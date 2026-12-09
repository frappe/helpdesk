import re
from email import message_from_string

import frappe
from frappe import _
from frappe.core.doctype.communication.communication import Communication
from frappe.email.doctype.email_account.email_account import EmailAccount
from frappe.email.doctype.email_queue.email_queue import EmailQueue
from frappe.email.receive import InboundMail
from frappe.utils import get_string_between, parse_addr

from helpdesk.helpdesk.doctype.hd_blocked_sender.hd_blocked_sender import is_blocked
from helpdesk.helpdesk.doctype.hd_suspended_email.hd_suspended_email import (
    AUTO_SUBMITTED_PREFIX,
    BLOCKED_SENDER,
    BOUNCE_REASONS,
    DELIVERY_REPORT,
    NULL_RETURN_PATH,
    X_AUTO_GENERATED,
    get_header_fields,
)


def auto_generated_reason(msg) -> str | None:
    """Why this mail must not become a ticket or a reply, else None.

    A bounce or alert that gets in starts a mail loop: the new-ticket ack,
    the portal CC, and enable_auto_reply all answer it, and it answers back.
    Out-of-office mail (auto-replied) passes on purpose: senders rate-limit
    it, and agents should see it on the ticket.
    """
    if msg.get("X-Auto-Generated"):
        return X_AUTO_GENERATED

    # bounce markers first: a DSN usually carries Auto-Submitted too

    # RFC 3464 delivery report -- works even without a Return-Path
    if (
        msg.get_content_type() == "multipart/report"
        and msg.get_param("report-type") == "delivery-status"
    ):
        return DELIVERY_REPORT

    # bounces must use an empty sender (RFC 5321)
    if (msg.get("Return-Path") or "").strip() == "<>":
        return NULL_RETURN_PATH

    # RFC 3834; "no" means a human sent it and may carry parameters
    auto_submitted = (msg.get("Auto-Submitted") or "no").split(";")[0].strip().lower()
    if auto_submitted not in ("no", "auto-replied"):
        return f"{AUTO_SUBMITTED_PREFIX}{auto_submitted}"

    return None


def _failed_recipient(msg) -> str | None:
    """The address a DSN reports as undeliverable, if it names one."""
    for part in msg.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        for status_block in part.get_payload():
            recipient = status_block.get("Final-Recipient") or ""
            if ";" in recipient:
                return recipient.split(";", 1)[1].strip()
    return None


class CustomInboundMail(InboundMail):
    """
    Extend InboundMail with robust thread stitching for forwarded emails.
       1. Run the standard Frappe parent_communication lookups first (In-Reply-To → Communication, EmailQueue, communication-name fallback)
       2. If still no parent, use the References header from emails, which may contain multiple message IDs in a thread
    """

    def _find_communication_by_message_id(self, msg_id: str):
        """Return a Communication for msg_id, checking both Communication and EmailQueue."""
        # Direct hit: incoming email stored its message_id on Communication
        comm = Communication.find_one_by_filters(
            message_id=msg_id, order_by="creation DESC"
        )
        if comm:
            return comm

        # Outgoing email: message_id lives in EmailQueue, not on Communication
        eq = EmailQueue.find_one_by_filters(message_id=msg_id)
        if eq and eq.communication:
            return Communication.find(eq.communication, ignore_error=True) or None

        return None

    def parent_communication(self):
        # Respect cached result from any prior call on this instance
        if self._parent_communication is not None:
            return self._parent_communication

        # Run the standard Frappe lookup method first. Checks for finding in reply to in Communication then if not found it looks in EmailQueue
        result = super().parent_communication()
        if result:
            return result

        # fallback: use the References header from emails
        references_raw = self.mail.get("References") or ""
        ref_ids = re.findall(r"<([^>]+)>", references_raw)

        for ref_id in reversed(ref_ids):
            communication = self._find_communication_by_message_id(ref_id)
            if communication:
                self._parent_communication = communication
                return self._parent_communication

        self._parent_communication = ""
        return self._parent_communication


