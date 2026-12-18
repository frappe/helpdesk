import json
import uuid
from email.utils import parseaddr
from urllib.parse import unquote, urlparse

import frappe
from bs4 import BeautifulSoup, Comment
from frappe import _
from frappe.core.page.permission_manager.permission_manager import remove
from frappe.desk.form.assign_to import add as assign
from frappe.desk.form.assign_to import clear as clear_all_assignments
from frappe.desk.form.assign_to import get as get_assignees
from frappe.email.email_body import get_message_id
from frappe.model.document import Document
from frappe.permissions import add_permission, update_permission_property
from frappe.query_builder.functions import Max
from frappe.utils import (
    add_to_date,
    cint,
    get_email_address,
    get_email_addresses,
    get_string_between,
    get_url,
    get_user_by_email,
    get_user_display_id,
    getdate,
    now_datetime,
)
from frappe.utils.html_utils import sanitize_html
from pypika.functions import Count
from pypika.queries import Query
from pypika.terms import Criterion, ExistsCriterion

from helpdesk.consts import SERVER_COMPUTED_FIELDS, TICKET_INTERNAL_FIELD_PERMLEVEL
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import is_customer_manager
from helpdesk.helpdesk.doctype.hd_settings.helpers import (
    get_default_email_content,
    is_email_content_empty,
)
from helpdesk.helpdesk.utils.email import (
    default_outgoing_email_account,
    default_ticket_outgoing_email_account,
)
from helpdesk.integrations.whatsapp.outgoing import get_first_agent_reply_on
from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE
from helpdesk.notifications import clear as clear_notifications
from helpdesk.notifications import notify_ticket_reopened
from helpdesk.utils import (
    CUSTOMER_PORTAL_ROOT,
    agent_only,
    capture_customer_event,
    capture_event,
    get_agents_team,
    get_customers,
    get_doc_room,
    get_user_contact,
    is_admin,
    is_agent,
    publish_event,
)

from ..hd_service_level_agreement.utils import get_sla
from ..hd_ticket_task.exceptions import OpenTasksError
from ..hd_ticket_task.hd_ticket_task import (
    CLOSED_STATUSES,
    delete_ticket_tasks,
    get_open_tasks,
    log_ticket_activity,
)
from .customer_edit_controller import CustomerEditController
from .ticket_origin import resolve_ticket_origin

customer_not_allowed_fields = ["customer", "source"]


