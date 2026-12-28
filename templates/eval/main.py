"""Score shipped answers against the golden lines. Does not call a model."""
import sys
from pathlib import Path

import yaml

def _root():
    return Path(__file__).resolve().parents[2]

def _line(name, expected, actual):
    result = "pass" if actual == expected else "fail"
    return (
        f"case: {name} expected: {expected} actual: {actual} result: {result}",
        result,
    )

def score(root):
    """Return (stdout, stderr). stderr is set when the files cannot be scored."""
    judge = root / "evals" / "judge.txt"
    try:
        prompt = judge.read_text()
    except OSError as exc:
        return None, f"error: could not read judge prompt: {exc}\n"
    if not prompt.strip():
        return None, "error: judge prompt is empty\n"
    try:
        golden = yaml.safe_load((root / "evals" / "golden.yaml").read_text())
        answers = yaml.safe_load((root / "evals" / "answers.yaml").read_text())
    except (OSError, yaml.YAMLError) as exc:
        return None, f"error: could not read eval files: {exc}\n"
    if not isinstance(golden, list) or not golden:
        return None, "error: golden dataset must be a non-empty list\n"
    if not isinstance(answers, dict):
        return None, "error: answers must be a mapping\n"
    lines = ["dataset: evals/golden.yaml", "judge: evals/judge.txt"]
    failed = 0
    for case in golden:
        if not isinstance(case, dict) or "id" not in case or "expected" not in case:
            return None, "error: each golden case needs id and expected\n"
        name = case["id"]
        expected = case["expected"]
        if not isinstance(name, str) or not isinstance(expected, str):
            return None, "error: id and expected must be strings\n"
        if name not in answers or not isinstance(answers[name], str):
            actual = ""
        else:
            actual = answers[name]
        text, result = _line(name, expected, actual)
        lines.append(text)
        if result == "fail":
            failed += 1
    passed = len(golden) - failed
    lines.append(f"passed: {passed}")
    lines.append(f"failed: {failed}")
    return "\n".join(lines) + "\n", None

def main():
    text, err = score(_root())
    if err:
        sys.stderr.write(err)
        return 2
    sys.stdout.write(text)
    failed = int(text.splitlines()[-1].split(": ", 1)[1])
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
