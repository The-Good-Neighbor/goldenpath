import contextlib, io, os, shutil, subprocess, sys, tempfile, time, unittest, uuid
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
            self.assertIn("(job)", out.getvalue())
            self.assertIn("--rm", out.getvalue())
            self.assertNotIn("--detach", out.getvalue())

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

    def _set_deploy_file(self, dest, value):
        yaml_path = dest / "config" / "project.yaml"
        meta = yaml.safe_load(yaml_path.read_text())
        meta["deploy_file"] = value
        yaml_path.write_text(yaml.safe_dump(meta, sort_keys=False))
        return yaml_path

    def test_deploy_file_dry_run_names_the_compose_file_and_does_not_run(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            (dest / "compose.yaml").write_text("services: {}\n")
            self._set_deploy_file(dest, "compose.yaml")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=lambda argv: calls.append(argv) or 0)
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 0, text)
            self.assertEqual(calls, [])
            self.assertIn("compose file: compose.yaml", text)
            self.assertIn("docker compose -f compose.yaml up -d", text)
            self.assertIn("dry-run: no resources will be created", text)
            self.assertNotIn("docker build", text)

    def test_deploy_file_apply_starts_compose_and_rejects_a_missing_file(self):
        calls = []
        runner = lambda argv: calls.append(list(argv)) or 0
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            (dest / "compose.yaml").write_text("services: {}\n")
            self._set_deploy_file(dest, "compose.yaml")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=True, runner=runner)
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 0, text)
            self.assertEqual(calls, [["docker", "compose", "-f", "compose.yaml", "up", "-d"]])
            self.assertIn("applied: local-docker", text)
            self.assertNotIn("dry-run", text)
            calls.clear()
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=True, runner=lambda argv: 3)
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 3, text)
            self.assertIn("command failed (3)", text)
            self._set_deploy_file(dest, "missing.yaml")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=runner)
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("missing.yaml not found", err.getvalue())
            for bad in ("/tmp/compose.yaml", "../compose.yaml"):
                self._set_deploy_file(dest, bad)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = run_deploy(dest, apply=False, runner=runner)
                self.assertEqual(code, 2, err.getvalue())
                self.assertIn("relative path", err.getvalue())
            self.assertEqual(calls, [])

    def test_deploy_file_edges_stay_inside_the_project(self):
        calls = []
        runner = lambda argv: calls.append(argv) or 0
        with tempfile.TemporaryDirectory() as d:
            dest = _project(d)
            (dest / "Dockerfile").unlink()
            nested = dest / "deploy"
            nested.mkdir()
            (nested / "compose.yaml").write_text("services: {}\n")
            (dest / "alias.yaml").symlink_to(nested / "compose.yaml")
            outside = Path(d) / "outside.yaml"
            outside.write_text("services: {}\n")
            (dest / "escape.yaml").symlink_to(outside)
            (dest / "stack").mkdir()

            self._set_deploy_file(dest, "deploy/compose.yaml")
            previous = os.getcwd()
            try:
                os.chdir("/")
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = run_deploy(dest, apply=False, runner=runner)
            finally:
                os.chdir(previous)
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("compose file: deploy/compose.yaml", text)
            self.assertIn("docker compose -f deploy/compose.yaml up -d", text)
            self.assertNotIn("docker build", text)

            odd = dest / "foo..bar.yaml"
            odd.write_text("services: {}\n")
            self._set_deploy_file(dest, "foo..bar.yaml")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=runner)
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("compose file: foo..bar.yaml", out.getvalue())

            self._set_deploy_file(dest, "./deploy/compose.yaml")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=runner)
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("compose file: ./deploy/compose.yaml", out.getvalue())
            self.assertIn("docker compose -f ./deploy/compose.yaml up -d", out.getvalue())

            self._set_deploy_file(dest, "alias.yaml")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=runner)
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("compose file: alias.yaml", out.getvalue())

            self._set_deploy_file(dest, "escape.yaml")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=runner)
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("relative path", err.getvalue())

            self._set_deploy_file(dest, "stack")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = run_deploy(dest, apply=False, runner=runner)
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("stack not found", err.getvalue())

            for bad in ("", "  ", 1, "/tmp/compose.yaml"):
                self._set_deploy_file(dest, bad)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = run_deploy(dest, apply=True, runner=runner)
                self.assertEqual(code, 2, err.getvalue())
                self.assertIn("relative path", err.getvalue())
                self.assertIn("invalid metadata", err.getvalue())
                self.assertNotIn("does not apply yet", err.getvalue())

            self._set_deploy_file(dest, "deploy/compose.yaml")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_deploy(
                    dest, target="aws", apply=True, runner=runner,
                    cloud=lambda *args, **kwargs: calls.append("cloud") or 0,
                )
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("applied: local-docker", text)
            self.assertNotIn("App Runner", text)
            self.assertEqual(
                calls, [["docker", "compose", "-f", "deploy/compose.yaml", "up", "-d"]]
            )
            calls.clear()

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["deploy", str(dest), "--target", "gcp"])
            self.assertEqual(code, 2)
            self.assertIn("not available", err.getvalue())
            self.assertNotIn("compose file", out.getvalue())

            self._set_deploy_file(dest, "../compose.yaml")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["validate", str(dest)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("relative path", err.getvalue())
            self.assertEqual(calls, [])

    def _require_docker(self):
        if shutil.which("docker") is None:
            self.skipTest("docker is not installed")
        try:
            version = subprocess.run(
                ["docker", "compose", "version"],
                capture_output=True, text=True, timeout=20,
            )
            info = subprocess.run(
                ["docker", "info"],
                capture_output=True, text=True, timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.skipTest(f"docker is not usable: {exc}")
        if version.returncode != 0 or info.returncode != 0:
            self.skipTest("docker compose is not available")

    def test_deploy_file_apply_lets_one_container_reach_the_other(self):
        self._require_docker()
        project = "gpnet" + uuid.uuid4().hex[:8]
        previous = os.environ.get("COMPOSE_PROJECT_NAME")
        os.environ["COMPOSE_PROJECT_NAME"] = project
        try:
            with tempfile.TemporaryDirectory() as d:
                dest = _project(d, {**GOOD, "name": "netcheck", "project": "netcheck"})
                (dest / "compose.yaml").write_text(
                    "services:\n"
                    "  web:\n"
                    "    image: busybox:1.36\n"
                    "    command: [\"sh\", \"-c\", \"mkdir -p /www && printf hello-from-web > /www/index.html && httpd -f -p 8080 -h /www\"]\n"
                    "  client:\n"
                    "    image: busybox:1.36\n"
                    "    command: [\"sleep\", \"180\"]\n"
                )
                self._set_deploy_file(dest, "compose.yaml")
                try:
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = run_deploy(dest, apply=True)
                    text = out.getvalue() + err.getvalue()
                    self.assertEqual(code, 0, text)
                    self.assertIn("applied: local-docker", text)
                    self.assertNotIn("docker build", text)
                    body = ""
                    reached = False
                    detail = ""
                    for _ in range(15):
                        probe = subprocess.run(
                            ["docker", "compose", "-f", "compose.yaml", "exec", "-T", "client",
                             "wget", "-qO-", "http://web:8080/index.html"],
                            cwd=dest, capture_output=True, text=True, timeout=20,
                        )
                        detail = probe.stderr
                        if probe.returncode == 0:
                            body = probe.stdout
                            reached = True
                            break
                        time.sleep(1)
                    self.assertTrue(reached, detail)
                    self.assertIn("hello-from-web", body)
                finally:
                    subprocess.run(
                        ["docker", "compose", "-f", "compose.yaml", "-p", project, "down", "--remove-orphans"],
                        cwd=dest, capture_output=True, text=True, timeout=60,
                    )
        finally:
            if previous is None:
                os.environ.pop("COMPOSE_PROJECT_NAME", None)
            else:
                os.environ["COMPOSE_PROJECT_NAME"] = previous

if __name__ == "__main__":
    unittest.main()
