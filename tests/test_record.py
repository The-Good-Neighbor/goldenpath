"""Stdout record without MLflow. Printed lines are not an order."""
import contextlib, hashlib, io, os, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.run import run_project

LINES = 'print("line one")\nprint("line two")\n'
CHANGED = 'print("line one")\nprint("line changed")\n'


class TestStdoutRecord(unittest.TestCase):
    def _env(self, home):
        return {
            "HOME": str(home),
            "GOLDENPATH_POLICY": "",
            "GOLDENPATH_TARGETS": "",
            "AWS_PROFILE": "",
            "AWS_ACCESS_KEY_ID": "",
            "AWS_SECRET_ACCESS_KEY": "",
            "AWS_SESSION_TOKEN": "",
            "AWS_DEFAULT_REGION": "",
            "AWS_REGION": "",
        }

    def _init(self, root):
        home = Path(root) / "home"
        home.mkdir()
        with self._patch(home):
            code = main(["init", "printed", "--owner", "adam", "--output", root])
        self.assertEqual(code, 0)
        return Path(root) / "printed", home

    def _meta(self, project, **fields):
        path = project / "config" / "project.yaml"
        meta = yaml.safe_load(path.read_text())
        meta.update(fields)
        path.write_text(yaml.safe_dump(meta, sort_keys=False))
        return meta

    def test_field_records_a_diff_and_leaves_the_entrypoint(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, stdout_record=True)
            script = project / "src" / "printed" / "main.py"
            script.write_text(LINES)
            before = script.read_bytes()
            record = project / "records" / "stdout.txt"
            with self._patch(home):
                self.assertEqual(main(["check", str(project)]), 0)
                self.assertEqual(script.read_bytes(), before)
                self.assertEqual(main(["doctor", str(project), "--fix"]), 0)
                self.assertEqual(script.read_bytes(), before)
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("line one", out.getvalue())
            self.assertIn("line two", out.getvalue())
            self.assertNotIn("record:", out.getvalue())
            self.assertIn("record: wrote records/stdout.txt", err.getvalue())
            self.assertEqual(record.read_text(), "line one\nline two\n")
            self.assertNotIn("record:", record.read_text())
            self.assertIn("records/", (project / ".gitignore").read_text())
            self.assertIn("config/entry.local", (project / ".gitignore").read_text())
            script.write_text(CHANGED)
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("record: changed records/stdout.txt", err.getvalue())
            self.assertNotIn("record:", out.getvalue())
            self.assertIn("-line two", out.getvalue())
            self.assertIn("+line changed", out.getvalue())
            self.assertEqual(record.read_text(), "line one\nline changed\n")
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("record: unchanged", err.getvalue())
            self.assertNotIn("record: changed", err.getvalue())
            self.assertNotIn("record:", out.getvalue())
            self.assertEqual(record.read_text(), "line one\nline changed\n")

    def test_agent_first_run_writes_no_record(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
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
            # The default run does not pipe, so capture the process itself.
            # A parent redirect would miss the entrypoint's stdout.
            env = os.environ.copy()
            env.update(self._env(home))
            root = str(Path(__file__).resolve().parents[1])
            previous = env.get("PYTHONPATH")
            env["PYTHONPATH"] = root if not previous else root + os.pathsep + previous
            proc = subprocess.run(
                [sys.executable, "-m", "goldenpath.cli", "run", str(project)],
                env=env,
                capture_output=True,
                text=True,
            )
            combined = proc.stdout + proc.stderr
            self.assertEqual(proc.returncode, 0, combined)
            self.assertIn("hello world", combined)
            self.assertNotIn("gpu_used", combined)
            self.assertFalse((project / "records").exists())
            self.assertNotIn("Traceback", combined)

    def test_record_flag_without_the_field(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            meta = yaml.safe_load((project / "config" / "project.yaml").read_text())
            self.assertNotIn("stdout_record", meta)
            (project / "src" / "printed" / "main.py").write_text(LINES)
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project), "--record"])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertNotIn("record:", out.getvalue())
            self.assertIn("record: wrote records/stdout.txt", err.getvalue())
            self.assertEqual(
                (project / "records" / "stdout.txt").read_text(),
                "line one\nline two\n",
            )

    def test_non_bool_stdout_record_does_not_run(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, stdout_record=1)
            marker = project / "ran.txt"
            (project / "src" / "printed" / "main.py").write_text(
                "from pathlib import Path\n"
                "Path('ran.txt').write_text('ran\\n')\n"
            )
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 1)
            self.assertIn("stdout_record must be true or false", err.getvalue())
            self.assertFalse(marker.exists())
            self.assertFalse((project / "records").exists())

    def test_empty_stdout_after_a_zero_exit_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, stdout_record=True)
            script = project / "src" / "printed" / "main.py"
            script.write_text("raise SystemExit(0)\n")
            before = script.read_bytes()
            with self._patch(home):
                self.assertEqual(main(["check", str(project)]), 0)
                self.assertEqual(script.read_bytes(), before)
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            self.assertEqual(code, 1, out.getvalue() + err.getvalue())
            self.assertIn("record: empty records/stdout.txt", err.getvalue())
            self.assertEqual((project / "records" / "stdout.txt").read_text(), "")
            self.assertEqual(script.read_bytes(), before)
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            self.assertEqual(code, 1, out.getvalue() + err.getvalue())
            self.assertIn("record: empty records/stdout.txt", err.getvalue())

    def test_a_failed_entrypoint_with_no_stdout_keeps_its_code(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, stdout_record=True)
            (project / "src" / "printed" / "main.py").write_text("raise SystemExit(3)\n")
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 3, err.getvalue())
            self.assertNotIn("record: empty", err.getvalue())
            self.assertNotIn("record: wrote", err.getvalue())
            self.assertNotIn("record: changed", err.getvalue())
            self.assertFalse((project / "records" / "stdout.txt").exists())
            self.assertTrue((project / "records" / "stderr.txt").is_file())

    def test_nonzero_does_not_replace_stdout_and_stderr_is_stored(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, stdout_record=True)
            script = project / "src" / "printed" / "main.py"
            record = project / "records" / "stdout.txt"
            stderr = project / "records" / "stderr.txt"
            script.write_text(LINES)
            with self._patch(home), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["run", str(project)]), 0)
            self.assertEqual(record.read_text(), "line one\nline two\n")
            script.write_text(
                'import sys\nprint("partial")\nsys.stderr.write("boom\\n")\nraise SystemExit(4)\n'
            )
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 4, out.getvalue() + err.getvalue())
            self.assertIn("partial", out.getvalue())
            self.assertIn("boom", err.getvalue())
            self.assertNotIn("record:", err.getvalue())
            self.assertNotIn("boom", record.read_text())
            self.assertEqual(record.read_text(), "line one\nline two\n")
            self.assertEqual(stderr.read_text(), "boom\n")
            script.write_text('import sys\nsys.stderr.write("only-err\\n")\nraise SystemExit(5)\n')
            fresh = project / "records"
            record.unlink()
            stderr.unlink()
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 5, err.getvalue())
            self.assertNotIn("record:", err.getvalue())
            self.assertFalse(record.exists())
            self.assertEqual(stderr.read_text(), "only-err\n")
            script.write_text('import sys\nprint("kept")\nsys.stderr.write("noted\\n")\n')
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertEqual(record.read_text(), "kept\n")
            self.assertNotIn("noted", record.read_text())
            self.assertEqual(stderr.read_text(), "noted\n")
            self.assertNotIn("noted", out.getvalue())

    def test_ml_pipeline_entry_writes_captured_stdout_back(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            with self._patch(home):
                code = main(["init", "wrapped", "--owner", "adam",
                             "--template", "ml-pipeline", "--output", d])
            self.assertEqual(code, 0)
            project = Path(d) / "wrapped"
            script = project / "src" / "wrapped" / "main.py"
            before = script.read_bytes()
            self._meta(
                project,
                stdout_record=True,
                device_class="cpu",
                entry='python -c "print(\'line one\')"',
            )
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                self.assertEqual(main(["check", str(project)]), 0)
                self.assertEqual(script.read_bytes(), before)
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("line one", out.getvalue())
            self.assertNotIn("record:", out.getvalue())
            self.assertIn("record: wrote records/stdout.txt", err.getvalue())
            self.assertEqual((project / "records" / "stdout.txt").read_text(), "line one\n")
            self.assertNotIn("accuracy", text)

    def _status(self, project):
        found = {}
        for line in (project / "records" / "status.txt").read_text().splitlines():
            key, value = line.split(": ", 1)
            found[key] = value
        return found

    def test_status_sidecar_follows_the_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            with self._patch(home):
                self.assertEqual(main(["init", "wrapped", "--owner", "adam",
                                       "--template", "ml-pipeline", "--output", d]), 0)
            project = Path(d) / "wrapped"
            meta = self._meta(project, stdout_record=True)
            script = project / "src" / "wrapped" / "main.py"
            script.write_text('print("line one")\n')
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                self.assertEqual(main(["run", str(project)]), 0)
            status = self._status(project)
            digest = hashlib.sha256((project / "records" / "stdout.txt").read_bytes()).hexdigest()
            self.assertEqual(status["verdict"], "wrote")
            self.assertIn("record: wrote", err.getvalue())
            self.assertEqual(status["stdout_sha256"], digest)
            self.assertEqual(status["exit_code"], "0")
            self.assertEqual(status["baseline_kept"], "no")
            self.assertEqual(status["owner"], meta["owner"])
            self.assertEqual(status["project"], meta["project"])
            self.assertEqual(status["cost_center"], meta["cost_center"])
            self.assertEqual(status["environment"], meta["environment"])
            first_time = status["time"]
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                self.assertEqual(main(["run", str(project)]), 0)
            again = self._status(project)
            self.assertIn("record: unchanged", err.getvalue())
            self.assertEqual(again["verdict"], "wrote")
            self.assertEqual(again["stdout_sha256"], digest)
            self.assertEqual(again["exit_code"], "0")
            self.assertEqual(again["owner"], status["owner"])
            self.assertEqual(again["baseline_kept"], "no")
            self.assertGreaterEqual(again["time"], first_time)
            script.write_text('import sys\nprint("partial")\nraise SystemExit(4)\n')
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                self.assertEqual(main(["run", str(project)]), 4)
            self.assertNotIn("record:", err.getvalue())
            failed = self._status(project)
            self.assertEqual(failed["verdict"], "wrote")
            self.assertEqual(failed["stdout_sha256"], digest)
            self.assertEqual(failed["exit_code"], "0")
            self.assertEqual(failed["owner"], status["owner"])
            self.assertEqual(failed["baseline_kept"], "yes")
            self.assertEqual(failed["last_exit_code"], "4")
            self.assertEqual(
                (project / "records" / "stdout.txt").read_text(),
                "line one\n",
            )

    def test_a_path_python_is_not_rewritten_and_a_bare_one_is(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            bindir = Path(d) / "bin"
            bindir.mkdir()
            stub = bindir / "python3"
            stub.write_text("#!/bin/sh\necho from-stub\n")
            stub.chmod(0o755)
            other = bindir / "python3.12"
            other.write_text("#!/bin/sh\necho from-312\n")
            other.chmod(0o755)
            with self._patch(home):
                self.assertEqual(main(["init", "wrapped", "--owner", "adam",
                                       "--template", "ml-pipeline", "--output", d]), 0)
            project = Path(d) / "wrapped"
            self._meta(project, stdout_record=True, entry=str(stub))
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("record: wrote records/stdout.txt", err.getvalue())
            self.assertEqual((project / "records" / "stdout.txt").read_text(), "from-stub\n")
            self._meta(project, entry='python3 -c "import sys; print(sys.executable)"')
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("record: changed", err.getvalue())
            self.assertEqual(
                (project / "records" / "stdout.txt").read_text().strip(),
                sys.executable,
            )
            self._meta(project, entry=str(other))
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertEqual((project / "records" / "stdout.txt").read_text(), "from-312\n")

    def test_entry_must_be_a_command_string(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, entry=1)
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 1)
            self.assertIn("entry must be a command string", err.getvalue())
            self.assertFalse((project / "records").exists())

    def test_entry_cwd_is_where_a_sibling_import_resolves(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            with self._patch(home):
                code = main(["init", "wrapped", "--owner", "adam",
                             "--template", "ml-pipeline", "--output", d])
            self.assertEqual(code, 0)
            project = Path(d) / "wrapped"
            side = project / "side"
            side.mkdir()
            (side / "helper.py").write_text('TOKEN = "side-helper"\n')
            script = project / "src" / "wrapped" / "main.py"
            before = script.read_bytes()
            command = 'python -c "import helper; print(helper.TOKEN)"'
            self._meta(project, stdout_record=True, entry=command)
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                self.assertEqual(main(["check", str(project)]), 0)
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    missed = main(["run", str(project)])
            self.assertNotEqual(missed, 0, out.getvalue() + err.getvalue())
            self.assertNotIn("side-helper", out.getvalue())
            self._meta(project, entry_cwd="side")
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                self.assertEqual(script.read_bytes(), before)
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            text = out.getvalue() + err.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("side-helper", out.getvalue())
            saved = (project / "records" / "stdout.txt").read_text()
            self.assertEqual(saved, "side-helper\n")
            self._meta(project, entry_cwd=str(side.resolve()))
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertNotIn("record:", out.getvalue())
            self.assertIn("record: unchanged", err.getvalue())

    def test_entry_cwd_must_be_a_directory_path(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, entry_cwd=1)
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 1)
            self.assertIn("entry_cwd must be a directory path", err.getvalue())
            self.assertFalse((project / "records").exists())

    def test_a_missing_entry_cwd_fails_when_the_command_runs(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            with self._patch(home):
                code = main(["init", "wrapped", "--owner", "adam",
                             "--template", "ml-pipeline", "--output", d])
            self.assertEqual(code, 0)
            project = Path(d) / "wrapped"
            script = project / "src" / "wrapped" / "main.py"
            before = script.read_bytes()
            self._meta(
                project,
                entry='python -c "print(\'line one\')"',
                entry_cwd="missing-dir",
            )
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                self.assertEqual(main(["check", str(project)]), 0)
                self.assertEqual(script.read_bytes(), before)
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = run_project(project, capture=True)
            self.assertEqual(code, 2, out.getvalue() + err.getvalue())
            self.assertIn("could not run entry", err.getvalue())
            self.assertFalse((project / "records").exists())

    def test_record_status_stays_off_a_line_with_no_newline(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, stdout_record=True)
            (project / "src" / "printed" / "main.py").write_text(
                'import sys\nsys.stdout.write("line one")\n'
            )
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertEqual(out.getvalue(), "line one")
            self.assertIn("record: wrote records/stdout.txt", err.getvalue())
            self.assertEqual((project / "records" / "stdout.txt").read_text(), "line one")

    def test_entry_file_is_optional_at_check_and_required_at_run(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            with self._patch(home):
                code = main(["init", "wrapped", "--owner", "adam",
                             "--template", "ml-pipeline", "--output", d])
            self.assertEqual(code, 0)
            project = Path(d) / "wrapped"
            script = project / "src" / "wrapped" / "main.py"
            before = script.read_bytes()
            self._meta(project, stdout_record=True, entry_file="config/entry.local")
            yaml_text = (project / "config" / "project.yaml").read_text()
            self.assertIn("entry_file: config/entry.local", yaml_text)
            self.assertNotIn("python -c", yaml_text)
            local = project / "config" / "entry.local"
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["check", str(project)])
                self.assertEqual(code, 0, out.getvalue() + err.getvalue())
                self.assertEqual(script.read_bytes(), before)
                self.assertEqual(main(["doctor", str(project), "--fix"]), 0)
                self.assertEqual(script.read_bytes(), before)
                self.assertFalse(local.exists())
                self.assertIn("config/entry.local", (project / ".gitignore").read_text())
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = main(["run", str(project)])
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("entry file not found: config/entry.local", err.getvalue())
            self.assertFalse((project / "records").exists())
            env = os.environ.copy()
            env["PYTHONPATH"] = str(project / "src")
            proc = subprocess.run(
                [sys.executable, "-m", "wrapped.main"],
                cwd=project,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("entry file not found: config/entry.local", proc.stderr)
            local.write_text("\n")
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("entry file is empty: config/entry.local", err.getvalue())
            local.write_text('python -c "print(\'from-file\')"\n')
            out, err = io.StringIO(), io.StringIO()
            with self._patch(home), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertEqual(out.getvalue(), "from-file\n")
            self.assertIn("record: wrote records/stdout.txt", err.getvalue())
            self.assertEqual((project / "records" / "stdout.txt").read_text(), "from-file\n")
            self.assertNotIn("from-file", (project / "config" / "project.yaml").read_text())

    def test_entry_and_entry_file_cannot_both_be_set(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(
                project,
                entry='python -c "print(1)"',
                entry_file="config/entry.local",
            )
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 1)
            self.assertIn("set entry or entry_file, not both", err.getvalue())
            self.assertFalse((project / "records").exists())

    def test_entry_file_must_be_the_one_local_path(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._init(d)
            self._meta(project, entry_file="notes/command")
            err = io.StringIO()
            with self._patch(home), contextlib.redirect_stderr(err):
                code = main(["run", str(project)])
            self.assertEqual(code, 1)
            self.assertIn("entry_file must be config/entry.local", err.getvalue())
            self.assertFalse((project / "records").exists())

    def _patch(self, home):
        from unittest.mock import patch
        return patch.dict(os.environ, self._env(home), clear=False)


if __name__ == "__main__":
    unittest.main()
