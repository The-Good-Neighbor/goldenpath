import contextlib, io, json, os, sys, tempfile, unittest
from unittest.mock import patch
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.schema import validate_metadata
from goldenpath.port import plan_port
from goldenpath.generate import generate
from goldenpath.tags import format_tags, grafana_panel
from goldenpath.cli import main
from goldenpath.templates import TemplateError, render_text, template_names, validate_manifest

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
    def test_template_stamp_is_optional_sha256(self):
        self.assertEqual(validate_metadata(GOOD), [])
        self.assertEqual(validate_metadata({**GOOD, "template_stamp": "ab" * 32}), [])
        self.assertTrue(any("template_stamp" in e for e in validate_metadata({**GOOD, "template_stamp": "nope"})))

    def test_template_stamp_follows_the_template_not_the_project(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first = root / "churn-model"
            second = root / "other-model"
            generate(GOOD, first)
            generate({**GOOD, "name": "other-model", "project": "other", "owner": "ada"}, second)
            one = yaml.safe_load((first / "config" / "project.yaml").read_text())
            two = yaml.safe_load((second / "config" / "project.yaml").read_text())
            self.assertEqual(one["template_stamp"], two["template_stamp"])
            self.assertRegex(one["template_stamp"], r"^[0-9a-f]{64}$")
            main_py = next((first / "src").rglob("main.py"))
            main_py.write_text(main_py.read_text() + "\n# edited\n")
            again = yaml.safe_load((first / "config" / "project.yaml").read_text())
            self.assertEqual(again["template_stamp"], one["template_stamp"])
            home = root / "home"
            widget = home / ".config" / "goldenpath" / "templates" / "demo-widget"
            widget.mkdir(parents=True)
            (widget / "template.yaml").write_text(
                "name: demo-widget\ndescription: x\nvariables:\n  name: {}\nfiles:\n"
                "  - src: hello.txt\n    dest: hello.txt\n"
                "  - dest: config/project.yaml\n    render: metadata\n"
            )
            (widget / "hello.txt").write_text("one\n")
            stamped = {**GOOD, "template": "demo-widget"}
            left = root / "left"
            generate(stamped, left, home=home)
            left_stamp = yaml.safe_load((left / "config" / "project.yaml").read_text())["template_stamp"]
            (widget / "hello.txt").write_text("two\n")
            right = root / "right"
            generate(stamped, right, home=home)
            right_stamp = yaml.safe_load((right / "config" / "project.yaml").read_text())["template_stamp"]
            self.assertNotEqual(left_stamp, right_stamp)
            self.assertNotEqual(left_stamp, one["template_stamp"])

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
            self.assertIn('CMD ["python","-m","churn_model.main"]', docker)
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
        prom = format_tags(GOOD, "prometheus")
        self.assertIn("goldenpath_cost_center=CC-1042", prom)
        self.assertIn("goldenpath_managed_by=goldenpath", prom)
        self.assertNotIn("goldenpath_compute_target", prom)
        self.assertIn("goldenpath_compute_target=rtx4070",
                      format_tags({**GOOD, "compute_target": "rtx4070"}, "prometheus"))
        panel = grafana_panel()
        self.assertIn("sum by (goldenpath_cost_center) (SERIES)", panel)
        self.assertNotIn("rate(", panel)
        self.assertNotIn("goldenpath_cost{", panel)

class TestCLI(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","demo-agent","--owner","adam","--cost-center","CC-1",
                       "--environment","sandbox","--template","agent","--output",d])
            self.assertEqual(rc, 0)
            proj = str(Path(d)/"demo-agent")
            self.assertEqual(main(["validate",proj]), 0)
            self.assertEqual(main(["tags",proj,"--format","k8s"]), 0)
    def test_cost_prints_labels_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate(GOOD, dest)
            before = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["cost", str(dest)])
            after = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
            text = out.getvalue()
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(before, after)
            self.assertIn("goldenpath_name=churn-model", text)
            self.assertIn("goldenpath_project=churn", text)
            self.assertIn("goldenpath_owner=adam", text)
            self.assertIn("goldenpath_cost_center=CC-1042", text)
            self.assertIn("goldenpath_environment=dev", text)
            self.assertIn("goldenpath_template=ml-pipeline", text)
            self.assertIn("goldenpath_managed_by=goldenpath", text)
            self.assertIn("sum by (goldenpath_cost_center) (SERIES)", text)
            self.assertNotIn("rate(", text)
            self.assertNotIn("goldenpath_compute_target", text)
            yaml_path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(yaml_path.read_text())
            meta["environment"] = "production"
            yaml_path.write_text(yaml.safe_dump(meta))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["cost", str(dest)])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("environment", err.getvalue())
            missing = io.StringIO()
            with contextlib.redirect_stderr(missing):
                code = main(["cost", str(Path(d) / "absent")])
            self.assertEqual(code, 2, missing.getvalue())
            self.assertIn("not found", missing.getvalue())
    def test_catalog_prints_a_component_and_writes_only_with_write(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "churn-model"
            generate({**GOOD, "compute_target": "rtx4070"}, dest)
            yaml_path = dest / "config" / "project.yaml"
            before = yaml_path.read_text()
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["catalog", str(dest)])
            text = out.getvalue()
            self.assertEqual(code, 0, err.getvalue())
            self.assertFalse((dest / "catalog-info.yaml").exists())
            self.assertEqual(yaml_path.read_text(), before)
            self.assertIn("apiVersion: backstage.io/v1alpha1", text)
            self.assertIn("kind: Component", text)
            self.assertIn("name: churn-model", text)
            self.assertIn("goldenpath_cost_center: CC-1042", text)
            self.assertIn("goldenpath_template: ml-pipeline", text)
            self.assertIn("goldenpath_compute_target: rtx4070", text)
            self.assertIn("lifecycle: dev", text)
            self.assertIn("owner: adam", text)
            self.assertNotIn("CC_1042", text)
            self.assertNotIn("ml_pipeline", text)
            self.assertNotIn("apiVersion: v1\n", text)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["catalog", str(dest), "--write"])
            self.assertEqual(code, 0, err.getvalue())
            written = (dest / "catalog-info.yaml").read_text()
            self.assertEqual(written, out.getvalue())
            self.assertEqual(yaml_path.read_text(), before)
            meta = yaml.safe_load(before)
            meta["environment"] = "production"
            yaml_path.write_text(yaml.safe_dump(meta))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["catalog", str(dest), "--write"])
            self.assertEqual(code, 1, err.getvalue())
            self.assertIn("environment", err.getvalue())
            self.assertEqual((dest / "catalog-info.yaml").read_text(), written)
            missing = io.StringIO()
            with contextlib.redirect_stderr(missing):
                code = main(["catalog", str(Path(d) / "absent")])
            self.assertEqual(code, 2, missing.getvalue())
            self.assertIn("not found", missing.getvalue())

    def test_report_prints_each_path_and_writes_nothing(self):
        policy = "name: example-org\nenvironments: [dev, staging, prod]\n"
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            plain = root / "plain"
            limited = root / "limited"
            generate(GOOD, plain)
            generate({**GOOD, "environment": "test"}, limited)
            (limited / "goldenpath-policy.yaml").write_text(policy)
            versioned = plain / "config" / "project.yaml"
            meta = yaml.safe_load(versioned.read_text())
            meta["template_version"] = "0.1.0"
            versioned.write_text(yaml.safe_dump(meta))
            stamp = meta["template_stamp"]
            limited_stamp = yaml.safe_load(
                (limited / "config" / "project.yaml").read_text()
            )["template_stamp"]
            self.assertEqual(stamp, limited_stamp)
            before = {
                path: path.read_bytes()
                for path in root.rglob("*")
                if path.is_file()
            }
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"GOLDENPATH_POLICY": ""}):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["report", str(plain), str(limited)])
            after = {
                path: path.read_bytes()
                for path in root.rglob("*")
                if path.is_file()
            }
            self.assertEqual(before, after)
            self.assertEqual(code, 1, err.getvalue())
            self.assertEqual(err.getvalue(), "")
            first = "\n".join([
                "path: " + str(plain),
                "name: churn-model",
                "project: churn",
                "owner: adam",
                "cost_center: CC-1042",
                "environment: dev",
                "template: ml-pipeline",
                "template_version: 0.1.0",
                "template_stamp: " + stamp,
                "policy: none",
            ])
            second = "\n".join([
                "path: " + str(limited),
                "name: churn-model",
                "project: churn",
                "owner: adam",
                "cost_center: CC-1042",
                "environment: test",
                "template: ml-pipeline",
                "template_stamp: " + stamp,
                "environment 'test' violates rule environments (example-org): allowed dev, staging, prod",
            ])
            self.assertEqual(out.getvalue(), first + "\n\n" + second + "\n")
            self.assertNotIn("template_hash", out.getvalue())
            bare = yaml.safe_load(versioned.read_text())
            del bare["template_version"]
            versioned.write_text(yaml.safe_dump(bare))
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"GOLDENPATH_POLICY": ""}):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["report", str(plain)])
            self.assertEqual(code, 0, err.getvalue())
            self.assertNotIn("template_version", out.getvalue())
            self.assertIn("policy: none", out.getvalue())
            broken = root / "broken"
            generate(GOOD, broken)
            bad = broken / "config" / "project.yaml"
            bad_meta = yaml.safe_load(bad.read_text())
            bad_meta["environment"] = "production"
            bad.write_text(yaml.safe_dump(bad_meta))
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"GOLDENPATH_POLICY": ""}):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["report", str(plain), str(broken), str(root / "absent")])
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("name: churn-model", out.getvalue())
            self.assertIn("policy: none", out.getvalue())
            self.assertNotIn("production", out.getvalue())
            self.assertIn("production", err.getvalue())
            self.assertIn("not found", err.getvalue())
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"GOLDENPATH_POLICY": ""}):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["report", str(root)])
            self.assertEqual(code, 2, err.getvalue())
            self.assertEqual(out.getvalue(), "")
            self.assertIn("not found", err.getvalue())
            allowed = root / "allow.yaml"
            allowed.write_text(policy)
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"GOLDENPATH_POLICY": ""}):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["report", str(plain), "--policy", str(allowed)])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("policy: ok", out.getvalue())
            self.assertNotIn("policy: none", out.getvalue())

    def test_init_omitted_fields_use_defaults(self):
        from goldenpath.defaults import default_owner
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","x-proj","--output",d])
            self.assertEqual(rc, 0)
            meta = yaml.safe_load((Path(d)/"x-proj"/"config"/"project.yaml").read_text())
            self.assertEqual(meta["owner"], default_owner())
            self.assertEqual(meta["cost_center"], "personal")
            self.assertEqual(meta["environment"], "dev")
            self.assertEqual(meta["template"], "agent")
            self.assertEqual(meta["project"], "x-proj")
    def test_init_rejects_blank_owner(self):
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","x-proj","--owner"," ","--output",d])
            self.assertEqual(rc, 2)
            self.assertFalse((Path(d)/"x-proj").exists())
    def test_init_rejects_blank_cost_center_noninteractive(self):
        with tempfile.TemporaryDirectory() as d:
            rc = main(["init","x-proj","--owner","adam","--cost-center"," ","--environment","dev","--output",d])
            self.assertEqual(rc, 2)

