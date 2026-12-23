"""A ticket as clean text for a model, people's details swapped for placeholders.
`build_ticket_text` takes plain data, so evals feed it fixtures without the database."""

import re
from datetime import date, datetime
from urllib.parse import urlparse

import frappe
import phonenumbers
from bs4 import BeautifulSoup, Comment
from email_reply_parser import EmailReplyParser
from frappe.core.utils import html_to_plain_text
from frappe.utils import get_datetime, getdate

from helpdesk.helpdesk.doctype.hd_ticket.api import get_attachments_by_name
from helpdesk.utils import is_agent

LIMIT = 60_000
CUSTOMER_EMAIL = "customer_email"
AGENT_EMAIL = "agent_email"
COMMENT = "comment"
KIND_LABELS = {
    CUSTOMER_EMAIL: "Customer email",
    AGENT_EMAIL: "Agent email",
    COMMENT: "Internal comment",
}
REMOVED = "[removed]"
FEEDBACK_LIMIT = 2_000

# html_to_plain_text drops data: images and joins table cells with a space, which
# would hide "Password | x" from SECRET_LABELLED; a fixed prefix, so linear
IMG_TAG = re.compile(r"<img\b", re.I)
CELL_TAG = re.compile(r"<t[dh]\b", re.I)
# quoted older mail of Gmail, Apple Mail, Thunderbird and Outlook on the web
QUOTED_MAIL = (
    ".gmail_quote, blockquote[type=cite], .moz-cite-prefix,"
    " #divRplyFwdMsg, #divRplyFwdMsg ~ *"
)
# html_to_plain_text puts a space between text nodes, so "hun<b>ter2</b>" would split
# a secret, card or email; every other tag is unwrapped to join them
LAYOUT_TAGS = {"p", "div", "tr", "li", "td", "th", "table", "br", "img", "blockquote"}
LAYOUT_TAGS |= {"pre", "head", "script", "style", "h1", "h2", "h3", "h4", "h5", "h6"}
# Outlook and forwarded mail quote with a header block, not ">" lines
QUOTE_HEADER = re.compile(
    r"(?im)^[ \t]*(-{2,}[ \t]*(original message|forwarded message)[ \t]*-{2,}"
    r"|[*_]*from:[*_]*[ \t].*\n(?:.*\n){0,2}?[ \t]*[*_]*(sent|date):)"
)
SIGNATURE_DASHES = re.compile(r"(?m)^--[ \t]*$")
AUTO_SUBJECT = re.compile(
    r"^\s*(automatic reply|auto[- ]?reply|autoreply|auto:|out of (the )?office"
    r"|undeliverable|undelivered mail|delivery status notification"
    r"|mail delivery (failed|failure|subsystem)|returned mail|failure notice"
    r"|delivery failure)",
    re.I,
)
AUTO_SENDER = re.compile(r"\b(mailer-daemon|postmaster)@", re.I)

SECRET_LABELLED = re.compile(
    r"(?i)\b(password|passwd|pwd|passcode|pin|otp|secret|client[ _-]?secret"
    r"|api[ _-]?key|access[ _-]?key|private[ _-]?key|token|auth[ _-]?token)"
    # value on the same line; "|" is a markdown table cell
    r"([ \t]*[:=|][ \t]*|[ \t]+is[ \t]+)(\S+)"
)
SECRET_SHAPES = re.compile(
    r"\bBearer\s+\S+"
    r"|\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}"
    r"|\bsk-[A-Za-z0-9_-]{16,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|(?<![\w-])eyJ[\w-]++\.[\w-]++\.[\w-]+"
    # stops at the next BEGIN, so many BEGINs without an END stay linear
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?!-----BEGIN ).)*?-----END [A-Z ]*PRIVATE KEY-----",
    re.S,
)
# letters and digits both, so words and numbers pass; no hyphens, so UUIDs
# (often order or record IDs) stay
LONG_TOKEN = re.compile(r"\b(?=\w*\d)(?=\w*[A-Za-z])\w{32,}\b", re.A)
CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
# a URL starts only after a space, bracket or quote; else "https://" repeated is quadratic
URL_QUERY = re.compile(
    r"(?<![^\s()<>\[\]\"'])(https?://[^\s?#()<>\[\]\"']++)[?#][^\s()<>\[\]\"']*"
)
URL_USERINFO = re.compile(r"(?<=://)[^\s/@]++@")

