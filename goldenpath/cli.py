import argparse, shlex, sys
from pathlib import Path
import yaml
from .schema import validate_metadata, normalize, ENVIRONMENTS, TEMPLATES
from .generate import generate
from .catalog import catalog_document
from .report import report_block
from .tags import format_tags, grafana_panel
from .templates import TemplateError, template_names
from .doctor import doctor, entrypoint_problems
from .compose import run_compose
from .infra import upgrade_check, write_composition
from .connect import connect_aws
from .deploy import run_deploy, stop_project
from .defaults import default_owner
from .policy import PolicyError, discover_policy, enforce_policy
from .run import record_problems, report_status, run_project
from .onboard import ask_loopback, loopback_endpoints, onboard
from .probe import discover_to
from .targets import TargetError, assess, discover_targets, format_plan, format_registry
from .ui import serve

def _allowed_templates():
    return tuple(dict.fromkeys((*TEMPLATES, *template_names())))

def _policy_problems(meta, explicit, project_dir=None):
    try:
        policy = discover_policy(explicit, project_dir=project_dir)
    except PolicyError as exc:
        return [f"policy: {exc}"]
    return enforce_policy(meta, policy)

def cmd_init(a):
    # None means omitted. An explicit blank stays blank and fails validation.
    owner = default_owner() if a.owner is None else a.owner
    meta = {"name": a.name, "owner": owner, "project": a.project or a.name,
            "cost_center": a.cost_center, "environment": a.environment,
            "template": a.template, "description": a.description or "",
            "resources": {"store": "none", "trigger": "manual"}}
    meta = normalize(meta)
    errors = validate_metadata(meta, templates=_allowed_templates())
    errors.extend(_policy_problems(meta, getattr(a, "policy", None)))
    if errors:
        print("error: invalid metadata:", file=sys.stderr)
        [print(f"  - {e}", file=sys.stderr) for e in errors]
        return 2
    dest = Path(a.output) / a.name if a.output else Path(a.name)
    try:
        written = generate(meta, dest, force=a.force)
    except FileExistsError as e:
        print(f"error: {e}", file=sys.stderr); return 2
    except TemplateError as e:
        print("error: template:", file=sys.stderr)
        [print(f"  - {item}", file=sys.stderr) for item in e.errors]
        return 2
    print(f"Created {dest} ({meta['template']}) with {len(written)} files:")
    [print(f"  {w}") for w in written]
    print(_next_run(dest, meta["template"]))
    return 0

def _next_run(dest, template):
    """One next step. data-pipeline still needs MLflow. agent and ml-pipeline set entry."""
    run = f"cd {shlex.quote(str(dest))} && goldenpath run"
    if template == "data-pipeline":
        exe = shlex.quote(sys.executable)
        return (
            "Next: MLflow has to be importable on this interpreter before run. "
            f"{exe} -m pip install mlflow && {run}"
        )
    if template in ("ml-pipeline", "agent"):
        return (
            "Next: set entry in config/project.yaml to the command that already prints, "
            f"then {run}"
        )
    if template == "eval":
        return f"Next: {run}. It scores the shipped answers and does not call a model."
    if template == "compare":
        return f"Next: {run}. It counts matching lines and does not call a model."
    if template == "train":
        return f"Next: {run}. It fits the shipped rows and writes artifacts/fit.txt."
    return f"Next: {run}"

def _load(path):
    p = Path(path)
    f = p / "config/project.yaml" if p.is_dir() else p
    if not f.exists():
        raise FileNotFoundError(f"{f} not found")
    return yaml.safe_load(f.read_text()) or {}

def cmd_validate(a):
    try: meta = _load(a.path)
    except FileNotFoundError as e: print(f"error: {e}", file=sys.stderr); return 2
    errors = validate_metadata(meta, templates=_allowed_templates())
    project_dir = Path(a.path) if Path(a.path).is_dir() else Path(a.path).parent
    if Path(a.path).name == "project.yaml" and Path(a.path).parent.name == "config":
        project_dir = Path(a.path).parent.parent
    errors.extend(_policy_problems(meta, getattr(a, "policy", None), project_dir))
    if errors:
        print("INVALID:", file=sys.stderr)
        [print(f"  - {e}", file=sys.stderr) for e in errors]
        return 1
    print(f"OK: {meta['name']} (project={meta['project']}, owner={meta['owner']}, "
          f"cost_center={meta['cost_center']}, env={meta['environment']})")
    return 0

