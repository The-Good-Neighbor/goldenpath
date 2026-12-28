"""The eval template scores local files. It does not call a model."""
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
    "template": "eval",
    "description": "",
}
RECORD = (
    "dataset: evals/golden.yaml\n"
    "judge: evals/judge.txt\n"
    "case: greet expected: hello actual: hello result: pass\n"
    "case: farewell expected: goodbye actual: goodbye result: pass\n"
    "passed: 2\n"
    "failed: 0\n"
)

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

class TestEvalTemplate(unittest.TestCase):
    def test_scaffold_scores_without_a_model_or_new_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            meta_text = (dest / "config" / "project.yaml").read_text()
            self.assertNotIn("dataset", meta_text)
            self.assertNotIn("judge", meta_text)
            main_text = (dest / "src" / "churn_model" / "main.py").read_text()
            hook = (dest / "src" / "churn_model" / "tracking.py").read_text()
            self.assertNotIn("import mlflow", main_text)
            self.assertIn("import mlflow", hook)
            self.assertIn("log_metric(\"passed\"", hook)
            self.assertNotIn("accuracy", main_text)
            self.assertTrue((dest / "evals" / "judge.txt").read_text().strip())
            first = _run_main(dest)
            second = _run_main(dest)
            self.assertEqual(first.returncode, 0)
            self.assertEqual(first.stderr, "")
            self.assertEqual(first.stdout, RECORD)
            self.assertEqual(second.stdout, first.stdout)

    def test_a_wrong_answer_fails_and_stays_local(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            answers = dest / "evals" / "answers.yaml"
            answers.write_text(answers.read_text().replace("hello", "hi", 1))
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("case: greet expected: hello actual: hi result: fail", proc.stdout)
            self.assertIn("failed: 1\n", proc.stdout)
            self.assertNotIn("http", proc.stdout)
            self.assertNotIn("http", proc.stderr)

    def test_run_record_is_the_score(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            err = io.StringIO()
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main([
                    "init", "churn-model", "--owner", "adam", "--project", "churn",
                    "--cost-center", "CC-1042", "--environment", "dev",
                    "--template", "eval", "--output", d,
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

if __name__ == "__main__":
    unittest.main()
