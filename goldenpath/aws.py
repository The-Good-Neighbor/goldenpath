"""AWS via the aws CLI. No cloud SDK. Callers inject a runner in tests."""
import json
import subprocess
from decimal import Decimal

# App Runner list price for one 1 vCPU / 2 GB service in us-east-1.
# Active 8 hours a day, one instance provisioned 24 hours, 30 days.
# Active memory is not billed twice: those GB-hours are subtracted.
# The public pricing example rounds the same inputs to $25.50.
_ACTIVE_HOURS = Decimal("8")
_VCPU_HOUR = Decimal("0.064")
_GB_HOUR = Decimal("0.007")
_MEMORY_GB = Decimal("2")
_PROVISIONED_HOURS = Decimal("24")
_DAYS = Decimal("30")


class CloudError(Exception):
    pass


def monthly_cost():
    active = _ACTIVE_HOURS * _VCPU_HOUR
    provisioned = _PROVISIONED_HOURS * _MEMORY_GB * _GB_HOUR
    return ((active + provisioned) * _DAYS).quantize(Decimal("0.01"))


def format_monthly_cost():
    return f"${monthly_cost():.2f}"


def service_name(project, environment):
    """App Runner service names are at most 40 characters."""
    name = f"goldenpath-{project}-{environment}"
    if len(name) <= 40:
        return name
    tail = f"-{environment}"
    head = f"goldenpath-{project}"[: 40 - len(tail)].rstrip("-")
    return head + tail


def local_image(meta):
    return f"goldenpath-{meta['project']}:{meta['environment']}"


def _https(host):
    host = (host or "").strip()
    if not host:
        return ""
    if host.startswith("http://") or host.startswith("https://"):
        return host
    return "https://" + host


class AwsCli:
    """Read-only identity, and one App Runner service. Secrets are not stored."""

    def __init__(self, profile=None, region=None, run=None):
        self.profile = profile or None
        self.region = region or "us-east-1"
        self._run = run or subprocess.run

    def identity(self):
        data = self._json(["sts", "get-caller-identity"])
        account, arn = data.get("Account"), data.get("Arn")
        if not account or not arn:
            raise CloudError("identity response did not include Account and Arn")
        return {"Account": str(account), "Arn": str(arn)}

    def deploy(self, spec):
        role = (spec.get("access_role") or "").strip()
        if not role:
            raise CloudError(
                "an App Runner access role is not saved. "
                "Run goldenpath connect aws --access-role arn:aws:iam::ACCOUNT:role/NAME"
            )
        self.region = spec["region"]
        account = str(spec["account"])
        repository = spec["repository"]
        tag = spec["tag"]
        service = spec["service"]
        tags = spec["tags"]
        self._ensure_repository(repository, tags)
        host = f"{account}.dkr.ecr.{self.region}.amazonaws.com"
        remote = f"{host}/{repository}:{tag}"
        self._push(spec["image"], host, remote)
        arn = self._find_service(service)
        if arn:
            self._json(["apprunner", "start-deployment", "--service-arn", arn])
        else:
            created = self._create_service(service, remote, role, tags, spec)
            arn = created["ServiceArn"]
        described = self._json(["apprunner", "describe-service", "--service-arn", arn])
        service_obj = described.get("Service") or {}
        return {
            "url": _https(service_obj.get("ServiceUrl")),
            "service": service,
            "arn": arn,
        }

    def _ensure_repository(self, repository, tags):
        found = self._json(
            ["ecr", "describe-repositories", "--repository-names", repository],
            missing_ok=True,
        )
        if found is not None:
            return
        self._json([
            "ecr", "create-repository",
            "--repository-name", repository,
            "--tags", _tag_json(tags),
        ])

    def _push(self, local, host, remote):
        password = self._password()
        try:
            login = self._invoke([
                "docker", "login", "--username", "AWS", "--password-stdin", host,
            ], input=password)
            self._ok(login, "docker login failed")
            tagged = self._invoke(["docker", "tag", local, remote])
            self._ok(tagged, "docker tag failed")
            pushed = self._invoke(["docker", "push", remote])
            self._ok(pushed, "docker push failed")
        finally:
            del password

    def _find_service(self, service):
        token = None
        for _ in range(5):
            args = ["apprunner", "list-services"]
            if token:
                args.extend(["--next-token", token])
            page = self._json(args)
            for item in page.get("ServiceSummaryList") or []:
                if item.get("ServiceName") == service:
                    return item.get("ServiceArn")
            token = page.get("NextToken")
            if not token:
                return None
        return None

    def _create_service(self, service, remote, role, tags, spec):
        source = {
            "ImageRepository": {
                "ImageIdentifier": remote,
                "ImageRepositoryType": "ECR",
                "ImageConfiguration": {"Port": str(spec.get("port") or "8080")},
            },
            "AutoDeploymentsEnabled": False,
            "AuthenticationConfiguration": {"AccessRoleArn": role},
        }
        instance = {
            "Cpu": spec.get("vcpu") or "1 vCPU",
            "Memory": spec.get("memory") or "2 GB",
        }
        data = self._json([
            "apprunner", "create-service",
            "--service-name", service,
            "--source-configuration", json.dumps(source),
            "--instance-configuration", json.dumps(instance),
            "--tags", _tag_json(tags),
        ])
        created = data.get("Service") or {}
        if not created.get("ServiceArn"):
            raise CloudError("App Runner did not return a service ARN")
        return created

    def _password(self):
        completed = self._invoke(self._aws(["ecr", "get-login-password"], output="text"))
        if completed.returncode != 0:
            detail = (completed.stderr or "").strip()
            raise CloudError(detail or "could not read an ECR login")
        return (completed.stdout or "").strip()

    def _json(self, args, missing_ok=False):
        completed = self._invoke(self._aws(args))
        if completed.returncode != 0:
            err = (completed.stderr or "").strip()
            blob = err + (completed.stdout or "")
            if missing_ok and "RepositoryNotFoundException" in blob:
                return None
            raise CloudError(err or "aws command failed")
        try:
            return json.loads(completed.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise CloudError("aws did not return JSON") from exc

    def _aws(self, args, output="json"):
        argv = ["aws", *args, "--region", self.region, "--output", output]
        if self.profile:
            argv.extend(["--profile", self.profile])
        return argv

    def _invoke(self, argv, input=None):
        kwargs = {"capture_output": True, "text": True}
        if input is not None:
            kwargs["input"] = input
        try:
            return self._run(argv, **kwargs)
        except FileNotFoundError as exc:
            raise CloudError(f"the {argv[0]} command was not found") from exc

    def _ok(self, completed, fallback):
        if completed.returncode != 0:
            detail = (completed.stderr or "").strip()
            raise CloudError(detail or fallback)


def _tag_json(tags):
    return json.dumps([{"Key": key, "Value": value} for key, value in tags.items()])
