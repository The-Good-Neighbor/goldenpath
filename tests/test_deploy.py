import contextlib, io, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.deploy import commands, run_deploy
from goldenpath.generate import generate
from goldenpath.tags import tag_map

GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}

def _project(parent, meta=None):
    meta = dict(meta or GOOD)
    dest = Path(parent) / meta["name"]
    generate(meta, dest)
    return dest

class TestDeploy(unittest.TestCase):
    def test_dry_run_lists_every_tag_and_creates_nothing(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=False, runner=lambda argv: calls.append(argv) or 0)
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            text = out.getvalue()
            self.assertIn("dry-run: no resources will be created", text)
            self.assertIn("resource: image goldenpath-churn:dev", text)
            self.assertIn("resource: container goldenpath-churn-dev (job)", text)
            for key, value in tag_map(GOOD).items():
                self.assertGreaterEqual(text.count(f"tag: {key}={value}"), 2)
            self.assertIn("--rm", text)
            agent = {**GOOD, "template": "agent", "name": "helper", "project": "helper"}
            dest = _project(d, agent)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["deploy", str(dest), "--target", "local-docker"]), 0)
            self.assertIn("(service)", out.getvalue())
            self.assertIn("--detach", out.getvalue())

    def test_apply_puts_every_tag_on_every_create(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            calls = []
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=True, runner=lambda argv: calls.append(list(argv)) or 0)
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0:2], ["docker", "build"])
            self.assertEqual(calls[1][0:2], ["docker", "run"])
            for argv in calls:
                blob = " ".join(argv)
                for key, value in tag_map(GOOD).items():
                    self.assertIn(f"--label {key.replace(':', '.')}={value}", blob)
            self.assertIn("applied: local-docker", out.getvalue())

    def test_invalid_metadata_and_unknown_target_do_not_create(self):
        calls = []
        runner = lambda argv: calls.append(argv) or 0
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            yaml_path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(yaml_path.read_text())
            meta["owner"] = " "
            yaml_path.write_text(yaml.safe_dump(meta))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(run_deploy(dest, apply=True, runner=runner), 2)
            self.assertIn("owner", err.getvalue())
            self.assertEqual(calls, [])
            valid = _project(d, {**GOOD, "name": "valid-model", "project": "valid"})
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["deploy", str(valid), "--target", "gcp", "--apply"])
            self.assertEqual(code, 2)
            self.assertIn("not available", err.getvalue())
            self.assertEqual(calls, [])

    def test_commands_match_the_plan(self):
        image, container, build, run = commands(GOOD, Path("/tmp/churn-model"))
        self.assertEqual(image, "goldenpath-churn:dev")
        self.assertEqual(container, "goldenpath-churn-dev")
        self.assertEqual(build[-1], "/tmp/churn-model")
        self.assertIn("--rm", run)
        self.assertNotIn("--detach", run)

if __name__ == "__main__":
    unittest.main()
