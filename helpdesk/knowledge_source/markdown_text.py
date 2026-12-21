import re
from datetime import date

import yaml
from frappe.utils.data import md_to_html

FRONT_MATTER = re.compile(r"\A\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
HEADING = re.compile(r"^# (.+)$", re.M)
# The page's `# Title`, after nothing but quoted notes such as instructions for AI agents.
TITLE_HEADING = re.compile(r"\A(?:[ \t]*(?:>.*)?\n)*# (.+)\n")
LEAD_QUOTE = re.compile(r"\A\s*((?:>.*(?:\n|\Z))+)")
# GitHub's `> [!NOTE]`, which markdown2 leaves as text.
ALERT = re.compile(r"^(>[ \t]*)\[!(\w+)\][ \t\r]*$", re.M)
QUOTE_MARK = re.compile(r"^> ?", re.M)
# markdown2 reads a fence only when the language is all that follows it; docs sites add tab titles and options.
CODE_BLOCK_END = re.compile(r"\n+(?=</code></pre>)")
FENCE_INFO = re.compile(r"^([ \t]*(?:```|~~~)[`~]*)[ \t]*([\w+#.-]*)[^\n`]*$", re.M)
# markdown2 slows down quadratically on long runs of one punctuation mark.
REPEATED_PUNCTUATION = re.compile(r"([^\w\s]|_)\1{9,}")


def markdown_to_html(text: str) -> tuple[str, str]:
    """A Markdown page's title, and its body as HTML."""
    front_matter, markdown = split_front_matter(text)
    title = markdown_title(front_matter, markdown)
    markdown = FENCE_INFO.sub(r"\1\2", without_title_heading(markdown, title))
    markdown = ALERT.sub(
        lambda match: f"{match[1]}**{match[2].capitalize()}:**", markdown
    )
    html = md_to_html(REPEATED_PUNCTUATION.sub(lambda match: match[1] * 10, markdown))
    return title, CODE_BLOCK_END.sub("", html or "")


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Scalar front matter values, and the page without it."""
    match = FRONT_MATTER.match(text)
    if not match:
        return {}, text
    return scalar_values(match[1]), text[match.end() :]


def scalar_values(front_matter: str) -> dict[str, str]:
    """The YAML's scalar values. Lists are dropped: aliases can blow up."""
    try:
        values = yaml.safe_load(front_matter)
    except Exception:  # odd values raise more than YAMLError: 2024-25-12 a ValueError
        return {}
    if not isinstance(values, dict):
        return {}
    return {
        # half an emoji, as in "\ud83d", can't be saved
        key: str(value).encode(errors="ignore").decode()
        for key, value in values.items()
        if isinstance(value, str | int | float | date)
    }


def markdown_title(front_matter: dict[str, str], markdown: str) -> str:
    heading = HEADING.search(markdown)
    return (front_matter.get("title") or (heading[1] if heading else "")).strip()


def without_title_heading(markdown: str, title: str) -> str:
    """`markdown` from after its `# Title`, with the summary quoted under it as a plain paragraph."""
    match = TITLE_HEADING.match(markdown)
    if not match or match[1].strip() != title:
        return markdown
    markdown = markdown[match.end() :]
    if lead := LEAD_QUOTE.match(markdown):
        markdown = QUOTE_MARK.sub("", lead[1]) + markdown[lead.end() :]
    return markdown
