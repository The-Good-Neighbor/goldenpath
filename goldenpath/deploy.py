"""Deploy a project container. Dry-run is the default. No cloud SDK."""
import shlex
import subprocess
import sys
from pathlib import Path
import yaml
from .schema import TEMPLATES, validate_metadata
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

def commands(meta, project_dir):
    """Return (image, container, build argv, run argv). Both create calls carry every tag."""
    image, container = _names(meta)
    labels = _label_args(meta)
    build = ["docker", "build", "--tag", image, *labels, str(project_dir)]
    run = ["docker", "run", "--name", container, *labels]
    if meta.get("template") == "agent":
        run.append("--detach")
    else:
        run.append("--rm")
    run.append(image)
    return image, container, build, run

def format_plan(meta, project_dir):
    image, container, build, run = commands(meta, project_dir)
    kind = "service" if meta.get("template") == "agent" else "job"
    lines = ["target: local-docker", f"resource: image {image}"]
    for key, value in tag_map(meta).items():
        lines.append(f"  tag: {key}={value}")
    lines.append(f"resource: container {container} ({kind})")
    lines.append(f"  image: {image}")
    for key, value in tag_map(meta).items():
        lines.append(f"  tag: {key}={value}")
    lines.append("command: " + shlex.join(build))
    lines.append("command: " + shlex.join(run))
    return "\n".join(lines)

def _docker(argv):
    completed = subprocess.run(argv)
    return completed.returncode

def run_deploy(path, target=TARGET, apply=False, runner=None):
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
    if target != TARGET:
        print(f"error: target {target!r} is not available; this version deploys {TARGET} only",
              file=sys.stderr)
        return 2
    if not (root / "Dockerfile").is_file():
        print(f"error: {root / 'Dockerfile'} not found", file=sys.stderr)
        return 2
    plan = format_plan(meta, root)
    if not apply:
        print(plan)
        print("dry-run: no resources will be created")
        return 0
    print(plan)
    run = runner or _docker
    _, _, build, start = commands(meta, root)
    for argv in (build, start):
        code = run(argv)
        if code != 0:
            print(f"error: command failed ({code}): {shlex.join(argv)}", file=sys.stderr)
            return code or 1
    print(f"applied: {TARGET}")
    return 0