def cmd_tags(a):
    try: meta = _load(a.path)
    except FileNotFoundError as e: print(f"error: {e}", file=sys.stderr); return 2
    errors = validate_metadata(meta, templates=_allowed_templates())
    if errors:
        print("error: fix metadata first: " + "; ".join(errors), file=sys.stderr); return 1
    fmts = ["aws","mlflow","docker","k8s"] if a.format == "all" else [a.format]
    for fmt in fmts:
        if len(fmts) > 1: print(f"# {fmt}")
        print(format_tags(meta, fmt))
    return 0

def cmd_cost(a):
    try: meta = _load(a.path)
    except FileNotFoundError as e: print(f"error: {e}", file=sys.stderr); return 2
    errors = validate_metadata(meta, templates=_allowed_templates())
    if errors:
        print("error: fix metadata first: " + "; ".join(errors), file=sys.stderr); return 1
    print(format_tags(meta, "prometheus"))
    print(grafana_panel())
    return 0

def _project_dir(path):
    p = Path(path)
    if p.is_dir():
        return p
    if p.name == "project.yaml" and p.parent.name == "config":
        return p.parent.parent
    return p.parent

def cmd_report(a):
    """Print one note per path. Keep going after a bad path. Write nothing."""
    paths = list(a.paths or ["."])
    code = 0
    blocks = []
    explicit = getattr(a, "policy", None)
    for raw in paths:
        try:
            meta = _load(raw)
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            code = max(code, 2)
            continue
        except yaml.YAMLError as exc:
            print(f"error: {raw} is not valid YAML: {exc}", file=sys.stderr)
            code = max(code, 2)
            continue
        errors = validate_metadata(meta, templates=_allowed_templates())
        if errors:
            print(f"error: {raw}: fix metadata first: " + "; ".join(errors), file=sys.stderr)
            code = max(code, 1)
            continue
        project_dir = _project_dir(raw)
        try:
            policy = discover_policy(explicit, project_dir=project_dir)
        except PolicyError as exc:
            blocks.append(report_block(meta, [f"policy: {exc}"], raw))
            code = max(code, 1)
            continue
        if not policy:
            policy_lines = ["policy: none"]
        else:
            violations = enforce_policy(meta, policy)
            if violations:
                policy_lines = violations
                code = max(code, 1)
            else:
                policy_lines = ["policy: ok"]
        blocks.append(report_block(meta, policy_lines, raw))
    if blocks:
        print("\n\n".join(blocks))
    return code

def cmd_catalog(a):
    try: meta = _load(a.path)
    except FileNotFoundError as e: print(f"error: {e}", file=sys.stderr); return 2
    errors = validate_metadata(meta, templates=_allowed_templates())
    if errors:
        print("error: fix metadata first: " + "; ".join(errors), file=sys.stderr); return 1
    text = catalog_document(meta)
    print(text, end="" if text.endswith("\n") else "\n")
    if a.write:
        (_project_dir(a.path) / "catalog-info.yaml").write_text(text)
    return 0

def _fit_target(path, target_name):
    """Print a fit plan. Does not connect or copy. Returns an exit code."""
    try:
        meta = _load(path)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        registry = discover_targets()
    except TargetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    target = registry.get(target_name)
    if target is None:
        known = ", ".join(registry)
        print(f"error: target {target_name!r} is not in the registry. known: {known}",
              file=sys.stderr)
        return 2
    errors, plan = assess(meta, target)
    for item in errors:
        print(f"error: {item}", file=sys.stderr)
    if plan is not None:
        print(format_plan(plan))
    elif not errors:
        print(f"{target_name} satisfies {meta.get('name', path)}. No needs are declared.")
    return 1 if errors else 0

def cmd_doctor(a, announce=True):
    code, drift, errors, fixed, name = doctor(a.path, fix=a.fix)
    for line in errors:
        print(line, file=sys.stderr)
    for line in drift:
        print(line)
    for rel in fixed:
        print(f"fixed {rel}")
    target_name = getattr(a, "target", None)
    if target_name and code != 2:
        fit_code = _fit_target(a.path, target_name)
        code = code or fit_code
    if announce and code == 0 and name:
        print(f"OK: {name}")
    return code

def cmd_targets(a):
    action = getattr(a, "action", None)
    if action == "discover":
        try:
            path, target = discover_to(getattr(a, "file", None))
        except TargetError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"Wrote {path}")
        print(format_registry({target["name"]: target}))
        return 0
    if action == "onboard":
        describe = getattr(a, "describe", "") or ""
        endpoints = loopback_endpoints()
        ask = None
        if endpoints and describe.strip():
            ask = lambda text: ask_loopback(text, endpoints)
        return onboard(
            path=getattr(a, "file", None),
            describe=describe,
            yes=bool(getattr(a, "yes", False)),
            endpoints=endpoints,
            ask_model=ask,
        )
    try:
        registry = discover_targets(getattr(a, "file", None))
    except TargetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(format_registry(registry))
    return 0

