"""The compare template counts shipped lines. It does not call a model."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from goldenpath.cli import main
from goldenpath.generate import generate

GOOD = {
    "name": "churn-model",
    "owner": "adam",
    "project": "churn",
    "cost_center": "CC-1042",
    "environment": "dev",
    "template": "compare",
    "description": "",
}
RECORD = (
    "data_id: cases-v1\n"
    "metric: matches\n"
    "value: 2\n"
    "count: 2\n"
)
CHANGED = RECORD.replace("value: 2", "value: 1", 1)
KEYS = {
    "name", "owner", "project", "cost_center", "environment",
    "template", "description", "template_stamp",
}

def _run_main(dest):
    env = os.environ.copy()
    src = str(dest / "src")
    previous = env.get("PYTHONPATH")
    env["PYTHONPATH"] = src if not previous else src + os.pathsep + previous
    return subprocess.run(
        [sys.executable, "-m", "churn_model.main"],
        cwd=dest,
        env=env,
        capture_output=True,
        text=True,
    )

class TestCompareTemplate(unittest.TestCase):
    def test_scaffold_counts_shipped_lines(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            import yaml
            meta = yaml.safe_load((dest / "config" / "project.yaml").read_text())
            self.assertEqual(set(meta), KEYS)
            self.assertNotIn("data_id", meta)
            text = (dest / "src" / "churn_model" / "main.py").read_text()
            self.assertNotIn("import mlflow", text)
            self.assertNotIn("records/stdout", text)
            self.assertNotIn("prompt.txt", text)
            self.assertTrue((dest / "fixtures" / "prompt.txt").read_text().strip())
            (dest / "records").mkdir()
            (dest / "records" / "stdout.txt").write_text("value: 9\n")
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stderr, "")
            self.assertEqual(proc.stdout, RECORD)

    def test_a_changed_answer_still_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            answers = dest / "fixtures" / "answers.txt"
            answers.write_text(answers.read_text().replace("beta", "gamma", 1))
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, CHANGED)

    def test_missing_golden_exits_2_with_no_metric(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            (dest / "fixtures" / "golden.txt").unlink()
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stdout, "")
            self.assertNotIn("data_id", proc.stdout)
            self.assertNotIn("value:", proc.stderr)

    def test_record_keeps_stdout_and_diffs_the_next_change(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main([
                    "init", "churn-model", "--owner", "adam", "--project", "churn",
                    "--cost-center", "CC-1042", "--environment", "dev",
                    "--template", "compare", "--output", d,
                ])
            self.assertEqual(code, 0)
            self.assertIn("does not call a model", out.getvalue())
            out.seek(0)
            out.truncate()
            err.seek(0)
            err.truncate()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["run", str(dest), "--record"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual((dest / "records" / "stdout.txt").read_text(), RECORD)
            self.assertEqual(out.getvalue(), RECORD)
            self.assertIn("record: wrote", err.getvalue())
            out.seek(0)
            out.truncate()
            err.seek(0)
            err.truncate()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["run", str(dest), "--record"])
            self.assertEqual(code, 0)
            self.assertIn("record: unchanged", err.getvalue())
            self.assertEqual((dest / "records" / "stdout.txt").read_text(), RECORD)
            answers = dest / "fixtures" / "answers.txt"
            answers.write_text(answers.read_text().replace("beta", "gamma", 1))
            out.seek(0)
            out.truncate()
            err.seek(0)
            err.truncate()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["run", str(dest), "--record"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("record: changed", err.getvalue())
            self.assertEqual((dest / "records" / "stdout.txt").read_text(), CHANGED)

if __name__ == "__main__":
    unittest.main()
