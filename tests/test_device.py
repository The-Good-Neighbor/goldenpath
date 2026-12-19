"""A named device and a data binding. Run stays on this machine."""
import contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.run import run_project

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "targets.yaml"
SAMPLE = {"name": "sample_set", "host": "mac-studio", "path": "missing/sample.bin"}
MARKER = "from pathlib import Path\nPath('ran.txt').write_text('ran\\n')\n"


class TestDeviceAndData(unittest.TestCase):
    def _env(self, home, targets=None):
        return {
            "HOME": str(home),
            "GOLDENPATH_POLICY": "",
            "GOLDENPATH_TARGETS": str(EXAMPLE if targets is None else targets),
            "AWS_PROFILE": "",
            "AWS_ACCESS_KEY_ID": "",
            "AWS_SECRET_ACCESS_KEY": "",
            "AWS_SESSION_TOKEN": "",
            "AWS_DEFAULT_REGION": "",
            "AWS_REGION": "",
        }

    def _project(self, root):
        home = Path(root) / "home"
        home.mkdir()
        with patch.dict(os.environ, self._env(home), clear=False):
            code = main(["init", "cpu-job", "--owner", "adam", "--output", root])
        self.assertEqual(code, 0)
        project = Path(root) / "cpu-job"
        return project, home

    def _meta(self, project, **fields):
        path = project / "config" / "project.yaml"
        meta = yaml.safe_load(path.read_text())
        meta.update(fields)
        path.write_text(yaml.safe_dump(meta, sort_keys=False))

    def _entry(self, project, source=MARKER):
        (project / "src" / "cpu_job" / "main.py").write_text(source)

    def _run(self, project, home, args, targets=None):
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, self._env(home, targets), clear=False):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["run", str(project), *args])
        return code, out.getvalue(), err.getvalue()

    def _binding_missing(self, *roots):
        for root in roots:
            self.assertFalse((Path(root) / "missing" / "sample.bin").exists(), root)

    def test_cpu_plus_cuda_does_not_run(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cpu", needs=["cuda"])
            self._entry(project)
            code, _out, err = self._run(project, home, [])
            self.assertEqual(code, 1)
            self.assertIn("cannot declare need cuda", err)
            self.assertFalse((project / "ran.txt").exists())

    def test_named_binding_runs_when_the_file_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(
                project,
                device_class="cpu",
                compute_target="rtx4070",
                data=[SAMPLE],
            )
            self._entry(project)
            code, out, err = self._run(project, home, [])
            self.assertEqual(code, 0, out + err)
            self.assertIn("stays idle", out)
            self.assertIn("gpu_used: false", out)
            self.assertIn("sample_set", out)
            self.assertIn("port: rtx4070", out)
            self.assertTrue((project / "ran.txt").is_file())
            self._binding_missing(d, project, home, Path.cwd())

    def test_target_flag_overrides_the_project_and_still_runs(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(
                project,
                device_class="cpu",
                compute_target="rtx4070",
                data=[SAMPLE],
            )
            self._entry(project)
            code, out, err = self._run(project, home, ["--target", "mac-mini"])
            self.assertEqual(code, 0, out + err)
            self.assertIn("port: mac-mini", out)
            self.assertNotIn("stays idle", out)
            self.assertNotIn("port: rtx4070", out)
            self.assertTrue((project / "ran.txt").is_file())
            self._binding_missing(d, project, home, Path.cwd())

    def test_unknown_target_exits_before_the_entrypoint(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cpu", compute_target="rtx4070")
            self._entry(project)
            code, _out, err = self._run(project, home, ["--target", "missing-box"])
            self.assertEqual(code, 2)
            self.assertIn("target 'missing-box' is not in the registry", err)
            self.assertIn("rtx4070", err)
            self.assertFalse((project / "ran.txt").exists())

    def test_a_bad_fit_is_printed_and_the_local_run_still_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cuda", compute_target="pi-1")
            self._entry(project)
            code, out, err = self._run(project, home, [])
            self.assertEqual(code, 0, out + err)
            self.assertIn("starts: false", out)
            self.assertIn("no CUDA device", err)
            self.assertTrue((project / "ran.txt").is_file())

    def test_the_plan_is_not_part_of_the_stdout_record(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(
                project,
                device_class="cpu",
                compute_target="rtx4070",
                data=[SAMPLE],
                stdout_record=True,
            )
            self._entry(project, MARKER + "print('ran locally')\n")
            code, out, err = self._run(project, home, [])
            self.assertEqual(code, 0, out + err)
            self.assertLess(out.find("port: rtx4070"), out.find("ran locally"))
            saved = (project / "records" / "stdout.txt").read_text()
            self.assertEqual(saved, "ran locally\n")
            self.assertNotIn("port:", saved)
            self.assertNotIn("stays idle", saved)
            self.assertNotIn("sample_set", saved)
            self.assertNotIn("this machine", saved)
            self.assertIn("This cpu job runs on this machine.", out)

    def test_captured_run_shows_the_plan_before_the_output(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cpu", compute_target="rtx4070", data=[SAMPLE])
            self._entry(project, MARKER + "print('ran locally')\n")
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, self._env(home), clear=False):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = run_project(project, capture=True)
            text = out.getvalue()
            self.assertEqual(code, 0, text + err.getvalue())
            self.assertLess(text.find("stays idle"), text.find("ran locally"))
            self.assertFalse((project / "records").exists())

    def test_cpu_without_a_target_is_not_a_gpu_run(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cpu", stdout_record=True)
            self._entry(project, MARKER + "print('ran locally')\n")
            code, out, err = self._run(project, home, [])
            self.assertEqual(code, 0, out + err)
            self.assertIn("device_class: cpu", out)
            self.assertIn("gpu_used: false", out)
            self.assertIn("This cpu job runs on this machine.", out)
            self.assertNotIn("port:", out)
            self.assertNotIn("stays idle", out)
            self.assertTrue((project / "ran.txt").is_file())
            saved = (project / "records" / "stdout.txt").read_text()
            self.assertEqual(saved, "ran locally\n")
            self.assertNotIn("gpu_used", saved)
            self.assertNotIn("this machine", saved)

    def test_cuda_without_a_target_is_not_called_a_cpu_run(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cuda")
            self._entry(project)
            code, out, err = self._run(project, home, [])
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("gpu_used", out)
            self.assertNotIn("This cpu job", out)
            self.assertTrue((project / "ran.txt").is_file())

    def test_a_name_with_no_needs_still_runs(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, compute_target="rtx4070")
            self._entry(project)
            code, out, err = self._run(project, home, [])
            self.assertEqual(code, 0, out + err)
            self.assertIn("rtx4070 satisfies cpu-job. No needs are declared.", out)
            self.assertTrue((project / "ran.txt").is_file())

    def test_a_binding_still_needs_a_host_and_a_path(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cpu", data=[{"name": "sample_set"}])
            self._entry(project)
            code, _out, err = self._run(project, home, [])
            self.assertEqual(code, 1)
            self.assertIn("data binding host is required", err)
            self.assertIn("data binding path is required", err)
            self.assertFalse((project / "ran.txt").exists())

    def test_a_missing_registry_does_not_run(self):
        with tempfile.TemporaryDirectory() as d:
            project, home = self._project(d)
            self._meta(project, device_class="cpu", compute_target="rtx4070")
            self._entry(project)
            missing = Path(d) / "no-registry.yaml"
            code, _out, err = self._run(project, home, [], targets=missing)
            self.assertEqual(code, 2)
            self.assertIn("not found", err)
            self.assertFalse((project / "ran.txt").exists())


if __name__ == "__main__":
    unittest.main()