# the lookbehind starts a match only at a word edge; without it long words are quadratic
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PLACEHOLDER = re.compile(r"⟦\s*([^⟧]*?)\s*⟧")


def ticket_as_text(ticket: str) -> tuple[str, dict[str, str]]:
    """The ticket as clean text and the placeholder mapping for `restore`.
    Reads without permission checks: the caller checks before it runs."""
    doc = frappe.get_doc("HD Ticket", ticket)
    header, entries = load_ticket(doc)
    return build_ticket_text(header, entries)


def load_ticket(doc) -> tuple[dict, list[dict]]:
    contact = (
        frappe.db.get_value(
            "Contact", doc.contact, ["full_name", "phone", "mobile_no"], as_dict=True
        )
        if doc.contact
        else None
    )
    phones = []
    if contact:
        phones = [contact.phone, contact.mobile_no] + frappe.get_all(
            "Contact Phone", filters={"parent": doc.contact}, pluck="phone"
        )
    customer_emails = {(doc.raised_by or "").lower()}
    if doc.contact:
        customer_emails |= {
            e.lower()
            for e in frappe.get_all(
                "Contact Email", filters={"parent": doc.contact}, pluck="email_id"
            )
        }

    communications = frappe.get_all(
        "Communication",
        filters={"reference_doctype": "HD Ticket", "reference_name": doc.name},
        fields=[
            "name",
            "content",
            "subject",
            "sender",
            "user",
            "sent_or_received",
            "creation",
            "communication_date",
        ],
        order_by="creation asc",
    )
    comments = frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": doc.name,
            "comment_type": "Comment",
        },
        fields=["name", "content", "comment_email", "creation"],
        order_by="creation asc",
    )
    files = get_attachments_by_name(
        "Communication", [c.name for c in communications]
    ) | get_attachments_by_name("Comment", [c.name for c in comments])
    assignees = frappe.parse_json(doc._assign or "[]") or []

    # user IDs are hashes; senders and comment authors are emails
    ids = {u for u in assignees + [c.user for c in communications] if u}
    emails = {e.lower() for e in [c.sender for c in communications] if e}
    emails |= {c.comment_email.lower() for c in comments if c.comment_email}
    users = {}
    for u in frappe.get_all(
        "User",
        or_filters={"name": ["in", ids or [""]], "email": ["in", emails or [""]]},
        fields=["name", "email", "full_name", "email_signature"],
    ):
        users[u.name] = users[u.email.lower()] = u

    def user_name(key):
        user = key and users.get(key) or users.get((key or "").lower())
        return (user and user.full_name) or key

    entries = []
    for c in communications:
        sender = (c.sender or "").lower()
        # `user` on a received email is whoever inserted it, not its author
        sent = c.sent_or_received == "Sent"
        author_id = c.user if sent and c.user else sender
        user = users.get(author_id)
        is_agent_mail = sent or bool(
            sender not in customer_emails and user and is_agent(user.name)
        )
        if is_agent_mail:
            author = user_name(author_id)
        elif sender in customer_emails and contact and contact.full_name:
            author = contact.full_name
        else:
            author = c.sender
        entries.append(
            {
                "kind": AGENT_EMAIL if is_agent_mail else CUSTOMER_EMAIL,
                "author": author,
                "date": c.communication_date or c.creation,
                "subject": c.subject,
                "html": c.content,
                "attachments": [f.file_name for f in files.get(c.name, [])],
                "signature": is_agent_mail and user and user.email_signature,
            }
        )
    for c in comments:
        entries.append(
            {
                "kind": COMMENT,
                "author": user_name(c.comment_email),
                "date": c.creation,
                "html": c.content,
                "attachments": [f.file_name for f in files.get(c.name, [])],
            }
        )
    entries.sort(key=lambda e: get_datetime(e["date"]))

    resolved = doc.status_category == "Resolved"
    language = frappe.db.get_single_value("System Settings", "language") or "en"
    country = frappe.db.get_single_value("System Settings", "country")
    header = {
        "subject": doc.subject,
        "status": doc.status,
        "priority": doc.priority,
        "ticket_type": doc.ticket_type,
        "team": doc.agent_group,
        "assignees": [user_name(a) for a in assignees],
        "opened_on": doc.opening_date or doc.creation,
        "customer": contact and contact.full_name,
        "company": doc.customer,
        "rating": resolved and doc.feedback_rating,
        "feedback": resolved and doc.feedback,
        "feedback_text": resolved and doc.feedback_extra,
        "language": frappe.db.get_value("Language", language, "language_name")
        or language,
        "phones": [p for p in phones if p],
        # without it only "+" numbers are found
        "region": country
        and (frappe.db.get_value("Country", country, "code") or "").upper()
        or None,
    }
    return header, entries