class HDTicket(Document, CustomerEditController):
    @property
    def default_open_status(self):
        return frappe.db.get_value(
            "HD Service Level Agreement",
            self.sla,
            "default_ticket_status",
        ) or frappe.db.get_single_value("HD Settings", "default_ticket_status")

    @property
    def ticket_reopen_status(self):
        return frappe.db.get_value(
            "HD Service Level Agreement",
            self.sla,
            "ticket_reopen_status",
        ) or frappe.db.get_single_value("HD Settings", "ticket_reopen_status")

    def publish_update(self):
        room = get_doc_room("HD Ticket", self.name)
        publish_event(
            "helpdesk:ticket-update", room=room, data={"ticket_id": self.name}
        )
        if self.has_customer_visible_change():
            self.notify_customers()

    def has_customer_visible_change(self) -> bool:
        """Customers can't read internal fields; no ping for those alone."""
        # The email is visible, though the fields it sets may all be internal
        if self.flags.new_communication:
            return True
        before = self.get_doc_before_save()
        return not before or any(
            self.get(df.fieldname) != before.get(df.fieldname)
            for df in self.meta.fields
            if df.permlevel < TICKET_INTERNAL_FIELD_PERMLEVEL
        )

    def on_trash(self):
        # resolve customers before the row is gone
        self.notify_customers()
        self.delete_tasks()

    def autoname(self):
        return self.name

    def before_insert(self):
        self.generate_key()
        self.apply_ticket_insert_rules()

    def validate_higher_perm_levels(self):
        # ahead of the framework's silent reset of fields the user cannot write,
        # so a customer's change is refused out loud instead of vanishing
        self.prevent_customer_edits()
        super().validate_higher_perm_levels()

    def before_validate(self):
        self.check_update_perms()
        self.set_ticket_type()
        self.set_raised_by()
        self.set_priority()
        self.set_first_responded_on()
        self.set_feedback_values()
        self.set_default_status()
        self.set_status_category()
        self.set_sla()

        self.validate_portal_contact()
        self.set_contact()
        self.set_customer()
        self.set_ticket_origin()

    def validate(self):
        self.validate_source()
        self.validate_feedback()
        self.validate_open_tasks()

    def before_save(self):
        self.set_resolution_date()
        self.apply_sla()
        self.handle_email_feedback()

        if self.is_new():
            self.raised_outside_working_hours = (
                self.is_currently_outside_working_hours()
            )

    def _get_rendered_template(
        self, content: str, default_content: str, args: dict[str, str] | None = None
    ):
        if args is None:
            args = dict()
        template_args = {
            "doc": self.as_dict(),
        }
        for key, value in args.items():
            template_args[key] = value
        return frappe.render_template(  # nosemgrep
            default_content if is_email_content_empty(content) else content,
            template_args,
        )

    def handle_email_feedback(self):
        if (
            self.is_new()
            or self.source != "Email"
            or self.feedback_rating
            or not self.has_value_changed("status")
            or not self.key
        ):
            return

        [is_email_feedback_enabled, email_feedback_status] = frappe.get_cached_value(
            "HD Settings",
            "HD Settings",
            ["enable_email_ticket_feedback", "send_email_feedback_on_status"],
        )

        send_feedback_email = int(is_email_feedback_enabled) and (
            email_feedback_status == self.status
            or email_feedback_status == ""
            and self.status == "Closed"
        )

        if not send_feedback_email:
            return

        in_reply_to = self._last_threadable_communication()

        url = f"{frappe.utils.get_url()}/ticket-feedback/new?key={self.key}"
        feedback_email_content = frappe.db.get_single_value(
            "HD Settings", "feedback_email_content"
        )
        default_feedback_email_content = get_default_email_content("share_feedback")
        try:
            frappe.sendmail(
                recipients=[self.raised_by],
                subject=self.get_reply_subject(in_reply_to),
                message=self._get_rendered_template(
                    feedback_email_content,
                    default_feedback_email_content,
                    {"url": url},
                ),
                reference_doctype="HD Ticket",
                reference_name=self.name,
                now=self.instantly_send_email(),
                in_reply_to=in_reply_to,
                email_headers={"X-Auto-Generated": "hd-email-feedback"},
            )
            frappe.msgprint(_("Feedback email has been sent to the customer"))
        except Exception as e:
            frappe.throw(_("Could not send feedback email,due to: {0}").format(str(e)))

    def after_insert(self):
        # Telemetry Event
        self.capture_ticket_created_telemetry_events()
        publish_event("helpdesk:new-ticket")

        # a WhatsApp ticket's first message lives in its WhatsApp thread
        if self.get("description") and self.source != "WhatsApp":
            self.create_communication_via_contact(self.description, new_ticket=True)
            self.handle_inline_media_new_ticket()
        # after the first message, so its tag row follows that message in the timeline
        self.tag_first_ticket()

        send_ack_email = frappe.db.get_single_value(
            "HD Settings", "send_acknowledgement_email"
        )
        # neither old mail nor mail an agent recovered gets an acknowledgement
        muted = frappe.flags.initial_sync or self.flags.skip_acknowledgement
        if self.source == "Email" and not muted and send_ack_email:
            self.send_acknowledgement_email()

    def capture_ticket_created_telemetry_events(self):
        if self.subject == "Welcome to Helpdesk":
            return

        capture_event("ticket_created")
        if self.source == "Email":
            capture_event("ticket_created_via_email")
        if self.source == "WhatsApp":
            capture_event("ticket_created_via_whatsapp")
        if self.source == "Portal" and not is_agent():
            capture_event(
                "ticket_created_via_customer", {"entry_point": self.entry_point}
            )
            if self.entry_point == "Article":
                capture_event(
                    "ticket_created_from_article", {"article": self.source_article}
                )

        if self.ticket_split_from:
            self.add_comment(
                "Info", "split the ticket from #{0}".format(self.ticket_split_from)
            )
            capture_event("ticket_split")

    def tag_first_ticket(self):
        """Tag the first ticket a requester ever raises.

        This is a one-time tag, so it only applies to the first ticket a requester raises.
        """
        from helpdesk.api.tags import FIRST_TICKET_TAG, FIRST_TICKET_TAG_COLOR

        if not self.raised_by:
            return
        earlier_ticket = frappe.db.exists(
            "HD Ticket", {"raised_by": self.raised_by, "name": ["!=", self.name]}
        )
        if earlier_ticket:
            return

        self.add_tag(FIRST_TICKET_TAG, FIRST_TICKET_TAG_COLOR)
        # The system adds this tag, but its Tag comment took the session user (often the customer).
        frappe.db.set_value(
            "Comment",
            {
                "reference_doctype": self.doctype,
                "reference_name": self.name,
                "comment_type": "Tag",
                "content": FIRST_TICKET_TAG,
            },
            {
                "owner": "Administrator",
                "comment_email": "Administrator",
                "comment_by": frappe.utils.get_fullname("Administrator"),
            },
            update_modified=False,
        )

    def on_update(self):
        # flake8: noqa
        if self.status_category == "Open":
            if (
                self.get_doc_before_save()
                and self.get_doc_before_save().status_category != "Open"
            ):
                agents = self.get_assigned_agents()
                if agents:
                    notify_ticket_reopened(
                        self.name,
                        [agent.name for agent in agents],
                        reopened_by=self.flags.reopened_by,
                    )

        self.remove_assignment_if_not_in_team()
        self.publish_update()
        self.capture_update_telemetry_events()

    def capture_update_telemetry_events(self):
        capture_event("ticket_updated")

        if self.has_value_changed("status"):
            capture_event("ticket_status_updated")
        if (
            self.has_value_changed("status_category")
            and self.status_category == "Resolved"
        ):
            capture_event("ticket_resolved")
            capture_customer_event("ticket_closed_by_customer")
        if self.has_value_changed("feedback_rating") and self.feedback_rating:
            capture_customer_event(
                "ticket_rated", {"stars": round(self.feedback_rating * 5)}
            )

    def set_ticket_type(self):
        if self.ticket_type:
            return
        self.ticket_type = (
            frappe.db.get_single_value("HD Settings", "default_ticket_type") or ""
        )

    def set_raised_by(self):
        # a WhatsApp customer may have no email; never fall back to the session user
        if self.raised_by or self.source == "WhatsApp":
            return
        if frappe.session.user == "Guest":
            self.raised_by = frappe.session.user
            return
        self.raised_by = get_email_address()

    def set_ticket_origin(self):
        # after the permlevel reset, which would wipe these for a customer
        if not self.is_new() or self.flags.ticket_origin is None:
            return
        self.update(resolve_ticket_origin(self.flags.ticket_origin))

    def validate_portal_contact(self) -> None:
        """Block non-agent users from attributing a ticket to another contact.

        Agents are unrestricted, and so are system channels like email intake,
        which run as Administrator.
        """
        if is_agent():
            return
        if not self.contact:
            return
        if not self.is_new() and not self.has_value_changed("contact"):
            return

        if self.contact != self.get_session_contact():
            frappe.throw(
                _("You can only raise tickets for your own contact."),
                frappe.PermissionError,
            )

    def get_session_contact(self) -> str | None:
        """Resolve the Contact owned by the current session user.

        Match strictly on the ``user`` link. Fall back to the email only when
        it is the session user's own verified email and the Contact is not
        already linked to a different user, so an unrelated record that merely
        shares the email can never satisfy the ownership check.
        """
        contact = get_user_contact()
        if contact:
            return contact

        user_email = frappe.db.get_value("User", frappe.session.user, "email")
        if not user_email:
            return None
        return frappe.db.get_value(
            "Contact", {"email_id": user_email, "user": ("in", ("", None))}
        )

    def set_contact(self):
        email_id = parseaddr(self.raised_by)[1]
        # flake8: noqa
        if email_id:
            if not self.contact:
                contact = frappe.db.get_value("Contact", {"email_id": email_id})
                if contact:
                    self.contact = contact

    def set_customer(self):
        # For existing tickets, only validate if customer value has changed
        if not self.is_new() and not self.has_value_changed("customer"):
            return

        contact_customers = get_customers(contact=self.contact) if self.contact else []

        if self.customer:
            if self.customer not in contact_customers and not is_agent():
                frappe.throw(
                    _(
                        "The selected customer {0} is not linked to the contact {1}."
                        "Please select a valid customer or update the contact's linked customers."
                    ).format(self.customer, self.contact),
                    frappe.ValidationError,
                )
            return

        if not frappe.db.get_single_value(
            "HD Settings", "auto_set_customer_from_contact"
        ):
            return

        # Auto-set customer only for new tickets
        if self.is_new() and self.contact:
            if len(contact_customers) == 1:
                self.customer = contact_customers[0]
            elif (
                len(contact_customers) > 1
                and not is_agent()
                and self.source == "Portal"
            ):
                frappe.throw(
                    _(
                        "The contact {0} is linked to multiple customers. Please select the customer manually."
                    ).format(self.contact),
                    frappe.ValidationError,
                )

    def set_priority(self):
        if self.priority:
            return
        self.priority = frappe.get_cached_value(
            "HD Ticket Type", self.ticket_type, "priority"
        ) or frappe.get_cached_value("HD Settings", "HD Settings", "default_priority")

    def set_first_responded_on(self):
        if self.is_new():
            return
        if self.first_responded_on:
            return

        old_status_category = (
            self.get_doc_before_save().status_category
            if self.get_doc_before_save()
            else None
        )
        is_closed_or_resolved = (
            old_status_category == "Open" and self.status_category == "Resolved"
        )

        if self.status_category == "Paused" or is_closed_or_resolved:
            self.first_responded_on = frappe.utils.now_datetime()

    def set_feedback_values(self):
        if not self.feedback:
            return
        feedback_option = frappe.get_doc("HD Ticket Feedback Option", self.feedback)
        self.feedback_rating = feedback_option.rating

    @property
    def has_agent_replied(self) -> bool:
        if self.source == WHATSAPP_SOURCE:
            return bool(get_first_agent_reply_on(self.name))
        return bool(
            frappe.db.exists(
                "Communication",
                {
                    "reference_doctype": "HD Ticket",
                    "reference_name": self.name,
                    "sent_or_received": "Sent",
                },
            )
        )

    def validate_source(self) -> None:
        """The channel a ticket came in through is fixed once it exists."""
        if not self.is_new() and self.has_value_changed("source"):
            frappe.throw(_("The ticket source cannot be changed."))

    def validate_feedback(self):
        is_feedback_mandatory = frappe.get_cached_value(
            "HD Settings", "HD Settings", "is_feedback_mandatory"
        )
        if (
            self.feedback_rating
            or self.status_category != "Resolved"
            or is_agent()
            or not self.has_agent_replied
            or not is_feedback_mandatory
        ):
            return

        frappe.throw(
            _("Ticket must be resolved with a feedback"), frappe.ValidationError
        )

    def validate_open_tasks(self) -> None:
        """Block entry into a Resolved-category status while tasks are open, unless
        HD Settings allows it; customers closing from the portal are never blocked."""
        if self.is_new() or self.flags.ignore_task_check:
            return
        if not self.is_entering_resolved_category():
            return
        open_tasks = get_open_tasks(self.name)
        if not open_tasks:
            return
        if not is_agent():
            log_ticket_activity(
                self.name,
                _("closed the ticket with {0} open tasks").format(len(open_tasks)),
            )
            return
        if frappe.db.get_single_value(
            "HD Settings", "allow_resolution_with_open_tasks"
        ):
            log_ticket_activity(
                self.name,
                _("resolved the ticket with {0} open tasks").format(len(open_tasks)),
            )
            return
        titles = ", ".join(f"“{task.title}”" for task in open_tasks[:3])
        frappe.throw(
            _("Close or cancel its {0} open tasks before resolving: {1}").format(
                len(open_tasks), titles
            ),
            OpenTasksError,
            title=_("Ticket has open tasks"),
        )

    def is_entering_resolved_category(self) -> bool:
        # from the statuses: set_status_category keeps a stale status_category
        before = self.get_doc_before_save()
        if not before or before.status == self.status:
            return False

        def category(status: str) -> str | None:
            return frappe.get_cached_value("HD Ticket Status", status, "category")

        return (
            category(self.status) == "Resolved"
            and category(before.status) != "Resolved"
        )

    def delete_tasks(self) -> None:
        delete_ticket_tasks(self.name)

    def generate_key(self):
        self.key = uuid.uuid4()

    def remove_assignment_if_not_in_team(self):
        """
        Removes the assignment if the agent is not in the team.
        Should be called inside on_update
        """
        if self.is_new():
            return
        if not self.agent_group or (hasattr(self, "_assign") and not self._assign):
            return
        if self.has_value_changed("agent_group") and self.status_category == "Open":
            current_assigned_agent = self.get_assigned_agent()
            if not current_assigned_agent:
                return
            is_agent_in_assigned_team = self.agent_in_assigned_team(
                current_assigned_agent, self.agent_group
            )

            if (
                not is_agent_in_assigned_team
            ) and self.users_present_in_team_assignment_rule():
                clear_all_assignments("HD Ticket", self.name)

    def agent_in_assigned_team(self, agent, team):
        return frappe.db.exists(
            "HD Team Member",
            {
                "parent": team,
                "user": agent,
            },
        )

    def users_present_in_team_assignment_rule(self):
        if not self.agent_group:
            return False

        assignment_rule = frappe.db.get_value(
            "HD Team", self.agent_group, "assignment_rule"
        )
        if not assignment_rule:
            return False

        is_disabled = frappe.db.get_value(
            "Assignment Rule", assignment_rule, "disabled"
        )
        if is_disabled:
            return False

        users = frappe.get_all(
            "Assignment Rule User", filters={"parent": assignment_rule}
        )
        if not users:
            return False

        return True

    @frappe.whitelist()
    @agent_only
    def assign_agent(self, agent: str):
        """Assign the ticket to `agent` (a user ID), alongside any current assignees.
        The agent is notified and emailed. Agents only."""
        # core assign_to notifies and emails the agent (self-assign suppressed);
        # its Notification Log row derives app="helpdesk" from the ticket
        assign({"assign_to": [agent], "doctype": "HD Ticket", "name": self.name})

    def get_assigned_agents(self):
        assignees = get_assignees({"doctype": "HD Ticket", "name": self.name})
        if len(assignees) > 0:
            names = [assignee.owner for assignee in assignees]
            return frappe.get_all("HD Agent", filters={"name": ["in", names]})

    def get_assigned_agent(self):
        # TODO: deprecate this
        # for some reason _assign is not set, maybe a framework bug?
        if hasattr(self, "_assign") and self._assign:
            assignees = json.loads(self._assign)
            if len(assignees) > 0:
                # TODO: temporary fix, remove this when only agents can be assigned to ticket
                exists = frappe.db.exists("HD Agent", assignees[0])
                if exists:
                    return assignees[0]

        assignees = get_assignees({"doctype": "HD Ticket", "name": self.name})
        if len(assignees) > 0:
            # TODO: temporary fix, remove this when only agents can be assigned to ticket
            return frappe.db.exists("HD Agent", assignees[0].owner)

        return None

    def skip_email_workflow(self):
        skip: str = frappe.get_value("HD Settings", None, "skip_email_workflow") or "0"

        return bool(int(skip))

    def _resolve_sender_email(self, email_account_name, from_email_id):
        if not email_account_name:
            sender_email = self.sender_email()
            return sender_email, (sender_email.name if sender_email else None)

        if not frappe.db.exists("Email Account", email_account_name):
            frappe.throw(_("No Email Account found for {0}").format(from_email_id))

        sender_email = frappe._dict(name=email_account_name, email_id=from_email_id)
        return sender_email, email_account_name

    def instantly_send_email(self):
        check: str = (
            frappe.get_value("HD Settings", None, "instantly_send_email") or "0"
        )

        return bool(int(check))

    @frappe.whitelist()
    def get_last_communication(self):
        """The ticket's newest Communication (email or reply) as a document, or None."""
        filters = {
            "reference_doctype": "HD Ticket",
            "reference_name": ["=", str(self.name)],
        }

        try:
            communication = frappe.get_last_doc(
                "Communication",
                filters=filters,
            )

            return communication
        except Exception:
            return None

    def _last_threadable_communication(self) -> str | None:
        """Name of the newest communication that has a message_id.

        Frappe builds In-Reply-To from that field, so a communication without one
        cannot be replied to. Portal replies sent no email and have none.
        """
        return frappe.db.get_value(
            "Communication",
            {
                "reference_doctype": "HD Ticket",
                "reference_name": str(self.name),
                "message_id": ["is", "set"],
            },
            "name",
            order_by="creation desc",
        )

    def get_reply_subject(self, in_reply_to: str | None) -> str:
        """`Re:` only with a parent to thread on; spam filters flag a `Re:` without
        In-Reply-To as a fake reply."""
        return f"Re: {self.subject}" if in_reply_to else self.subject

    def last_communication_email(self):
        if not (communication := self.get_last_communication()):
            return

        if not communication.email_account:
            return

        email_account = frappe.get_doc("Email Account", communication.email_account)

        if not email_account.enable_outgoing:
            return

        return email_account

    def sender_email(self):
        """
        Find an email to use as sender. Fall back through multiple choices

        :return: `Email Account`
        """
        if email_account := self.last_communication_email():
            return email_account

        if email_account := default_ticket_outgoing_email_account():
            return email_account

        if email_account := default_outgoing_email_account():
            return email_account

    @property
    def portal_uri(self):
        root_uri = frappe.utils.get_url()
        return f"{root_uri}{CUSTOMER_PORTAL_ROOT}/my-tickets/{self.name}"

    @frappe.whitelist()
    def new_comment(self, content: str, attachments: list[str] = []):
        """Add an internal comment (HTML `content`) to the ticket; return its name.
        Agents only. The caller's own uploads among `attachments` (dicts with
        `file_url`) and embedded images move onto the comment, so customers can't
        read them."""
        if not is_agent():
            frappe.throw(
                _("You are not permitted to add a comment"), frappe.PermissionError
            )
        comment = self.add_comment("Comment", content)
        urls = [a.get("file_url") for a in attachments if a.get("file_url")]
        soup = BeautifulSoup(content or "", "html.parser")
        urls += [
            tag["src"] for tag in soup.find_all(["img", "video"]) if tag.has_attr("src")
        ]
        self.claim_comment_files(comment.name, urls)
        return comment.name

    def claim_comment_files(self, comment: str, urls: list[str]):
        """Move a comment's files off the ticket and onto the comment.

        The editor uploads against the ticket, which every customer on it can
        read. Only the comment is agent-only, so the file has to hang off the
        comment to inherit that, and no row may be left on the ticket: any one
        readable row serves the url (see frappe's `find_file_by_url`).
        """
        if not urls:
            return
        # Someone else's file was embedded, not uploaded here; leave it be
        claimed = frappe.get_all(
            "File",
            filters={
                "file_url": ["in", urls],
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": self.name,
                "owner": frappe.session.user,
            },
            pluck="name",
        )
        for name in claimed:
            frappe.db.set_value(
                "File",
                name,
                {"attached_to_doctype": "Comment", "attached_to_name": comment},
            )
        # own uploads only: a row on the comment makes its url servable to readers
        owned = frappe.get_all(
            "File",
            filters={"file_url": ["in", urls], "owner": frappe.session.user},
            pluck="file_url",
        )
        for url in set(owned):
            self.attach_file_with_doc("Comment", comment, url)

    @frappe.whitelist()
    @agent_only
    def reply_via_agent(
        self,
        message: str,
        from_email: dict | None = None,
        to: str | None = None,
        cc: str | None = None,
        bcc: str | None = None,
        attachments: list[str] = [],
    ):
        """Reply on the ticket as an agent and return the Communication name.
        Agents only. Emails `to`/`cc`/`bcc` from `from_email` (`email_id`,
        `email_account`) or the default account, unless HD Settings skips email or
        has agent reply emails off. With no recipient given, `to` is the ticket's
        `raised_by`. `attachments` are File names."""
        if not is_agent():
            frappe.throw(
                _("You are not permitted to reply as an agent"), frappe.PermissionError
            )
        if self.source == "WhatsApp":
            frappe.throw(_("Reply to this ticket on WhatsApp."))
        skip_email_workflow = self.skip_email_workflow()
        medium = "" if skip_email_workflow else "Email"
        in_reply_to = self._last_threadable_communication()
        subject = self.get_reply_subject(in_reply_to)
        from_email_id = from_email.get("email_id") if from_email else None
        email_account_name = from_email.get("email_account") if from_email else None
        sender = from_email_id or get_email_address()
        # the UI always sends `to`; a caller that names nobody means the customer
        if to is None and not cc and not bcc:
            to = self.raised_by
        recipients = to

        sender_email = None
        if not skip_email_workflow:
            sender_email, email_account_name = self._resolve_sender_email(
                email_account_name, from_email_id
            )

        if recipients == "Administrator":
            recipients = frappe.get_value("User", "Administrator", "email")

        communication = frappe.get_doc(
            {
                "bcc": bcc,
                "cc": cc,
                "communication_medium": medium,
                "communication_type": "Communication",
                "content": message,
                "doctype": "Communication",
                "email_account": email_account_name,
                "email_status": "Open",
                "recipients": recipients,
                "reference_doctype": "HD Ticket",
                "reference_name": self.name,
                "sender": sender,
                "sender_full_name": frappe.utils.get_fullname(),
                "sent_or_received": "Sent",
                "status": "Linked",
                "subject": subject,
                "in_reply_to": in_reply_to,
            }
        )

        # Each reply needs its own id so the next reply can point at it. Saved after
        # the send below, not here.
        should_send_email = not skip_email_workflow and frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_via_agent"
        )
        message_id = None
        if should_send_email:
            # fail before writing anything we would have to undo
            if not sender_email:
                frappe.throw(
                    _(
                        "Unable to send email. Please setup default outgoing email account."
                    )
                )
            message_id = get_string_between("<", get_message_id(), ">")

        communication.insert(ignore_permissions=True)
        capture_event("agent_replied")

        _attachments = []

        for attachment in attachments:
            file_url = frappe.db.get_value("File", attachment, "file_url")
            self.attach_file_with_doc("Communication", communication.name, file_url)
            self.attach_file_with_doc("HD Ticket", self.name, file_url)
            _attachments.append({"file_url": file_url})

        if not should_send_email:
            return communication.name

        message = self.parse_content(message)

        reply_to_email = sender_email.email_id
        rendered_template: str | None = None
        if self.source == "Portal":
            email_content = frappe.db.get_single_value(
                "HD Settings", "reply_via_agent_email_content"
            )
            default_email_content = get_default_email_content("reply_via_agent")
            try:
                rendered_template = self._get_rendered_template(
                    email_content,
                    default_email_content,
                    {"message": message, "ticket_url": self.portal_uri},
                )
            except Exception as e:
                frappe.throw(_("Could not an email due to: {0}").format(str(e)))

        send_delayed = True
        send_now = False

        if self.instantly_send_email():
            send_delayed = False
            send_now = True

        try:
            queued_email = frappe.sendmail(
                attachments=_attachments,
                bcc=bcc,
                cc=cc,
                communication=communication.name,
                delayed=send_delayed,
                expose_recipients="header",
                message=rendered_template if rendered_template is not None else message,
                as_markdown=True,
                now=send_now,
                recipients=recipients,
                reference_doctype="HD Ticket",
                reference_name=self.name,
                reply_to=reply_to_email,
                sender=reply_to_email,
                subject=subject,
                with_container=False,
                in_reply_to=communication.in_reply_to,
                message_id=message_id,
            )
        except Exception as e:
            frappe.throw(str(e))

        # Save the id now that a mail is queued carrying it. A reply we could not hand
        # off keeps no id, so it can never become the next reply's parent.
        if queued_email:
            communication.db_set("message_id", message_id)

        return communication.name

    @frappe.whitelist(allow_website_user=True)
    # flake8: noqa
    def create_communication_via_contact(
        self,
        message: str,
        attachments: list[dict] | None = None,
        new_ticket: bool = False,
    ):
        """Post a customer reply on the ticket from the session user.
        Unless `new_ticket`, reopens the ticket and, if HD Settings says so, emails
        the assigned agents. `attachments` are File records (`name`) the caller
        uploaded; they move onto the reply."""
        if not new_ticket and self.source == "WhatsApp":
            frappe.throw(_("Reply to this ticket on WhatsApp."), frappe.PermissionError)
        if not new_ticket and frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_to_agent"
        ):
            # send email to assigned agents
            self.send_reply_email_to_agent(message)

        # if self.status_category == "Paused" and not new_ticket:
        if not new_ticket:
            self.status = self.ticket_reopen_status
            # flag for allowing status change when reply came in outside support portal
            self.flags.customer_reply_reopen = True
            self.save(ignore_permissions=True)

        c = frappe.new_doc("Communication")
        c.communication_type = "Communication"
        c.communication_medium = "Email"
        c.sent_or_received = "Received"
        c.email_status = "Open"
        c.subject = f"Re: {self.subject}"
        c.sender = get_user_display_id()
        c.content = message
        c.status = "Linked"
        c.reference_doctype = "HD Ticket"
        c.reference_name = self.name
        c.ignore_permissions = True
        c.ignore_mandatory = True
        c.save(ignore_permissions=True)
        if not new_ticket:
            capture_customer_event("customer_replied")

        _attachments = self.get("attachments") or attachments or []
        if not len(_attachments):
            return
        QBFile = frappe.qb.DocType("File")
        condition_name = [QBFile.name == i["name"] for i in _attachments]
        unattached_or_this_ticket = (
            QBFile.attached_to_name.isnull()
            | (QBFile.attached_to_name == "")
            | (
                (QBFile.attached_to_doctype == "HD Ticket")
                & (QBFile.attached_to_name == self.name)
            )
        )
        frappe.qb.update(QBFile).set(QBFile.attached_to_name, c.name).set(
            QBFile.attached_to_doctype, "Communication"
        ).where(Criterion.any(condition_name)).where(
            QBFile.owner == frappe.session.user
        ).where(
            unattached_or_this_ticket
        ).run()

        # attach files to ticket
        file_urls = frappe.get_all(
            "File", filters={"attached_to_name": c.name}, pluck="file_url"
        )
        for url in file_urls:
            self.attach_file_with_doc("HD Ticket", self.name, url)

    def handle_inline_media_new_ticket(self):
        soup = BeautifulSoup(self.description, "html.parser")
        urls = {
            get_site_file_url(tag.get("src")) for tag in soup.find_all(["img", "video"])
        }
        urls.discard(None)
        if not urls:
            return
        # an image pasted twice is uploaded twice under one URL, so a URL can match
        # several Files; the same URL means the same bytes, so attach them all
        files = frappe.get_all(
            "File",
            filters={
                "file_url": ["in", list(urls)],
                "attached_to_doctype": ["is", "not set"],
                "owner": frappe.session.user,
            },
            pluck="name",
        )
        for name in files:
            doc = frappe.get_doc("File", name)
            doc.attached_to_doctype = "HD Ticket"
            doc.attached_to_name = self.name
            doc.save()

    def send_reply_email_to_agent(
        self, message: str = "Please check the latest update on the portal."
    ):
        assigned_agents = self.get_assigned_agents()
        if not assigned_agents:
            return

        recipients = list(get_email_addresses(a.name for a in assigned_agents))

        email_content = frappe.db.get_single_value(
            "HD Settings", "reply_email_to_agent_content"
        )
        default_email_content = get_default_email_content("reply_to_agents")
        try:
            frappe.sendmail(
                recipients=recipients,
                # a notice, not a reply to a mail the agents got, so no `Re:`
                subject=_("New reply on {0} (#{1})").format(self.subject, self.name),
                message=self._get_rendered_template(
                    email_content,
                    default_email_content,
                    {
                        "ticket_url": frappe.utils.get_url(
                            "/helpdesk/tickets/" + str(self.name)
                        ),
                        "message": message,
                    },
                ),
                reference_doctype="HD Ticket",
                reference_name=self.name,
                now=self.instantly_send_email(),
            )
        except Exception as e:
            frappe.throw(_(e))

    def send_acknowledgement_email(self):
        acknowledgement_email_content = frappe.db.get_single_value(
            "HD Settings", "acknowledgement_email_content"
        )
        default_acknowledgement_email_content = get_default_email_content(
            "acknowledgement"
        )

        try:
            frappe.sendmail(
                recipients=[self.raised_by],
                subject=_("Ticket #{0}: We've received your request").format(self.name),
                message=self._get_rendered_template(
                    acknowledgement_email_content,
                    default_acknowledgement_email_content,
                ),
                reference_doctype="HD Ticket",
                reference_name=self.name,
                now=self.instantly_send_email(),
                expose_recipients="header",
                email_headers={"X-Auto-Generated": "hd-acknowledgement"},
            )
        except Exception as e:
            frappe.throw(
                _("Could not send an acknowledgement email due to: {0}").format(str(e))
            )

    @frappe.whitelist()
    def mark_seen(self) -> int:
        """Mark the ticket seen and its notifications read; return the count cleared.
        Seen and viewed by the session user, and only their helpdesk notifications."""
        self.add_viewed(
            unique_views=True, force=True
        )  # Document class method, no way to add unique_views via document settings, hence used force and unique_views=True
        self.add_seen()
        return clear_notifications(ticket=self.name)

    def is_valid_status_transition(self) -> bool:
        """Closing an already-resolved ticket wraps up an outcome, it is not a new one."""
        if self.is_new() or not self.has_value_changed("status"):
            return False
        if self.status != "Closed":
            return True
        previous = self.get_doc_before_save()
        return not previous or previous.status_category != "Resolved"

    def set_resolution_date(self):
        """Stamp when the ticket was resolved. Runs for every ticket, with or
        without an SLA, since it is what resolution analytics bucket by."""
        if not self.is_valid_status_transition():
            return

        if self.status_category != "Resolved":
            self.resolution_date = None
            self.resolution_time = None  # apply_sla() won't run to clear it if no SLA is attached, so clear it here
            return
        if self.resolution_date and not self.has_value_changed("status_category"):
            return
        self.resolution_date = now_datetime()

    def set_sla(self):
        """
        Find an SLA to apply to this ticket.

        If no SLA is found, clear the SLA fields. If an SLA is found, set the SLA field
        """
        if sla := get_sla(self):
            self.sla = sla.name
        else:
            self.clear_sla_fields()

    def clear_sla_fields(self):
        """If no sla is found, clear the sla fields. The clock start is kept, so
        flapping a condition off and on buys no time."""
        self.sla = None
        self.response_by = None
        self.resolution_by = None
        if self.status_category != "Paused":
            self.on_hold_since = (
                None  # else the detached window is added into the hold time.
            )
        if self.agreement_status != "Failed":
            self.agreement_status = None

    def apply_sla(self):
        """
        Apply SLA if set.
        """
        if sla := self.get_sla():
            sla.apply(self)

    def get_sla(self):
        if not self.sla:
            return None
        return frappe.get_doc("HD Service Level Agreement", self.sla)

    def get_overdue_by(self) -> dict:
        sla = self.get_sla()
        if not sla or self.status_category == "Paused":
            return {}
        now = now_datetime()
        return {
            "response": (
                None
                if self.first_responded_on
                else sla.get_time_past(self.response_by, now)
            ),
            "resolution": (
                None
                if self.resolution_date
                else sla.get_time_past(self.resolution_by, now)
            ),
        }

    def is_currently_outside_working_hours(self):
        """Return True if today is a holiday or now is outside this SLA's working hours."""
        sla = self.get_sla()
        if not sla:
            return False
        if getdate() in sla.get_holidays():
            return True
        return not sla.is_working_time(now_datetime(), sla.get_working_hours())

    def set_default_status(self):
        if self.is_new():
            self.status = self.default_open_status

    def set_status_category(self):
        self.status_category = self.status_category or frappe.get_value(
            "HD Ticket Status",
            self.status,
            "category",
        )

    def get_merge_target(self):
        # Follow the chain of merged tickets to the final, non-merged ticket. Return None
        # if the chain dead-ends on a missing ticket or loops back on itself (a corrupt
        # cycle), so a reply is never redirected onto another merged ticket.
        current_ticket_name = self.merged_with
        visited_ticket_names = {self.name}
        while current_ticket_name and current_ticket_name not in visited_ticket_names:
            ticket = frappe.db.get_value(
                "HD Ticket",
                current_ticket_name,
                ["is_merged", "merged_with"],
                as_dict=True,
            )
            if not ticket:
                return None
            visited_ticket_names.add(current_ticket_name)
            if not ticket.is_merged:
                return current_ticket_name
            if not ticket.merged_with:
                return None
            current_ticket_name = ticket.merged_with
        return None

    def record_agent_response(self):
        """Stamp an agent's reply, by email or WhatsApp, for SLA and status."""
        self.first_responded_on = self.first_responded_on or frappe.utils.now_datetime()
        self.last_agent_response = frappe.utils.now_datetime()

        # TODO: remove this feature once we add automation feature
        if frappe.db.get_single_value("HD Settings", "auto_update_status"):
            self.status = frappe.db.get_single_value("HD Settings", "update_status_to")

    def redirect_communication_to_merge_target(self, communication):
        merge_target_name = self.get_merge_target()
        if not merge_target_name:
            return False
        communication.db_set("reference_name", merge_target_name)
        merge_target = frappe.get_doc("HD Ticket", merge_target_name)
        merge_target.on_communication_update(communication)
        return True

    # `on_communication_update` is a special method exposed from `Communication` doctype.
    # It is called when a communication is updated. Beware of changes as this effectively
    # is an external dependency. Refer `communication.py` of Frappe framework for more.
    # Since this is called from communication itself, `c` is the communication doc.
    def on_communication_update(self, c):
        # A reply to a merged ticket belongs to its merge target; redirect it there. If no
        # safe target resolves (cycle/dead-end), fall through and handle it here so the
        # reply isn't dropped.
        if c.sent_or_received == "Received" and self.is_merged and self.merged_with:
            if self.redirect_communication_to_merge_target(c):
                return

        # If communication is incoming, then it is a reply from customer, and ticket must
        # be reopened.
        # handle re opening tickets for email
        if c.sent_or_received == "Received":
            # check if agent has replied

            if self.has_agent_replied:
                self.status = self.ticket_reopen_status
                self.flags.reopened_by = get_user_by_email(c.sender) or c.sender
            else:
                self.status = self.default_open_status
            # if received that means customer has replied
            self.last_customer_response = frappe.utils.now_datetime()
        # If communication is outgoing, it must be a reply from agent
        if c.sent_or_received == "Sent":
            # Ignore system notifications
            if c.communication_type and c.communication_type == "Automated Message":
                # no save follows to notify open pages
                self.publish_update()
                return
            self.record_agent_response()

        # email tickets are inserted blank; set_only_once refuses the save that
        # would fill it, so write it already sanitized the way that save would
        if not self.description:
            self.db_set(
                "description",
                sanitize_html(c.content, linkify=True),
                update_modified=False,
            )
        # portal replies save as the customer; the reset must keep server-set fields
        self.flags.ignore_permlevel_for_fields = list(SERVER_COMPUTED_FIELDS)
        self.flags.ignore_customer_edit_guard = True
        self.flags.new_communication = True
        # Save the ticket, allowing for hooks to run.
        self.save()

    def attach_file_with_doc(self, doctype, docname, file_url):
        if frappe.db.exists(
            "File",
            {
                "file_url": file_url,
                "attached_to_doctype": doctype,
                "attached_to_name": docname,
            },
        ):
            return
        file_doc = frappe.new_doc("File")
        file_doc.attached_to_doctype = doctype
        file_doc.attached_to_name = docname
        file_doc.file_url = file_url
        file_doc.save(ignore_permissions=True)

    @staticmethod
    def default_list_data(show_customer_portal_fields=False):
        columns = [
            {
                "label": "ID",
                "type": "Int",
                "key": "name",
                "width": "auto",
            },
            {
                "label": "Subject",
                "type": "Data",
                "key": "subject",
                "width": "25rem",
            },
            {
                "label": "Status",
                "type": "Select",
                "key": "status",
                "width": "8rem",
            },
            {
                "label": "First Response",
                "type": "Datetime",
                "key": "response_by",
                "width": "8rem",
            },
            {
                "label": "Resolution",
                "type": "Datetime",
                "key": "resolution_by",
                "width": "8rem",
            },
            {
                "label": "Assigned To",
                "type": "MultipleAvatar",
                "key": "_assign",
                "width": "8rem",
            },
            {
                "label": "Customer",
                "type": "Link",
                "key": "customer",
                "options": "HD Customer",
                "width": "8rem",
            },
            {
                "label": "Priority",
                "type": "Link",
                "options": "HD Ticket Priority",
                "key": "priority",
                "width": "10rem",
            },
            {
                "label": "Type",
                "type": "Link",
                "options": "HD Ticket Type",
                "key": "ticket_type",
                "width": "11rem",
            },
            {
                "label": "Team",
                "type": "Link",
                "options": "HD Team",
                "key": "agent_group",
                "width": "10rem",
            },
            {
                "label": "Contact",
                "type": "Link",
                "key": "contact",
                "options": "Contact",
                "width": "8rem",
            },
            {
                "label": "Rating",
                "type": "Rating",
                "key": "feedback_rating",
                "width": "10rem",
            },
            {
                "label": "Created",
                "type": "Datetime",
                "key": "creation",
                "options": "Contact",
                "width": "8rem",
            },
        ]
        customer_portal_columns = [
            {
                "label": "ID",
                "type": "Int",
                "key": "name",
                "width": "5rem",
            },
            {
                "label": "Subject",
                "type": "Data",
                "key": "subject",
                "width": "22rem",
            },
            {
                "label": "Status",
                "type": "Select",
                "key": "status",
                "width": "11rem",
            },
            {
                "label": "Priority",
                "type": "Link",
                "options": "HD Ticket Priority",
                "key": "priority",
                "width": "10rem",
            },
            {
                "label": "First response",
                "type": "Datetime",
                "key": "response_by",
                "width": "8rem",
            },
            {
                "label": "Resolution",
                "type": "Datetime",
                "key": "resolution_by",
                "width": "8rem",
            },
            {
                "label": "Team",
                "type": "Link",
                "options": "HD Team",
                "key": "agent_group",
                "width": "10rem",
            },
            {
                "label": "Created",
                "type": "Datetime",
                "key": "creation",
                "options": "Contact",
                "width": "8rem",
            },
        ]
        rows = [
            "name",
            "subject",
            "status",
            "priority",
            "ticket_type",
            "agent_group",
            "contact",
            "agreement_status",
            "response_by",
            "resolution_by",
            "customer",
            "first_responded_on",
            "modified",
            "creation",
            "_assign",
            "resolution_date",
        ]
        return {
            "columns": (
                customer_portal_columns if show_customer_portal_fields else columns
            ),
            "rows": rows,
        }

    def parse_content(self, content):
        """
        Finds 'src' attribute of img/video and replaces it  with 'embed' attribute
        embed tag is important because framework replaces it with <img src="cid:content_id">
        this in turn is displayed as an image in the mail sent to the customer
        """
        if not content:
            return ""

        soup = BeautifulSoup(content, "html.parser")

        # comments (e.g. Outlook MSO conditionals in quoted replies) get mangled
        # by the markdown conversion in sendmail and show up as visible text
        for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
            comment.extract()

        for tag in soup.find_all(["img", "video"]):
            # only site files can be embedded; external URLs must keep their src
            file_url = get_site_file_url(tag.get("src"))
            if not file_url:
                continue
            tag["embed"] = file_url
            del tag["src"]

        return str(soup)

    @staticmethod
    def filter_standard_fields(fields):
        return [f for f in fields if f["name"] not in customer_not_allowed_fields]

    def notify_customers(self):
        ping_customers(self)


