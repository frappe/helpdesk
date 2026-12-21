import re
from email import message_from_bytes, message_from_string
from email.errors import MissingHeaderBodySeparatorDefect
from functools import cached_property

import frappe
from frappe import _
from frappe.core.doctype.communication.communication import Communication
from frappe.email.doctype.email_account.email_account import EmailAccount
from frappe.email.doctype.email_queue.email_queue import EmailQueue
from frappe.email.receive import InboundMail
from frappe.model.document import Document
from frappe.utils import parse_addr

from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE

# transfer encodings the email parser leaves on an attached mail
ENCODINGS = ("quoted-printable", "base64")

# the signals auto_generated_reason returns
X_AUTO_GENERATED = "X-Auto-Generated"
DELIVERY_REPORT = "delivery status notification"
NULL_RETURN_PATH = "null return-path"
BOUNCE_REASONS = (DELIVERY_REPORT, NULL_RETURN_PATH)
BLOCKED_SENDER = "blocked sender"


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
        return f"Auto-Submitted: {auto_submitted}"

    return None


def get_failed_recipient(msg) -> str | None:
    """The address a delivery report names as undeliverable, if it names one."""
    for part in msg.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        for status_block in part.get_payload():
            recipient = status_block.get("Final-Recipient") or ""
            if ";" in recipient:
                return recipient.split(";", 1)[1].strip()
    return None


def is_blocked(address: str | None) -> bool:
    """Whether an Email Rule marks this exact address as spam."""
    address = (address or "").strip().lower()
    return bool(
        address and frappe.db.exists("Email Rule", {"email_id": address, "is_spam": 1})
    )


class CustomInboundMail(InboundMail):
    """
    Extend InboundMail with robust thread stitching for forwarded emails.
       1. Run the standard Frappe parent_communication lookups first (In-Reply-To → Communication, EmailQueue, communication-name fallback)
       2. If still no parent, use the References header from emails, which may contain multiple message IDs in a thread

    Held mail never opens or joins a ticket. It is kept as a Communication marked Spam,
    and machine mail answering a ticket leaves a comment there for agents.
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

    @property
    def opens_tickets(self) -> bool:
        account = self.email_account
        append_to = self.append_to if account.use_imap else account.append_to
        return append_to == "HD Ticket"

    @cached_property
    def hold_reason(self) -> str | None:
        """Why this mail must not open a ticket, or None for mail a person sent."""
        # other apps' inboxes are theirs to filter
        if not self.opens_tickets:
            return None
        if is_blocked(self.from_email):
            return BLOCKED_SENDER
        return auto_generated_reason(self.mail)

    def process(self) -> Communication:
        communication = super().process()
        if self.flags.is_new_communication:
            self.comment_on_bounced_ticket()
        return communication

    def comment_on_bounced_ticket(self) -> None:
        """Tell agents their reply bounced: held mail itself never shows on the ticket."""
        # a blocked sender, or our own looped-back ack, is not news for agents
        if self.hold_reason in (None, BLOCKED_SENDER, X_AUTO_GENERATED):
            return
        parent = self.parent_communication()
        if not parent or parent.reference_doctype != "HD Ticket":
            return
        ticket = self.get_doc("HD Ticket", parent.reference_name, ignore_error=True)
        if ticket:
            # a system note, not the pulling user's
            ticket.add_comment(
                "Comment", self.get_ticket_comment(), comment_email="Administrator"
            )

    def get_ticket_comment(self) -> str:
        if self.hold_reason not in BOUNCE_REASONS:
            sender = parse_addr(self.mail.get("From") or "")[1]
            return _("Auto-reply received from {0}.").format(
                frappe.utils.escape_html(sender or _("the customer"))
            )
        if recipient := get_failed_recipient(self.mail):
            return _(
                "Delivery failed: the reply to this ticket could not be delivered to {0}."
            ).format(frappe.utils.escape_html(recipient))
        return _("Delivery failed: the reply to this ticket could not be delivered.")

    def reference_document(self) -> Document | str:
        """Mail threaded onto a WhatsApp ticket opens a new ticket, as refusing it stalls the mailbox."""
        if self.hold_reason:
            return ""
        document = super().reference_document()
        if document and (document.doctype, document.get("source")) == (
            "HD Ticket",
            WHATSAPP_SOURCE,
        ):
            self._reference_document = ""
        # the sent mail it answers is on no ticket, as when that ticket was deleted
        if document and self.opens_tickets and document.doctype == "Communication":
            self._reference_document = ""
        return self._reference_document

    def match_record_by_subject_and_sender(self, doctype):
        """A mail that is not a reply opens its own ticket, even under the subject of
        an existing one. Only a ticket number in its subject still threads it."""
        record = super().match_record_by_subject_and_sender(doctype)
        if not record or doctype != "HD Ticket" or self.looks_like_reply:
            return record
        if str(record.name) == self.get_reference_name_from_subject():
            return record
        return None

    @property
    def looks_like_reply(self) -> bool:
        """Threading headers, or a prefix such as "Re:" from clients that drop them."""
        return bool(
            self.is_reply()
            or self.mail.get("References")
            or self.clean_subject(self.subject) != self.subject.strip()
        )

    def _create_reference_document(self, doctype):
        if self.hold_reason:
            return None
        return super()._create_reference_document(doctype)

    def show_attached_email_headers_in_content(self, part):
        if part.get("Content-Transfer-Encoding", "").lower() in ENCODINGS:
            self.decode_attached_mail(part)
        super().show_attached_email_headers_in_content(part)

    def decode_attached_mail(self, part):
        """The email parser reads an attached mail still encoded: decode it and parse it again."""
        part.set_payload(self.get_text_as_sent(part.get_payload(0)))
        attached = message_from_bytes(part.get_payload(decode=True))
        del part["Content-Transfer-Encoding"]
        part.set_payload([attached])

    def get_text_as_sent(self, attached) -> str:
        """The parser ends the headers at a line that is not one: writing it back adds a blank line there."""
        text = attached.as_string()
        if any(
            isinstance(d, MissingHeaderBodySeparatorDefect) for d in attached.defects
        ):
            return text.replace("\n\n", "\n", 1)
        return text

    def as_dict(self):
        data = super().as_dict()
        if self.hold_reason:
            data["email_status"] = "Spam"
        return data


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

    def send_auto_reply(self, communication, email):
        """Never answer held mail: a blocked sender, or a machine that may answer back."""
        if getattr(email, "hold_reason", None):
            return
        super().send_auto_reply(communication, email)

    def get_inbound_mails(self) -> list[InboundMail]:
        """retrive and return inbound mails."""
        mails = []

        def process_mail(messages, append_to=None):
            for index, message in enumerate(messages.get("latest_messages", [])):
                try:
                    uid = (
                        messages["uid_list"][index]
                        if messages.get("uid_list")
                        else None
                    )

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
