import argparse
import json
import time
from pathlib import Path

import requests

DEFAULT_URL = "http://localhost:8000/query"


def run(question_file: str, endpoint: str) -> list[dict]:
    questions = json.loads(Path(question_file).read_text())
    results = []

    for index, item in enumerate(questions, start=1):
        payload = {
            "question": item["question"],
            "invoice_id": item.get("invoice_id"),
            "thread_id": f"question-test-{index}",
        }

        try:
            response = requests.post(endpoint, json=payload, timeout=60)
            response.raise_for_status()
            body = response.json()
            mode_match = body.get("mode") == item["expected_mode"]
            results.append({
                **item,
                "actual_status": response.status_code,
                "actual_mode": body.get("mode"),
                "mode_match": mode_match,
                "answer": body.get("answer"),
                "score": body.get("score"),
                "message": body.get("message"),
            })
        except Exception as exc:
            results.append({
                **item,
                "actual_status": None,
                "actual_mode": None,
                "mode_match": False,
                "answer": None,
                "score": None,
                "message": str(exc),
            })

        time.sleep(0.1)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Send sample questions to the invoice query endpoint.")
    parser.add_argument("--file", default=str(Path(__file__).with_name("sample_questions.json")))
    parser.add_argument("--endpoint", default=DEFAULT_URL)
    parser.add_argument("--output", default=str(Path(__file__).with_name("question_results.json")))
    args = parser.parse_args()

    results = run(args.file, args.endpoint)
    Path(args.output).write_text(json.dumps(results, indent=2))

    print(f"Ran {len(results)} question(s)")
    print(f"Mode matches: {sum(r['mode_match'] for r in results)}/{len(results)}")
    for result in results:
        print(f"\n[{result['category']}] {result['question']}")
        print(f"Expected: {result['expected_mode']} | Actual: {result['actual_mode']} | Match: {result['mode_match']}")
        print(result.get("answer") or result.get("message"))
    print(f"\nSaved: {args.output}")


if __name__ == "__main__":
    main()