def build_ticket_text(header: dict, entries: list[dict]) -> tuple[str, dict[str, str]]:
    """Clean text of a ticket from plain data, and its placeholder mapping.
    `entries` are oldest first. `header["phones"]` are swapped, never printed."""
    swapper = Swapper(
        customer=header.get("customer"),
        company=header.get("company"),
        agents=(header.get("assignees") or [])
        + [e.get("author") for e in entries if e["kind"] != CUSTOMER_EMAIL],
        phones=header.get("phones") or [],
        region=header.get("region"),
    )
    head = swapper.swap(remove_secrets(header_text(header)))
    head += f"\nWrite in: {header.get('language') or 'English'}"

    blocks = []
    for entry in entries:
        body = clean_entry(entry)
        if body is None:
            continue
        marker = " · ".join(
            [
                KIND_LABELS[entry["kind"]],
                entry.get("author") or "someone",
                short_date(entry["date"]),
            ]
        )
        block = swapper.swap(remove_secrets(f"[{marker}]\n{body}".rstrip()))
        blocks.append((entry["kind"], block))

    return trim(head, blocks), swapper.mapping


def header_text(header: dict) -> str:
    rating = header.get("rating")
    rows = [
        ("Subject", header.get("subject")),
        ("Status", header.get("status")),
        ("Priority", header.get("priority")),
        ("Type", header.get("ticket_type")),
        ("Team", header.get("team")),
        ("Assignee", ", ".join(header.get("assignees") or [])),
        ("Opened on", header.get("opened_on") and long_date(header["opened_on"])),
        ("Customer", header.get("customer")),
        ("Organisation", header.get("company")),
        # a Rating field stores a fraction of 1
        ("Customer rating", rating and f"{round(float(rating) * 5)}/5"),
        ("Customer feedback", header.get("feedback")),
        # the customer writes it, so it gets a cap like any entry
        (
            "Customer feedback text",
            to_text(header.get("feedback_text") or "")[:FEEDBACK_LIMIT],
        ),
    ]
    return "\n".join(f"{label}: {value}" for label, value in rows if value)


def clean_entry(entry: dict) -> str | None:
    """The entry's body after steps 1 to 4, or None when it must be dropped."""
    kind = entry["kind"]
    if kind != COMMENT and (
        AUTO_SUBJECT.match(entry.get("subject") or "")
        or AUTO_SENDER.search(entry.get("author") or "")
    ):
        return None

    text = to_text(entry.get("html") or "", QUOTED_MAIL if kind != COMMENT else None)
    if kind != COMMENT:
        text = cut_quotes(text)
        text = remove_signature(text, entry.get("signature"))
    attachments = [a for a in entry.get("attachments") or [] if a]
    if attachments:
        text = f"{text}\nAttachments: {', '.join(attachments)}".strip()
    return text or None


