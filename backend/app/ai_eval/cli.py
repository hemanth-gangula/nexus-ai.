"""Run a golden evaluation against the configured Groq model.

    cd backend
    .venv\\Scripts\\python.exe -m app.ai_eval.cli            # data questions (NL-to-SQL)
    .venv\\Scripts\\python.exe -m app.ai_eval.cli --rag      # document answers

Prints a per-case table and the summary metrics; exits non-zero if any
case fails, so it can gate a deploy. Results are not stored - use the
AI Observability page (or POST /ai-observability/eval-runs) for a
recorded, comparable run.
"""

import argparse
import json
import sys

from app.ai.groq_client import get_chat_client
from app.ai_eval.rag_runner import run_rag_golden_suite
from app.ai_eval.runner import run_golden_suite


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rag", action="store_true", help="evaluate document answers instead of data questions")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # answers contain non-ASCII; Windows consoles default to cp1252

    client = get_chat_client()
    if client is None:
        print("GROQ_API_KEY is not configured - nothing to evaluate.", file=sys.stderr)
        return 2
    suite = run_rag_golden_suite(client) if args.rag else run_golden_suite(client)
    for r in suite.results:
        mark = "PASS" if r.passed else "FAIL"
        print(f"{mark}  {r.case.category:<12} {r.case.id:<20} {r.latency_ms:>6} ms  {r.reason}")
        if not r.passed:
            detail = getattr(r, "generated_sql", None) or getattr(r, "answer", None)
            if detail:
                print(f"      {'answer' if args.rag else 'sql'}: {detail}")
    print(json.dumps(suite.metrics, indent=2))
    return 0 if all(r.passed for r in suite.results) else 1


if __name__ == "__main__":
    sys.exit(main())