def get_site_file_url(src: str | None) -> str | None:
    """Turn an absolute file URL of this site into its relative path.
    https://<this site>/private/files/x.png -> /private/files/x.png
    /private/files/x.png -> /private/files/x.png (already relative)
    Returns None for other sites or non-file links."""
    if not src:
        return None
    url = urlparse(src)
    if url.scheme or url.netloc:
        if url.scheme not in ("http", "https"):
            return None
        if url.netloc != urlparse(get_url()).netloc:
            return None
    path = unquote(url.path)
    if not path.startswith(("/private/files/", "/files/")):
        return None
    return path


def ping_customers(ticket):
    """Customers aren't in the ticket's room; ping each user's channel."""
    for user in get_customers_to_notify(ticket):
        frappe.publish_realtime(
            "helpdesk:ticket-update",
            {"ticket_id": ticket.name},
            user=user,
            after_commit=True,
        )


def get_customers_to_notify(ticket) -> set[str]:
    """Skips the author and agents: they refetch already.

    The readers `has_permission` lets in; not called per user, it repeats these lookups.
    """
    candidates = {ticket.owner}
    if ticket.raised_by:
        candidates.update({get_user_by_email(ticket.raised_by), ticket.raised_by})
    contacts = [ticket.contact] if ticket.contact else []
    if ticket.customer:
        contacts += frappe.get_all(
            "HD Customer Member",
            filters={"parent": ticket.customer, "is_manager": 1},
            pluck="contact_name",
        )
    if contacts:
        candidates.update(
            frappe.get_all(
                "Contact",
                filters={"name": ["in", contacts], "user": ["is", "set"]},
                pluck="user",
            )
        )
    candidates -= {None, "", "Guest", frappe.session.user}
    if not candidates:
        return set()
    users = frappe.get_all(
        "User",
        filters={"name": ["in", list(candidates)], "enabled": 1},
        pluck="name",
    )
    return {u for u in users if not is_agent(u)}


