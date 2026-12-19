"""Compute onboarding. Fixtures only: no cloud, no model download, no real home."""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from goldenpath.cli import main
from goldenpath.onboard import ask_loopback, loopback_endpoints, onboard, parse_description
from goldenpath.targets import load_targets

GIB = 1024 ** 3
PROBE = {
    "hostname": "this-machine",
    "system": "Darwin",
    "machine": "arm64",
    "memory_bytes": 64 * GIB,
    "nvidia_smi": "",
    "system_profiler": "      Chip: Apple M1 Max\n      Memory: 64 GB\n",
}
SAMPLE = (
    "DGX Spark running vLLM, a Windows box with a 4070 named win-box, "
    "two Pis, prod is AWS us-east-1."
)
ACCESS_KEY = "AKIAIOSFODNN7EXAMPLE"
SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
ACCOUNT = "123456789012"
DOC_IP = "192.0.2.10"
LAN_IP = "192.168.1.50"
SENTINELS = (ACCESS_KEY, "wJalrXUtnFEMI", ACCOUNT, DOC_IP, LAN_IP)
MINI = (
    "targets:\n"
    "  - name: mac-mini\n"
    "    type: local-mac\n"
    "    host: mac-mini\n"
    "    capabilities:\n"
    "      gpu: false\n"
    "      arch: arm64\n"
    "      memory_gb: 16\n"
    "    labels:\n"
    "      role: always-on\n"
)
SSH = f"""
Host pi-1
    HostName {DOC_IP}
    User adam
    IdentityFile /tmp/{ACCESS_KEY}

Host *
    HostName {DOC_IP}

Host dgx-spark pi-2
    HostName spark.example

Host {DOC_IP}
    HostName {DOC_IP}
"""
AWS = f"""
[default]
region = us-east-1
aws_access_key_id = {ACCESS_KEY}
aws_secret_access_key = {SECRET}

[profile prod]
region = us-west-2

[profile {ACCOUNT}]
region = us-east-1
"""
AWS_CREDENTIALS = f"""
[default]
aws_access_key_id = {ACCESS_KEY}
aws_secret_access_key = {SECRET}
"""


def assert_clean(test, text):
    for item in SENTINELS:
        test.assertNotIn(item, text)


def written(path):
    data = yaml.safe_load(Path(path).read_text())
    return {item["name"]: item for item in data["targets"]}


class TestParse(unittest.TestCase):
    def test_sample_sentence(self):
        rows = {row["name"]: row for row in parse_description(SAMPLE)}
        self.assertEqual(list(rows), ["dgx-spark", "win-box", "pi-1", "pi-2", "prod"])
        self.assertEqual(rows["dgx-spark"]["type"], "dgx")
        self.assertTrue(rows["dgx-spark"]["capabilities"]["gpu"])
        self.assertEqual(rows["dgx-spark"]["labels"]["model"], "vllm")
        self.assertNotIn("endpoint", rows["dgx-spark"])
        self.assertNotIn("http", str(rows["dgx-spark"]))
        self.assertEqual(rows["win-box"]["type"], "windows-gpu")
        self.assertEqual(rows["win-box"]["host"], "win-box")
        self.assertEqual(rows["win-box"]["capabilities"]["gpu_memory_gb"], 12)
        self.assertEqual(rows["pi-1"]["type"], "pi")
        self.assertEqual(rows["pi-2"]["type"], "pi")
        self.assertFalse(rows["pi-1"]["capabilities"]["gpu"])
        self.assertEqual(rows["prod"]["type"], "aws")
        self.assertEqual(rows["prod"]["host"], "prod")
        self.assertEqual(rows["prod"]["labels"]["region"], "us-east-1")
        assert_clean(self, str(rows))

    def test_an_address_is_not_a_target(self):
        rows = parse_description(
            f"a Windows box with a 4070 at {LAN_IP} named win-box"
        )
        self.assertEqual([row["name"] for row in rows], ["win-box"])
        assert_clean(self, str(rows))

    def test_keyword_rows_win_over_a_model(self):
        model = [
            {
                "name": "mac-mini", "type": "local-mac", "host": "mac-mini",
                "capabilities": {"gpu": False}, "labels": {"role": "always-on"},
            },
            {
                "name": "win-box", "type": "pi", "host": "win-box",
                "capabilities": {"gpu": False}, "labels": {"model": "override"},
            },
            {
                "name": "closet", "type": "ssh", "host": DOC_IP,
                "capabilities": {}, "labels": {},
            },
        ]
        rows = {row["name"]: row for row in parse_description(SAMPLE, model)}
        self.assertEqual(rows["win-box"]["type"], "windows-gpu")
        self.assertEqual(rows["win-box"]["host"], "win-box")
        self.assertIn("mac-mini", rows)
        self.assertNotIn("closet", rows)
        assert_clean(self, str(rows))


