"""Run the NL-to-SQL golden evaluation against the configured Groq model.

    cd backend
    .venv\\Scripts\\python.exe -m app.ai_eval.cli

Prints a per-case table and the summary metrics; exits non-zero if any
case fails, so it can gate a deploy. Results are not stored - use the
AI Observability page (or POST /ai-observability/eval-runs) for a
recorded, comparable run.
"""

import json
import sys

from app.ai.groq_client import get_chat_client
from app.ai_eval.runner import run_golden_suite


def main() -> int:
    client = get_chat_client()
    if client is None:
        print("GROQ_API_KEY is not configured - nothing to evaluate.", file=sys.stderr)
        return 2
    suite = run_golden_suite(client)
    for r in suite.results:
        mark = "PASS" if r.passed else "FAIL"
        print(f"{mark}  {r.case.category:<8} {r.case.id:<24} {r.latency_ms:>6} ms  {r.reason}")
        if not r.passed and r.generated_sql:
            print(f"      sql: {r.generated_sql}")
    print(json.dumps(suite.metrics, indent=2))
    return 0 if all(r.passed for r in suite.results) else 1


if __name__ == "__main__":
    sys.exit(main())
