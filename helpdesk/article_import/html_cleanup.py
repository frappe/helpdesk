from dataclasses import dataclass

import nh3
from bs4 import BeautifulSoup, Tag
from bs4.builder import HTMLTreeBuilder
from frappe.utils.html_utils import (
    acceptable_attributes,
    acceptable_elements,
    mathml_elements,
)

NOISE_SELECTOR = "nav, footer, aside, script, style, noscript, template, svg"
# Inside the main content: the title, which the article already has, and page widgets.
PAGE_TOOLS_SELECTOR = "header, h1, button, [role=tablist], [hidden], [aria-hidden=true]"
MAX_ICON_SIZE = 32
# A site menu built without <nav>: this many links or more, with no text longer than a short label.
MIN_MENU_LINKS = 6
MAX_LABEL_WORDS = 3
CARD_BLOCKS = ("div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "figure")
KEPT_WHEN_EMPTY = ("img", "video", "audio", "iframe", "hr", "br", "td", "th")
DISALLOWED_TAGS = ("form", "input", "button", "select", "textarea")
BLOCK_TAGS = HTMLTreeBuilder.DEFAULT_BLOCK_ELEMENTS | {"br", "tr", "td", "th"}
# Placeholder characters that outlive the collapsing of whitespace: a line break, and a space inside <pre>.
LINE_BREAK, KEPT_SPACE = "\x00", "\x01"
# nh3 slows down quadratically with nesting depth; real pages stay far below this.
MAX_NESTING = 100
# Another site's markup: no styles, classes or ids that could restyle or clobber the page it is shown in.
PAGE_TAGS = (acceptable_elements | mathml_elements).difference(DISALLOWED_TAGS)
PAGE_ATTRIBUTES = acceptable_attributes.difference(
    {"style", "class", "id", "name", "ping", "background", "longdesc", "poster"}
)


def remove_noise(soup: BeautifulSoup):
    for tag in soup.select(NOISE_SELECTOR):
        tag.decompose()


def main_content(soup: BeautifulSoup) -> Tag:
    articles = soup.select("article")
    if len(articles) == 1:
        return articles[0]
    return soup.select_one("main, [role=main]") or soup.body or soup


def page_title(soup: BeautifulSoup) -> str:
    for tag in (soup.title, soup.find("h1")):
        if tag and (title := tag.get_text(" ", strip=True)):
            return title
    return ""


def remove_page_tools(main: Tag):
    for tag in main.select(PAGE_TOOLS_SELECTOR):
        tag.decompose()
    for image in main.select("img[width][height]"):
        if is_icon(image):
            image.decompose()
    remove_link_menus(main)


def is_icon(image: Tag) -> bool:
    try:
        return max(int(image["width"]), int(image["height"])) <= MAX_ICON_SIZE
    except ValueError:
        return False


def remove_link_menus(main: Tag):
    counts = text_counts(main)
    stack = main.find_all(True, recursive=False)
    while stack:
        tag = stack.pop()
        if counts[id(tag)].is_link_menu:
            tag.decompose()
        else:
            stack += tag.find_all(True, recursive=False)


def text_counts(main: Tag) -> dict[int, "TextCounts"]:
    counts = {}
    # children before parents, so each tag is counted once
    for tag in reversed(main.find_all(True)):
        counts[id(tag)] = TextCounts.of_tag(tag, counts)
    return counts


@dataclass(frozen=True)
class TextCounts:
    words: int = 0
    links: int = 0
    has_long_text: bool = False

    @classmethod
    def of_tag(cls, tag: Tag, counts: dict[int, "TextCounts"]) -> "TextCounts":
        total = cls(links=int(tag.name == "a"))
        for child in tag.contents:
            total += counts[id(child)] if isinstance(child, Tag) else cls.of_text(child)
        is_long_link = tag.name == "a" and total.words > MAX_LABEL_WORDS
        return cls(total.words, total.links, total.has_long_text or is_long_link)

    @classmethod
    def of_text(cls, node) -> "TextCounts":
        if type(node) not in Tag.MAIN_CONTENT_STRING_TYPES:
            return cls()
        words = len(node.split())
        return cls(words=words, has_long_text=words > MAX_LABEL_WORDS)

    def __add__(self, other: "TextCounts") -> "TextCounts":
        return TextCounts(
            self.words + other.words,
            self.links + other.links,
            self.has_long_text or other.has_long_text,
        )

    @property
    def is_link_menu(self) -> bool:
        return self.links >= MIN_MENU_LINKS and not self.has_long_text


def plain_text(element: Tag) -> str:
    text = " ".join("".join(text_parts(element)).split())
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
        elif type(node) in Tag.MAIN_CONTENT_STRING_TYPES:
            yield preformatted(node) if in_pre else node


def child_nodes(tag: Tag, in_pre: bool) -> list:
    edge = [(LINE_BREAK, in_pre)] if tag.name in BLOCK_TAGS else []
    return edge + [(child, in_pre) for child in reversed(tag.contents)] + edge


def preformatted(text: str) -> str:
    return text.replace("\n", LINE_BREAK).replace(" ", KEPT_SPACE)


def remove_deep_tags(element: Tag):
    """Removes the tags nested deeper than MAX_NESTING. Call it after reading the text."""
    deep, stack = [], [(element, 0)]
    while stack:
        node, depth = stack.pop()
        children = node.find_all(True, recursive=False)
        if depth == MAX_NESTING:
            deep += children
        else:
            stack += [(child, depth + 1) for child in children]
    for tag in deep:
        tag.decompose()


def flatten_card_links(element: Tag):
    """A link that wraps a card's blocks becomes a paragraph: the card's first line linked, the rest as text."""
    builder = BeautifulSoup("", "html.parser")
    for link in element.select("a[href]"):
        lines = plain_text(link).splitlines()
        if lines and link.find(CARD_BLOCKS):
            link.replace_with(card_paragraph(builder, link["href"], lines))


def card_paragraph(builder: BeautifulSoup, href: str, lines: list[str]) -> Tag:
    paragraph, title = builder.new_tag("p"), builder.new_tag("strong")
    title.append(builder.new_tag("a", href=href, string=lines[0]))
    paragraph.append(title)
    for line in lines[1:]:
        paragraph.extend([builder.new_tag("br"), line])
    return paragraph


def remove_empty_tags(element: Tag):
    for tag in reversed(element.find_all(True)):
        if is_empty(tag):
            tag.decompose()


def is_empty(tag: Tag) -> bool:
    return (
        tag.name not in KEPT_WHEN_EMPTY
        and not tag.find(KEPT_WHEN_EMPTY)
        and not tag.get_text(strip=True)
    )


def allowed_html(html: str, page_url: str) -> str:
    """Only the allowed tags and attributes, with relative addresses resolved against the page's own."""
    return nh3.clean(
        html,
        tags=PAGE_TAGS,
        attributes={"*": PAGE_ATTRIBUTES},
        url_relative=("rewrite_with_base", page_url),
    )
