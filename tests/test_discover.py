"""Local target discovery. Probes are mocked; nothing is contacted."""
import contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from goldenpath.cli import main
from goldenpath.probe import collect_probe, destination_path, local_target
from goldenpath.targets import TargetError, load_targets

GIB = 1024 ** 3
PI = (
    "targets:\n"
    "  - name: pi-1\n"
    "    type: pi\n"
    "    host: pi-1\n"
    "    capabilities:\n"
    "      gpu: false\n"
    "      arch: aarch64\n"
    "      memory_gb: 4\n"
)

class TestLocalTarget(unittest.TestCase):
    def test_apple_silicon_is_not_cuda(self):
        target = local_target({
            "hostname": "Mac-Studio.local",
            "system": "Darwin",
            "machine": "arm64",
            "memory_bytes": 64 * GIB,
            "nvidia_smi": "",
            "system_profiler": "      Chip: Apple M1 Max\n      Memory: 32 GB\n",
        })
        self.assertEqual(target["name"], "mac-studio")
        self.assertEqual(target["type"], "local-mac")
        self.assertFalse(target["capabilities"]["gpu"])
        self.assertEqual(target["capabilities"]["arch"], "arm64")
        self.assertEqual(target["capabilities"]["unified_memory_gb"], 64)
        self.assertNotIn("memory_gb", target["capabilities"])
        self.assertEqual(target["labels"]["chip"], "Apple M1 Max")

    def test_nvidia_memory_is_the_largest_card_in_gb(self):
        target = local_target({
            "hostname": "build-box",
            "system": "Linux",
            "machine": "x86_64",
            "memory_bytes": 16 * GIB,
            "nvidia_smi": "8192\n12282\n",
        })
        self.assertEqual(target["type"], "local-linux")
        self.assertTrue(target["capabilities"]["gpu"])
        self.assertEqual(target["capabilities"]["gpu_memory_gb"], 12)
        self.assertEqual(target["capabilities"]["memory_gb"], 16)
        self.assertNotIn("unified_memory_gb", target["capabilities"])

    def test_intel_mac_uses_memory_gb_and_an_address_is_not_a_name(self):
        target = local_target({
            "hostname": "192.168.1.20",
            "system": "Darwin",
            "machine": "x86_64",
            "system_profiler": "Memory: 16 GB\n",
        })
        self.assertEqual(target["name"], "this-machine")
        self.assertEqual(target["type"], "local-mac")
        self.assertFalse(target["capabilities"]["gpu"])
        self.assertEqual(target["capabilities"]["memory_gb"], 16)
        self.assertNotIn("192.168", target["name"])

    def test_windows_gpu_and_plain_windows(self):
        gpu = local_target({
            "hostname": "rtx4070", "system": "Windows", "machine": "AMD64",
            "memory_bytes": 32 * GIB, "nvidia_smi": "12288\n",
        })
        self.assertEqual(gpu["type"], "windows-gpu")
        self.assertEqual(gpu["capabilities"]["arch"], "x86_64")
        self.assertEqual(gpu["capabilities"]["gpu_memory_gb"], 12)
        plain = local_target({
            "hostname": "desk", "system": "Windows", "machine": "AMD64",
            "nvidia_smi": "N/A\n",
        })
        self.assertEqual(plain["type"], "local-windows")
        self.assertFalse(plain["capabilities"]["gpu"])

    def test_collect_probe_uses_local_commands_only(self):
        calls = []
        def run(argv, timeout=5):
            calls.append(argv)
            if argv[0] == "sysctl":
                return str(64 * GIB)
            if argv[0] == "system_profiler":
                return "Chip: Apple M2\n"
            return ""
        with patch("goldenpath.probe.platform.system", return_value="Darwin"), \
             patch("goldenpath.probe.platform.machine", return_value="arm64"), \
             patch("goldenpath.probe.socket.gethostname", return_value="dev-mac"):
            probe = collect_probe(run)
        self.assertEqual(probe["nvidia_smi"], "")
        self.assertEqual(probe["memory_bytes"], 64 * GIB)
        self.assertEqual(calls[0][0], "nvidia-smi")
        self.assertIn(["sysctl", "-n", "hw.memsize"], calls)
        self.assertIn(["system_profiler", "SPHardwareDataType"], calls)
        self.assertEqual(local_target(probe)["capabilities"]["unified_memory_gb"], 64)


