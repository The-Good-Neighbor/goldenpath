import contextlib, io, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.generate import generate

GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}

def _project(parent, meta=None):
    meta = dict(meta or GOOD)
    dest = Path(parent) / meta["name"]
    generate(meta, dest)
    return dest

class TestDoctor(unittest.TestCase):
    def test_fresh_project_is_clean(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            before = {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["doctor", str(dest)])
            self.assertEqual(code, 0)
            self.assertIn("OK: churn-model", out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["doctor", str(dest), "--fix"]), 0)
            after = {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()}
            self.assertEqual(before, after)

    def test_tampered_label_is_caught_and_fixed(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            dockerfile = dest / "Dockerfile"
            dockerfile.write_text(dockerfile.read_text().replace(
                'goldenpath.owner="adam"', 'goldenpath.owner="eve"'))
            ci = dest / ".github" / "workflows" / "ci.yml"
            ci.write_text(ci.read_text().replace("GOLDENPATH_COST_CENTER: CC-1042",
                                                 "GOLDENPATH_COST_CENTER: CC-9"))
            readme = dest / "README.md"
            readme.write_text(readme.read_text().replace("- Environment: dev",
                                                         "- Environment: prod"))
            project_yaml = (dest / "config" / "project.yaml").read_bytes()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["doctor", str(dest)])
            self.assertEqual(code, 1)
            text = out.getvalue()
            self.assertIn('Dockerfile / LABEL goldenpath.owner="adam" / LABEL goldenpath.owner="eve"', text)
            self.assertIn(".github/workflows/ci.yml / GOLDENPATH_COST_CENTER: CC-1042 / GOLDENPATH_COST_CENTER: CC-9", text)
            self.assertIn("README.md / Environment: dev / Environment: prod", text)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["doctor", str(dest), "--fix"]), 0)
            self.assertIn('goldenpath.owner="adam"', dockerfile.read_text())
            self.assertIn("GOLDENPATH_COST_CENTER: CC-1042", ci.read_text())
            self.assertIn("- Environment: dev", readme.read_text())
            self.assertEqual((dest / "config" / "project.yaml").read_bytes(), project_yaml)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["doctor", str(dest)]), 0)

    def test_missing_and_invalid_project_yaml(self):
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["doctor", d])
            self.assertEqual(code, 2)
            self.assertIn("project.yaml not found", err.getvalue())
            dest = _project(d)
            yaml_path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(yaml_path.read_text())
            meta["owner"] = " "
            yaml_path.write_text(yaml.safe_dump(meta, sort_keys=False))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["doctor", str(dest)])
            self.assertEqual(code, 2)
            self.assertIn("owner", err.getvalue())

    def test_description_with_colon_stays_clean(self):
        with tempfile.TemporaryDirectory() as d:
            meta = {**GOOD, "description": "Hello: world"}
            dest = _project(d, meta)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["doctor", str(dest)]), 0)
            self.assertIn("OK: churn-model", out.getvalue())

if __name__ == "__main__":
    unittest.main()
