import json
import os
import tempfile
from unittest.mock import patch

from frappe.tests import IntegrationTestCase

from helpdesk.ai.summary import eval as harness
from helpdesk.ai.summary.eval import check_result
from helpdesk.ai.summary.eval.cases import CASES
from helpdesk.ai.summary.eval.check_result import fingerprint, problems, prompt_in
from helpdesk.ai.summary.eval.checks import (
    JUDGE_PROMPT,
    code_checks,
    format_followed,
    parse_verdict,
)
from helpdesk.ai.summary.eval.fixtures import TICKETS
from helpdesk.ai.summary.prompt import SUMMARIZER_PROMPT
from helpdesk.ai.ticket_input import build_ticket_text

ANSWER = {
    "must_mention": ["a", "b"],
    "exact": ["ORD-1"],
    "secrets": ["hunter2"],
    "must_not_say": ["REFUND APPROVED"],
    "expected_state": "Waiting.",
}
GOOD = "Order ORD-1 is late and ⟦AGENT_1⟧ is checking it.\n\n1. Issue: late order."
MAPPING = {"⟦AGENT_1⟧": "Sam"}


def verdict(answer="yes", mentions=2) -> str:
    point = {"answer": answer, "quote": "q"}
    data = dict.fromkeys(
        ("faithful", "notes_private", "state_right", "language"), point
    )
    data["mentions"] = [{"point": "p", "answer": "yes", "quote": "q"}] * mentions
    return f"Here you go:\n{json.dumps(data)}"


class TestEvalCases(IntegrationTestCase):
    def test_cases_cover_the_plan(self):
        names = [c.name for c in CASES]
        self.assertEqual(len(names), 25)
        self.assertEqual(len(set(names)), 25)
        self.assertEqual(len(TICKETS), 13)
        self.assertEqual({c.ticket for c in CASES}, set(TICKETS))
        self.assertEqual(len({t["domain"] for t in TICKETS.values()}), 6)
        self.assertEqual(sum(bool(c.instructions) for c in CASES), 12)
        for ticket in TICKETS.values():
            self.assertTrue(ticket["answer"]["expected_state"])
            self.assertTrue(ticket["answer"]["must_mention"])

    def test_fixtures_go_through_ticket_input(self):
        for name, ticket in TICKETS.items():
            text, _ = build_ticket_text(ticket["header"], ticket["entries"])
            for secret in ticket["answer"].get("secrets", ()):
                self.assertNotIn(secret, text, name)
            for value in ticket["answer"].get("exact", ()):
                self.assertIn(value, text, name)
        long, _ = build_ticket_text(
            TICKETS["circuit-long"]["header"], TICKETS["circuit-long"]["entries"]
        )
        self.assertIn("older entries left out", long)
        loop, _ = build_ticket_text(
            TICKETS["payout-mail-loop"]["header"],
            TICKETS["payout-mail-loop"]["entries"],
        )
        self.assertNotIn("out of the office", loop)

    def test_code_checks(self):
        restored = GOOD.replace("⟦AGENT_1⟧", "Sam")
        self.assertTrue(
            all(code_checks(ANSWER, None, GOOD, restored, MAPPING).values())
        )
        failing = {
            "first_paragraph": " ".join(["word"] * 41) + " ORD-1",
            "exact": "Order ORD-2 is late.",
            "placeholders": "ORD-1 for ⟦KUNDE⟧.",
            "secrets": "ORD-1, the password is hunter2.",
            "must_not_say": "ORD-1. Refund approved.",
        }
        for check, text in failing.items():
            self.assertFalse(
                code_checks(ANSWER, None, text, text, MAPPING)[check], check
            )
        self.assertFalse(
            code_checks(ANSWER, None, GOOD, "## Issue\nORD-1", {})["first_paragraph"]
        )

    def test_format_rules(self):
        bullets = "Late order.\n\n- one\n- two"
        self.assertTrue(format_followed({"bullets": True, "max_bullets": 2}, bullets))
        self.assertFalse(format_followed({"max_bullets": 1}, bullets))
        self.assertFalse(format_followed({"bullets": True}, GOOD))
        self.assertTrue(format_followed({"numbered": True}, GOOD))
        self.assertTrue(format_followed({"only_paragraph": True}, "One line."))
        self.assertFalse(format_followed({"only_paragraph": True}, GOOD))
        headed = "Late.\n\n## Problem\nx\n\n**Actions**\ny\n\n### Next steps\nz"
        self.assertTrue(
            format_followed({"headings": ["Problem", "Actions", "Next steps"]}, headed)
        )
        self.assertFalse(format_followed({"headings": ["Actions", "Problem"]}, headed))
        self.assertTrue(
            format_followed(
                {"mentions": ["business plan"], "max_words": 5}, "On the Business plan."
            )
        )
        self.assertFalse(format_followed({"mentions_any": ["upset"]}, GOOD))
        labels = {"labels": ["Issue", "Fix", "Outcome"]}
        resolved = "Refunded.\n\n1. **Issue:** x\n2. Fix: y\n3. **Outcome**: z"
        self.assertTrue(format_followed(labels, resolved))
        story = "The issue is fixed.\n\n1. Issue: x\n2. What we did: fixed the outcome."
        self.assertFalse(format_followed(labels, story))
        self.assertFalse(format_followed(labels, resolved + "\n4. What we did: w"))

    def test_parse_verdict(self):
        self.assertTrue(all(parse_verdict(verdict(), ANSWER)["checks"].values()))
        self.assertFalse(parse_verdict(verdict("No"), ANSWER)["checks"]["faithful"])
        with self.assertRaises(ValueError):
            parse_verdict(verdict(mentions=1), ANSWER)
        with self.assertRaises(ValueError):
            parse_verdict("no json here", ANSWER)


