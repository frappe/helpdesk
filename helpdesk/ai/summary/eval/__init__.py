"""The Summarizer's prompt eval: made-up tickets through ticket_input and the real
model, scored by code checks and a judge model. Run it before any prompt change ships.

	bench --site hd-flow.localhost execute helpdesk.ai.summary.eval.run \\
		--kwargs "{'model': 'GPT-5.6 terra', 'judge': 'GPT-6 luna'}"
	git show develop:helpdesk/ai/summary/eval/result.json > /tmp/develop.json
	bench --site hd-flow.localhost execute helpdesk.ai.summary.eval.compare \\
		--kwargs "{'a': '/tmp/develop.json', 'b': 'apps/helpdesk/helpdesk/ai/summary/eval/result.json'}"

A full run (every case, 3 repeats) rewrites result.json, which the pre-commit hook
checks against the prompt. Each attempt's summary and the judge's quotes go to
`out_dir`. Model calls go straight to the provider: no ticket, session or run is written.
Never run in CI: it calls real models.
"""

import asyncio
import json
import os
import time

import frappe

from helpdesk.ai.summary.prompt import SUMMARIZER_PROMPT
from helpdesk.ai.ticket_input import build_ticket_text, restore

from .cases import CASES
from .check_result import REPEAT, fingerprint
from .checks import JUDGE_PROMPT, code_checks, judge_input, parse_verdict
from .fixtures import TICKETS

RESULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "result.json")
# calls at once; the provider rate-limits above this
PARALLEL = 5


def run(
    model: str = "GPT-5.6 terra",
    judge: str = "GPT-6 luna",
    repeat: int = REPEAT,
    only=None,
    label: str = "run",
    out_dir=None,
) -> str:
    """Run every case (or those named in `only`) `repeat` times; returns `out_dir`.
    `model` and `judge` are Flow Model names."""
    stamp = frappe.utils.now_datetime().strftime("%Y%m%d-%H%M")
    out_dir = out_dir or frappe.get_site_path(
        "private", "helpdesk-eval", f"{label}-{stamp}"
    )
    os.makedirs(out_dir, exist_ok=True)
    jobs = [
        (prepare(case), attempt)
        for case in CASES
        if not only or case.name in only
        for attempt in range(1, repeat + 1)
    ]
    results = asyncio.run(run_all(jobs, model_config(model), model_config(judge)))
    for result in results:
        write_json(
            os.path.join(out_dir, f"{result['case']}-{result['attempt']}.json"), result
        )
        print(summary_line(result))  # nosemgrep
    write_json(
        os.path.join(out_dir, "summary.json"),
        {"model": model, "judge": judge, "label": label, "results": results},
    )
    if not only:
        write_json(RESULT, result_file(results, model, judge, repeat))
    return out_dir


def compare(a: str, b: str) -> None:
    """Two result files side by side: the pass count and each check, per case."""
    arms = [(os.path.basename(path), read_json(path)) for path in (a, b)]
    for label, result in arms:
        print(f"{label}: pass {result['pass']} | {result['summarizer']}")  # nosemgrep
    for name in [c.name for c in CASES]:
        print(f"\n## {name}")  # nosemgrep
        for label, result in arms:
            case = result["cases"].get(name)
            if not case:
                continue
            checks = " ".join(f"{k}={v}" for k, v in case["checks"].items())
            line = f"  {label}: {case['pass']}/{case['runs']} pass | {checks}"
            print(
                line + (f" | errors {case['errors']}" if case["errors"] else "")
            )  # nosemgrep


def prepare(case) -> dict:
    ticket = TICKETS[case.ticket]
    text, mapping = build_ticket_text(ticket["header"], ticket["entries"])
    # Flow's own assembly, so the eval sees the prompt the Summarizer runs with
    agent = frappe.get_doc(
        {
            "doctype": "Flow Agent",
            "instructions": SUMMARIZER_PROMPT,
            "additional_instructions": case.instructions,
        }
    )
    return {
        "case": case,
        "answer": {**ticket["answer"], **case.answer},
        "text": text,
        "mapping": mapping,
        "system": agent.render_instructions() + agent.additional_instructions_text(),
    }


def model_config(name: str) -> dict:
    from frappe.flow.lib.model import model_config

    return model_config(name)


