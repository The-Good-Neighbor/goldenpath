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

    def test_missing_project_fails(self):
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", d])
            self.assertEqual(code, 2)
            self.assertIn("project.yaml not found", err.getvalue())

if __name__ == "__main__":
    unittest.main()
