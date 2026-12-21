import re
from dataclasses import dataclass

import nh3
from bs4 import BeautifulSoup, CData, NavigableString, Tag
from frappe.utils.html_utils import (
    acceptable_attributes,
    acceptable_elements,
    mathml_elements,
)

NOISE = "nav, footer, aside, script, style, noscript, template, svg"
# Inside the main content: the title, which the article already has, and page widgets.
PAGE_TOOLS = "header, h1, button, [role=tablist], [hidden], [aria-hidden=true]"
ICON_SIZE = 32
# A site menu built without <nav>: this many links or more, with no text longer than a short label.
MENU_MIN_LINKS = 6
LABEL_WORDS = 3
CARD_BLOCKS = ("div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "figure")
KEPT_WHEN_EMPTY = ("img", "video", "audio", "iframe", "hr", "br", "td", "th")
DISALLOWED_TAGS = (
    "form",
    "input",
    "button",
    "select",
    "textarea",
    "meta",
    "link",
    "html",
    "head",
    "body",
)
NEW_LINE_TAGS = (
	"address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "figcaption", "figure",
	"footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
	"section", "table", "td", "th", "tr", "ul",
)  # fmt: skip
LINE_BREAK, KEPT_SPACE = "\x00", "\x01"
WHITESPACE = re.compile(r"\s+")
TEXT_NODES = (NavigableString, CData)
# nh3 slows down quadratically with nesting depth; real pages stay far below this.
MAX_NESTING = 100
# Another site's markup: no styles, classes or ids that could restyle or clobber the page it is shown in.
PAGE_CLEANER = nh3.Cleaner(
    tags=(acceptable_elements | mathml_elements).difference(DISALLOWED_TAGS),
    attributes={
        "*": acceptable_attributes.difference(
            {"style", "class", "id", "name", "ping", "background", "longdesc", "poster"}
        )
    },
)


def main_content(soup: BeautifulSoup) -> Tag:
    """The page's only article, else its main element. A listing page has many articles."""
    for tag in soup.select(NOISE):
        tag.decompose()
    articles = soup.select("article")
    if len(articles) == 1:
        return articles[0]
    return soup.select_one("main, [role=main]") or soup.body or soup


def page_title(soup: BeautifulSoup) -> str:
    for tag in (soup.title, soup.find("h1")):
        if tag and (title := tag.get_text(" ", strip=True)):
            return title
    return ""


def without_page_tools(main: Tag) -> Tag:
    """`main` without its title, widgets, icons and site menus."""
    for tag in main.select(PAGE_TOOLS):
        tag.decompose()
    for image in main.select("img[width][height]"):
        if is_icon(image):
            image.decompose()
    without_link_menus(main)
    return main


def is_icon(image: Tag) -> bool:
    try:
        return max(int(image["width"]), int(image["height"])) <= ICON_SIZE
    except ValueError:
        return False


def without_link_menus(main: Tag):
    """Drops the outermost blocks that hold only short links and labels."""
    counts = text_counts(main)
    stack = child_tags(main)
    while stack:
        tag = stack.pop()
        if counts[id(tag)].is_link_menu:
            tag.decompose()
        else:
            stack += child_tags(tag)


def text_counts(main: Tag) -> dict[int, "TextCounts"]:
    """The counts of every tag under `main`, in one pass, children first."""
    counts = {}
    tags = [tag for tag in main.descendants if isinstance(tag, Tag)]
    for tag in reversed(tags):
        counts[id(tag)] = TextCounts.of_tag(tag, counts)
    return counts


def child_tags(tag: Tag) -> list[Tag]:
    return [child for child in tag.contents if isinstance(child, Tag)]


@dataclass(frozen=True)
class TextCounts:
    """The words and links in a tag, and whether any text in it is longer than a label."""

    words: int = 0
    links: int = 0
    has_long_text: bool = False

    @classmethod
    def of_tag(cls, tag: Tag, counts: dict[int, "TextCounts"]) -> "TextCounts":
        total = cls(links=int(tag.name == "a"))
        for child in tag.contents:
            total += counts[id(child)] if isinstance(child, Tag) else cls.of_text(child)
        is_long_link = tag.name == "a" and total.words > LABEL_WORDS
        return cls(total.words, total.links, total.has_long_text or is_long_link)

    @classmethod
    def of_text(cls, node) -> "TextCounts":
        if type(node) not in TEXT_NODES:
            return cls()
        words = len(node.split())
        return cls(words=words, has_long_text=words > LABEL_WORDS)

    def __add__(self, other: "TextCounts") -> "TextCounts":
        return TextCounts(
            self.words + other.words,
            self.links + other.links,
            self.has_long_text or other.has_long_text,
        )

    @property
    def is_link_menu(self) -> bool:
        return self.links >= MENU_MIN_LINKS and not self.has_long_text


def plain_text(element: Tag) -> str:
    """The visible text, a line per block."""
    text = WHITESPACE.sub(" ", "".join(text_parts(element)))
    lines = (line.strip().replace(KEPT_SPACE, " ") for line in text.split(LINE_BREAK))
    return "\n".join(line for line in lines if line)


def text_parts(element: Tag):
    """The text nodes and line breaks, in order. Iterative, so deep nesting can't recurse or go quadratic."""
    stack = [(element, False)]
    while stack:
        node, in_pre = stack.pop()
        if isinstance(node, Tag):
            stack += child_nodes(node, in_pre or node.name == "pre")
        elif node is LINE_BREAK:
            yield LINE_BREAK
        elif type(node) in TEXT_NODES:
            yield preformatted(node) if in_pre else node


def child_nodes(tag: Tag, in_pre: bool) -> list:
    """`tag`'s children for the stack, last first, between line breaks when it is a block."""
    edge = [(LINE_BREAK, in_pre)] if tag.name in NEW_LINE_TAGS else []
    return edge + [(child, in_pre) for child in reversed(tag.contents)] + edge


def preformatted(text: str) -> str:
    """Text whose line breaks and spaces survive the whitespace collapse."""
    return text.replace("\n", LINE_BREAK).replace(" ", KEPT_SPACE)


def prune_deep(element: Tag) -> Tag:
    """`element` without the tags nested deeper than MAX_NESTING. Call it after reading the text."""
    deep, stack = [], [(element, 0)]
    while stack:
        node, depth = stack.pop()
        if depth == MAX_NESTING:
            deep += child_tags(node)
        else:
            stack += [(child, depth + 1) for child in child_tags(node)]
    for tag in deep:
        tag.decompose()
    return element


def tidy(element: Tag) -> Tag:
    return without_empty_tags(with_flat_card_links(element))


def with_flat_card_links(element: Tag) -> Tag:
    """Links that wrap a card's blocks, as a paragraph: the card's first line linked, the rest as text."""
    builder = BeautifulSoup("", "html.parser")
    for link in element.select("a[href]"):
        lines = plain_text(link).splitlines()
        if lines and link.find(CARD_BLOCKS):
            link.replace_with(card_paragraph(builder, link["href"], lines))
    return element


def card_paragraph(builder: BeautifulSoup, href: str, lines: list[str]) -> Tag:
    paragraph, title = builder.new_tag("p"), builder.new_tag("strong")
    title.append(builder.new_tag("a", href=href, string=lines[0]))
    paragraph.append(title)
    for line in lines[1:]:
        paragraph.extend([builder.new_tag("br"), line])
    return paragraph


def without_empty_tags(element: Tag) -> Tag:
    """`element` without layout wrappers left empty, which would show as blank lines."""
    for tag in reversed(element.find_all(True)):
        if is_empty(tag):
            tag.decompose()
    return element


def is_empty(tag: Tag) -> bool:
    return (
        tag.name not in KEPT_WHEN_EMPTY
        and not tag.find(KEPT_WHEN_EMPTY)
        and not tag.get_text(strip=True)
    )
