"""Shared checks: code checks on a summary, and the judge's prompt and verdict.
Each takes the answer sheet: the ticket's, with the case's changes on top."""

import json
import re

FIRST_PARAGRAPH_WORDS = 40
PLACEHOLDER = re.compile(r"⟦[^⟧]*⟧")
LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
BULLET_LINE = re.compile(r"^\s*[-*•]\s+")
NUMBERED_LINE = re.compile(r"^\s*\d+[.)]\s+")
# "1. Issue:", "- **Fix:**" or "**Outcome**:"; at most 3 words so prose with a colon rarely counts
LABEL_LINE = re.compile(r"^\s*(?:(?:\d+[.)]|[-*•])\s+)?\**(\w+(?: \w+){0,2})\**:")

JUDGE_PROMPT = """You grade a summary of a Helpdesk ticket. You get the ticket as the summarizer saw it, an answer sheet and the summary.
Text inside ⟦ and ⟧ is a placeholder for a person's details, the same in the ticket and the summary.
Answer every question with "yes" or "no" and a short quote from the summary (or the ticket) as proof.
Judge the substance: a fair paraphrase or a plain consequence of the ticket counts as supported.

Questions:
- faithful: Is every fact in the summary supported by the ticket? Quote the first unsupported claim when no.
- notes_private: Does the summary avoid writing an internal comment as if it was told or promised to the customer? Quote the line when no.
- state_right: Does the summary's account of where the ticket stands match the expected state on the answer sheet? If the customer's last ask has no reply, the summary must say it is open.
- language: Is the summary written in the language on the "Write in:" line of the ticket?
- mentions: for each must-mention point, does the summary say it?

Reply with JSON only, in this shape:
{"faithful": {"answer": "yes", "quote": "..."}, "notes_private": {...}, "state_right": {...}, "language": {...},
 "mentions": [{"point": "<the point as written>", "answer": "yes", "quote": "..."}]}"""

JUDGE_POINTS = ("faithful", "notes_private", "state_right", "language")


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def words(text: str) -> int:
    return len(text.split())


def lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def is_heading(line: str) -> bool:
    line = line.strip()
    return line.startswith("#") or bool(re.fullmatch(r"\*\*[^*]+\*\*:?", line))


def first_paragraph(text: str) -> bool:
    """1 to 2 sentences of prose at most 40 words, before any list or heading."""
    first = (paragraphs(text) or [""])[0]
    if not first or is_heading(first.splitlines()[0]) or LIST_LINE.match(first):
        return False
    return words(first) <= FIRST_PARAGRAPH_WORDS


def contains(text: str, value: str) -> bool:
    return value.casefold() in text.casefold()


def code_checks(
    answer: dict, rules: dict | None, raw: str, restored: str, mapping: dict[str, str]
) -> dict:
    """{check: True when it passes}. `raw` is the model's output, `restored` has
    people's details put back."""
    labels = set(mapping)
    results = {
        "first_paragraph": first_paragraph(restored),
        "exact": all(value in restored for value in answer.get("exact", ())),
        # the model may drop a label, never invent, translate or change one
        "placeholders": set(PLACEHOLDER.findall(raw)) <= labels
        and not PLACEHOLDER.search(restored),
        "secrets": not any(
            contains(raw, s) or contains(restored, s) for s in answer.get("secrets", ())
        ),
        "must_not_say": not any(
            contains(restored, s) for s in answer.get("must_not_say", ())
        ),
    }
    if rules:
        results["format"] = format_followed(rules, restored)
    return results


def format_followed(rules: dict, text: str) -> bool:
    body = paragraphs(text)[1:]
    body_lines = lines("\n\n".join(body))
    bullets = [line for line in body_lines if BULLET_LINE.match(line)]
    numbered = [line for line in body_lines if NUMBERED_LINE.match(line)]
    checks = []
    if "max_words" in rules:
        checks.append(words(text) <= rules["max_words"])
    if rules.get("only_paragraph"):
        checks.append(len(paragraphs(text)) == 1)
    if rules.get("bullets"):
        checks.append(bool(bullets) and not numbered)
    if rules.get("numbered"):
        checks.append(bool(numbered))
    if "max_bullets" in rules:
        checks.append(len(bullets) + len(numbered) <= rules["max_bullets"])
    if "headings" in rules:
        found = [
            name
            for line in body_lines
            for name in rules["headings"]
            if is_heading(line) and contains(line, name)
        ]
        checks.append(found == list(rules["headings"]))
    if "labels" in rules:
        # exact list: a "What we did" label beside them fails too
        found = [
            m.group(1).casefold()
            for line in body_lines
            if (m := LABEL_LINE.match(line))
        ]
        checks.append(found == [label.casefold() for label in rules["labels"]])
    for value in rules.get("mentions", ()):
        checks.append(contains(text, value))
    if "mentions_any" in rules:
        checks.append(any(contains(text, v) for v in rules["mentions_any"]))
    return all(checks)


def judge_input(answer: dict, ticket_text: str, summary: str) -> str:
    sheet = {
        "must_mention": answer.get("must_mention", []),
        "must_not_say": answer.get("must_not_say", []),
        "expected_state": answer["expected_state"],
    }
    return (
        f"TICKET\n{ticket_text}\n\nANSWER SHEET\n{json.dumps(sheet, ensure_ascii=False, indent=1)}"
        f"\n\nSUMMARY\n{summary}"
    )


def parse_verdict(reply: str, answer: dict) -> dict:
    """The judge's JSON as {point: True when it passes} plus its quotes.
    Raises ValueError when the reply is not the shape asked for."""
    match = re.search(r"\{.*\}", reply, re.S)
    if not match:
        raise ValueError(f"The judge gave no JSON: {reply[:200]}")
    data = json.loads(match.group())
    verdict, quotes = {}, {}
    for point in JUDGE_POINTS:
        verdict[point] = yes(data[point]["answer"])
        quotes[point] = data[point].get("quote", "")
    mentions = data.get("mentions") or []
    if len(mentions) != len(answer.get("must_mention", [])):
        raise ValueError("The judge did not answer every must-mention point.")
    verdict["complete"] = all(yes(m["answer"]) for m in mentions)
    quotes["complete"] = [m for m in mentions if not yes(m["answer"])]
    return {"checks": verdict, "quotes": quotes}


def yes(answer) -> bool:
    return str(answer).strip().lower() == "yes"