class TestDetect(unittest.TestCase):
    def _home(self, root):
        home = Path(root) / "home"
        (home / ".ssh").mkdir(parents=True)
        (home / ".aws").mkdir()
        (home / ".config" / "gcloud" / "configurations").mkdir(parents=True)
        (home / ".ssh" / "config").write_text(SSH)
        (home / ".aws" / "config").write_text(AWS)
        (home / ".aws" / "credentials").write_text(AWS_CREDENTIALS)
        configs = home / ".config" / "gcloud" / "configurations"
        (configs / "config_dev").write_text(f"project = {ACCOUNT}\nkey = {ACCESS_KEY}\n")
        (configs / "config_default").write_text(f"account = {ACCOUNT}\n")
        (home / ".config" / "gcloud" / "credentials.db").write_text(SECRET)
        return home

    def _run(self, argv):
        if argv[0] == "docker":
            return f"Server Version: 27\n{DOC_IP}\n"
        if argv[:3] == ["aws", "sts", "get-caller-identity"]:
            return f"{ACCOUNT}\tarn:aws:iam::{ACCOUNT}:root\n"
        if argv[0] == "gcloud":
            return f"project: {ACCOUNT}\n"
        if argv[0] == "az" and "list" in argv:
            return f"prod\n{ACCOUNT}\nDev Sandbox\nmy-sub\n"
        return ""

    def test_fixtures_merge_and_keep_other_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = self._home(root)
            dest = root / "targets.yaml"
            dest.write_text(MINI)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = onboard(
                    path=dest, yes=True, home=home, run=self._run, probe=PROBE,
                    endpoints=[
                        {"host": "127.0.0.1", "port": 11434, "kind": "ollama"},
                        {"host": DOC_IP, "port": 8000, "kind": "vllm"},
                    ],
                )
            self.assertEqual(code, 0, out.getvalue())
            text = dest.read_text()
            assert_clean(self, text)
            assert_clean(self, out.getvalue())
            self.assertNotIn("spark.example", text)
            self.assertIn("Written by `goldenpath targets onboard`", text)
            found = written(dest)
            self.assertEqual(found["mac-mini"]["capabilities"]["memory_gb"], 16)
            self.assertNotIn("verified", found["mac-mini"])
            local = found["this-machine"]
            self.assertEqual(local["type"], "local-mac")
            self.assertTrue(local["verified"])
            self.assertFalse(local["capabilities"]["gpu"])
            self.assertEqual(local["capabilities"]["unified_memory_gb"], 64)
            self.assertEqual(local["labels"]["docker"], "true")
            self.assertEqual(local["labels"]["ollama"], "true")
            self.assertNotIn("vllm", local["labels"])
            self.assertEqual(found["pi-1"]["type"], "pi")
            self.assertEqual(found["pi-1"]["host"], "pi-1")
            self.assertFalse(found["pi-1"]["verified"])
            self.assertEqual(found["pi-2"]["host"], "pi-2")
            self.assertEqual(found["dgx-spark"]["type"], "dgx")
            self.assertEqual(found["dgx-spark"]["labels"]["source"], "ssh")
            self.assertEqual(found["aws"]["host"], "default")
            self.assertEqual(found["aws"]["labels"]["region"], "us-east-1")
            self.assertTrue(found["aws"]["verified"])
            self.assertEqual(found["prod"]["host"], "prod")
            self.assertEqual(found["prod"]["labels"]["region"], "us-west-2")
            self.assertEqual(found["dev"]["type"], "gcp")
            self.assertEqual(found["dev"]["labels"]["provider"], "gcloud")
            self.assertEqual(found["gcloud"]["host"], "default")
            self.assertEqual(found["azure-prod"]["type"], "azure")
            self.assertEqual(found["azure-prod"]["host"], "prod")
            self.assertFalse(found["azure-prod"]["verified"])
            self.assertEqual(found["my-sub"]["type"], "azure")
            self.assertNotIn(ACCOUNT, found)
            loaded = load_targets(dest)
            self.assertIn("mac-mini", loaded)
            self.assertIn("this-machine", loaded)

    def test_json_account_list_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            dest = root / "targets.yaml"

            def run(argv):
                if argv[0] == "az":
                    return json.dumps([{"name": "prod", "id": ACCOUNT}])
                return ""

            with contextlib.redirect_stdout(io.StringIO()):
                code = onboard(path=dest, yes=True, home=home, run=run, probe=PROBE, endpoints=())
            self.assertEqual(code, 0)
            found = written(dest)
            self.assertEqual(list(found), ["this-machine"])
            assert_clean(self, dest.read_text())

    def test_a_raising_probe_still_saves_the_local_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            dest = root / "targets.yaml"

            def run(argv):
                raise RuntimeError("down")

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = onboard(path=dest, yes=True, home=home, run=run, probe=PROBE, endpoints=())
            self.assertEqual(code, 0, out.getvalue())
            found = written(dest)
            self.assertTrue(found["this-machine"]["verified"])
            self.assertNotIn("docker", found["this-machine"]["labels"])


