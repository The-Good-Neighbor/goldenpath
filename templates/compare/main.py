"""Count positional matches against the golden lines. Does not call a model."""
import sys
from pathlib import Path

DATA_ID = "cases-v1"
METRIC = "matches"

def _root():
    return Path(__file__).resolve().parents[2]

def _rows(path):
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]

def compare(root):
    """Return (stdout, stderr). stderr is set when the fixtures cannot be counted."""
    golden_path = root / "fixtures" / "golden.txt"
    answers_path = root / "fixtures" / "answers.txt"
    if not golden_path.is_file():
        return None, "error: golden file is missing\n"
    if not answers_path.is_file():
        return None, "error: answers file is missing\n"
    try:
        golden = _rows(golden_path)
        answers = _rows(answers_path)
    except OSError as exc:
        return None, f"error: could not read fixtures: {exc}\n"
    if not golden:
        return None, "error: golden file is empty\n"
    value = 0
    for index, expected in enumerate(golden):
        if index < len(answers) and answers[index] == expected:
            value += 1
    text = (
        f"data_id: {DATA_ID}\n"
        f"metric: {METRIC}\n"
        f"value: {value}\n"
        f"count: {len(golden)}\n"
    )
    return text, None

def main():
    text, err = compare(_root())
    if err:
        sys.stderr.write(err)
        return 2
    sys.stdout.write(text)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
