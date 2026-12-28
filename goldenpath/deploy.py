"""Deploy a project container. Dry-run is the default. No cloud SDK."""
import shlex
import sqlite3
import subprocess
import sys
from pathlib import Path
import yaml
from .aws import AwsCli, CloudError, format_monthly_cost, local_image, service_name
from .connect import ConnectError, load_aws
from .schema import TEMPLATES, deploy_file_error, validate_metadata
from .tags import tag_map
from .templates import TemplateError, template_names

TARGET = "local-docker"

def _allowed_templates():
    try:
        found = template_names()
    except TemplateError:
        found = ()
    return tuple(dict.fromkeys((*TEMPLATES, *found)))

def _locate(path):
    p = Path(path)
    if p.is_file() and p.name == "project.yaml":
        root = p.parent.parent if p.parent.name == "config" else p.parent
        return root, p
    return p, p / "config" / "project.yaml"

def _label_args(meta):
    args = []
    for key, value in tag_map(meta).items():
        args.extend(["--label", f"{key.replace(':', '.')}={value}"])
    return args

def _names(meta):
    image = f"goldenpath-{meta['project']}:{meta['environment']}"
    container = f"goldenpath-{meta['project']}-{meta['environment']}"
    return image, container

DEFAULT_PORT = 8080


def _resources(meta):
    resources = meta.get("resources")
    return resources if isinstance(resources, dict) else {}


def _store(meta):
    """The store this project declared. Absent means none."""
    value = _resources(meta).get("store")
    if value in (None, ""):
        return "none"
    return value


def _trigger(meta):
    """The trigger this project declared. Absent means manual."""
    value = _resources(meta).get("trigger")
    if value in (None, ""):
        return "manual"
    return value


def _port(meta):
    """The one published port. Only an always-on container has one."""
    if _trigger(meta) != "always_on":
        return None
    value = _resources(meta).get("port", DEFAULT_PORT)
    return value


def _health_cmd(port):
    """One check of the published port. The image supplies python."""
    probe = (
        "import urllib.request; "
        f"urllib.request.urlopen('http://127.0.0.1:{port}/')"
    )
    return f'python -c "{probe}"'


def volume_name(meta):
    """Named volume for a directory or sqlite store. Not a second container."""
    _, container = _names(meta)
    return f"{container}-data"


def sqlite_file(project_dir):
    """Host path of the empty database. The container sees /data/store.sqlite."""
    return Path(project_dir) / "data" / "store.sqlite"