class TestConfirm(unittest.TestCase):
    def test_without_yes_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "targets.yaml"
            home = Path(tmp) / "home"
            home.mkdir()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = onboard(
                    path=dest, describe=SAMPLE, yes=False, home=home,
                    run=lambda argv: "", probe=PROBE, endpoints=(),
                )
            self.assertEqual(code, 0)
            self.assertFalse(dest.exists())
            self.assertIn("win-box", out.getvalue())
            self.assertIn("verified=false", out.getvalue())
            self.assertIn("--yes", out.getvalue())
            self.assertNotIn("Wrote", out.getvalue())
            self.assertIn("Next:", out.getvalue())

    def test_description_does_not_replace_a_detected_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            (home / ".ssh").mkdir(parents=True)
            (home / ".ssh" / "config").write_text(
                f"Host dgx-spark\n    HostName {DOC_IP}\n"
            )
            dest = root / "targets.yaml"
            with contextlib.redirect_stdout(io.StringIO()):
                code = onboard(
                    path=dest, describe=SAMPLE, yes=True, home=home,
                    run=lambda argv: "", probe=PROBE, endpoints=(),
                )
            self.assertEqual(code, 0)
            found = written(dest)
            self.assertEqual(found["dgx-spark"]["labels"], {"source": "ssh"})
            self.assertNotIn("gpu", found["dgx-spark"]["capabilities"])
            self.assertEqual(found["win-box"]["type"], "windows-gpu")
            self.assertEqual(found["prod"]["labels"]["region"], "us-east-1")
            self.assertFalse(found["win-box"]["verified"])
            self.assertIn("pi-1", found)
            self.assertIn("pi-2", found)
            assert_clean(self, dest.read_text())

    def test_invalid_destination_is_left_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "targets.yaml"
            dest.write_text("targets: [\n")
            before = dest.read_text()
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = onboard(
                    path=dest, yes=True, home=Path(tmp), run=lambda argv: "",
                    probe=PROBE, endpoints=(),
                )
            self.assertEqual(code, 2)
            self.assertIn("not valid YAML", err.getvalue())
            self.assertEqual(dest.read_text(), before)

    def test_model_failure_falls_back_and_is_not_called_without_an_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "targets.yaml"
            home = Path(tmp) / "home"
            home.mkdir()

            def explode(text):
                raise RuntimeError("down")

            with contextlib.redirect_stdout(io.StringIO()):
                code = onboard(
                    path=dest, describe=SAMPLE, yes=True, home=home,
                    run=lambda argv: "", probe=PROBE,
                    endpoints=[{"host": "127.0.0.1", "port": 9, "kind": "vllm"}],
                    ask_model=explode,
                )
            self.assertEqual(code, 0)
            self.assertEqual(written(dest)["win-box"]["type"], "windows-gpu")

            other = Path(tmp) / "other.yaml"

            def refuse(text):
                raise AssertionError("model was called")

            with contextlib.redirect_stdout(io.StringIO()):
                code = onboard(
                    path=other, describe=SAMPLE, yes=True, home=home,
                    run=lambda argv: "", probe=PROBE, endpoints=(), ask_model=refuse,
                )
            self.assertEqual(code, 0)
            self.assertIn("win-box", written(other))

    def test_unverified_targets_do_not_block_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            work = root / "work"
            work.mkdir()
            dest = root / "targets.yaml"
            with contextlib.redirect_stdout(io.StringIO()):
                code = onboard(
                    path=dest, describe="two Pis", yes=True, home=home,
                    run=lambda argv: "", probe=PROBE, endpoints=(),
                )
            self.assertEqual(code, 0)
            self.assertFalse(written(dest)["pi-1"]["verified"])
            out, err = io.StringIO(), io.StringIO()
            old = os.getcwd()
            os.chdir(work)
            try:
                with patch.dict(os.environ, {"HOME": str(home), "GOLDENPATH_TARGETS": str(dest)}):
                    os.environ.pop("GOLDENPATH_POLICY", None)
                    with patch("sys.stdin", io.StringIO("")):
                        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                            init_code = main([
                                "init", "demo-agent", "--owner", "adam", "--output", str(work),
                            ])
            finally:
                os.chdir(old)
            self.assertEqual(init_code, 0, err.getvalue())
            self.assertIn("Next:", out.getvalue())
            project = work / "demo-agent"
            self.assertTrue((project / "config" / "project.yaml").is_file())
            self.assertFalse((project / "goldenpath.yaml").exists())
            self.assertFalse(written(dest)["pi-1"]["verified"])
            self.assertEqual(err.getvalue(), "")


