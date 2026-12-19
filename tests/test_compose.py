"""Composition check. Reads pins and writes nothing. No cloud calls."""
import contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.cli import main
from goldenpath.compose import validate_composition

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "goldenpath.yaml"
META = {
    "name": "helper", "owner": "adam", "project": "helper",
    "cost_center": "personal", "environment": "dev", "template": "agent",
}
PROFILES = {
    "dev": {"account": "example", "region": "us-east-1", "network": "default"},
}


def _load_example():
    return yaml.safe_load(EXAMPLE.read_text())


def _module(root, name, **overrides):
    body = {
        "name": name,
        "version": "0.1.0",
        "engine": "terraform",
        "inputs": {},
        "outputs": {"out": {"required": False, "description": "An output"}},
        "requires": [],
        "required_metadata": ["name", "owner", "project", "cost_center", "environment"],
        "capabilities": ["edge"],
        "cost_drivers": ["minutes"],
        "infra": "infra",
    }
    body.update(overrides)
    dest = Path(root) / name
    dest.mkdir(parents=True)
    (dest / "module.yaml").write_text(yaml.safe_dump(body, sort_keys=False))
    return dest


def _errors(data, composition_dir=".", modules_root=None):
    errors, selected = validate_composition(
        data, composition_dir=composition_dir, modules_root=modules_root,
    )
    return errors, selected


class TestCompose(unittest.TestCase):
    def setUp(self):
        self._policy = os.environ.pop("GOLDENPATH_POLICY", None)

    def tearDown(self):
        if self._policy is not None:
            os.environ["GOLDENPATH_POLICY"] = self._policy

    def test_example_composition_passes(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["compose", str(EXAMPLE)])
        text = out.getvalue()
        self.assertEqual(code, 0, text)
        self.assertIn("OK: agent-service", text)
        self.assertIn("ci-pipeline 0.1.0", text)
        self.assertIn("container-service 0.1.0", text)
        self.assertIn("profiles: dev, uat, prod", text)
        self.assertIn("Infra is not generated yet.", text)

    def test_compose_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "goldenpath.yaml"
            dest.write_text(EXAMPLE.read_text())
            before = sorted(p.name for p in Path(d).iterdir())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["compose", d])
            after = sorted(p.name for p in Path(d).iterdir())
            self.assertEqual(code, 0, out.getvalue())
            self.assertEqual(before, after)
            self.assertFalse(any(Path(d).rglob("*.tf")))

    def test_missing_file_exits_2(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stderr(err):
                code = main(["compose", str(Path(d) / "goldenpath.yaml")])
        self.assertEqual(code, 2)
        self.assertIn("not found", err.getvalue())

    def test_invalid_yaml_exits_2(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "goldenpath.yaml"
            path.write_text(":\n  - [")
            with contextlib.redirect_stderr(err):
                code = main(["compose", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("not valid YAML", err.getvalue())

    def test_unpinned_version_fails(self):
        data = _load_example()
        data["modules"][0]["version"] = "latest"
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, ["ci-pipeline version is not pinned"])

    def test_yaml_float_version_is_not_pinned(self):
        data = _load_example()
        data["modules"][0]["version"] = 0.1
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, ["ci-pipeline version is not pinned"])

    def test_version_mismatch_fails(self):
        data = _load_example()
        data["modules"][0]["version"] = "9.9.9"
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(
            errors, ["ci-pipeline is pinned to 9.9.9 but the module is 0.1.0"],
        )

    def test_missing_required_input_fails(self):
        data = _load_example()
        data["modules"][1].pop("inputs", None)
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, ["container-service input port is required"])

    def test_blank_owner_fails(self):
        data = _load_example()
        data["metadata"]["owner"] = " "
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertIn("owner is required and must not be blank", errors)

    def test_missing_dependency_fails(self):
        with tempfile.TemporaryDirectory() as d:
            _module(d, "edge", requires=["network"])
            data = {"metadata": dict(META), "profiles": PROFILES,
                    "modules": [{"name": "edge", "version": "0.1.0"}]}
            errors, _ = _errors(data, d, modules_root=d)
        self.assertEqual(
            errors, ["edge requires network, which is not in this composition"],
        )

    def test_extra_required_metadata_fails(self):
        with tempfile.TemporaryDirectory() as d:
            fields = ["name", "owner", "project", "cost_center", "environment", "team"]
            _module(d, "edge", required_metadata=fields)
            data = {"metadata": dict(META), "profiles": PROFILES,
                    "modules": [{"name": "edge", "version": "0.1.0"}]}
            errors, _ = _errors(data, d, modules_root=d)
        self.assertEqual(errors, ["edge requires metadata team"])

    def test_secret_key_and_akia_value_are_refused(self):
        data = _load_example()
        data["password"] = "nope"
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, ["composition refuses to store password"])
        data = _load_example()
        data["metadata"]["description"] = "AKIATESTVALUE"
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, ["composition refuses a secret value"])

    def test_recipe_only_inherits_the_port(self):
        data = _load_example()
        del data["modules"]
        errors, selected = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, [])
        service = next(item for item in selected if item["name"] == "container-service")
        self.assertEqual(service["provided"]["port"], "8080")

    def test_ci_module_alone_is_allowed(self):
        data = _load_example()
        data["modules"] = [{"name": "ci-pipeline", "version": "0.1.0"}]
        errors, selected = _errors(data, EXAMPLE.parent)
        self.assertEqual(errors, [])
        self.assertEqual([item["name"] for item in selected], ["ci-pipeline"])

    def test_module_outside_the_recipe_fails(self):
        with tempfile.TemporaryDirectory() as d:
            _module(d, "edge")
            data = _load_example()
            data["modules"].append({"name": "edge", "version": "0.1.0"})
            errors, _ = _errors(data, EXAMPLE.parent, modules_root=d)
        self.assertEqual(errors, ["edge is not in recipe agent-service"])

    def test_path_must_stay_inside_the_composition(self):
        data = _load_example()
        data["modules"][0]["path"] = "../modules/ci-pipeline"
        errors, _ = _errors(data, EXAMPLE.parent)
        self.assertEqual(
            errors, ["ci-pipeline path must stay inside the composition directory"],
        )

    def test_other_engines_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            _module(d, "edge", engine="pulumi")
            data = {"metadata": dict(META), "profiles": PROFILES,
                    "modules": [{"name": "edge", "version": "0.1.0"}]}
            errors, _ = _errors(data, d, modules_root=d)
        self.assertEqual(
            errors, ["edge engine 'pulumi' is not available; this version uses terraform"],
        )

    def test_modules_are_required_without_a_recipe(self):
        errors, _ = _errors({"metadata": dict(META), "profiles": PROFILES})
        self.assertEqual(errors, ["modules are required when no recipe is set"])

    def test_init_does_not_create_goldenpath_yaml(self):
        with tempfile.TemporaryDirectory() as d:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["init", "helper", "--owner", "adam", "--output", d])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            project = Path(d) / "helper"
            self.assertTrue((project / "config" / "project.yaml").is_file())
            self.assertFalse((project / "goldenpath.yaml").exists())
            with contextlib.redirect_stderr(err):
                code = main(["compose", str(project)])
            self.assertEqual(code, 2)
            self.assertIn("not found", err.getvalue())

    def test_help_lists_compose(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stdout(buf):
                main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("compose", buf.getvalue())
        self.assertIn("pinned modules", buf.getvalue())
        sub = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stdout(sub):
                main(["compose", "--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("goldenpath.yaml", sub.getvalue())


if __name__ == "__main__":
    unittest.main()
