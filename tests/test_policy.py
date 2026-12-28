import contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from goldenpath.cli import main
from goldenpath.generate import generate
from goldenpath.policy import enforce_policy, load_policy
from goldenpath.schema import validate_metadata

GOOD = {"name":"churn-model","owner":"adam","project":"churn",
        "cost_center":"CC-1042","environment":"dev","template":"ml-pipeline"}
ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "org-policy.yaml"
PACK = ROOT / "examples" / "packs" / "example-org"

class TestPolicy(unittest.TestCase):
    def test_no_policy_keeps_current_behavior(self):
        self.assertEqual(validate_metadata(GOOD), [])
        self.assertEqual(enforce_policy(GOOD, None), [])
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            saved = os.environ.pop("GOLDENPATH_POLICY", None)
            try:
                self.assertEqual(main(["validate", str(dest)]), 0)
                self.assertEqual(main(["init", "plain", "--owner", "adam", "--cost-center", "freeform",
                                       "--environment", "dev", "--output", d]), 0)
            finally:
                if saved is not None:
                    os.environ["GOLDENPATH_POLICY"] = saved

    def test_allowlist_pass_and_fail_names_the_rule(self):
        policy = load_policy(EXAMPLE)
        missing = enforce_policy(GOOD, policy)
        self.assertTrue(any("team is required by rule required_fields" in e for e in missing))
        blocked = enforce_policy({**GOOD, "team": "platform", "cost_center": "nope"}, policy)
        self.assertTrue(any("violates rule cost_center_allow" in e for e in blocked))
        self.assertEqual(enforce_policy({**GOOD, "team": "platform"}, policy), [])
        limited = enforce_policy({**GOOD, "team": "platform", "environment": "sandbox"}, policy)
        self.assertTrue(any("violates rule environments" in e for e in limited))

    def test_init_and_validate_cite_the_rule(self):
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["init", "x-proj", "--owner", "adam", "--cost-center", "nope",
                             "--environment", "dev", "--policy", str(EXAMPLE), "--output", d])
            self.assertEqual(code, 2)
            self.assertIn("cost_center_allow", err.getvalue())
            self.assertFalse((Path(d) / "x-proj").exists())
            dest = Path(d) / "churn-model"
            generate({**GOOD, "team": "platform"}, dest)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["validate", str(dest), "--policy", str(EXAMPLE)])
            self.assertEqual(code, 0, err.getvalue())
            text = (dest / "config" / "project.yaml").read_text().replace("CC-1042", "nope")
            (dest / "config" / "project.yaml").write_text(text)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["validate", str(dest), "--policy", str(EXAMPLE)])
            self.assertEqual(code, 1)
            self.assertIn("violates rule cost_center_allow", err.getvalue())

    def test_prod_only_narrows_environments_and_copies_no_template(self):
        org = load_policy(PACK / "policy.yaml")
        prod = load_policy(PACK / "prod-only.yaml")
        example = load_policy(EXAMPLE)
        self.assertEqual(org, example)
        self.assertEqual(prod["name"], "example-org")
        for key, value in org.items():
            if key == "environments":
                continue
            self.assertEqual(prod[key], value)
        self.assertEqual(prod["project_allow"], r"^[a-z][a-z0-9-]{1,40}$")
        self.assertEqual(prod["environments"], ["prod"])
        self.assertEqual(set(prod) - {"environments"}, set(org) - {"environments"})
        allowed = {**GOOD, "team": "platform", "environment": "prod"}
        self.assertEqual(enforce_policy(allowed, prod), [])
        blocked = enforce_policy({**GOOD, "team": "platform"}, prod)
        self.assertTrue(any("violates rule environments (example-org)" in e for e in blocked))
        self.assertEqual(
            (PACK / "templates.txt").read_text().split(),
            ["ml-pipeline", "agent", "data-pipeline"],
        )
        self.assertNotIn("eval", org["templates"])
        self.assertNotIn("compare", org["templates"])
        self.assertNotIn("train", org["templates"])
        self.assertEqual(list(PACK.rglob("template.yaml")), [])

if __name__ == "__main__":
    unittest.main()