def cmd_run(a):
    return run_project(
        a.path,
        record=bool(getattr(a, "record", False)),
        target=getattr(a, "target", None),
    )

def cmd_status(a):
    """Print the sidecar. Do not start the entry or write a file."""
    return report_status(a.path)

def cmd_stop(a):
    """Stop the always-on container named for this project. No other container."""
    return stop_project(a.path)

def cmd_ui(a):
    return serve(a.root, a.port)

def cmd_deploy(a):
    if a.dry_run and a.apply:
        print("error: pass only one of --dry-run and --apply", file=sys.stderr)
        return 2
    return run_deploy(a.path, target=a.target, apply=a.apply)

def cmd_connect(a):
    return connect_aws(profile=a.profile, region=a.region, access_role=a.access_role)

def cmd_check(a):
    """Run validate and doctor. Fail if either fails. Never rewrites files.

    When a command or stdout_record is set, also report an old entrypoint.
    That report does not rewrite main.py, and doctor --fix does not either.
    """
    a.fix = False
    validate_code = cmd_validate(a)
    if validate_code == 2:
        return 2
    doctor_code = cmd_doctor(a, announce=False)
    stale = []
    drifted = []
    if validate_code == 0 and doctor_code != 2:
        stale = entrypoint_problems(a.path)
        drifted = record_problems(a.path)
        for line in stale + drifted:
            print(line, file=sys.stderr)
    code = validate_code or doctor_code or (1 if stale or drifted else 0)
    if code == 0:
        try:
            meta = _load(a.path)
        except FileNotFoundError:
            meta = None
        if isinstance(meta, dict) and meta.get("name"):
            print(f"OK: {meta['name']}")
    return code

def cmd_compose(a):
    if a.write:
        return write_composition(a.path)
    return run_compose(a.path)

def cmd_upgrade(a):
    if not a.check:
        print("error: upgrade only checks. Pass --check. It does not apply.", file=sys.stderr)
        return 2
    return upgrade_check(a.path)

