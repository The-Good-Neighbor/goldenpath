"""Local web UI. Pages call the CLI functions and stay on loopback."""
import os, threading, urllib.request, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.ui import UI, ThreadingHTTPServer, _handler

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "targets.yaml"
GIB = 1024 ** 3

def _form(ui, **fields):
    data = {"token": [ui.token]}
    for key, value in fields.items():
        data[key] = [value]
    return data

class TestUI(unittest.TestCase):
    def setUp(self):
        self._policy = os.environ.pop("GOLDENPATH_POLICY", None)

    def tearDown(self):
        if self._policy is not None:
            os.environ["GOLDENPATH_POLICY"] = self._policy

    def test_pages_have_one_next_action_and_create_edits_and_runs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            ui = UI(root)
            status, _headers, home = ui.handle("GET", "/", {})
            self.assertEqual(status, 200)
            self.assertEqual(home.count('class="next"'), 1)
            self.assertIn("Next: create a project.", home)
            status, _headers, new = ui.handle("GET", "/new", {})
            self.assertIn("Next: create the project.", new)
            self.assertEqual(new.count('class="next"'), 1)
            status, headers, _body = ui.handle("POST", "/new", _form(
                ui, name="demo-agent", owner="ada", cost_center="personal",
                environment="dev", template="agent",
            ))
            self.assertEqual(status, 303)
            self.assertEqual(headers["Location"], "/p/demo-agent")
            project = root / "demo-agent"
            self.assertTrue((project / "config" / "project.yaml").is_file())
            meta_path = project / "config" / "project.yaml"
            meta = yaml.safe_load(meta_path.read_text())
            _status, _headers, page = ui.handle("GET", "/p/demo-agent", {})
            self.assertEqual(page.count('class="next"'), 1)
            self.assertIn("Next: run this project.", page)
            meta["team"] = "platform"
            meta["description"] = '"><script>'
            meta_path.write_text(yaml.safe_dump(meta, sort_keys=False))
            _status, _headers, dirty = ui.handle("GET", "/p/demo-agent", {})
            self.assertEqual(dirty.count('class="next"'), 1)
            self.assertNotIn("<script>", dirty)
            self.assertIn("&lt;script&gt;", dirty)
            self.assertIn("Next: update the generated files.", dirty)
            ui.handle("POST", "/p/demo-agent/save", _form(
                ui, name="demo-agent", owner="ada", project="demo-agent",
                cost_center="personal", environment="dev", template="agent",
                description="kept",
            ))
            saved = yaml.safe_load(meta_path.read_text())
            self.assertEqual(saved["description"], "kept")
            self.assertEqual(saved["team"], "platform")
            docker = (project / "Dockerfile").read_text().replace(
                'goldenpath.owner="ada"', 'goldenpath.owner="nope"',
            )
            (project / "Dockerfile").write_text(docker)
            _status, _headers, drifted = ui.handle("GET", "/p/demo-agent", {})
            self.assertIn("Next: update the generated files.", drifted)
            ui.handle("POST", "/p/demo-agent/fix", _form(ui))
            self.assertIn('goldenpath.owner="ada"', (project / "Dockerfile").read_text())
            main_py = project / "src" / "demo_agent" / "main.py"
            main_py.write_text("import sys\nprint('marker-from-run')\nsys.stderr.write('marker-err\\n')\n")
            _status, _headers, ran = ui.handle("POST", "/p/demo-agent/run", _form(ui))
            self.assertIn("marker-from-run", ran)
            self.assertIn("marker-err", ran)
            self.assertIn("Next: show the deploy plan.", ran)
            with patch("goldenpath.deploy._docker", side_effect=AssertionError("docker")):
                _status, _headers, plan = ui.handle("POST", "/p/demo-agent/deploy", _form(ui))
            self.assertIn("dry-run: no resources will be created", plan)
            self.assertIn("Next: run this project.", plan)

    def test_bad_token_writes_nothing_and_escape_hatches_fail(self):
        with tempfile.TemporaryDirectory() as d:
            ui = UI(d)
            status, _headers, body = ui.handle("POST", "/new", {"name": ["x-proj"], "token": ["nope"]})
            self.assertEqual(status, 400)
            self.assertIn("Next: reload the page and try again.", body)
            self.assertFalse((Path(d) / "x-proj").exists())
            for path in ("/p/..", "/p/%2e%2e", "/p/no-such"):
                status, _headers, _body = ui.handle("GET", path, {})
                self.assertEqual(status, 404, path)

    def test_targets_page_lists_and_discover_merges(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            work = Path(d) / "work"
            home.mkdir()
            work.mkdir()
            ui = UI(work)
            saved = os.environ.pop("GOLDENPATH_TARGETS", None)
            old = os.getcwd()
            probe = {
                "hostname": "laptop", "system": "Linux", "machine": "x86_64",
                "memory_bytes": 8 * GIB, "nvidia_smi": "",
            }
            try:
                os.chdir(work)
                with patch.dict(os.environ, {"HOME": str(home), "GOLDENPATH_TARGETS": str(EXAMPLE)}):
                    _status, _headers, page = ui.handle("GET", "/targets", {})
                self.assertEqual(page.count('class="next"'), 1)
                self.assertIn("Next: record this machine.", page)
                self.assertIn("mac-studio", page)
                with patch.dict(os.environ, {"HOME": str(home)}), \
                     patch("goldenpath.probe.collect_probe", return_value=probe):
                    _status, _headers, recorded = ui.handle("POST", "/targets/discover", _form(ui))
                self.assertIn("laptop", recorded)
                self.assertIn("Next: record this machine.", recorded)
                dest = home / ".config" / "goldenpath" / "targets.yaml"
                self.assertTrue(dest.is_file())
                self.assertNotIn("192.168", dest.read_text())
            finally:
                os.chdir(old)
                if saved is not None:
                    os.environ["GOLDENPATH_TARGETS"] = saved

    def test_server_is_loopback_only(self):
        with tempfile.TemporaryDirectory() as d:
            ui = UI(d)
            server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(ui))
            self.assertEqual(server.server_address[0], "127.0.0.1")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_address[1]
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/new") as resp:
                    body = resp.read().decode()
                self.assertEqual(resp.status, 200)
                self.assertIn("Next: create the project.", body)
                token = body.split('name="token" value="', 1)[1].split('"', 1)[0]
                data = urlencode({
                    "token": token, "name": "demo-agent", "owner": "ada",
                    "cost_center": "personal", "environment": "dev", "template": "agent",
                }).encode()
                class _NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, req, fp, code, msg, headers, newurl):
                        return None
                opener = urllib.request.build_opener(_NoRedirect)
                try:
                    opener.open(urllib.request.Request(
                        f"http://127.0.0.1:{port}/new", data=data,
                    ))
                    self.fail("expected redirect")
                except urllib.error.HTTPError as exc:
                    self.assertEqual(exc.code, 303)
                    self.assertTrue(exc.headers["Location"].endswith("/p/demo-agent"))
                self.assertTrue((Path(d) / "demo-agent" / "config" / "project.yaml").is_file())
            finally:
                server.shutdown()
                server.server_close()

    def test_help_lists_ui(self):
        buf = __import__("io").StringIO()
        with self.assertRaises(SystemExit) as caught:
            with __import__("contextlib").redirect_stdout(buf):
                main(["ui", "--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("--port", buf.getvalue())
        self.assertIn("--root", buf.getvalue())

if __name__ == "__main__":
    unittest.main()