def _create_sqlite(project_dir):
    """Create an empty database file. This does not start a server."""
    path = sqlite_file(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA user_version = 0")
        conn.commit()
    finally:
        conn.close()
    return path


def commands(meta, project_dir):
    """Return (image, container, build argv, run argv). Both create calls carry every tag."""
    image, container = _names(meta)
    labels = _label_args(meta)
    build = ["docker", "build", "--tag", image, *labels, str(project_dir)]
    run = ["docker", "run", "--name", container, *labels]
    store = _store(meta)
    if store in ("directory", "sqlite"):
        run.extend(["--volume", f"{volume_name(meta)}:/data"])
    if store == "sqlite":
        run.extend(["--volume", f"{sqlite_file(project_dir)}:/data/store.sqlite"])
    if _trigger(meta) == "always_on":
        port = _port(meta)
        run.extend([
            "--detach",
            "--publish", f"{port}:{port}",
            "--restart", "unless-stopped",
            "--health-cmd", _health_cmd(port),
        ])
    else:
        run.append("--rm")
    run.append(image)
    return image, container, build, run

def format_plan(meta, project_dir):
    image, container, build, run = commands(meta, project_dir)
    kind = "service" if _trigger(meta) == "always_on" else "job"
    lines = ["target: local-docker", f"resource: image {image}"]
    for key, value in tag_map(meta).items():
        lines.append(f"  tag: {key}={value}")
    lines.append(f"resource: container {container} ({kind})")
    if _trigger(meta) == "always_on":
        lines.append(f"resource: port {_port(meta)}")
    lines.append(f"  image: {image}")
    for key, value in tag_map(meta).items():
        lines.append(f"  tag: {key}={value}")
    store = _store(meta)
    if store in ("directory", "sqlite"):
        lines.append(f"resource: volume {volume_name(meta)}")
        file_path = "/data/store.sqlite" if store == "sqlite" else "/data"
        lines.append(f"resource: file {file_path}")
        lines.append("command: " + shlex.join(["docker", "volume", "create", volume_name(meta)]))
    lines.append("command: " + shlex.join(build))
    lines.append("command: " + shlex.join(run))
    return "\n".join(lines)

def _docker(argv):
    completed = subprocess.run(argv)
    return completed.returncode

def format_aws_plan(meta, project_dir, conn):
    image = local_image(meta)
    service = service_name(meta["project"], meta["environment"])
    _image, _container, build, _run = commands(meta, project_dir)
    lines = [
        "target: aws",
        f"account: {conn['account']}",
        f"region: {conn['region']}",
        f"service: apprunner {service}",
        f"resource: image {image}",
    ]
    for key, value in tag_map(meta).items():
        lines.append(f"  tag: {key}={value}")
    lines.append(f"resource: service {service}")
    lines.append(f"  image: {image}")
    for key, value in tag_map(meta).items():
        lines.append(f"  tag: {key}={value}")
    lines.append(f"url: https://<assigned>.{conn['region']}.awsapprunner.com")
    lines.append(
        f"estimated monthly cost: {format_monthly_cost()} "
        "(1 vCPU, 2 GB, active 8 hours a day; us-east-1 list price, not a quote)"
    )
    if conn.get("access_role"):
        lines.append("access role: saved")
    else:
        lines.append("access role: not saved (required for --apply)")
    lines.append("note: the service expects the container to listen on port 8080.")
    lines.append("command: " + shlex.join(build))
    return "\n".join(lines)


def aws_spec(meta, conn):
    return {
        "image": local_image(meta),
        "repository": f"goldenpath-{meta['project']}",
        "tag": str(meta["environment"]),
        "service": service_name(meta["project"], meta["environment"]),
        "tags": tag_map(meta),
        "region": conn["region"],
        "account": str(conn["account"]),
        "access_role": conn.get("access_role") or "",
        "port": "8080",
        "vcpu": "1 vCPU",
        "memory": "2 GB",
    }


def run_deploy(path, target=TARGET, apply=False, runner=None, cloud=None):
    root, yaml_path = _locate(path)
    if not yaml_path.is_file():
        print(f"error: {yaml_path} not found", file=sys.stderr)
        return 2
    try:
        meta = yaml.safe_load(yaml_path.read_text()) or {}
    except yaml.YAMLError as exc:
        print(f"error: {yaml_path} is not valid YAML: {exc}", file=sys.stderr)
        return 2
    errors = validate_metadata(meta, templates=_allowed_templates())
    if errors:
        print("error: invalid metadata:", file=sys.stderr)
        for item in errors:
            print(f"  - {item}", file=sys.stderr)
        return 2
    if target not in (TARGET, "aws"):
        print(f"error: target {target!r} is not available; this version deploys local-docker and aws",
              file=sys.stderr)
        return 2
    if _store(meta) == "postgres":
        if not (root / "Dockerfile").is_file():
            print(f"error: {root / 'Dockerfile'} not found", file=sys.stderr)
            return 2
        return _deploy_postgres(root, meta, apply, runner)
    if "deploy_file" in meta:
        return _deploy_compose(root, meta, apply, runner)
    if not (root / "Dockerfile").is_file():
        print(f"error: {root / 'Dockerfile'} not found", file=sys.stderr)
        return 2
    if target == "aws":
        return _deploy_aws(root, meta, apply, runner, cloud)
    return _deploy_local(root, meta, apply, runner)


STORE_COMPOSE = "deploy/store.yaml"


def postgres_document(meta):
    """Two services. The app and one Postgres container. No migrations."""
    image, container = _names(meta)
    labels = {key.replace(":", "."): value for key, value in tag_map(meta).items()}
    volume = f"{container}-pg"
    app = {
        "build": ".",
        "image": image,
        "container_name": container,
        "labels": labels,
        "environment": {
            "GOLDENPATH_STORE": "postgres",
            "DATABASE_URL": "postgresql://postgres@postgres:5432/postgres",
        },
        "depends_on": ["postgres"],
    }
    if _trigger(meta) == "always_on":
        port = _port(meta)
        app["ports"] = [f"{port}:{port}"]
        app["restart"] = "unless-stopped"
        app["healthcheck"] = {
            "test": ["CMD", "python", "-c", (
                "import urllib.request; "
                f"urllib.request.urlopen('http://127.0.0.1:{port}/')"
            )],
        }
    return {
        "name": container,
        "services": {
            "app": app,
            "postgres": {
                "image": "postgres:16",
                "container_name": f"{container}-postgres",
                "labels": labels,
                "environment": {"POSTGRES_HOST_AUTH_METHOD": "trust"},
                "volumes": [f"{volume}:/var/lib/postgresql/data"],
            },
        },
        "volumes": {volume: {}},
    }


def _deploy_postgres(root, meta, apply, runner):
    """Write a compose file and start it. Dry-run writes nothing."""
    _, container = _names(meta)
    argv = ["docker", "compose", "-f", STORE_COMPOSE, "up", "-d"]
    print(f"compose file: {STORE_COMPOSE}")
    print(f"resource: container {container} (app)")
    if _trigger(meta) == "always_on":
        print(f"resource: port {_port(meta)}")
    print(f"resource: container {container}-postgres (postgres)")
    print("command: " + shlex.join(argv))
    if not apply:
        print("dry-run: no resources will be created")
        return 0
    path = root / STORE_COMPOSE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(postgres_document(meta), sort_keys=False))
    except OSError as exc:
        print(f"error: could not write {STORE_COMPOSE}: {exc}", file=sys.stderr)
        return 2
    run = runner or (lambda cmd: subprocess.run(cmd, cwd=root).returncode)
    code = run(argv)
    if code != 0:
        print(f"error: command failed ({code}): {shlex.join(argv)}", file=sys.stderr)
        return code or 1
    print(f"applied: {TARGET}")
    return 0


