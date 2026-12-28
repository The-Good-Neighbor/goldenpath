import contextlib, io, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.deploy import run_deploy
from goldenpath.generate import generate
from goldenpath.run import run_project

GOOD = {"name": "churn-model", "owner": "adam", "project": "churn",
        "cost_center": "CC-1042", "environment": "dev", "template": "agent"}


def _project(parent, meta=None):
    meta = dict(meta or GOOD)
    dest = Path(parent) / meta["name"]
    generate(meta, dest)
    return dest


def _plan(dest):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = run_deploy(dest, apply=False, runner=lambda argv: 0)
    lines = [
        line for line in out.getvalue().splitlines()
        if not line.startswith("command: docker build")
    ]
    return code, "\n".join(lines) + "\n"


class TestResources(unittest.TestCase):
    def test_init_writes_none_and_manual(self):
        with tempfile.TemporaryDirectory() as d:
            code = main(["init", "churn-model", "--owner", "adam",
                         "--cost-center", "CC-1042", "--output", d])
            self.assertEqual(code, 0)
            meta = yaml.safe_load((Path(d) / "churn-model" / "config" / "project.yaml").read_text())
            self.assertEqual(meta["resources"], {"store": "none", "trigger": "manual"})
            self.assertEqual(main(["validate", str(Path(d) / "churn-model")]), 0)

    def test_omitted_block_stays_valid(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            self.assertNotIn("resources", yaml.safe_load((dest / "config" / "project.yaml").read_text()))
            self.assertEqual(main(["validate", str(dest)]), 0)

    def test_other_values_are_rejected(self):
        cases = (
            "none",
            {"store": "bucket"},
            {"trigger": "always_on"},
            {"store": "none", "trigger": "manual", "port": 8080},
        )
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            original = yaml.safe_load(path.read_text())
            for resources in cases:
                written = dict(original)
                written["resources"] = resources
                path.write_text(yaml.safe_dump(written, sort_keys=False))
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(main(["validate", str(dest)]), 1, resources)
                self.assertIn("resources", err.getvalue())

    def test_deploy_and_run_match_a_project_without_the_block(self):
        def fake_run(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, stdout="hello world\n", stderr="")

        with tempfile.TemporaryDirectory() as d:
            plain = _project(Path(d) / "plain")
            declared = _project(Path(d) / "declared")
            path = declared / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "none", "trigger": "manual"}
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            plain_code, plain_text = _plan(plain)
            declared_code, declared_text = _plan(declared)
            self.assertEqual(plain_code, 0)
            self.assertEqual(declared_code, 0)
            self.assertEqual(plain_text, declared_text)
            self.assertNotIn("volume", declared_text)
            self.assertIn("dry-run: no resources will be created", declared_text)
            with patch("goldenpath.run.subprocess.run", fake_run):
                plain_run, declared_run = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(plain_run):
                    self.assertEqual(run_project(plain, capture=True), 0)
                with contextlib.redirect_stdout(declared_run):
                    self.assertEqual(run_project(declared, capture=True), 0)
            self.assertEqual(plain_run.getvalue(), declared_run.getvalue())
            self.assertEqual(declared_run.getvalue(), "hello world\n")

    def test_directory_dry_run_names_the_volume_and_creates_nothing(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "directory", "trigger": "manual"}
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            self.assertEqual(main(["validate", str(dest)]), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=False, runner=lambda argv: calls.append(argv) or 0)
            text = out.getvalue()
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            self.assertIn("resource: volume goldenpath-churn-dev-data", text)
            self.assertIn("resource: file /data", text)
            self.assertIn("resource: container goldenpath-churn-dev (service)", text)
            self.assertEqual(text.count("docker run"), 1)
            self.assertNotIn("postgres", text)
            self.assertIn("dry-run: no resources will be created", text)

    def test_directory_apply_creates_one_volume_and_one_container(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "directory", "trigger": "manual"}
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=True, runner=lambda argv: calls.append(list(argv)) or 0)
            self.assertEqual(code, 0)
            self.assertEqual(calls[0], ["docker", "volume", "create", "goldenpath-churn-dev-data"])
            self.assertEqual(calls[1][:2], ["docker", "build"])
            self.assertEqual(calls[2][:2], ["docker", "run"])
            self.assertIn("--volume", calls[2])
            self.assertIn("goldenpath-churn-dev-data:/data", calls[2])
            self.assertEqual(sum(1 for argv in calls if argv[:2] == ["docker", "run"]), 1)
            self.assertNotIn("postgres", out.getvalue())
            self.assertFalse((dest / "data" / "store.sqlite").exists())

    def test_sqlite_dry_run_names_the_database_and_creates_nothing(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "sqlite", "trigger": "manual"}
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            self.assertEqual(main(["validate", str(dest)]), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=False, runner=lambda argv: calls.append(argv) or 0)
            text = out.getvalue()
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            self.assertIn("resource: volume goldenpath-churn-dev-data", text)
            self.assertIn("resource: file /data/store.sqlite", text)
            self.assertEqual(text.count("docker run"), 1)
            self.assertIn("dry-run: no resources will be created", text)
            self.assertFalse((dest / "data" / "store.sqlite").exists())

    def test_sqlite_apply_creates_one_empty_database_and_one_container(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "sqlite", "trigger": "manual"}
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=True, runner=lambda argv: calls.append(list(argv)) or 0)
            database = dest / "data" / "store.sqlite"
            self.assertEqual(code, 0)
            self.assertEqual(calls[0], ["docker", "volume", "create", "goldenpath-churn-dev-data"])
            self.assertEqual(calls[1][:2], ["docker", "build"])
            self.assertEqual(calls[2][:2], ["docker", "run"])
            self.assertTrue(any(arg.endswith("data/store.sqlite:/data/store.sqlite") for arg in calls[2]))
            self.assertEqual(sum(1 for argv in calls if argv[:2] == ["docker", "run"]), 1)
            self.assertTrue(database.is_file())
            self.assertTrue(database.read_bytes().startswith(b"SQLite format 3"))
            self.assertNotIn("postgres", out.getvalue())

    def test_postgres_dry_run_names_two_containers_and_writes_nothing(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "postgres", "trigger": "manual"}
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            self.assertEqual(main(["validate", str(dest)]), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=False, runner=lambda argv: calls.append(argv) or 0)
            text = out.getvalue()
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            self.assertIn("compose file: deploy/store.yaml", text)
            self.assertIn("resource: container goldenpath-churn-dev (app)", text)
            self.assertIn("resource: container goldenpath-churn-dev-postgres (postgres)", text)
            self.assertIn("command: docker compose -f deploy/store.yaml up -d", text)
            self.assertEqual(text.count("resource: container"), 2)
            self.assertIn("dry-run: no resources will be created", text)
            self.assertFalse((dest / "deploy" / "store.yaml").exists())
            self.assertNotIn("psql", text)

    def test_postgres_apply_writes_two_services_and_starts_that_file(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(path.read_text())
            meta["resources"] = {"store": "postgres", "trigger": "manual"}
            meta["deploy_file"] = "compose.yaml"
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(main(["validate", str(dest)]), 1)
            self.assertIn("not both", err.getvalue())
            meta.pop("deploy_file")
            path.write_text(yaml.safe_dump(meta, sort_keys=False))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_deploy(dest, apply=True, runner=lambda argv: calls.append(list(argv)) or 0)
            document = yaml.safe_load((dest / "deploy" / "store.yaml").read_text())
            self.assertEqual(code, 0)
            self.assertEqual(calls, [["docker", "compose", "-f", "deploy/store.yaml", "up", "-d"]])
            self.assertEqual(set(document["services"]), {"app", "postgres"})
            self.assertEqual(document["services"]["postgres"]["image"], "postgres:16")
            self.assertNotIn("ports", document["services"]["postgres"])
            self.assertNotIn("psql", (dest / "deploy" / "store.yaml").read_text())
            self.assertIn("applied: local-docker", out.getvalue())
