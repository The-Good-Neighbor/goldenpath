"""Zero-config init, then run. Empty git config must still succeed."""
import contextlib, io, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.defaults import _account_name, default_owner
from goldenpath.doctor import _expected_env

class TestFirstRun(unittest.TestCase):
    def test_owner_uses_git_email_and_skips_a_spaced_name(self):
        with patch("goldenpath.defaults._git_config", return_value="ada@example.com"):
            self.assertEqual(default_owner(), "ada@example.com")
        def spaced(args):
            if args[-1] == "user.email":
                return ""
            if "--global" in args:
                return "Ada Lovelace"
            return ""
        with patch("goldenpath.defaults._git_config", side_effect=spaced):
            self.assertEqual(default_owner(), _account_name())

    def test_init_and_run_with_empty_config(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            empty = Path(d) / "gitconfig"
            empty.write_text("")
            work = Path(d) / "work"
            work.mkdir()
            env = {
                "HOME": str(home),
                "GIT_CONFIG_GLOBAL": str(empty),
                "GIT_CONFIG_NOSYSTEM": "1",
                "MLFLOW_TRACKING_URI": f"file:{d}/mlruns",
                "MLFLOW_ALLOW_FILE_STORE": "true",
            }
            saved_policy = os.environ.pop("GOLDENPATH_POLICY", None)
            old = os.getcwd()
            try:
                with patch.dict(os.environ, env):
                    os.chdir(work)
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        code = main(["init", "first-run"])
                    self.assertEqual(code, 0, out.getvalue())
                    project = work / "first-run"
                    meta = yaml.safe_load((project / "config" / "project.yaml").read_text())
                    self.assertEqual(meta["owner"], default_owner())
                    self.assertEqual(meta["cost_center"], "personal")
                    self.assertEqual(meta["environment"], "dev")
                    self.assertEqual(meta["template"], "agent")
                    self.assertEqual(meta["project"], "first-run")
                    next_lines = [line for line in out.getvalue().splitlines() if line.startswith("Next:")]
                    self.assertEqual(next_lines, ["Next: cd first-run && goldenpath run"])
                    self.assertEqual(main(["check", str(project)]), 0)
                    os.chdir(project)
                    self.assertEqual(main(["run"]), 0)
            finally:
                os.chdir(old)
                if saved_policy is not None:
                    os.environ["GOLDENPATH_POLICY"] = saved_policy

    def test_agent_logs_when_mlflow_is_importable(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d) / "first-run"
            self.assertEqual(main(["init", "first-run", "--owner", "ada", "--output", d]), 0)
            (project / "src" / "mlflow.py").write_text(
                "def log_param(*_a, **_k):\n    return None\n"
                "def set_tracking_uri(*_a, **_k):\n    return None\n"
                "def set_experiment(*_a, **_k):\n    return None\n"
                "class start_run:\n"
                "    def __init__(self, *_a, **_k):\n        pass\n"
                "    def __enter__(self):\n        return self\n"
                "    def __exit__(self, *_a):\n        return False\n"
            )
            self.assertEqual(main(["run", str(project)]), 0)

    def test_run_passes_metadata_env_and_stops_without_an_entrypoint(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d) / "first-run"
            self.assertEqual(main(["init", "first-run", "--owner", "ada", "--output", d]), 0)
            meta = yaml.safe_load((project / "config" / "project.yaml").read_text())
            seen = {}
            def fake_run(cmd, cwd, env):
                seen["cmd"] = cmd
                seen["cwd"] = Path(cwd)
                seen["env"] = env
                return subprocess.CompletedProcess(cmd, 0)
            with patch("goldenpath.run.subprocess.run", side_effect=fake_run):
                self.assertEqual(main(["run", str(project)]), 0)
            self.assertEqual(seen["cmd"], [sys.executable, "-m", "first_run.main"])
            self.assertEqual(seen["cwd"], project)
            for key, value in _expected_env(meta).items():
                self.assertEqual(seen["env"][key], value)
            self.assertTrue(seen["env"]["PYTHONPATH"].startswith(str(project / "src")))
            (project / "src" / "first_run" / "main.py").unlink()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 2)
            self.assertIn("entrypoint not found", err.getvalue())

if __name__ == "__main__":
    unittest.main()