def publish_assignment_update(todo, method=None):
    """Assigning writes `_assign` without saving the ticket, so `on_update` never runs."""
    if todo.reference_type != "HD Ticket" or not todo.reference_name:
        return
    # only an assign, unassign or close changes `_assign`; True on insert
    if not todo.has_value_changed("status"):
        return
    ticket = frappe.db.get_value(
        "HD Ticket",
        todo.reference_name,
        ["name", "raised_by", "owner", "contact", "customer"],
        as_dict=True,
    )
    if ticket:
        ping_customers(ticket)


# Check if `user` has access to this specific ticket (`doc`). This implements extra
# permission checks which is not possible with standard permission system. This function
# is being called from hooks. `doc` is the ticket to check against
def has_permission(doc, user=None):
    user = user or frappe.session.user
    if is_admin(user):
        return True
    if user == doc.owner:
        return True
    # a user from before Frappe 17 has the address they raised it from as their ID
    if doc.raised_by and doc.raised_by in (get_email_address(user), user):
        return True
    if doc.contact and frappe.db.get_value("Contact", doc.contact, "user") == user:
        return True
    if is_customer_manager(doc.customer, user):
        return True
    if not is_agent(user):
        return False
    return _agent_has_permission(doc, user)


def _agent_has_permission(doc, user: str) -> bool:
    if not frappe.db.get_single_value("HD Settings", "restrict_tickets_by_agent_group"):
        return True
    show_tickets_without_team = frappe.db.get_single_value(
        "HD Settings", "do_not_restrict_tickets_without_an_agent_group"
    )
    if show_tickets_without_team and not doc.get("agent_group"):
        return True

    if doc.get("_assign"):
        try:
            if user in json.loads(doc._assign):
                return True
        except (ValueError, TypeError):
            return False

    teams = get_agents_team(user)
    if any(team.get("ignore_restrictions") for team in teams):
        return True

    team_names = [t.team_name for t in teams]
    is_team_member = frappe.db.exists(
        "HD Team Member", {"parent": ["in", team_names], "user": user}
    )
    return bool(is_team_member) and doc.get("agent_group") in team_names