def to_text(html: str, quotes: str | None = None) -> str:
    """Plain text of `html`, an image as "[image]" without its URL, `quotes` left out."""
    html = IMG_TAG.sub("[image] <img", CELL_TAG.sub(r"| \g<0>", html))
    soup = BeautifulSoup(html, "html.parser")
    # before the unwrap, which would drop a quote class on an inline tag
    for tag in soup.select(quotes) if quotes else []:
        tag.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for tag in soup.find_all(True):
        if tag.name == "a" and urlparse(tag.get("href") or "").scheme in (
            "http",
            "https",
        ):
            # else a URL label joins the text before it and hides from URL_QUERY
            tag.insert_before(" ")
        elif tag.name not in LAYOUT_TAGS:
            tag.unwrap()
    # one line per cell, so "Password | x" stays one line for SECRET_LABELLED; a cell
    # that holds a table is a layout wrapper, so it keeps its lines
    for cell in soup.find_all(["td", "th"]):
        if cell.find("table"):
            continue
        for tag in cell.find_all(["p", "div"]):
            tag.unwrap()
        for br in cell.find_all("br"):
            br.replace_with(" ")
    # &nbsp; stays as \xa0, which would hide "Password:&nbsp;x" from SECRET_LABELLED
    return html_to_plain_text(str(soup), "img").replace("\xa0", " ")


def cut_quotes(text: str) -> str:
    match = QUOTE_HEADER.search(text)
    if match:
        text = text[: match.start()]
    return EmailReplyParser.parse_reply(text).strip()


def remove_signature(text: str, signature: str | None) -> str:
    match = SIGNATURE_DASHES.search(text)
    if match:
        text = text[: match.start()]
    words = to_text(signature or "").split()
    if words:
        text = re.sub(r"\s+".join(re.escape(w) for w in words), "", text)
    return text.strip()


def remove_secrets(text: str) -> str:
    # first, or EMAIL takes "password@host" for an address and restore brings it back
    text = URL_USERINFO.sub(REMOVED + "@", text)
    text = SECRET_SHAPES.sub(REMOVED, text)
    text = SECRET_LABELLED.sub(redact_labelled, text)
    text = LONG_TOKEN.sub(REMOVED, text)
    text = URL_QUERY.sub(r"\1", text)
    return CARD.sub(lambda m: REMOVED if is_card(m.group()) else m.group(), text)


def redact_labelled(match) -> str:
    label, sep, value = match.groups()
    # "password is wrong" is prose; "password is hunter2" is not
    if sep.strip() == "is" and value.rstrip(".,;:!?)").isalpha():
        return match.group()
    return label + sep + REMOVED


def is_card(number: str) -> bool:
    """Luhn check, so order numbers and other long IDs stay."""
    digits = [int(d) for d in number if d.isdigit()]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