class CustomEmailAccount(EmailAccount):
    def handle_bad_emails(self, uid, raw, reason):
        """The framework version only records for IMAP; POP3 and Frappe
        Mail drops deserve the same trace, so this one has no gate."""
        try:
            raw_str = (
                raw.decode("ASCII", "replace")
                if isinstance(raw, bytes)
                else raw.encode(errors="replace").decode()
            )
            message_id = message_from_string(raw_str).get("Message-ID")
        except Exception:
            raw_str = message_id = "can't be parsed"

        frappe.get_doc(
            {
                "doctype": "Unhandled Email",
                "raw": raw_str,
                "uid": uid,
                "reason": reason,
                "message_id": message_id,
                "email_account": self.name,
            }
        ).insert(ignore_permissions=True)
        # keep the record even if a later mail in this batch fails
        frappe.db.commit()  # nosemgrep

    def hold_email(self, uid, raw: bytes, reason: str, message_id: str | None):
        """Keep the mail out of tickets, for agents to review as a suspended email."""
        email = frappe.get_doc(
            {
                "doctype": "HD Suspended Email",
                "email_account": self.name,
                "uid": frappe.safe_decode(uid),
                "message_id": message_id,
                "reason": reason,
            }
        )
        email.flags.raw = raw
        # no half-held mail: on failure the pull records it as unhandled instead
        frappe.db.savepoint("hold_email")
        try:
            email.insert(ignore_permissions=True)
        except Exception:
            frappe.db.rollback(save_point="hold_email")
            raise
        # keep the mail even if a later mail in this batch fails
        frappe.db.commit()  # nosemgrep

    def is_parked(self, message_id: str | None) -> bool:
        """A mail without a Message-ID cannot be matched, so it is parked again."""
        return bool(
            message_id
            and frappe.db.exists(
                "HD Suspended Email",
                {"email_account": self.name, "message_id": message_id},
            )
        )

    def is_received(self, message_id: str | None) -> bool:
        """Whether this mail is already on a ticket: it came in before its sender
        was blocked, or an agent recovered it."""
        message_id = get_string_between("<", message_id or "", ">")
        return bool(
            message_id
            and frappe.db.exists(
                "Communication",
                {
                    "email_account": self.name,
                    "message_id": message_id,
                    "sent_or_received": "Received",
                },
            )
        )

    def notify_ticket_of_parked_mail(self, message, msg, reason):
        """Parked mail never shows on the ticket, so leave a comment
        there -- agents must know their reply bounced."""
        communication = CustomInboundMail(message, self).parent_communication()
        if not communication or communication.reference_doctype != "HD Ticket":
            return

        if reason.startswith("Auto-Submitted"):
            sender = parse_addr(msg.get("From") or "")[1]
            content = _("Auto-reply received from {0}.").format(
                sender or _("the customer")
            )
        else:
            recipient = _failed_recipient(msg)
            content = (
                _(
                    "Delivery failed: the reply to this ticket could not be delivered to {0}."
                ).format(recipient)
                if recipient
                else _(
                    "Delivery failed: the reply to this ticket could not be delivered."
                )
            )

        ticket = frappe.get_doc("HD Ticket", communication.reference_name)
        # a system note, not the pulling user's
        ticket.add_comment("Comment", content, comment_email="Administrator")

    def get_inbound_mails(self) -> list[InboundMail]:
        """retrive and return inbound mails."""
        mails = []

        def process_mail(messages, append_to=None):
            for index, message in enumerate(messages.get("latest_messages", [])):
                try:
                    _msg = message_from_string(
                        message.decode("utf-8", errors="replace")
                    )

                    uid = (
                        messages["uid_list"][index]
                        if messages.get("uid_list")
                        else None
                    )

                    machine_reason = auto_generated_reason(_msg)
                    blocked = is_blocked(get_header_fields(message)["sender"])
                    reason = BLOCKED_SENDER if blocked else machine_reason

                    # machine mail starts loops -- park it, with a trace
                    if reason:
                        message_id = _msg.get("Message-ID")
                        # IMAP "ALL" sync fetches parked mail again on every pull
                        if self.is_parked(message_id) or self.is_received(message_id):
                            continue
                        self.hold_email(uid, message, reason, message_id)
                        # no note for our own ack; from a blocked sender, only bounces
                        if machine_reason in BOUNCE_REASONS or (
                            not blocked and reason != X_AUTO_GENERATED
                        ):
                            try:
                                self.notify_ticket_of_parked_mail(
                                    message, _msg, machine_reason
                                )
                            except Exception:
                                frappe.log_error(
                                    title=_("Could not note parked mail on ticket"),
                                    message=frappe.get_traceback(),
                                )
                        continue

                    seen_status = messages.get("seen_status", {}).get(uid)
                    if self.email_sync_option != "UNSEEN" or seen_status != "SEEN":
                        _inbound_mail = CustomInboundMail(
                            message,
                            self,
                            frappe.safe_decode(uid),
                            seen_status,
                            append_to,
                        )
                        mails.append(_inbound_mail)
                except Exception as e:
                    # Log the error but continue processing other emails
                    frappe.log_error(
                        title=_(
                            "Error processing email at index {0}, message: {1}"
                        ).format(index, str(e)),
                        message=frappe.get_traceback(),
                    )
                    self.handle_bad_emails(index, message, frappe.get_traceback())
                    continue

        if not self.enable_incoming:
            return []

        try:
            if self.service == "Frappe Mail":
                frappe_mail_client = self.get_frappe_mail_client()
                messages = frappe_mail_client.pull_raw(
                    last_received_at=self.last_synced_at
                )
                process_mail(messages)
                self.db_set(
                    "last_synced_at",
                    messages["last_received_at"],
                    update_modified=False,
                )
            else:
                email_sync_rule = self.build_email_sync_rule()
                email_server = self.get_incoming_server(
                    in_receive=True, email_sync_rule=email_sync_rule
                )
                if self.use_imap:
                    # process all given imap folder
                    for folder in self.imap_folder:
                        if email_server.select_imap_folder(folder.folder_name):
                            email_server.settings["uid_validity"] = folder.uidvalidity
                            messages = (
                                email_server.get_messages(
                                    folder=f'"{folder.folder_name}"'
                                )
                                or {}
                            )
                            process_mail(messages, folder.append_to)
                else:
                    # process the pop3 account
                    messages = email_server.get_messages() or {}
                    process_mail(messages)

                # close connection to mailserver
                email_server.logout()
        except Exception:
            self.log_error(
                title=_("Error while connecting to email account {0}").format(self.name)
            )
            return []

        return mails
