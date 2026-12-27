import re
from datetime import date

import yaml
from frappe.search.sqlite_search import strip_surrogates
from frappe.utils.data import md_to_html

FRONT_MATTER = re.compile(r"\A\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
FIRST_LEVEL_HEADING = re.compile(r"^# (.+)$", re.M)
# The page's `# Title`, after nothing but quoted notes such as instructions for AI agents.
TITLE_HEADING = re.compile(r"\A(?:[ \t]*(?:>.*)?\n)*# (.+)\n")
LEAD_QUOTE = re.compile(r"\A\s*((?:>.*(?:\n|\Z))+)")
QUOTE_MARK = re.compile(r"^> ?", re.M)
# markdown2 reads a fence only when the language is all that follows it; docs sites add tab titles and options.
FENCE_OPTIONS = re.compile(r"^([ \t]*(?:```|~~~)[`~]*)[ \t]*([\w+#.-]*)[^\n`]*$", re.M)
# GitHub's `> [!NOTE]`, which markdown2 leaves as text.
ALERT = re.compile(r"^(>[ \t]*)\[!(\w+)\][ \t]*$", re.M)
# markdown2 slows down quadratically on long runs of one punctuation mark.
REPEATED_PUNCTUATION = re.compile(r"([^\w\s]|_)\1{9,}")
CODE_BLOCK_END = re.compile(r"\n+(?=</code></pre>)")


def markdown_title_and_html(text: str) -> tuple[str, str]:
    front_matter, markdown = split_front_matter(text.replace("\r\n", "\n"))
    title = (front_matter_title(front_matter) or first_heading(markdown)).strip()
    markdown = without_fence_options(without_title_heading(markdown, title))
    html = md_to_html(with_capped_punctuation(with_bold_alerts(markdown)))
    return title, CODE_BLOCK_END.sub("", html or "")


def split_front_matter(text: str) -> tuple[str, str]:
    match = FRONT_MATTER.match(text)
    if not match:
        return "", text
    return match[1], text[match.end() :]


def front_matter_title(front_matter: str) -> str:
    try:
        values = yaml.safe_load(front_matter)
    except Exception:  # odd values raise more than YAMLError: 2024-25-12 a ValueError
        return ""
    title = values.get("title") if isinstance(values, dict) else None
    if not isinstance(title, str | int | float | date):
        return ""
    return strip_surrogates(str(title))


def first_heading(markdown: str) -> str:
    heading = FIRST_LEVEL_HEADING.search(markdown)
    return heading[1] if heading else ""


def without_title_heading(markdown: str, title: str) -> str:
    match = TITLE_HEADING.match(markdown)
    if not match or match[1].strip() != title:
        return markdown
    markdown = markdown[match.end() :]
    if lead := LEAD_QUOTE.match(markdown):
        markdown = QUOTE_MARK.sub("", lead[1]) + markdown[lead.end() :]
    return markdown


def without_fence_options(markdown: str) -> str:
    return FENCE_OPTIONS.sub(r"\1\2", markdown)


def with_bold_alerts(markdown: str) -> str:
    return ALERT.sub(lambda match: f"{match[1]}**{match[2].capitalize()}:**", markdown)


def with_capped_punctuation(markdown: str) -> str:
    return REPEATED_PUNCTUATION.sub(lambda match: match[1] * 10, markdown)
