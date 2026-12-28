"""The train template fits shipped rows. It does not call a remote model."""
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
    "template": "train",
    "description": "",
}
RECORD = (
    "dataset_id: sample-v1\n"
    "device_class: cpu\n"
    "metric: residual\n"
    "value: 0\n"
)
FIT = "intercept: 0\nslope: 2\n"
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

class TestTrainTemplate(unittest.TestCase):
    def test_scaffold_prints_the_dataset_and_cpu(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            import yaml
            meta = yaml.safe_load((dest / "config" / "project.yaml").read_text())
            self.assertEqual(set(meta), KEYS)
            self.assertNotIn("device_class", meta)
            self.assertNotIn("dataset_id", meta)
            text = (dest / "src" / "churn_model" / "main.py").read_text()
            self.assertNotIn("import mlflow", text)
            self.assertNotIn("tracking", text)
            hook = (dest / "src" / "churn_model" / "tracking.py").read_text()
            self.assertIn("import mlflow", hook)
            self.assertIn('log_metric("intercept"', hook)
            self.assertIn('log_metric("slope"', hook)
            self.assertIn('log_metric("residual"', hook)
            for word in ("cuda", "torch", "nvidia", "subprocess"):
                self.assertNotIn(word, text)
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stderr, "")
            self.assertEqual(proc.stdout, RECORD)
            self.assertEqual((dest / "artifacts" / "fit.txt").read_text(), FIT)

    def test_a_declared_device_is_printed_without_a_probe(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            path = dest / "config" / "project.yaml"
            path.write_text(path.read_text().replace(
                "environment: dev\n", "environment: dev\ndevice_class: cuda\n", 1
            ))
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(
                proc.stdout,
                "dataset_id: sample-v1\ndevice_class: cuda\nmetric: residual\nvalue: 0\n",
            )

    def test_missing_dataset_exits_2_with_no_stdout(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            (dest / "fixtures" / "sample-v1.yaml").unlink()
            proc = _run_main(dest)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stdout, "")
            self.assertNotIn("dataset_id", proc.stdout)
            self.assertNotIn("device_class", proc.stdout)
            self.assertFalse((dest / "artifacts" / "fit.txt").exists())

    def test_record_stores_the_two_lines(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main([
                    "init", "churn-model", "--owner", "adam", "--project", "churn",
                    "--cost-center", "CC-1042", "--environment", "dev",
                    "--template", "train", "--output", d,
                ])
            self.assertEqual(code, 0)
            self.assertIn("writes artifacts/fit.txt", out.getvalue())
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

if __name__ == "__main__":
    unittest.main()