class TestDiscoverMerge(unittest.TestCase):
    def test_merge_keeps_other_machines_and_refreshes_this_one(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "targets.yaml"
            path.write_text(PI)
            probe = {
                "hostname": "Build Box",
                "system": "Linux",
                "machine": "x86_64",
                "memory_bytes": 16 * GIB,
                "nvidia_smi": "12282\n",
            }
            out = io.StringIO()
            with patch("goldenpath.probe.collect_probe", return_value=probe):
                with contextlib.redirect_stdout(out):
                    code = main(["targets", "discover", "--file", str(path)])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn(f"Wrote {path}", out.getvalue())
            self.assertIn("gpu_memory_gb=12", out.getvalue())
            found = load_targets(path)
            self.assertEqual(list(found), ["pi-1", "build-box"])
            self.assertEqual(found["pi-1"]["capabilities"]["memory_gb"], 4)
            self.assertTrue(found["build-box"]["capabilities"]["gpu"])
            with patch("goldenpath.probe.collect_probe", return_value=probe):
                self.assertEqual(main(["targets", "discover", "--file", str(path)]), 0)
            self.assertEqual(list(load_targets(path)), ["pi-1", "build-box"])
            self.assertNotIn("192.168", path.read_text())

    def test_default_path_is_the_home_file_unless_cwd_has_one(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            work = Path(d) / "work"
            home.mkdir()
            work.mkdir()
            self.assertEqual(
                destination_path(cwd=work, home=home),
                home / ".config" / "goldenpath" / "targets.yaml",
            )
            (work / "targets.yaml").write_text(PI)
            self.assertEqual(destination_path(cwd=work, home=home), work / "targets.yaml")

    def test_invalid_file_is_left_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "targets.yaml"
            path.write_text("targets: [\n")
            before = path.read_text()
            err = io.StringIO()
            probe = {"hostname": "box", "system": "Linux", "machine": "x86_64", "nvidia_smi": ""}
            with patch("goldenpath.probe.collect_probe", return_value=probe):
                with contextlib.redirect_stderr(err):
                    code = main(["targets", "discover", "--file", str(path)])
            self.assertEqual(code, 2)
            self.assertIn("not valid YAML", err.getvalue())
            self.assertEqual(path.read_text(), before)

    def test_discover_does_not_require_a_project(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            work = Path(d) / "work"
            home.mkdir()
            work.mkdir()
            saved = os.environ.pop("GOLDENPATH_TARGETS", None)
            old = os.getcwd()
            probe = {
                "hostname": "laptop", "system": "Linux", "machine": "aarch64",
                "memory_bytes": 8 * GIB, "nvidia_smi": "",
            }
            try:
                os.chdir(work)
                with patch.dict(os.environ, {"HOME": str(home)}), \
                     patch("goldenpath.probe.collect_probe", return_value=probe):
                    code = main(["targets", "discover"])
                dest = home / ".config" / "goldenpath" / "targets.yaml"
                self.assertEqual(code, 0)
                self.assertEqual(list(load_targets(dest)), ["laptop"])
                self.assertFalse((work / "targets.yaml").exists())
                self.assertFalse(load_targets(dest)["laptop"]["capabilities"]["gpu"])
            finally:
                os.chdir(old)
                if saved is not None:
                    os.environ["GOLDENPATH_TARGETS"] = saved

    def test_bad_probe_is_an_error(self):
        with self.assertRaises(TargetError):
            local_target(["nope"])

if __name__ == "__main__":
    unittest.main()
