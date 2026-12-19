"""Save a cloud credential reference. The secret stays in the AWS CLI."""
import os
import re
import sys
from pathlib import Path
import yaml
from .aws import AwsCli, CloudError

_ROLE = re.compile(r"arn:aws:iam::\d{12}:role/[A-Za-z0-9+=,.@_/-]+$")
_PROFILE = re.compile(r"[A-Za-z0-9_-]{1,64}$")
_REGION = re.compile(r"[a-z]{2}(-[a-z0-9]+)+-\d+$")
_ACCOUNT = re.compile(r"\d{12}$")
_SECRET_KEYS = {
    "aws_access_key_id", "aws_secret_access_key", "aws_session_token",
    "secret_access_key", "access_key_id", "session_token", "password", "secret",
}


class ConnectError(Exception):
    pass


def connections_path(home=None):
    base = Path(home) if home is not None else Path.home()
    return base / ".config" / "goldenpath" / "connections.yaml"


def resolve_region(region):
    chosen = region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    chosen = str(chosen).strip()
    if not _REGION.match(chosen):
        raise ConnectError(f"region {chosen!r} is not an AWS region name")
    return chosen


def load_aws(home=None):
    path = connections_path(home)
    if not path.is_file():
        return None
    data = _read(path)
    aws = data.get("aws")
    if aws is None:
        return None
    if not isinstance(aws, dict):
        raise ConnectError(f"{path} aws entry must be a mapping")
    _reject_secrets(aws)
    if "account" in aws:
        aws = dict(aws)
        aws["account"] = str(aws["account"])
    return aws


def connect_aws(profile=None, region=None, access_role=None, client=None, home=None):
    """Check identity and write a reference under the home config. Never a key."""
    if profile is not None and (
        not _PROFILE.match(profile) or profile.startswith(("AKIA", "ASIA"))
    ):
        print("error: --profile must be a profile name, not a key", file=_err())
        return 2
    if access_role is not None and not _ROLE.match(access_role):
        print("error: --access-role must look like arn:aws:iam::123456789012:role/NAME", file=_err())
        return 2
    try:
        region = resolve_region(region)
    except ConnectError as exc:
        print(f"error: {exc}", file=_err())
        return 2
    path = connections_path(home)
    try:
        previous = load_aws(home) if path.is_file() else None
    except ConnectError as exc:
        print(f"error: {exc}", file=_err())
        return 2
    try:
        ident = (client or AwsCli(profile=profile, region=region)).identity()
    except CloudError as exc:
        _guide(exc)
        return 2
    account, arn = str(ident.get("Account", "")), str(ident.get("Arn", ""))
    if not _ACCOUNT.match(account) or not arn.startswith("arn:aws:"):
        print("error: identity response was not an AWS account", file=_err())
        return 2
    record = {
        "source": "profile" if profile else "env",
        "region": region,
        "account": account,
        "arn": arn,
    }
    if profile:
        record["profile"] = profile
    role = access_role or (previous or {}).get("access_role")
    if role:
        if not _ROLE.match(str(role)):
            print("error: the saved access role is not an IAM role ARN", file=_err())
            return 2
        record["access_role"] = str(role)
    try:
        _reject_secrets(record)
        saved = _write_aws(record, home)
    except ConnectError as exc:
        print(f"error: {exc}", file=_err())
        return 2
    source = f"profile {profile}" if profile else "env"
    print(f"connected: aws account {account}")
    print(f"identity: {arn}")
    print(f"credential: {source}")
    print(f"region: {region}")
    print("access role: saved" if role else "access role: not saved")
    print(f"saved: {saved}")
    print("Next: goldenpath deploy --target aws")
    return 0


def _write_aws(record, home):
    path = connections_path(home)
    data = _read(path) if path.is_file() else {}
    data["aws"] = record
    _reject_secrets(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = (
        "# Credential reference only. Secrets are not stored here.\n"
        + yaml.safe_dump(data, sort_keys=False)
    )
    path.write_text(text)
    path.chmod(0o600)
    return path


def _read(path):
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConnectError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConnectError(f"{path} must be a mapping")
    return data


def _reject_secrets(value):
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).lower().replace("-", "_")
            if normalized in _SECRET_KEYS:
                raise ConnectError("refusing to store a secret")
            _reject_secrets(item)
    elif isinstance(value, list):
        for item in value:
            _reject_secrets(item)
    elif isinstance(value, str) and (value.startswith("AKIA") or value.startswith("ASIA")):
        raise ConnectError("refusing to store a secret")


def _guide(exc):
    print(f"error: {exc}", file=_err())
    print("Next: use a profile or the environment, then run this again.", file=_err())
    print("Preferred: aws sso login --profile NAME, then goldenpath connect aws --profile NAME.", file=_err())
    print("Or export AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY in this shell.", file=_err())
    print("The key is not copied. This command saves the profile name, or the word env, in your home config.", file=_err())


def _err():
    return sys.stderr
