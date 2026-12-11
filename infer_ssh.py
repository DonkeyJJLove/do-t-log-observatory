"""Forecast a daemon verdict from an already routed, unfinished attempt."""
import argparse
import json
from pathlib import Path
import sys

from prepare import ROOT
from ssh import CLOSE, OUTCOME, TYPES


def forecast(messages, model):
    if not isinstance(messages, list) or not all(isinstance(s, str) for s in messages):
        raise ValueError("Provide a JSON list of up to four previous sshd message bodies")
    if len(messages) > 4:
        raise ValueError("Supply the last four messages from one unfinished attempt")
    key = []
    for msg in messages:
        raw = msg.encode("utf-8")
        if OUTCOME.match(raw) or CLOSE.search(raw):
            raise ValueError("The prefix contains a verdict or a closed connection")
        key.append(next((i+1 for i, word in enumerate(TYPES) if word in raw.lower()), 0))
    match = next((s for s in model["states"] if s["signature"] == key), None)
    count = match["n"] if match else 0
    failed = match["failed"] if match else 0
    estimate = (failed + 5 * model["prior"]) / (count + 5)
    return dict(predicted="failed" if estimate >= model["threshold"] else "accepted",
                estimated_failure_frequency=estimate, prefix_length=len(key), training_matches=count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, help="A JSON array of message bodies, or stdin")
    args = parser.parse_args()
    state = json.loads((ROOT / "evidence/ssh/freeze.json").read_text())
    payload = json.loads(args.input.read_text() if args.input else sys.stdin.read())
    print(json.dumps(forecast(payload,state)))