class TestLoopback(unittest.TestCase):
    def test_scan_uses_loopback_ports_only(self):
        calls = []

        def connect(address, timeout):
            calls.append(address)
            raise OSError("closed")

        with patch("goldenpath.onboard.socket.create_connection", connect):
            self.assertEqual(loopback_endpoints(), [])
        self.assertEqual(calls, [("127.0.0.1", 11434), ("127.0.0.1", 8000)])

    def test_a_remote_host_and_a_key_are_not_sent(self):
        def boom(*args, **kwargs):
            raise AssertionError("request was sent")

        with patch("goldenpath.onboard.urllib.request.urlopen", boom):
            self.assertIsNone(ask_loopback(
                "two Pis", [{"host": DOC_IP, "port": 80, "kind": "vllm"}],
            ))
            self.assertIsNone(ask_loopback(
                f"key {ACCESS_KEY}", [{"host": "127.0.0.1", "port": 9, "kind": "ollama"}],
            ))

    def test_chat_response_adds_a_name_and_cannot_override(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                content = json.dumps([
                    {
                        "name": "mac-mini", "type": "local-mac", "host": "mac-mini",
                        "capabilities": {"gpu": False}, "labels": {"role": "always-on"},
                    },
                    {
                        "name": "win-box", "type": "pi", "host": DOC_IP,
                        "capabilities": {"gpu": False}, "labels": {},
                    },
                ])
                payload = json.dumps({
                    "choices": [{"message": {"content": content}}],
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, fmt, *args):
                return

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            found = ask_loopback(
                SAMPLE, [{"host": "127.0.0.1", "port": port, "kind": "vllm"}], timeout=2,
            )
        finally:
            server.server_close()
            thread.join(timeout=2)
        rows = {row["name"]: row for row in parse_description(SAMPLE, found)}
        self.assertEqual(rows["win-box"]["type"], "windows-gpu")
        self.assertEqual(rows["mac-mini"]["type"], "local-mac")
        assert_clean(self, str(rows))

    def test_closed_port_returns_none(self):
        self.assertIsNone(ask_loopback(
            "two Pis", [{"host": "127.0.0.1", "port": 1, "kind": "ollama"}], timeout=0.3,
        ))


class TestCli(unittest.TestCase):
    def test_onboard_yes_and_list_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            dest = root / "targets.yaml"
            out = io.StringIO()
            with patch("goldenpath.onboard.command_output", lambda argv, timeout=5: ""), \
                 patch("goldenpath.onboard.collect_probe", return_value=PROBE), \
                 patch("goldenpath.onboard.Path.home", return_value=home), \
                 patch("goldenpath.cli.loopback_endpoints", return_value=[]):
                with contextlib.redirect_stdout(out):
                    code = main([
                        "targets", "onboard", "--yes", "--file", str(dest),
                        "--describe", SAMPLE,
                    ])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn(f"Wrote {dest}", out.getvalue())
            self.assertIn("Next: goldenpath init my-agent", out.getvalue())
            found = written(dest)
            self.assertEqual(found["win-box"]["type"], "windows-gpu")
            self.assertTrue(found["this-machine"]["verified"])
            self.assertFalse(found["pi-1"]["verified"])
            assert_clean(self, dest.read_text())
            listed = io.StringIO()
            with contextlib.redirect_stdout(listed):
                self.assertEqual(main(["targets", "--file", str(dest)]), 0)
            self.assertIn("win-box", listed.getvalue())
            preview = root / "preview.yaml"
            preview_out = io.StringIO()
            with patch("goldenpath.onboard.command_output", lambda argv, timeout=5: ""), \
                 patch("goldenpath.onboard.collect_probe", return_value=PROBE), \
                 patch("goldenpath.onboard.Path.home", return_value=home), \
                 patch("goldenpath.cli.loopback_endpoints", return_value=[]):
                with contextlib.redirect_stdout(preview_out):
                    code = main(["targets", "onboard", "--file", str(preview)])
            self.assertEqual(code, 0)
            self.assertFalse(preview.exists())
            self.assertIn("--yes", preview_out.getvalue())


if __name__ == "__main__":
    unittest.main()
