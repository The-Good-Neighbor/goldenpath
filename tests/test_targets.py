import contextlib, io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from goldenpath.cli import main
from goldenpath.generate import generate
from goldenpath.schema import validate_metadata
from goldenpath.tags import format_tags
from goldenpath.targets import assess, load_targets

GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "targets.yaml"
LAKE = {"name": "equities_lake", "host": "mac-studio",
        "path": "~/data/equities/equities.sqlite"}

class TestTargets(unittest.TestCase):
    def setUp(self):
        self.fleet = load_targets(EXAMPLE)

    def test_example_fleet_loads(self):
        self.assertEqual(
            list(self.fleet),
            ["mac-studio", "dgx-spark", "rtx4070", "mac-mini", "pi-1", "pi-2"],
        )
        self.assertTrue(self.fleet["rtx4070"]["capabilities"]["gpu"])
        self.assertFalse(self.fleet["pi-1"]["capabilities"]["gpu"])

    def test_targets_command_lists_the_fleet(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["targets", "--file", str(EXAMPLE)])
        self.assertEqual(code, 0)
        text = out.getvalue()
        for name in self.fleet:
            self.assertIn(name, text)
        self.assertIn("gpu_memory_gb=12", text)
        self.assertIn("unified_memory_gb=128", text)

    def test_cuda_fits_rtx4070_and_fails_on_pi(self):
        meta = {**GOOD, "needs": ["cuda"]}
        self.assertEqual(validate_metadata(meta), [])
        ok, plan = assess(meta, self.fleet["rtx4070"])
        self.assertEqual(ok, [])
        self.assertTrue(plan["starts"])
        self.assertTrue(plan["gpu_used"])
        bad, plan = assess(meta, self.fleet["pi-1"])
        self.assertFalse(plan["starts"])
        self.assertTrue(bad)
        self.assertIn("pi-1", bad[0])
        self.assertIn("CUDA", bad[0])

    def test_cpu_job_ports_onto_the_gpu_box(self):
        meta = {**GOOD, "device_class": "cpu", "data": [LAKE]}
        errors, plan = assess(meta, self.fleet["rtx4070"])
        self.assertEqual(errors, [])
        self.assertTrue(plan["starts"])
        self.assertEqual(plan["action"], "sync_and_run")
        self.assertFalse(plan["gpu_used"])
        self.assertEqual(plan["sync"][0]["name"], "equities_lake")
        self.assertIn("stays idle", plan["message"])

    def test_weights_must_fit_and_the_message_names_both_sizes(self):
        meta = {**GOOD, "device_class": "model_endpoint", "weights_gb": 24}
        errors, plan = assess(meta, self.fleet["rtx4070"])
        self.assertFalse(plan["starts"])
        self.assertIn("24", errors[0])
        self.assertIn("12", errors[0])
        errors, plan = assess(meta, self.fleet["dgx-spark"])
        self.assertEqual(errors, [])
        self.assertTrue(plan["starts"])
        self.assertTrue(plan["gpu_used"])

    def test_cpu_cannot_claim_cuda(self):
        errors = validate_metadata({**GOOD, "device_class": "cpu", "needs": ["cuda"]})
        self.assertTrue(any("cannot declare need cuda" in item for item in errors))

    def test_compute_target_is_in_every_tag_dialect(self):
        meta = {**GOOD, "compute_target": "rtx4070"}
        self.assertIn({"Key": "goldenpath:compute-target", "Value": "rtx4070"},
                      json.loads(format_tags(meta, "aws")))
        self.assertIn("goldenpath:compute-target=rtx4070", format_tags(meta, "mlflow"))
        self.assertIn('LABEL goldenpath.compute-target="rtx4070"', format_tags(meta, "docker"))
        self.assertIn("goldenpath/compute-target: rtx4070", format_tags(meta, "k8s"))

    def test_doctor_target_reports_fit_without_connecting(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            dest = Path(d) / "churn-model"
            generate({**GOOD, "needs": ["cuda"]}, dest)
            env = {"HOME": str(home), "GOLDENPATH_TARGETS": ""}
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, env, clear=False):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    pi = main(["doctor", str(dest), "--target", "pi-1"])
            self.assertEqual(pi, 1, err.getvalue())
            self.assertIn("CUDA", err.getvalue())
            self.assertNotIn("applied", out.getvalue())
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, env, clear=False):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    ok = main(["doctor", str(dest), "--target", "rtx4070"])
            self.assertEqual(ok, 0, err.getvalue())
            self.assertIn("gpu_used: true", out.getvalue())
            self.assertIn("OK: churn-model", out.getvalue())

if __name__ == "__main__":
    unittest.main()
