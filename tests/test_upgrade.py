"""Thin root and read-only upgrade check. Nothing is applied."""
import contextlib, io, shutil, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.infra import upgrade_check, write_composition

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "goldenpath.yaml"


def _copy_example(directory):
    dest = Path(directory) / "goldenpath.yaml"
    dest.write_text(EXAMPLE.read_text())
    return dest


class TestUpgrade(unittest.TestCase):
    def test_write_root_contains_pins_and_tags(self):
        with tempfile.TemporaryDirectory() as d:
            original = EXAMPLE.read_text()
            _copy_example(d)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["compose", "--write", d])
            self.assertEqual(code, 0, out.getvalue())
            text = (Path(d) / "infra" / "main.tf").read_text()
            self.assertIn('source  = "goldenpath://modules/ci-pipeline"', text)
            self.assertIn('source  = "goldenpath://modules/container-service"', text)
            self.assertIn('version = "0.1.0"', text)
            self.assertEqual(text.count('version = "0.1.0"'), 2)
            for key in (
                "goldenpath:name", "goldenpath:project", "goldenpath:owner",
                "goldenpath:cost-center", "goldenpath:environment",
                "goldenpath:template", "goldenpath:managed-by",
            ):
                self.assertIn(key, text)
            self.assertIn('"adam"', text)
            self.assertIn('"personal"', text)
            self.assertIn('port = "8080"', text)
            self.assertIn('account = "example"', text)
            self.assertNotIn('resource "', text)
            self.assertNotIn('provider "', text)
            self.assertNotIn("AKIA", text)
            workflow = (Path(d) / ".github" / "workflows" / "ci.yml").read_text()
            self.assertIn("GOLDENPATH_OWNER: adam", workflow)
            self.assertIn("GOLDENPATH_COST_CENTER: personal", workflow)
            self.assertIn("goldenpath compose", workflow)
            self.assertIn("applied: no", out.getvalue())
            self.assertIn("Nothing was applied.", out.getvalue())
            self.assertEqual((Path(d) / "goldenpath.yaml").read_text(), original)
            self.assertFalse(any(Path(d).rglob("*.tf.json")))

    def test_write_without_ci_skips_the_workflow(self):
        with tempfile.TemporaryDirectory() as d:
            data = yaml.safe_load(EXAMPLE.read_text())
            data["modules"] = [data["modules"][1]]
            path = Path(d) / "goldenpath.yaml"
            path.write_text(yaml.safe_dump(data, sort_keys=False))
            code = write_composition(path)
            self.assertEqual(code, 0)
            self.assertTrue((Path(d) / "infra" / "main.tf").is_file())
            self.assertFalse((Path(d) / ".github" / "workflows" / "ci.yml").exists())

    def test_invalid_composition_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            data = yaml.safe_load(EXAMPLE.read_text())
            data["modules"][0]["version"] = "latest"
            path = Path(d) / "goldenpath.yaml"
            path.write_text(yaml.safe_dump(data, sort_keys=False))
            before = path.read_text()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["compose", "--write", d])
            self.assertEqual(code, 1)
            self.assertIn("not pinned", err.getvalue())
            self.assertFalse((Path(d) / "infra").exists())
            self.assertEqual(path.read_text(), before)

    def test_upgrade_check_is_read_only_when_pins_match(self):
        with tempfile.TemporaryDirectory() as d:
            path = _copy_example(d)
            before = sorted(p.relative_to(d).as_posix() for p in Path(d).rglob("*"))
            text_before = path.read_text()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["upgrade", "--check", d])
            after = sorted(p.relative_to(d).as_posix() for p in Path(d).rglob("*"))
            self.assertEqual(code, 0, out.getvalue())
            self.assertEqual(before, after)
            self.assertEqual(path.read_text(), text_before)
            self.assertIn("no bumps", out.getvalue())
            self.assertIn("no pins were changed", out.getvalue())
            self.assertIn("no resources will be created", out.getvalue())
            self.assertNotIn(".tf", out.getvalue())

    def test_upgrade_check_reports_a_bump_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            modules = Path(d) / "modules"
            source = ROOT / "modules" / "ci-pipeline"
            dest = modules / "ci-pipeline"
            shutil.copytree(source, dest)
            manifest = dest / "module.yaml"
            body = yaml.safe_load(manifest.read_text())
            body["version"] = "0.2.0"
            manifest.write_text(yaml.safe_dump(body, sort_keys=False))
            project = Path(d) / "project"
            project.mkdir()
            data = yaml.safe_load(EXAMPLE.read_text())
            del data["recipe"]
            del data["recipe_version"]
            data["modules"] = [{"name": "ci-pipeline", "version": "0.1.0"}]
            path = project / "goldenpath.yaml"
            path.write_text(yaml.safe_dump(data, sort_keys=False))
            before = path.read_text()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = upgrade_check(path, modules_root=modules)
            self.assertEqual(code, 1, out.getvalue())
            shown = out.getvalue()
            self.assertIn("ci-pipeline 0.1.0 -> 0.2.0", shown)
            self.assertIn("-version: 0.1.0", shown)
            self.assertIn("+version: 0.2.0", shown)
            self.assertIn("no pins were changed", shown)
            self.assertIn("no resources will be created", shown)
            self.assertEqual(path.read_text(), before)
            self.assertFalse((project / "infra").exists())

    def test_upgrade_without_check_does_not_apply(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(["upgrade", str(EXAMPLE)])
        self.assertEqual(code, 2)
        self.assertIn("does not apply", err.getvalue())

    def test_help_lists_write_and_upgrade(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stdout(buf):
                main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("upgrade", buf.getvalue())
        sub = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stdout(sub):
                main(["compose", "--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("--write", sub.getvalue())


if __name__ == "__main__":
    unittest.main()