# Custom perms for list query. Only the `WHERE` part
# https://frappeframework.com/docs/user/en/python-api/hooks#modify-list-query
def permission_query(user: str | None = None):
    user = user or frappe.session.user
    if is_admin(user):
        return
    if not is_agent(user):
        return _customer_query(user)
    return _agent_query(user)


def _customer_query(user: str) -> str:
    """Non-agents see their own tickets, plus all tickets of customers they manage."""
    query = _get_base_visibility(user)
    managed_customers = _get_managed_customers(user)
    if managed_customers:
        query += " OR " + _build_in_clause("customer", managed_customers)
    return query


def _agent_query(user: str) -> str | None:
    if not frappe.db.get_single_value("HD Settings", "restrict_tickets_by_agent_group"):
        return  # Restrictions disabled, return all tickets

    query = _get_base_visibility(user)

    show_tickets_without_team = frappe.db.get_single_value(
        "HD Settings", "do_not_restrict_tickets_without_an_agent_group"
    )
    if show_tickets_without_team:
        query += " OR (`tabHD Ticket`.agent_group is null OR `tabHD Ticket`.agent_group = '')"

    # An agent on a team with `ignore_restrictions` set can see every team's tickets.
    teams = get_agents_team(user)
    if any(team.get("ignore_restrictions") for team in teams):
        all_teams = frappe.get_all("HD Team", pluck="name")
        if not all_teams:
            return query
        query += " OR (" + _build_in_clause("agent_group", all_teams) + ")"
        if not show_tickets_without_team:
            query += " OR (`tabHD Ticket`.agent_group is null)"
        return query

    query += " OR (JSON_SEARCH(`tabHD Ticket`._assign, 'all', {u}) IS NOT NULL)".format(
        u=frappe.db.escape(user)
    )
    team_names = [t.get("team_name") for t in teams]
    if team_names:
        query += " OR (" + _build_in_clause("agent_group", team_names) + ")"
    return query