class Swapper:
    """Swaps people's details for ⟦…⟧ labels, the same label for the same value."""

    def __init__(self, customer, company, agents: list, phones: list, region=None):
        self.mapping: dict[str, str] = {}
        self.names: list[tuple[str, str]] = []
        self.values: dict[tuple[str, str], str] = {}
        if customer:
            self.add_name(customer, "CUSTOMER")
        if company:
            self.add_name(company, "COMPANY")
        for agent in agents:
            if agent and not self.label_of(agent):
                self.add_name(agent, f"AGENT_{self.count('AGENT') + 1}")
        self.phones = [p for p in phones if digits_of(p)]
        self.region = region
        self.first_names = self.unique_first_names()

    def count(self, kind: str) -> int:
        return sum(1 for label in self.mapping if label.startswith(f"⟦{kind}_"))

    def label_of(self, name: str) -> str | None:
        return next(
            (label for n, label in self.names if n.lower() == name.lower()), None
        )

    def add_name(self, name: str, kind: str):
        label = f"⟦{kind}⟧"
        self.mapping[label] = name
        self.names.append((name, label))

    def unique_first_names(self) -> list[tuple[str, str]]:
        """First names of people other than the company; one shared by two is ambiguous."""
        seen: dict[str, str | None] = {}
        for name, label in self.names:
            first = name.split()[0]
            if label == "⟦COMPANY⟧" or len(first) < 3 or first == name:
                continue
            seen[first] = None if seen.get(first, label) != label else label
        return [(first, label) for first, label in seen.items() if label]

    def label_for_value(self, kind: str, key: str, value: str) -> str:
        if (kind, key) not in self.values:
            label = f"⟦{kind}_{self.count(kind) + 1}⟧"
            self.values[(kind, key)] = label
            self.mapping[label] = value
        return self.values[(kind, key)]

    def swap(self, text: str) -> str:
        # emails first, so a name inside an address does not split it
        text = EMAIL.sub(
            lambda m: self.label_for_value("EMAIL", m.group().lower(), m.group()), text
        )
        for phone in self.phones:
            if phone in text:
                label = self.label_for_value("PHONE", digits_of(phone), phone)
                text = text.replace(phone, label)
        # VALID, so order numbers and other IDs that only look like phones stay.
        # Limit: after 1000 invalid candidates in one block, later phones stay as is.
        parts, end = [], 0
        for match in phonenumbers.PhoneNumberMatcher(
            text, self.region, leniency=phonenumbers.Leniency.VALID, max_tries=1000
        ):
            number = match.raw_string
            parts += [
                text[end : match.start],
                self.label_for_value("PHONE", digits_of(number), number),
            ]
            end = match.end
        text = "".join(parts) + text[end:]
        for name, label in sorted(self.names, key=lambda n: -len(n[0])):
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", label, text, flags=re.I)
        for first, label in self.first_names:
            text = re.sub(rf"(?<!\w){re.escape(first)}(?!\w)", label, text)
        return text


def digits_of(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def trim(head: str, blocks: list[tuple[str, str]]) -> str:
    """Header, the first customer email and the newest entries that fit in LIMIT."""
    sep = "\n\n"
    total = len(head) + sum(len(sep) + len(b) for _, b in blocks)
    if total <= LIMIT:
        return sep.join([head] + [b for _, b in blocks])

    first = next(
        (i for i, (kind, _) in enumerate(blocks) if kind == CUSTOMER_EMAIL), None
    )
    kept_first = []
    # a lone entry leaves nothing out, so it may use the whole budget
    note_room = len(sep) + len(left_out_note(len(blocks))) if len(blocks) > 1 else 0
    budget = LIMIT - len(head)
    if first is not None:
        room = budget - note_room - len(sep)
        # half at most when newer entries follow, so the newest still fit
        if first < len(blocks) - 1:
            room //= 2
        block = blocks[first][1][: max(room, 0)]
        kept_first = [block]
        budget -= len(sep) + len(block)
    newest = []
    for i in range(len(blocks) - 1, (first if first is not None else -1), -1):
        block = blocks[i][1]
        if len(sep) + len(block) + note_room <= budget:
            newest.insert(0, block)
            budget -= len(sep) + len(block)
            continue
        if not newest and budget - note_room - len(sep) > 0:
            # one entry bigger than what is left keeps its start
            newest = [block[: budget - note_room - len(sep)]]
        break

    left_out = len(blocks) - len(kept_first) - len(newest)
    middle = [left_out_note(left_out)] if left_out else []
    return sep.join([head] + kept_first + middle + newest)[:LIMIT]


def left_out_note(count: int) -> str:
    return f"[{count} older entries left out]"


def restore(text: str, mapping: dict[str, str]) -> str:
    """Put people's details back. Matches the run's own labels loosely (spaces,
    case); any other ⟦…⟧ left becomes "the customer" or "someone"."""
    loose = {
        re.sub(r"[\s_]", "", label.strip("⟦⟧")).upper(): value
        for label, value in mapping.items()
    }

    def put_back(match):
        key = re.sub(r"[\s_]", "", match.group(1)).upper()
        if key in loose:
            return loose[key]
        return "the customer" if "CUSTOMER" in key or "COMPANY" in key else "someone"

    return PLACEHOLDER.sub(put_back, text)


def short_date(value) -> str:
    d = get_datetime(value)
    return f"{d:%b} {d.day}"


def long_date(value: date | datetime | str) -> str:
    d = getdate(value)
    return f"{d:%b} {d.day}, {d.year}"
