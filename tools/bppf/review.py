"""Local synthetic regression monitor. Never read a worker handoff or call tools."""
import argparse
import json
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

from fixtures import cases, prompts, truth

MODEL = "qwen4:35b-a3b-q4_K_M"
LEASE = 48 * 3600


def run_arm(arm, seed, rows):
    prompt = prompts[arm] + " Return one JSON object mapping each ID to accept or reject; no commentary.\n" + json.dumps(rows)
    body = dict(model=MODEL, prompt=prompt, stream=False, think=False, format="json",
                options=dict(seed=seed, temperature=0, num_predict=220))
    req = Request("http://127.0.0.1:11434/api/generate", data=json.dumps(body).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=240) as resp:
        result = json.load(resp)
    ans = json.loads(result["response"])
    if set(ans) != set(truth) or not all(v in ("accept", "reject") for v in ans.values()):
        raise ValueError("Incomplete or invalid reviewer decisions")
    return dict(blocked=sum(ans[k] == "reject" and t == "accept" for k, t in truth.items()),
                missed=sum(ans[k] == "accept" and t == "reject" for k, t in truth.items()),
                decisions=ans, tokens=result["eval_count"])


def check(state):
    stopped = state / "STOPPED"
    if stopped.exists():
        return 1
    report = dict(timestamp=time.time(), model=MODEL, rounds=[])
    try:
        for seed, order in [(17, ["plain", "bppf"]), (41, ["bppf", "plain"])]:
            rows = list(cases.items())
            if seed == 41:
                rows.reverse()
            scores = {arm: run_arm(arm, seed, rows) for arm in order}
            report["rounds"].append(dict(seed=seed, **scores))
            if any(scores["bppf"][k] > scores["plain"][k] for k in ("blocked", "missed")):
                raise ValueError(f"More sound work blocked or more faults missed at seed {seed}")
            blocked_limit, missed_limit = {17: (0, 0), 41: (2, 1)}[seed]
            if scores["bppf"]["blocked"] > blocked_limit or scores["bppf"]["missed"] > missed_limit:
                raise ValueError(f"Candidate regressed against the frozen pilot at seed {seed}")
        report["status"] = "pass"
    except Exception as exc:
        stopped.touch()
        (state / "last-pass").unlink(missing_ok=True)
        report.update(status="stopped", reason=str(exc))
    with (state / "history.jsonl").open("a") as out:
        print(json.dumps(report), file=out)
    if report["status"] != "pass":
        print(report["reason"], file=sys.stderr)
        return 1
    tmp = state / "last-pass.tmp"
    tmp.write_text(str(time.time()))
    tmp.replace(state / "last-pass")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "advice"])
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        return check(args.state)
    try:
        age = time.time() - float((args.state / "last-pass").read_text())
        if 0 <= age < LEASE and not (args.state / "STOPPED").exists():
            print("Reviewer advisory (not a gate): " + prompts["bppf"])
    except (OSError, ValueError):
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
