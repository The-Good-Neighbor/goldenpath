"""goldenpath check, the command the GitHub Action and pre-commit hook run."""
import contextlib, io, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.generate import generate

ROOT = Path(__file__).resolve().parents[1]
GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}

class TestCheck(unittest.TestCase):
    def test_action_and_hook_yaml(self):
        action = yaml.safe_load((ROOT / "action.yml").read_text())
        self.assertEqual(action["runs"]["using"], "composite")
        self.assertEqual(action["inputs"]["path"]["default"], ".")
        steps = action["runs"]["steps"]
        self.assertTrue(all("shell" in step or "uses" in step for step in steps))
        run_steps = [step["run"] for step in steps if "run" in step]
        self.assertTrue(any("pip install" in step for step in run_steps))
        self.assertTrue(any('goldenpath check "${{ inputs.path }}"' in step for step in run_steps))
        hook = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text())
        self.assertEqual(hook[0]["id"], "goldenpath")
        self.assertEqual(hook[0]["entry"], "goldenpath check")
        self.assertFalse(hook[0]["pass_filenames"])

    def test_clean_passes_and_broken_label_fails(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / GOOD["name"]
            generate(GOOD, dest)
            ci = (dest / ".github" / "workflows" / "ci.yml").read_text()
            self.assertIn("uses: The-Good-Neighbor/goldenpath@main", ci)
            self.assertIn("path: .", ci)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["check", str(dest)]), 0)
            self.assertIn("OK: churn-model", out.getvalue())
            dockerfile = dest / "Dockerfile"
            dockerfile.write_text(dockerfile.read_text().replace(
                'goldenpath.owner="adam"', 'goldenpath.owner="eve"'))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["check", str(dest)])
            self.assertEqual(code, 1)
            self.assertIn(
                'Dockerfile / LABEL goldenpath.owner="adam" / LABEL goldenpath.owner="eve"',
                out.getvalue(),
            )

    def test_an_old_accuracy_entrypoint_is_reported_and_not_rewritten(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / GOOD["name"]
            generate(GOOD, dest)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["stdout_record"] = True
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            script = dest / "src" / "churn_model" / "main.py"
            script.write_text(
                "def main():\n"
                "    import mlflow\n"
                "    mlflow.log_metric(\"accuracy\", 1.0)\n"
                "    return 0\n"
            )
            before = script.read_bytes()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", str(dest)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("still logs accuracy=1.0", err.getvalue())
            self.assertIn("does not rewrite main.py", err.getvalue())
            self.assertEqual(script.read_bytes(), before)
            self.assertEqual(main(["doctor", str(dest)]), 0)
            self.assertEqual(main(["doctor", str(dest), "--fix"]), 0)
            self.assertEqual(script.read_bytes(), before)

    def test_a_swallowed_command_is_reported_and_not_rewritten(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / GOOD["name"]
            generate(GOOD, dest)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["entry"] = "python -c \"print('kept')\""
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            script = dest / "src" / "churn_model" / "main.py"
            script.write_text(
                "import subprocess\n"
                "def main():\n"
                "    subprocess.run(['python', '-c', 'print(1)'], capture_output=True, text=True)\n"
                "    return 0\n"
            )
            before = script.read_bytes()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", str(dest)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("does not write it back", err.getvalue())
            self.assertEqual(script.read_bytes(), before)
            self.assertEqual(main(["doctor", str(dest), "--fix"]), 0)
            self.assertEqual(script.read_bytes(), before)

    def test_old_rewrite_fails_only_when_the_command_names_a_path(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / GOOD["name"]
            generate(GOOD, dest)
            script = dest / "src" / "churn_model" / "main.py"
            script.write_text(
                "from pathlib import Path\n"
                "name = Path(argv[0]).name\n"
                "if name == 'python' or name.startswith('python3'):\n"
                "    pass\n"
            )
            before = script.read_bytes()
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["entry"] = 'python3 -c "print(1)"'
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            self.assertEqual(main(["check", str(dest)]), 0)
            self.assertEqual(script.read_bytes(), before)
            meta["entry"] = str(Path(d) / "bin" / "python3")
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", str(dest)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("rewrites a python3 filename", err.getvalue())
            self.assertIn("does not rewrite main.py", err.getvalue())
            self.assertEqual(script.read_bytes(), before)
            self.assertEqual(main(["doctor", str(dest)]), 0)
            self.assertEqual(main(["doctor", str(dest), "--fix"]), 0)
            self.assertEqual(script.read_bytes(), before)
            fresh = Path(d) / "fresh"
            generate(GOOD, fresh)
            yaml_path = fresh / "config" / "project.yaml"
            fresh_meta = yaml.safe_load(yaml_path.read_text())
            fresh_meta["entry"] = str(Path(d) / "bin" / "python3")
            yaml_path.write_text(yaml.safe_dump(fresh_meta, sort_keys=False))
            self.assertEqual(main(["check", str(fresh)]), 0)

    def test_accuracy_without_a_command_or_record_does_not_fail_check(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / GOOD["name"]
            generate(GOOD, dest)
            script = dest / "src" / "churn_model" / "main.py"
            script.write_text(
                "def main():\n"
                "    import mlflow\n"
                "    mlflow.log_metric(\"accuracy\", 1.0)\n"
                "    return 0\n"
            )
            before = script.read_bytes()
            self.assertEqual(main(["check", str(dest)]), 0)
            self.assertEqual(script.read_bytes(), before)

    def test_missing_project_fails(self):
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", d])
            self.assertEqual(code, 2)
            self.assertIn("project.yaml not found", err.getvalue())

if __name__ == "__main__":
    unittest.main()
