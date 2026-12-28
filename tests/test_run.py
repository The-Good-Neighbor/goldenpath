"""Zero-config init, then run. Empty git config must still succeed."""
import contextlib, io, os, shlex, site, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.defaults import _account_name, default_owner
from goldenpath.doctor import _expected_env
from goldenpath.run import run_project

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
            # MLflow's own dependencies may live in the user site. A temp HOME
            # hides that site, so keep it on PYTHONPATH or the import fails
            # halfway and the agent re-raises.
            user_site = site.getusersitepackages()
            if user_site:
                env["PYTHONPATH"] = user_site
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
                    self.assertEqual(
                        next_lines,
                        [
                            "Next: set entry in config/project.yaml to the command that already prints, "
                            "then cd first-run && goldenpath run"
                        ],
                    )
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

    def test_data_pipeline_names_the_interpreter_before_run(self):
        phrase = "MLflow has to be importable on this interpreter before run."
        install = f"{shlex.quote(sys.executable)} -m pip install mlflow"
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["init", "job", "--owner", "adam",
                             "--template", "data-pipeline", "--output", d])
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn(phrase, text)
            self.assertIn(install, text)
            self.assertIn("&& goldenpath run", text)
            project = Path(d) / "job"
            meta = yaml.safe_load((project / "config" / "project.yaml").read_text())
            self.assertNotIn("needs", meta)
            self.assertFalse((project / "goldenpath.yaml").exists())
            # Hide the installed MLflow from the child only.
            (project / "src" / "sitecustomize.py").write_text(
                "import sys\n"
                "class _Block:\n"
                "    def find_spec(self, name, path, target=None):\n"
                "        if name == 'mlflow' or name.startswith('mlflow.'):\n"
                "            raise ModuleNotFoundError("
                "\"No module named 'mlflow'\", name='mlflow')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Block())\n"
            )
            err, shown = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(shown), contextlib.redirect_stderr(err):
                run_code = run_project(project, capture=True)
            combined = shown.getvalue() + err.getvalue()
            self.assertEqual(run_code, 1, combined)
            self.assertIn(phrase, combined)
            self.assertIn(install, combined)
            self.assertNotIn("Traceback", combined)
            self.assertNotIn("rows_out", combined)

    def test_ml_pipeline_runs_without_mlflow_and_does_not_log_a_dummy(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["init", "job", "--owner", "adam",
                             "--template", "ml-pipeline", "--output", d])
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("set entry in config/project.yaml", text)
            self.assertNotIn("pip install mlflow", text)
            project = Path(d) / "job"
            (project / "src" / "sitecustomize.py").write_text(
                "import sys\n"
                "class _Block:\n"
                "    def find_spec(self, name, path, target=None):\n"
                "        if name == 'mlflow' or name.startswith('mlflow.'):\n"
                "            raise ModuleNotFoundError("
                "\"No module named 'mlflow'\", name='mlflow')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Block())\n"
            )
            shown, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(shown), contextlib.redirect_stderr(err):
                run_code = run_project(project, capture=True)
            combined = shown.getvalue() + err.getvalue()
            self.assertEqual(run_code, 0, combined)
            self.assertIn("entry: not set", combined)
            self.assertNotIn("accuracy", combined)
            self.assertNotIn("Traceback", combined)

if __name__ == "__main__":
    unittest.main()
