import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.schema import validate_metadata
from goldenpath.generate import generate
from goldenpath.tags import format_tags
from goldenpath.cli import main

GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}

class TestSchema(unittest.TestCase):
    def test_good(self): self.assertEqual(validate_metadata(GOOD), [])
    def test_blank_rejected(self):
        self.assertTrue(any("owner" in e for e in validate_metadata({**GOOD,"owner":"  "})))
        self.assertTrue(any("cost_center" in e for e in validate_metadata({**GOOD,"cost_center":""})))
    def test_bad_env_and_template(self):
        errs = validate_metadata({**GOOD,"environment":"production","template":"web"})
        self.assertEqual(len(errs), 2)
    def test_bad_slug(self):
        self.assertTrue(validate_metadata({**GOOD,"name":"Churn Model!"}))

class TestGenerateAndTags(unittest.TestCase):
    def test_init_files_and_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d)/"churn-model"
            written = generate(GOOD, dest)
            for rel in ["README.md","pyproject.toml","config/project.yaml","Dockerfile",
                        ".github/workflows/ci.yml",".gitignore","src/churn_model/main.py",
                        "src/churn_model/tracking.py"]:
                self.assertIn(rel, written); self.assertTrue((dest/rel).exists())
            meta = yaml.safe_load((dest/"config/project.yaml").read_text())
            self.assertEqual(meta["cost_center"], "CC-1042")
            docker = (dest/"Dockerfile").read_text()
            self.assertIn('goldenpath.cost-center="CC-1042"', docker)
            self.assertIn("COPY config/ ./config/", docker)
            tracking = (dest/"src/churn_model/tracking.py").read_text()
            self.assertIn('tags["goldenpath:managed-by"] = "goldenpath"', tracking)
            ci = (dest/".github/workflows/ci.yml").read_text()
            self.assertIn("GOLDENPATH_NAME: churn-model", ci)
            self.assertIn("GOLDENPATH_TEMPLATE: ml-pipeline", ci)
            self.assertIn("GOLDENPATH_MANAGED_BY: goldenpath", ci)
    def test_refuses_nonempty(self):
        with tempfile.TemporaryDirectory() as d:
            generate(GOOD, Path(d)/"x")
            with self.assertRaises(FileExistsError): generate(GOOD, Path(d)/"x")
    def test_tag_formats(self):
        aws = json.loads(format_tags(GOOD,"aws"))
        self.assertIn({"Key":"goldenpath:owner","Value":"adam"}, aws)
        self.assertIn("goldenpath:environment=dev", format_tags(GOOD,"mlflow"))
        self.assertIn('LABEL goldenpath.project="churn"', format_tags(GOOD,"docker"))
        k8s = format_tags(GOOD,"k8s")
        self.assertIn("goldenpath/name: churn-model", k8s)
        self.assertIn("goldenpath/cost-center: CC-1042", k8s)
        self.assertNotIn("app.kubernetes.io/name", k8s)
        mailed = format_tags({**GOOD, "owner": "adam@example.com"}, "k8s")
        self.assertIn("goldenpath/owner: adam-example.com", mailed)

class TestCLI(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","demo-agent","--owner","adam","--cost-center","CC-1",
                       "--environment","sandbox","--template","agent","--output",d])
            self.assertEqual(rc, 0)
            proj = str(Path(d)/"demo-agent")
            self.assertEqual(main(["validate",proj]), 0)
            self.assertEqual(main(["tags",proj,"--format","k8s"]), 0)
    def test_init_rejects_missing_owner_noninteractive(self):
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","x-proj","--cost-center","CC-1","--environment","dev","--output",d])
            self.assertEqual(rc, 2)
    def test_init_rejects_blank_cost_center_noninteractive(self):
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","x-proj","--owner","adam","--cost-center"," ","--environment","dev","--output",d])
            self.assertEqual(rc, 2)

if __name__ == "__main__":
    unittest.main()