class TestTemplates(unittest.TestCase):
    def test_discovery_and_help(self):
        self.assertEqual(
            template_names()[:6],
            ["ml-pipeline", "agent", "data-pipeline", "eval", "compare", "train"],
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as caught:
                main(["init", "--help"])
        self.assertEqual(caught.exception.code, 0)
        text = buf.getvalue()
        for name in ("ml-pipeline", "agent", "data-pipeline", "eval", "compare", "train"):
            self.assertIn(name, text)

    def test_placeholder_and_manifest(self):
        self.assertEqual(render_text("{{cost_center}}", {"cost_center": "CC-1"}), "CC-1")
        with self.assertRaises(TemplateError):
            render_text("{{nope}}", {})
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "broken"
            bad.mkdir()
            (bad / "template.yaml").write_text("name: other\ndescription: x\nvariables: {}\nfiles: []\n")
            errs = validate_manifest(bad)
            self.assertTrue(any("name" in e for e in errs))
            self.assertTrue(any("files" in e for e in errs))

    def test_unknown_template(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(TemplateError):
                generate({**GOOD, "template": "no-such"}, Path(d) / "x")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                main(["init", "x-proj", "--owner", "adam", "--cost-center", "CC-1",
                      "--environment", "dev", "--template", "no-such"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("no-such", err.getvalue())

    def test_user_template_without_code_change(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".config" / "goldenpath" / "templates" / "demo-widget"
            root.mkdir(parents=True)
            (root / "template.yaml").write_text(
                "name: demo-widget\n"
                "description: A tiny extra template.\n"
                "variables:\n"
                "  name: {}\n"
                "  shout:\n"
                "    default: hi\n"
                "files:\n"
                "  - src: hello.txt.tpl\n"
                "    dest: hello.txt\n"
            )
            (root / "hello.txt.tpl").write_text("{{name}} {{shout}}\n")
            with patch("goldenpath.templates.Path.home", return_value=Path(home)):
                self.assertIn("demo-widget", template_names())
                parent = Path(home) / "out"
                rc = main(["init", "widget", "--owner", "adam", "--cost-center", "CC-1",
                           "--environment", "dev", "--template", "demo-widget",
                           "--output", str(parent)])
                self.assertEqual(rc, 0)
                self.assertEqual((parent / "widget" / "hello.txt").read_text(), "widget hi\n")
                self.assertEqual(main(["validate", str(parent / "widget")]), 2)

    def test_invalid_user_manifest_is_loud(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".config" / "goldenpath" / "templates" / "bad-one"
            root.mkdir(parents=True)
            (root / "template.yaml").write_text(
                "name: bad-one\ndescription: broken\nvariables: {}\nfiles: []\n"
            )
            with patch("goldenpath.templates.Path.home", return_value=Path(home)):
                with self.assertRaises(TemplateError):
                    template_names()

LAKE = {"name": "equities_lake", "host": "local-mac",
        "path": "~/data/equities/equities.sqlite"}
CPU_JOB = {"device_class": "cpu", "data": [LAKE]}
RTX = {"name": "windows-gpu", "host": "rtx4070",
       "capabilities": {"gpu": True, "gpu_memory_gb": 12, "arch": "x86_64"}}
MAC = {"name": "local-mac", "host": "local-mac",
       "capabilities": {"gpu": False, "arch": "arm64", "memory_gb": 64}}
SPARK = {"name": "dgx-spark", "host": "dgx-spark",
         "capabilities": {"gpu": True, "unified_memory_gb": 128, "arch": "aarch64"}}


class TestPort(unittest.TestCase):
    def test_cpu_job_ports_to_gpu_box_by_syncing_the_lake(self):
        plan = plan_port(CPU_JOB, RTX)
        self.assertTrue(plan["starts"])
        self.assertEqual(plan["action"], "sync_and_run")
        self.assertFalse(plan["gpu_used"])
        self.assertEqual(plan["sync"][0]["name"], "equities_lake")
        self.assertEqual(plan["sync"][0]["from_host"], "local-mac")
        self.assertEqual(plan["sync"][0]["to"], "windows-gpu")
        self.assertIn("stays idle", plan["message"])

    def test_same_machine_runs_without_a_copy(self):
        plan = plan_port(CPU_JOB, MAC)
        self.assertTrue(plan["starts"])
        self.assertEqual(plan["action"], "run")
        self.assertEqual(plan["sync"], [])

    def test_weights_that_do_not_fit_name_both_sizes(self):
        job = {"device_class": "model_endpoint", "weights_gb": 24}
        plan = plan_port(job, RTX)
        self.assertFalse(plan["starts"])
        self.assertIn("24", plan["message"])
        self.assertIn("12", plan["message"])
        fitted = plan_port(job, SPARK)
        self.assertTrue(fitted["starts"])
        self.assertTrue(fitted["gpu_used"])

    def test_cuda_job_needs_a_gpu_cpu_job_does_not(self):
        pi = {"name": "pi-1", "host": "pi-worker1", "capabilities": {"gpu": False}}
        cuda = plan_port({"device_class": "cuda"}, pi)
        self.assertFalse(cuda["starts"])
        self.assertIn("no CUDA", cuda["message"])
        cpu = plan_port({"device_class": "cpu"}, pi)
        self.assertTrue(cpu["starts"])
        self.assertFalse(cpu["gpu_used"])


if __name__ == "__main__":
    unittest.main()