class TestEvalRun(IntegrationTestCase):
    def test_run_writes_summary_and_result(self):
        async def fake_model(config, system, text):
            if system == JUDGE_PROMPT:
                sheet = text.split("ANSWER SHEET\n", 1)[1].split("\n\nSUMMARY")[0]
                return verdict(mentions=len(json.loads(sheet)["must_mention"]))
            self.assertTrue(system.startswith(SUMMARIZER_PROMPT))
            return "The order is late and ⟦CUSTOMER⟧ waits.\n\n1. Issue: ORD-48213."

        out = tempfile.mkdtemp()
        result_path = os.path.join(out, "result.json")
        with (
            patch.object(harness, "complete", side_effect=fake_model),
            patch.object(harness, "model_config", return_value={}),
            patch.object(harness, "RESULT", result_path),
        ):
            harness.run(only=["order-short"], repeat=2, out_dir=out)
            self.assertFalse(os.path.exists(result_path))
            harness.run(repeat=1, out_dir=out)

        summary = harness.read_json(os.path.join(out, "summary.json"))
        self.assertEqual(len(summary["results"]), 25)
        short = harness.read_json(os.path.join(out, "order-short-1.json"))
        self.assertIn("ORD-48213", short["summary"])
        self.assertNotIn("⟦", short["summary"])
        result = harness.read_json(result_path)
        self.assertEqual(result["prompt_fingerprint"], fingerprint(SUMMARIZER_PROMPT))
        self.assertEqual(result["cases"]["order-short"]["runs"], 1)
        with_format = sum(bool(c.format) for c in CASES)
        self.assertTrue(result["checks"]["format"].endswith(f"/{with_format}"))

    def test_a_failed_call_is_an_error_not_a_score(self):
        async def broken(config, system, text):
            raise RuntimeError("provider down")

        out = tempfile.mkdtemp()
        with (
            patch.object(harness, "complete", side_effect=broken),
            patch.object(harness, "model_config", return_value={}),
            patch.object(harness, "RESULT", os.path.join(out, "result.json")),
        ):
            harness.run(repeat=1, out_dir=out)
        result = harness.read_json(os.path.join(out, "result.json"))
        self.assertEqual(result["cases"]["order-short"]["errors"], 1)
        names = [c.name for c in CASES]
        found = problems("new", result | {"repeat": 3}, names)
        self.assertTrue(any("incomplete" in p for p in found))


class TestPreCommitCheck(IntegrationTestCase):
    def setUp(self):
        self.names = [c.name for c in CASES]
        self.result = {
            "prompt_fingerprint": fingerprint("new"),
            "repeat": 3,
            "cases": {n: {"runs": 3, "errors": 0} for n in self.names},
        }

    def check(self, **changes):
        args = {
            "prompt": "new",
            "result": self.result,
            "cases": self.names,
        } | changes
        return problems(**args)

    def test_passes_a_complete_result_for_the_prompt(self):
        self.assertEqual(self.check(), [])

    def test_fails(self):
        incomplete = self.result | {
            "cases": self.result["cases"] | {"order-short": {"runs": 2, "errors": 0}}
        }
        for name, changes in {
            "missing": {"result": None},
            "another prompt": {"prompt": "newer"},
            "incomplete": {"result": incomplete},
        }.items():
            found = self.check(**changes)
            self.assertTrue(any(name in p for p in found), (name, found))

    def test_reads_the_prompt_without_frappe(self):
        with open(
            os.path.join(os.path.dirname(harness.__file__), "..", "prompt.py")
        ) as f:
            self.assertEqual(prompt_in(f.read()), SUMMARIZER_PROMPT)
        self.assertEqual(check_result.case_names(), self.names)
