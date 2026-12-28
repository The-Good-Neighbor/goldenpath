"""Rendered MLflow hooks. The goldenpath package itself does not import mlflow."""
import re, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from goldenpath.generate import generate
from goldenpath.tags import tag_map

GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}

def _tag_keys(text):
    fields = re.search(r"for k in\s*\(([^)]*)\)", text)
    names = re.findall(r'"([a-z_]+)"', fields.group(1))
    keys = {f"goldenpath:{name.replace('_', '-')}" for name in names}
    keys.update(re.findall(r'"(goldenpath:[a-z0-9-]+)"', text))
    return keys

class TestMLflowTemplates(unittest.TestCase):
    def test_core_does_not_import_mlflow(self):
        root = Path(__file__).resolve().parents[1] / "goldenpath"
        for path in root.glob("*.py"):
            self.assertNotIn("import mlflow", path.read_text(), path.name)

    def test_tracking_tag_keys_match_tag_map(self):
        expected = set(tag_map(GOOD))
        for template in ("ml-pipeline", "agent", "data-pipeline", "eval", "train"):
            meta = {**GOOD, "template": template}
            with tempfile.TemporaryDirectory() as d:
                dest = Path(d) / meta["name"]
                generate(meta, dest)
                text = (dest / "src" / "churn_model" / "tracking.py").read_text()
            self.assertEqual(_tag_keys(text), expected, template)
            self.assertIn('TEMPLATE_VERSION = "0.1.0"', text)
            self.assertIn('MLFLOW_TRACKING_URI', text)
            self.assertIn('file:./mlruns', text)
            self.assertIn('MLFLOW_ALLOW_FILE_STORE', text)
            self.assertIn('log_param("git_commit"', text)
            self.assertIn('log_param("template"', text)
            self.assertIn('log_param("template_version"', text)

    def test_entrypoints_log_a_real_payload(self):
        expects = {
            "agent": 'log_param("example_input", "hello")',
            "data-pipeline": 'log_metric("rows_out", 3)',
        }
        for template, snippet in expects.items():
            meta = {**GOOD, "template": template}
            with tempfile.TemporaryDirectory() as d:
                dest = Path(d) / meta["name"]
                generate(meta, dest)
                text = (dest / "src" / "churn_model" / "main.py").read_text()
                self.assertIn("config/entry.local", (dest / ".gitignore").read_text(), template)
            self.assertIn(snippet, text, template)
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            text = (dest / "src" / "churn_model" / "main.py").read_text()
            self.assertIn('sys.stdout.write(proc.stdout or "")', text)
            self.assertNotIn("accuracy", text)
            self.assertNotIn("import mlflow", text)
            ignore = (dest / ".gitignore").read_text()
            self.assertIn("records/", ignore)
            self.assertIn("config/entry.local", ignore)

if __name__ == "__main__":
    unittest.main()
