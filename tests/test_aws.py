"""AWS connect and deploy. The cloud client is mocked. No key is written."""
import json, os, stat, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from goldenpath.aws import AwsCli, CloudError, monthly_cost, service_name
from goldenpath.cli import main
from goldenpath.connect import connect_aws, connections_path
from goldenpath.deploy import run_deploy
from goldenpath.generate import generate
from goldenpath.tags import tag_map

GOOD = {"name": "churn-model", "owner": "adam", "project": "churn",
        "cost_center": "CC-1042", "environment": "dev", "template": "ml-pipeline"}
SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
ACCESS_KEY = "AKIAIOSFODNN7EXAMPLE"
ROLE = "arn:aws:iam::123456789012:role/GoldenpathAppRunner"
ACCOUNT = "123456789012"
ARN = "arn:aws:iam::123456789012:user/goldenpath"
URL = "https://abc.us-east-1.awsapprunner.com"
ENV_KEYS = (
    "GOLDENPATH_POLICY", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN", "AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION",
)


def _project(parent, meta=None):
    meta = dict(meta or GOOD)
    dest = Path(parent) / meta["name"]
    generate(meta, dest)
    return dest


class _Identity:
    def __init__(self, profile=None, region=None, run=None):
        self.profile = profile
        self.region = region
        self.calls = 0

    def identity(self):
        self.calls += 1
        return {
            "Account": ACCOUNT,
            "Arn": ARN,
            "SecretAccessKey": SECRET,
            "AccessKeyId": ACCESS_KEY,
        }


class _Boom:
    def identity(self):
        raise CloudError("the aws command was not found")


class _Apply:
    def __init__(self, profile=None, region=None, run=None):
        self.profile = profile
        self.region = region
        self.spec = None

    def deploy(self, spec):
        self.spec = spec
        return {"url": URL, "service": spec["service"], "arn": "arn:aws:apprunner:example"}


