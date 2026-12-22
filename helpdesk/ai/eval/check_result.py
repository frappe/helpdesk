"""Pre-commit hook: a commit that changes the Summarizer prompt carries a complete
eval result for that prompt. Stdlib only; it never calls a model and ignores the scores.
"""

import ast
import hashlib
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = "helpdesk/ai/agents.py"
RESULT = "helpdesk/ai/eval/result.json"
REPEAT = 3


def fingerprint(prompt: str) -> str:
    return "sha256:" + hashlib.sha256(prompt.encode()).hexdigest()


def prompt_in(source: str) -> str | None:
    """SUMMARIZER_PROMPT read from agents.py source, without importing frappe."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == "SUMMARIZER_PROMPT" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    return None


def case_names() -> list[str]:
    # by path: importing the package would import frappe
    spec = importlib.util.spec_from_file_location(
        "eval_cases", os.path.join(HERE, "cases.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return [case.name for case in module.CASES]


def problems(
    prompt: str,
    head_prompt: str | None,
    result: dict | None,
    cases: list[str],
    staged: set[str],
) -> list[str]:
    # agents.py holds more than the prompt; other edits need no new eval
    if prompt == head_prompt:
        return []
    if result is None:
        return [
            f"{RESULT} is missing. Run the evals (see helpdesk/ai/eval/__init__.py)."
        ]
    found = []
    if result.get("prompt_fingerprint") != fingerprint(prompt):
        found.append(f"{RESULT} is for another prompt. Run the evals again.")
    ran = result.get("cases") or {}
    incomplete = [
        name
        for name in cases
        if (ran.get(name) or {}).get("runs") != REPEAT
        or (ran.get(name) or {}).get("errors")
    ]
    if result.get("repeat") != REPEAT or incomplete:
        found.append(
            f"The eval run is incomplete: every case needs {REPEAT} runs without errors"
            + (f" ({', '.join(incomplete)})." if incomplete else ".")
        )
    if RESULT not in staged:
        found.append(f"The prompt changed: add {RESULT} to the commit.")
    return found


def git(*args: str) -> str | None:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def main() -> int:
    with open(AGENTS) as f:  # nosemgrep: fixed repo path
        prompt = prompt_in(f.read())
    head = git("show", f"HEAD:{AGENTS}")
    head_prompt = prompt_in(head) if head else None
    result = None
    if os.path.exists(RESULT):
        with open(RESULT) as f:  # nosemgrep: fixed repo path
            result = json.load(f)
    staged = set((git("diff", "--cached", "--name-only") or "").split())
    found = problems(prompt, head_prompt, result, case_names(), staged)
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
