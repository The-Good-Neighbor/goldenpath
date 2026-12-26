"""Read-only status. The sidecar is not a run."""
import contextlib, hashlib, io, os, sys, tempfile, unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.generate import generate

ROOT = Path(__file__).resolve().parents[1]

GOOD = {
    "name": "churn-model",
    "owner": "adam",
    "project": "churn",
    "cost_center": "CC-1042",
    "environment": "dev",
    "template": "ml-pipeline",
}
STDOUT = "line one\n"


def _digest(text=STDOUT):
    return hashlib.sha256(text.encode()).hexdigest()


def _sidecar(digest, **overrides):
    data = {
        "verdict": "wrote",
        "exit_code": "0",
        "time": "2026-12-24T00:00:00Z",
        "stdout_sha256": digest,
        "owner": GOOD["owner"],
        "project": GOOD["project"],
        "cost_center": GOOD["cost_center"],
        "environment": GOOD["environment"],
        "baseline_kept": "no",
        "last_exit_code": "0",
    }
    data.update(overrides)
    return "".join(f"{key}: {value}\n" for key, value in data.items())


class TestStatus(unittest.TestCase):
    def _project(self, root):
        dest = Path(root) / GOOD["name"]
        generate(GOOD, dest)
        return dest

    def _write_pair(self, project, text=STDOUT, **overrides):
        records = project / "records"
        records.mkdir()
        (records / "stdout.txt").write_text(text)
        (records / "status.txt").write_text(_sidecar(_digest(text), **overrides))

    def test_a_matching_sidecar_prints_the_name_and_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            self._write_pair(project)
            marker = project / "src" / "churn_model" / "ran.txt"
            script = project / "src" / "churn_model" / "main.py"
            script.write_text(
                "from pathlib import Path\n"
                "Path(__file__).with_name('ran.txt').write_text('ran')\n"
            )
            before = {
                path: path.read_bytes()
                for path in (project / "records").iterdir()
            }
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["status", str(project)])
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("churn-model", text)
            self.assertIn("records/status.txt", text)
            self.assertIn(f"stdout_sha256: {_digest()}", text)
            self.assertIn("hash: matches", text)
            self.assertFalse(marker.exists())
            for path, body in before.items():
                self.assertEqual(path.read_bytes(), body)

    def test_a_stale_sidecar_shows_the_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            self._write_pair(project)
            (project / "records" / "stdout.txt").write_text("line two\n")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["status", str(project)])
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 1, text)
            self.assertIn("hash: mismatch", text)
            self.assertIn(_digest(), text)
            self.assertIn(_digest("line two\n"), text)

    def test_a_missing_sidecar_is_said_and_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["status", str(project)])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("churn-model", out.getvalue())
            self.assertIn("records/status.txt: missing", out.getvalue())
            self.assertFalse((project / "records").exists())

    def test_status_does_not_walk_from_home(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            project = self._project(home)
            self._write_pair(project)
            empty = Path(d) / "empty"
            empty.mkdir()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["status", str(empty)])
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("not found", err.getvalue())
            self.assertTrue((project / "records" / "status.txt").is_file())

    def test_check_fails_on_a_hash_or_identity_mismatch_only(self):
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            self.assertEqual(main(["check", str(project)]), 0)
            self._write_pair(project)
            self.assertEqual(main(["check", str(project)]), 0)
            stdout = project / "records" / "stdout.txt"
            sidecar = project / "records" / "status.txt"
            stdout.write_text("line two\n")
            script = project / "src" / "churn_model" / "main.py"
            before_script = script.read_bytes()
            before_side = sidecar.read_bytes()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", str(project)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("stdout_sha256", err.getvalue())
            self.assertIn(_digest("line two\n"), err.getvalue())
            self.assertEqual(script.read_bytes(), before_script)
            self.assertEqual(sidecar.read_bytes(), before_side)
            stdout.write_text(STDOUT)
            text = sidecar.read_text().replace("owner: adam", "owner: eve")
            sidecar.write_text(text)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["check", str(project)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("owner / adam / eve", err.getvalue())
            sidecar.unlink()
            self.assertEqual(main(["check", str(project)]), 0)
            sidecar.write_text(_sidecar(_digest(), owner="eve"))
            stdout.unlink()
            self.assertEqual(main(["check", str(project)]), 0)
            sidecar.unlink()
            stdout.parent.rmdir()
            self.assertEqual(main(["check", str(project)]), 0)

    def test_check_rejects_each_identity_field_and_does_not_rewrite(self):
        fields = (
            ("project", "churn", "other"),
            ("cost_center", "CC-1042", "CC-9"),
            ("environment", "dev", "prod"),
        )
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            self._write_pair(project)
            sidecar = project / "records" / "status.txt"
            script = project / "src" / "churn_model" / "main.py"
            before_script = script.read_bytes()
            for key, expected, got in fields:
                with self.subTest(key=key):
                    sidecar.write_text(_sidecar(_digest(), **{key: got}))
                    before_side = sidecar.read_bytes()
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        code = main(["check", str(project)])
                    self.assertEqual(code, 1, err.getvalue())
                    self.assertIn(f"{key} / {expected} / {got}", err.getvalue())
                    self.assertEqual(sidecar.read_bytes(), before_side)
                    self.assertEqual(script.read_bytes(), before_script)

    def test_ways_to_use_it_names_the_main_path_and_keeps_the_previews(self):
        readme = (ROOT / "README.md").read_text()
        start = readme.index("## Ways to use it")
        end = readme.index("## Quickstart")
        ways = readme[start:end]
        self.assertIn("scaffold, check, run, and status", ways)
        self.assertIn("Machine fit, deploy,\nthe loopback page, and compose are previews", ways)
        self.assertIn("A fit plan\nis advisory and the run stays on this machine.", ways)
        for command in ("init", "check", "run", "status", "targets", "deploy", "ui", "compose"):
            self.assertIn(command, ways)

    def test_a_recorded_run_matches(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            env = {
                "HOME": str(home),
                "GOLDENPATH_POLICY": "",
                "GOLDENPATH_TARGETS": "",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                self.assertEqual(
                    main(["init", "printed", "--owner", "adam",
                          "--template", "ml-pipeline", "--output", d]),
                    0,
                )
            project = Path(d) / "printed"
            path = project / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["stdout_record"] = True
            meta["entry"] = 'python -c "print(\'line one\')"'
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            with mock.patch.dict(os.environ, env, clear=False):
                self.assertEqual(main(["run", str(project)]), 0)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = main(["status", str(project)])
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("printed", text)
            self.assertIn("hash: matches", text)
            self.assertIn("verdict: wrote", text)