async def run_all(jobs, summarizer: dict, judge: dict) -> list[dict]:
    gate = asyncio.Semaphore(PARALLEL)
    return await asyncio.gather(
        *(attempt(job, n, summarizer, judge, gate) for job, n in jobs)
    )


async def attempt(job: dict, n: int, summarizer: dict, judge: dict, gate) -> dict:
    result = {"case": job["case"].name, "attempt": n}
    async with gate:
        clock = time.monotonic()
        try:
            raw = await complete(summarizer, job["system"], job["text"])
            restored = restore(raw, job["mapping"]).strip()
            checks = code_checks(
                job["answer"], job["case"].format, raw, restored, job["mapping"]
            )
            verdict = await judged(judge, job, raw)
        except Exception as e:
            return result | {"error": repr(e)[:500]}
    checks |= verdict["checks"]
    return result | {
        "ok": all(checks.values()),
        "checks": checks,
        "quotes": verdict["quotes"],
        "summary": restored,
        "seconds": round(time.monotonic() - clock, 1),
    }


async def judged(judge: dict, job: dict, raw: str) -> dict:
    prompt = judge_input(job["answer"], job["text"], raw)
    # one retry: a reply that is not the asked JSON would leave the run incomplete
    for tries_left in (1, 0):
        try:
            return parse_verdict(
                await complete(judge, JUDGE_PROMPT, prompt), job["answer"]
            )
        except (ValueError, KeyError, TypeError):
            if not tries_left:
                raise


async def complete(config: dict, system: str, text: str) -> str:
    """One model turn, sent as the flow server sends it."""
    from flow_harness.events import AssistantMessage, UserMessage
    from flow_harness.model import ModelRequest, get_model

    model = get_model(
        config["model"],
        api=config.get("api"),
        api_key=config.get("api_key"),
        api_base=config.get("api_base"),
        params=config.get("model_params"),
    )
    request = ModelRequest(messages=[UserMessage(content=text)], system_prompt=system)
    reply = None
    async for event in model.run(request):
        if isinstance(event, AssistantMessage):
            reply = event
    if not reply or reply.stop_reason != "stop":
        raise RuntimeError(
            (reply and reply.error_message) or "The model gave no reply."
        )
    return "".join(c.text for c in reply.content if c.type == "text")


def result_file(results: list[dict], model: str, judge: str, repeat: int) -> dict:
    """What gets committed: the prompt's fingerprint and the scores per case."""
    cases = {}
    for r in results:
        case = cases.setdefault(
            r["case"], {"runs": 0, "pass": 0, "errors": 0, "checks": {}}
        )
        case["runs"] += 1
        if "error" in r:
            case["errors"] += 1
            continue
        case["pass"] += r["ok"]
        for check, passed in r["checks"].items():
            case["checks"][check] = case["checks"].get(check, 0) + passed
    # [passed, scored]: the format check runs only on cases with format rules
    totals = {}
    for case in cases.values():
        for check, passed in case["checks"].items():
            total = totals.setdefault(check, [0, 0])
            total[0] += passed
            total[1] += case["runs"] - case["errors"]
    return {
        "prompt_fingerprint": fingerprint(SUMMARIZER_PROMPT),
        "summarizer": model,
        "judge": judge,
        "repeat": repeat,
        "ran_on": frappe.utils.today(),
        "pass": f"{sum(c['pass'] for c in cases.values())}/{len(results)}",
        "checks": {check: f"{n}/{of}" for check, (n, of) in totals.items()},
        "cases": cases,
    }


def summary_line(result: dict) -> str:
    name = f"{result['case']} #{result['attempt']}"
    if "error" in result:
        return f"{name}: ERROR {result['error']}"
    failed = [k for k, v in result["checks"].items() if not v]
    verdict = "PASS" if result["ok"] else f"FAIL {','.join(failed)}"
    return f"{name}: {verdict} | {result['seconds']}s"


def write_json(path: str, data) -> None:
    with open(path, "w") as f:  # nosemgrep
        json.dump(data, f, indent=1, ensure_ascii=False, default=str)
        f.write("\n")


def read_json(path: str):
    with open(path) as f:  # nosemgrep
        return json.load(f)