def _get_base_visibility(user: str) -> str:
    """WHERE fragment for tickets a user is directly tied to: owner, contact, or raiser."""

    # raised_by also matches the ID: before Frappe 17 that was the user's address
    query = (
        "(`tabHD Ticket`.owner = {u} OR `tabHD Ticket`.raised_by in ({u}, {email})"
    ).format(u=frappe.db.escape(user), email=frappe.db.escape(get_email_address(user)))
    if contacts := frappe.get_all("Contact", filters={"user": user}, pluck="name"):
        query += " OR " + _build_in_clause("contact", contacts)
    return query + ")"


def _get_managed_customers(user: str) -> list[str]:
    return [
        str(c.get("name"))
        for c in get_customers(user, get_roles=True)
        if c.get("is_manager")
    ]


def _build_in_clause(field: str, values: list[str]) -> str:
    _values = ", ".join(frappe.db.escape(v) for v in values)
    return f"`tabHD Ticket`.{field} in ({_values})"


def set_guest_ticket_creation_permission():
    doctype = "HD Ticket"
    add_permission(doctype, "Guest", 0)

    role = "Guest"
    permlevel = 0
    ptype = ["read", "write", "create", "if_owner"]

    for p in ptype:
        # update permissions
        update_permission_property(doctype, role, permlevel, p, 1)