class TestConnect(unittest.TestCase):
    def setUp(self):
        self._saved = {key: os.environ.pop(key, None) for key in ENV_KEYS}

    def tearDown(self):
        for key, value in self._saved.items():
            if value is not None:
                os.environ[key] = value

    def test_connect_saves_a_reference_and_not_the_key(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            project = Path(d) / "project"
            project.mkdir()
            home.mkdir()
            before = sorted(project.rglob("*"))
            client = _Identity()
            out, err = _streams()
            with patch.dict(os.environ, {
                "HOME": str(home),
                "AWS_SECRET_ACCESS_KEY": SECRET,
                "AWS_ACCESS_KEY_ID": ACCESS_KEY,
            }):
                with out, err:
                    code = connect_aws(client=client, home=home)
            self.assertEqual(code, 0)
            self.assertEqual(client.calls, 1)
            text = out.getvalue()
            self.assertIn("connected: aws account 123456789012", text)
            self.assertIn("credential: env", text)
            self.assertIn("Next: goldenpath deploy --target aws", text)
            self.assertNotIn(SECRET, text)
            self.assertNotIn(ACCESS_KEY, text)
            self.assertNotIn(SECRET, err.getvalue())
            saved = connections_path(home)
            self.assertTrue(str(saved).startswith(str(home)))
            body = saved.read_text()
            self.assertNotIn(SECRET, body)
            self.assertNotIn(ACCESS_KEY, body)
            self.assertNotIn("SecretAccessKey", body)
            data = yaml.safe_load(body)
            self.assertEqual(data["aws"]["source"], "env")
            self.assertEqual(str(data["aws"]["account"]), ACCOUNT)
            self.assertNotIn("profile", data["aws"])
            self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
            self.assertEqual(sorted(project.rglob("*")), before)

    def test_profile_is_kept_and_a_missing_cli_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            out, err = _streams()
            with out, err:
                code = connect_aws(profile="dev", access_role=ROLE, client=_Identity(), home=home)
            self.assertEqual(code, 0)
            data = yaml.safe_load(connections_path(home).read_text())
            self.assertEqual(data["aws"]["source"], "profile")
            self.assertEqual(data["aws"]["profile"], "dev")
            self.assertEqual(data["aws"]["access_role"], ROLE)
            self.assertIn("credential: profile dev", out.getvalue())
            other = connections_path(home)
            saved = yaml.safe_load(other.read_text())
            saved["gcp"] = {"source": "env"}
            other.write_text(yaml.safe_dump(saved, sort_keys=False))
            with _streams()[0], _streams()[1]:
                code = connect_aws(profile="dev", client=_Identity(), home=home)
            self.assertEqual(code, 0)
            kept = yaml.safe_load(other.read_text())
            self.assertEqual(kept["gcp"]["source"], "env")
            self.assertEqual(kept["aws"]["access_role"], ROLE)
            broken = "not: [\n"
            other.write_text(broken)
            err = _streams()[1]
            with err:
                code = connect_aws(client=_Boom(), home=home)
            self.assertEqual(code, 2)
            self.assertEqual(other.read_text(), broken)
            self.assertIn("not valid YAML", err.getvalue())
            missing = Path(d) / "empty-home"
            missing.mkdir()
            err = _streams()[1]
            with err:
                code = connect_aws(client=_Boom(), home=missing)
            self.assertEqual(code, 2)
            self.assertFalse(connections_path(missing).exists())
            self.assertIn("Next: use a profile or the environment", err.getvalue())
            self.assertNotIn(SECRET, err.getvalue())

    def test_a_key_is_refused_and_help_lists_connect(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            path = connections_path(home)
            path.parent.mkdir(parents=True)
            original = "aws:\n  aws_secret_access_key: should-not-stay\n"
            path.write_text(original)
            err = _streams()[1]
            with err:
                code = connect_aws(client=_Identity(), home=home)
            self.assertEqual(code, 2)
            self.assertEqual(path.read_text(), original)
            self.assertIn("refusing to store a secret", err.getvalue())
            err = _streams()[1]
            with err:
                code = connect_aws(profile=ACCESS_KEY, client=_Identity(), home=home)
            self.assertEqual(code, 2)
            self.assertIn("profile name", err.getvalue())
        buf = _streams()[0]
        with self.assertRaises(SystemExit) as caught:
            with buf:
                main(["connect", "aws", "--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("--profile", buf.getvalue())
        self.assertIn("--access-role", buf.getvalue())


class TestAwsDeploy(unittest.TestCase):
    def setUp(self):
        self._saved = {key: os.environ.pop(key, None) for key in ENV_KEYS}

    def tearDown(self):
        for key, value in self._saved.items():
            if value is not None:
                os.environ[key] = value

    def test_dry_run_prints_tags_url_and_cost_and_creates_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            dest = _project(d)
            self.assertEqual(connect_aws(client=_Identity(), home=home), 0)

            def boom(argv):
                raise AssertionError(argv)

            class BoomCloud:
                def deploy(self, spec):
                    raise AssertionError(spec)

            out, err = _streams()
            with patch.dict(os.environ, {"HOME": str(home)}), out, err:
                code = run_deploy(dest, target="aws", apply=False, runner=boom, cloud=BoomCloud())
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn("target: aws", text)
            self.assertIn("service: apprunner goldenpath-churn-dev", text)
            self.assertIn("url: https://<assigned>.us-east-1.awsapprunner.com", text)
            self.assertIn("estimated monthly cost: $25.44", text)
            self.assertIn("dry-run: no resources will be created", text)
            self.assertIn("Next: goldenpath connect aws --access-role <arn>", text)
            self.assertNotIn("applied:", text)
            for key, value in tag_map(GOOD).items():
                self.assertGreaterEqual(text.count(f"tag: {key}={value}"), 2)
            from decimal import Decimal
            self.assertEqual(monthly_cost(), Decimal("25.44"))
            calls = []
            out, err = _streams()
            with patch.dict(os.environ, {"HOME": str(home)}), out, err:
                code = run_deploy(
                    dest, target="aws", apply=True,
                    runner=lambda argv: calls.append(argv) or 0,
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertIn("access role is not saved", err.getvalue())
            bare = Path(d) / "no-aws"
            bare.mkdir()
            err = _streams()[1]
            with patch.dict(os.environ, {"HOME": str(bare)}), err:
                code = run_deploy(dest, target="aws", apply=True, runner=boom)
            self.assertEqual(code, 2)
            self.assertIn("aws is not connected", err.getvalue())
            self.assertIn("Next: goldenpath connect aws", err.getvalue())

    def test_apply_builds_and_asks_the_client_for_one_service(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            dest = _project(d)
            meta_path = dest / "config" / "project.yaml"
            meta = yaml.safe_load(meta_path.read_text())
            meta["compute_target"] = "rtx4070"
            meta_path.write_text(yaml.safe_dump(meta, sort_keys=False))
            self.assertEqual(
                connect_aws(profile="dev", access_role=ROLE, client=_Identity(), home=home), 0,
            )
            calls = []
            cloud = _Apply()
            out = _streams()[0]
            with patch.dict(os.environ, {"HOME": str(home)}), out:
                code = run_deploy(
                    dest, target="aws", apply=True,
                    runner=lambda argv: calls.append(list(argv)) or 0,
                    cloud=cloud,
                )
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0:2], ["docker", "build"])
            self.assertNotIn("run", calls[0])
            loaded = yaml.safe_load(meta_path.read_text())
            for key, value in tag_map(loaded).items():
                self.assertEqual(cloud.spec["tags"][key], value)
            self.assertEqual(cloud.spec["access_role"], ROLE)
            self.assertEqual(cloud.spec["service"], "goldenpath-churn-dev")
            text = out.getvalue()
            self.assertIn(f"url: {URL}", text)
            self.assertIn("estimated monthly cost: $25.44", text)
            self.assertIn("applied: aws", text)
            self.assertIn(f"Next: open {URL}", text)
            self.assertNotIn(SECRET, text)
            long_name = service_name("p" * 63, "staging")
            self.assertLessEqual(len(long_name), 40)
            self.assertTrue(long_name.endswith("-staging"))

    def test_default_deploy_stays_local_and_the_cli_uses_the_client(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            home.mkdir()
            dest = _project(d)
            out = _streams()[0]
            with out:
                self.assertEqual(main(["deploy", str(dest)]), 0)
            self.assertIn("target: local-docker", out.getvalue())
            self.assertNotIn("apprunner", out.getvalue())
            self.assertEqual(connect_aws(profile="dev", access_role=ROLE, client=_Identity(), home=home), 0)
            calls = []
            made = []

            class Recorder(_Apply):
                def __init__(self, profile=None, region=None, run=None):
                    super().__init__(profile, region, run)
                    made.append(self)

            out, err = _streams()
            with patch.dict(os.environ, {"HOME": str(home)}), \
                 patch("goldenpath.deploy._docker", side_effect=lambda argv: calls.append(argv) or 0), \
                 patch("goldenpath.deploy.AwsCli", Recorder), out, err:
                code = main(["deploy", str(dest), "--target", "aws", "--apply"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(made[0].profile, "dev")
            self.assertEqual(made[0].region, "us-east-1")
            self.assertEqual(calls[0][0:2], ["docker", "build"])
            self.assertIn("applied: aws", out.getvalue())
            help_out = _streams()[0]
            with self.assertRaises(SystemExit) as caught:
                with help_out:
                    main(["deploy", "--help"])
            self.assertEqual(caught.exception.code, 0)
            self.assertIn("aws", help_out.getvalue())


class _Script:
    def __init__(self, existing=False):
        self.calls = []
        self.password = "SECRET-TOKEN"
        self.existing = existing

    def __call__(self, argv, capture_output=False, text=False, input=None):
        self.calls.append((list(argv), input))
        cmd = list(argv)
        if cmd[1:3] == ["ecr", "describe-repositories"]:
            if self.existing:
                return subprocess.CompletedProcess(cmd, 0, stdout='{"repositories":[{}]}', stderr="")
            return subprocess.CompletedProcess(
                cmd, 254, stdout="", stderr="RepositoryNotFoundException: missing",
            )
        if cmd[1:3] == ["ecr", "create-repository"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        if cmd[1:3] == ["ecr", "get-login-password"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=self.password + "\n", stderr="")
        if cmd[:2] == ["docker", "login"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="Login Succeeded\n", stderr="")
        if cmd[:2] in (["docker", "tag"], ["docker", "push"]):
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[1:3] == ["apprunner", "list-services"]:
            if self.existing:
                body = {"ServiceSummaryList": [{
                    "ServiceName": "goldenpath-churn-dev",
                    "ServiceArn": "arn:aws:apprunner:us-east-1:123456789012:service/goldenpath-churn-dev/id",
                }]}
            else:
                body = {"ServiceSummaryList": []}
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(body), stderr="")
        if cmd[1:3] == ["apprunner", "create-service"]:
            body = {"Service": {
                "ServiceArn": "arn:aws:apprunner:us-east-1:123456789012:service/goldenpath-churn-dev/id",
                "ServiceUrl": "",
            }}
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(body), stderr="")
        if cmd[1:3] == ["apprunner", "start-deployment"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        if cmd[1:3] == ["apprunner", "describe-service"]:
            body = {"Service": {"ServiceUrl": "abc.us-east-1.awsapprunner.com"}}
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(body), stderr="")
        if cmd[1:3] == ["sts", "get-caller-identity"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"Account": ACCOUNT, "Arn": ARN}), stderr="",
            )
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unexpected " + " ".join(cmd))


def _spec():
    return {
        "image": "goldenpath-churn:dev",
        "repository": "goldenpath-churn",
        "tag": "dev",
        "service": "goldenpath-churn-dev",
        "tags": tag_map(GOOD),
        "region": "us-east-1",
        "account": ACCOUNT,
        "access_role": ROLE,
        "port": "8080",
        "vcpu": "1 vCPU",
        "memory": "2 GB",
    }


class TestAwsCli(unittest.TestCase):
    def test_identity_and_deploy_use_the_cli_and_hide_the_password(self):
        script = _Script()
        ident = AwsCli(profile="dev", region="us-east-1", run=script).identity()
        self.assertEqual(ident, {"Account": ACCOUNT, "Arn": ARN})
        ident_argv = script.calls[0][0]
        self.assertEqual(ident_argv[:3], ["aws", "sts", "get-caller-identity"])
        self.assertIn("--profile", ident_argv)
        self.assertNotIn(SECRET, " ".join(ident_argv))
        script.calls.clear()
        result = AwsCli(region="us-east-1", run=script).deploy(_spec())
        self.assertEqual(result["url"], URL)
        names = [" ".join(argv[:4]) for argv, _stdin in script.calls]
        self.assertTrue(any("ecr create-repository" in name for name in names))
        self.assertTrue(any("apprunner create-service" in name for name in names))
        self.assertFalse(any("start-deployment" in name for name in names))
        create = next(argv for argv, _stdin in script.calls if "create-service" in argv)
        tags = json.loads(create[create.index("--tags") + 1])
        self.assertEqual({item["Key"]: item["Value"] for item in tags}, tag_map(GOOD))
        source = json.loads(create[create.index("--source-configuration") + 1])
        self.assertEqual(
            source["ImageRepository"]["ImageIdentifier"],
            "123456789012.dkr.ecr.us-east-1.amazonaws.com/goldenpath-churn:dev",
        )
        self.assertEqual(source["AuthenticationConfiguration"]["AccessRoleArn"], ROLE)
        login = next((argv, stdin) for argv, stdin in script.calls if argv[:2] == ["docker", "login"])
        self.assertEqual(login[1], "SECRET-TOKEN")
        for argv, stdin in script.calls:
            blob = " ".join(argv)
            self.assertNotIn("SECRET-TOKEN", blob)
            if argv[:2] != ["docker", "login"]:
                self.assertNotEqual(stdin, "SECRET-TOKEN")
        again = _Script(existing=True)
        result = AwsCli(region="us-east-1", run=again).deploy(_spec())
        self.assertEqual(result["url"], URL)
        names = [" ".join(argv) for argv, _stdin in again.calls]
        self.assertFalse(any("create-repository" in name for name in names))
        self.assertFalse(any("create-service" in name for name in names))
        self.assertTrue(any("start-deployment" in name for name in names))

    def test_missing_role_and_missing_cli_do_not_call_aws(self):
        def explode(*_a, **_k):
            raise AssertionError("aws was called")

        with self.assertRaises(CloudError) as caught:
            AwsCli(run=explode).deploy({"access_role": ""})
        self.assertIn("access role", str(caught.exception))
        self.assertNotIn(SECRET, str(caught.exception))

        def missing(*_a, **_k):
            raise FileNotFoundError("aws")

        with self.assertRaises(CloudError) as caught:
            AwsCli(run=missing).identity()
        self.assertIn("aws command was not found", str(caught.exception))

    def test_package_does_not_import_a_cloud_sdk(self):
        root = Path(__file__).resolve().parents[1] / "goldenpath"
        for path in root.glob("*.py"):
            text = path.read_text()
            self.assertNotIn("boto3", text)
            self.assertNotIn("import mlflow", text)


class _Buf:
    def __init__(self, kind):
        import contextlib, io
        self.buf = io.StringIO()
        redirect = contextlib.redirect_stdout if kind == "out" else contextlib.redirect_stderr
        self._cm = redirect(self.buf)

    def __enter__(self):
        self._cm.__enter__()
        return self

    def __exit__(self, *args):
        return self._cm.__exit__(*args)

    def getvalue(self):
        return self.buf.getvalue()


def _streams():
    return _Buf("out"), _Buf("err")


if __name__ == "__main__":
    unittest.main()