def main(argv=None):
    try:
        names = template_names()
    except TemplateError as e:
        print("error: template:", file=sys.stderr)
        [print(f"  - {item}", file=sys.stderr) for item in e.errors]
        return 2
    if not names:
        print("error: no templates discovered", file=sys.stderr)
        return 2
    p = argparse.ArgumentParser(prog="goldenpath",
        description="Launch ML/agent projects on a golden path: required metadata, propagated tags.")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="scaffold a new project")
    i.add_argument("name")
    i.add_argument("--owner", help="default: git config user.email, else the account name")
    i.add_argument("--project")
    i.add_argument("--cost-center", dest="cost_center", default="personal",
                   help="default: personal")
    i.add_argument("--environment", choices=ENVIRONMENTS, default="dev",
                   help="default: dev")
    default_template = "agent" if "agent" in names else names[0]
    i.add_argument("--template", choices=names, default=default_template,
                   help=f"default: {default_template}")
    i.add_argument("--description"); i.add_argument("--output", help="parent directory")
    i.add_argument("--policy", help="org policy YAML; default is discovery or none")
    i.add_argument("--force", action="store_true"); i.set_defaults(fn=cmd_init)
    v = sub.add_parser("validate", help="validate config/project.yaml")
    v.add_argument("path", nargs="?", default=".")
    v.add_argument("--policy", help="org policy YAML; default is discovery or none")
    v.set_defaults(fn=cmd_validate)
    t = sub.add_parser("tags", help="print propagated tags")
    t.add_argument("path", nargs="?", default=".")
    t.add_argument("--format", choices=["aws","mlflow","docker","k8s","prometheus","all"], default="all")
    t.set_defaults(fn=cmd_tags)
    cost = sub.add_parser("cost", help="print Prometheus labels and a Grafana panel")
    cost.add_argument("path", nargs="?", default=".")
    cost.set_defaults(fn=cmd_cost)
    rep = sub.add_parser("report", help="print owner, project, and policy for each path")
    rep.add_argument("paths", nargs="*", help="project directories or config/project.yaml files")
    rep.add_argument("--policy", help="org policy YAML; default is discovery or none")
    rep.set_defaults(fn=cmd_report)
    cat = sub.add_parser("catalog", help="print a Backstage Component")
    cat.add_argument("path", nargs="?", default=".")
    cat.add_argument("--write", action="store_true",
                     help="write catalog-info.yaml; does not edit project.yaml")
    cat.set_defaults(fn=cmd_catalog)
    d = sub.add_parser("doctor", help="check Dockerfile, CI env, and README against project.yaml")
    d.add_argument("path", nargs="?", default=".")
    d.add_argument("--fix", action="store_true",
                   help="rewrite those derived files from project.yaml; never edits project.yaml")
    d.add_argument("--target",
                   help="check capability fit against this registry name; does not connect")
    d.set_defaults(fn=cmd_doctor)
    tg = sub.add_parser("targets", help="list compute targets, discover this machine, or onboard")
    tg.add_argument("action", nargs="?", choices=("discover", "onboard"), default=None,
                    help="discover probes this machine; onboard confirms a table before it writes")
    tg.add_argument("--file", help="targets.yaml to read, or to write when discovering or onboarding")
    tg.add_argument("--describe", default="",
                    help="plain-English machines to add. Optional. Keywords win over a local model.")
    tg.add_argument("--yes", action="store_true",
                    help="write the onboard table. Without this, onboard writes nothing.")
    tg.set_defaults(fn=cmd_targets)
    r = sub.add_parser("run", help="run the project entrypoint with metadata env vars")
    r.add_argument("path", nargs="?", default=".")
    r.add_argument("--record", action="store_true",
                   help="save stdout to records/stdout.txt and print a diff. Does not use MLflow.")
    r.add_argument("--target",
                   help="print the fit plan for this registry name, then run locally. Does not copy.")
    r.set_defaults(fn=cmd_run)
    st = sub.add_parser("status", help="print the run sidecar and whether its hash matches")
    st.add_argument("path", nargs="?", default=".")
    st.set_defaults(fn=cmd_status)
    stop = sub.add_parser("stop", help="stop the always-on container for this project")
    stop.add_argument("path", nargs="?", default=".")
    stop.set_defaults(fn=cmd_stop)
    ui_parser = sub.add_parser("ui", help="open a local page for projects in this folder")
    ui_parser.add_argument("--root", default=".", help="folder to list (default: .)")
    ui_parser.add_argument("--port", type=int, default=8765)
    ui_parser.set_defaults(fn=cmd_ui)
    c = sub.add_parser("check", help="run validate and doctor; fail if either fails")
    c.add_argument("path", nargs="?", default=".")
    c.set_defaults(fn=cmd_check, fix=False)
    comp = sub.add_parser("compose", help="check a composition of pinned modules")
    comp.add_argument("path", nargs="?", default="goldenpath.yaml",
                      help="goldenpath.yaml, or a directory that contains it")
    comp.add_argument("--write", action="store_true",
                      help="write a thin root and CI. Does not apply or copy module bodies.")
    comp.set_defaults(fn=cmd_compose)
    up = sub.add_parser("upgrade", help="report pinned module bumps. Never applies.")
    up.add_argument("path", nargs="?", default="goldenpath.yaml",
                    help="goldenpath.yaml, or a directory that contains it")
    up.add_argument("--check", action="store_true",
                    help="read-only. Prints bumps and changes nothing.")
    up.set_defaults(fn=cmd_upgrade)
    conn = sub.add_parser("connect", help="save a cloud credential reference and check identity")
    conn_sub = conn.add_subparsers(dest="provider", required=True)
    aws_p = conn_sub.add_parser("aws", help="check AWS with a read-only identity call")
    aws_p.add_argument("--profile", help="AWS CLI profile name. The key stays in that profile.")
    aws_p.add_argument("--region", help="default: AWS_REGION, else us-east-1")
    aws_p.add_argument("--access-role", help="App Runner ECR access role ARN. Required only to apply.")
    aws_p.set_defaults(fn=cmd_connect)
    dep = sub.add_parser("deploy", help="deploy the project. Default target is local Docker.")
    dep.add_argument("path", nargs="?", default=".")
    dep.add_argument("--target", default="local-docker",
                     help="local-docker (default) or aws")
    dep.add_argument("--dry-run", action="store_true",
                     help="print the plan only (this is the default)")
    dep.add_argument("--apply", action="store_true",
                     help="local-docker: build and run. aws: one App Runner service.")
    dep.set_defaults(fn=cmd_deploy)
    a = p.parse_args(argv)
    return a.fn(a)

if __name__ == "__main__":
    sys.exit(main())