def stop_project(path, runner=None):
    """Stop the always-on container this project names. No other container."""
    _root, yaml_path = _locate(path)
    if not yaml_path.is_file():
        print(f"error: {yaml_path} not found", file=sys.stderr)
        return 2
    try:
        meta = yaml.safe_load(yaml_path.read_text()) or {}
    except yaml.YAMLError as exc:
        print(f"error: {yaml_path} is not valid YAML: {exc}", file=sys.stderr)
        return 2
    errors = validate_metadata(meta, templates=_allowed_templates())
    if errors:
        print("error: invalid metadata:", file=sys.stderr)
        for item in errors:
            print(f"  - {item}", file=sys.stderr)
        return 2
    if _trigger(meta) != "always_on":
        print("error: stop applies to trigger always_on", file=sys.stderr)
        return 2
    _, container = _names(meta)
    argv = ["docker", "stop", container]
    print("command: " + shlex.join(argv))
    run = runner or _docker
    code = run(argv)
    if code != 0:
        print(f"error: command failed ({code}): {shlex.join(argv)}", file=sys.stderr)
        return code or 1
    print(f"stopped: {container}")
    return 0


def _deploy_compose(root, meta, apply, runner):
    """Print a Docker Compose plan. --apply starts it detached."""
    raw = meta.get("deploy_file")
    error = deploy_file_error(raw)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        print("error: deploy_file must be a relative path inside the project", file=sys.stderr)
        return 2
    if not candidate.is_file():
        print(f"error: {raw} not found", file=sys.stderr)
        return 2
    argv = ["docker", "compose", "-f", raw, "up", "-d"]
    print(f"compose file: {raw}")
    print("command: " + shlex.join(argv))
    if not apply:
        print("dry-run: no resources will be created")
        return 0
    run = runner or (lambda cmd: subprocess.run(cmd, cwd=root).returncode)
    code = run(argv)
    if code != 0:
        print(f"error: command failed ({code}): {shlex.join(argv)}", file=sys.stderr)
        return code or 1
    print(f"applied: {TARGET}")
    return 0


def _deploy_local(root, meta, apply, runner):
    plan = format_plan(meta, root)
    if not apply:
        print(plan)
        print("dry-run: no resources will be created")
        return 0
    print(plan)
    run = runner or _docker
    _, _, build, start = commands(meta, root)
    steps = []
    if _store(meta) in ("directory", "sqlite"):
        steps.append(["docker", "volume", "create", volume_name(meta)])
    steps.extend((build, start))
    for argv in steps:
        code = run(argv)
        if code != 0:
            print(f"error: command failed ({code}): {shlex.join(argv)}", file=sys.stderr)
            return code or 1
        if argv[:3] == ["docker", "volume", "create"] and _store(meta) == "sqlite":
            _create_sqlite(root)
    print(f"applied: {TARGET}")
    return 0


def _deploy_aws(root, meta, apply, runner, cloud):
    try:
        conn = load_aws()
    except ConnectError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not conn or not conn.get("account") or not conn.get("region"):
        print("error: aws is not connected", file=sys.stderr)
        print("Next: goldenpath connect aws", file=sys.stderr)
        return 2
    plan = format_aws_plan(meta, root, conn)
    print(plan)
    if not apply:
        print("dry-run: no resources will be created")
        if conn.get("access_role"):
            print(f"Next: goldenpath deploy {shlex.quote(str(root))} --target aws --apply")
        else:
            print("Next: goldenpath connect aws --access-role <arn>")
        return 0
    if not (conn.get("access_role") or "").strip():
        print("error: an App Runner access role is not saved", file=sys.stderr)
        print("Next: goldenpath connect aws --access-role <arn>", file=sys.stderr)
        return 2
    run = runner or _docker
    _image, _container, build, _start = commands(meta, root)
    code = run(build)
    if code != 0:
        print(f"error: command failed ({code}): {shlex.join(build)}", file=sys.stderr)
        return code or 1
    client = cloud or AwsCli(profile=conn.get("profile"), region=conn["region"])
    try:
        result = client.deploy(aws_spec(meta, conn))
    except CloudError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    url = result.get("url") or ""
    print(f"url: {url or 'pending'}")
    print(f"estimated monthly cost: {format_monthly_cost()}")
    print("applied: aws")
    if url:
        print(f"Next: open {url}")
    else:
        print("Next: goldenpath deploy --target aws --apply")
    return 0