def remove_guest_ticket_creation_permission():
    doctype = "HD Ticket"
    role = "Guest"
    permlevel = 0
    remove(doctype, role, permlevel, 1)


def close_tickets_after_n_days():
    if frappe.db.get_single_value("HD Settings", "auto_close_tickets") == 0:
        return

    status, days_threshold = frappe.db.get_value(
        "HD Settings", "HD Settings", ["auto_close_status", "auto_close_after_days"]
    )
    days_threshold = cint(days_threshold)

    # Compute the cutoff in the system timezone to match how communication_date is
    # stored. Using the database's NOW() instead would select the wrong tickets when
    # the DB server runs in a different timezone (e.g. UTC) than the Frappe system.
    inactivity_cutoff = add_to_date(now_datetime(), days=-days_threshold)

    Ticket = frappe.qb.DocType("HD Ticket")
    Communication = frappe.qb.DocType("Communication")
    latest_comm = (
        frappe.qb.from_(Communication)
        .select(
            Communication.reference_name,
            Max(Communication.communication_date).as_("last_communication_date"),
        )
        .where(Communication.reference_doctype == "HD Ticket")
        .groupby(Communication.reference_name)
    )
    query = (
        frappe.qb.from_(Ticket)
        .join(latest_comm)
        .on(Ticket.name == latest_comm.reference_name)
        .select(Ticket.name)
        .where(Ticket.status == status)
        .where(latest_comm.last_communication_date < inactivity_cutoff)
    )

    # the save below skips validate, so the open-tasks guard is applied here
    if not frappe.db.get_single_value(
        "HD Settings", "allow_resolution_with_open_tasks"
    ):
        Task = frappe.qb.DocType("HD Ticket Task")
        open_tasks = (
            frappe.qb.from_(Task)
            .select(Task.name)
            .where(Task.ticket == Ticket.name)
            .where(Task.status.notin(CLOSED_STATUSES))
        )
        query = query.where(ExistsCriterion(open_tasks).negate())

    tickets_to_close = list(set(query.run(pluck="name")))

    # cant do set_value because SLA will not be applied as setting directly to db and doc is not running.
    for ticket in tickets_to_close:
        doc = frappe.get_doc("HD Ticket", ticket)
        doc.status = "Closed"
        doc.flags.ignore_validate = True
        try:
            doc.save(ignore_permissions=True)
            # the status flip has a Version row; the reason is only recorded here
            doc.add_comment(
                "Info",
                f"automatically closed the ticket after {days_threshold} day{'s' if days_threshold > 1 else ''} of inactivity",
            )
        except Exception as e:
            frappe.log_error(
                message=f"Failed to auto close ticket {doc.name} after {days_threshold} days. Error: {e}",
                title="Auto Close Ticket Failed",
            )
            continue

        frappe.db.commit()  # nosemgrep


def update_sla_status_in_ticket():
    stale_tickets = frappe.get_all(
        "HD Ticket",
        filters={
            "status_category": ["=", "Open"],
            "sla": ["is", "set"],
        },
        pluck="name",
    )
    for ticket in stale_tickets:
        doc = frappe.get_doc("HD Ticket", ticket)
        sla = frappe.get_doc("HD Service Level Agreement", doc.sla)
        sla.handle_agreement_status(doc)
        try:
            frappe.db.set_value(
                "HD Ticket",
                doc.name,
                "agreement_status",
                doc.agreement_status,
                update_modified=False,
            )

        except Exception as e:
            frappe.log_error(
                message=f"Failed to update agreement status for ticket {doc.name}. Error: {e}",
                title="Update SLA Status Failed",
            )
            continue
        frappe.db.commit()  # nosemgrep
