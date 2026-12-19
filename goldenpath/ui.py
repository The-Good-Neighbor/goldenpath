"""Local web UI. It calls the CLI functions; it does not reimplement them."""
import html
import io
import secrets
import sys
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, quote, unquote, urlparse
import yaml
from .defaults import default_owner
from .deploy import run_deploy
from .doctor import doctor
from .probe import discover_to
from .run import run_project
from .schema import ENVIRONMENTS, SLUG
from .targets import TargetError, discover_targets, format_registry
from .templates import TemplateError, template_names

EDITABLE = ("name", "owner", "project", "cost_center", "environment", "template", "description")
HOST = "127.0.0.1"

def serve(root=".", port=8765):
    """Listen on loopback until interrupted. Prints one next-step line."""
    ui = UI(root)
    try:
        httpd = ThreadingHTTPServer((HOST, port), _handler(ui))
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    bound = httpd.server_address[1]
    print(f"Next: open http://{HOST}:{bound}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        httpd.server_close()
    return 0

class UI:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.token = secrets.token_urlsafe(16)

    def handle(self, method, path, form):
        path = urlparse(path).path or "/"
        if path != "/" and path.endswith("/"):
            path = path[:-1]
        if method == "POST" and _field(form, "token") != self.token:
            return _response(400, _page("Try again", "reload the page and try again.", ""))
        if method == "GET" and path == "/":
            return _response(200, self._home())
        if path == "/new":
            return self._new(method, form)
        if path == "/targets":
            return _response(200, self._targets(None))
        if method == "POST" and path == "/targets/discover":
            return self._discover()
        if path == "/project" or path.startswith("/project/"):
            return self._project(method, None, path[len("/project"):].lstrip("/"), form)
        if path.startswith("/p/"):
            parts = [unquote(part) for part in path[3:].split("/") if part != ""]
            if not parts:
                return self._missing()
            return self._project(method, parts[0], "/".join(parts[1:]), form)
        return self._missing()

    def _home(self):
        rows = []
        for name, project in self._projects():
            meta = _read_meta(project) or {}
            label = meta.get("name") or (self.root.name if name is None else name)
            href = "/project" if name is None else "/p/" + quote(name)
            detail = esc(meta.get("template") or "")
            rows.append(
                f"<li><a href=\"{href}\">{esc(label)}</a> "
                f"({detail}, {esc(meta.get('environment') or 'unknown')})</li>"
            )
        if not rows:
            body = "<p>No projects in this folder.</p>" + self._link("Create a project", "/new", primary=True)
            return _page("Projects", "create a project.", body)
        body = "<ul>\n" + "\n".join(rows) + "\n</ul>\n" + self._link("Or create a project", "/new")
        return _page("Projects", "open a project.", body)

    def _new(self, method, form):
        error = ""
        if method == "POST":
            name = (_field(form, "name") or "").strip()
            if not name:
                error = "Name is required."
            else:
                code, _out, err = _capture(lambda: _cmd_init(_init_args(self.root, form)))
                if code == 0:
                    return _redirect("/p/" + quote(name))
                error = err or _out or "Could not create the project."
        body = ""
        if error:
            body += f"<pre>{esc(error)}</pre>"
        body += self._create_form()
        nxt = "fix the details below." if error else "create the project."
        return _response(200, _page("New project", nxt, body))

    def _project(self, method, name, action, form):
        project = self._open(name)
        if project is None:
            return self._missing()
        if method == "GET" and action == "":
            return _response(200, self._project_page(project))
        if method != "POST" or action not in ("save", "fix", "run", "deploy"):
            return self._missing()
        result = None
        if action == "save":
            self._save(project, form)
        elif action == "fix":
            _capture(lambda: _cmd_doctor(SimpleNamespace(path=str(project), fix=True, target=None)))
        elif action == "run":
            code, out, err = _capture(lambda: run_project(project, capture=True))
            result = {"kind": "run", "code": code, "text": _joined(out, err)}
        else:
            code, out, err = _capture(lambda: run_deploy(project, target="local-docker", apply=False))
            result = {"kind": "deploy", "code": code, "text": _joined(out, err)}
        return _response(200, self._project_page(project, result))

    def _targets(self, notice):
        try:
            text = format_registry(discover_targets())
            problem = ""
        except TargetError as exc:
            text = ""
            problem = str(exc)
        body = ""
        if notice:
            body += f"<pre>{esc(notice)}</pre>"
        if problem:
            body += f"<pre>{esc(problem)}</pre>"
            return _page("Machines", "fix the targets file.", body)
        body += f"<pre>{esc(text)}</pre>"
        body += (
            "<form method=\"post\" action=\"/targets/discover\">"
            f"{self._hidden()}"
            "<button class=\"primary\" type=\"submit\">Record this machine</button>"
            "</form>"
        )
        return _page("Machines", "record this machine.", body)

    def _discover(self):
        try:
            path, target = discover_to(None)
        except TargetError as exc:
            return _response(200, self._targets(str(exc)))
        notice = f"Wrote {path}\n{format_registry({target['name']: target})}"
        return _response(200, self._targets(notice))

    def _project_page(self, project, result=None):
        meta = _read_meta(project)
        ok, drift, detail = _status(project)
        nxt = _next_line(ok, drift, result)
        body = ""
        if result:
            label = "Run" if result["kind"] == "run" else "Deploy plan"
            body += f"<h2>{label}</h2><p>Exited {result['code']}.</p><pre>{esc(result['text'])}</pre>"
        if not ok:
            body += f"<pre>{esc(detail)}</pre>"
        elif drift:
            body += "<p>The Dockerfile, CI workflow, or README no longer matches these details.</p>"
            body += f"<pre>{esc(chr(10).join(drift))}</pre>"
        if isinstance(meta, dict):
            body += self._edit_form(project, meta, primary=nxt.startswith("fix"))
        if ok and drift:
            body += self._action_form(project, "fix", "Update the generated files", primary=True)
        if ok and not drift:
            body += self._action_form(
                project, "run", "Run this project", primary=nxt.startswith("run")
            )
            body += self._action_form(
                project, "deploy", "Show the deploy plan",
                primary=nxt.startswith("show"),
            )
        elif ok and drift:
            body += self._action_form(project, "run", "Run this project", primary=False)
        return _page(str((meta or {}).get("name") or project.name), nxt, body)

    def _save(self, project, form):
        path = project / "config" / "project.yaml"
        meta = _read_meta(project)
        if not isinstance(meta, dict):
            return
        for key in EDITABLE:
            if key not in form:
                continue
            value = _field(form, key)
            if value is None:
                continue
            if key == "description" and not value.strip():
                meta.pop("description", None)
            else:
                meta[key] = value
        path.write_text(yaml.safe_dump(meta, sort_keys=False))

    def _projects(self):
        found = []
        if (self.root / "config" / "project.yaml").is_file():
            found.append((None, self.root))
        if not self.root.is_dir():
            return found
        for child in sorted(self.root.iterdir(), key=lambda item: item.name):
            if not child.is_dir() or not SLUG.match(child.name):
                continue
            if self._open(child.name) is not None:
                found.append((child.name, child))
        return found

    def _open(self, name):
        if name is None:
            candidate = self.root
        elif isinstance(name, str) and SLUG.match(name):
            candidate = self.root / name
        else:
            return None
        config = candidate / "config" / "project.yaml"
        if not config.is_file():
            return None
        try:
            resolved = candidate.resolve()
            root = self.root.resolve()
        except OSError:
            return None
        if resolved != root and root not in resolved.parents:
            return None
        if name is not None and resolved.parent != root:
            return None
        return resolved

    def _create_form(self):
        try:
            names = template_names()
        except TemplateError as exc:
            return f"<pre>{esc(exc)}</pre>"
        owner = default_owner()
        template = "agent" if "agent" in names else names[0]
        return (
            "<form method=\"post\" action=\"/new\">"
            f"{self._hidden()}"
            f"{_input('name', 'Name', '')}"
            f"{_input('owner', 'Owner', owner)}"
            f"{_input('cost_center', 'Cost center', 'personal')}"
            f"{_select('environment', 'Environment', ENVIRONMENTS, 'dev')}"
            f"{_select('template', 'Template', names, template)}"
            "<button class=\"primary\" type=\"submit\">Create the project</button>"
            "</form>"
        )

    def _edit_form(self, project, meta, primary):
        try:
            names = list(template_names())
        except TemplateError:
            names = []
        selected = str(meta.get("template") or "")
        if selected and selected not in names:
            names = [selected, *names]
        env = str(meta.get("environment") or "")
        envs = list(ENVIRONMENTS)
        if env and env not in envs:
            envs = [env, *envs]
        action = _action_path(self.root, project, "save")
        klass = " class=\"primary\"" if primary else ""
        return (
            f"<form method=\"post\" action=\"{action}\">"
            f"{self._hidden()}"
            f"{_input('name', 'Name', meta.get('name') or '')}"
            f"{_input('owner', 'Owner', meta.get('owner') or '')}"
            f"{_input('project', 'Project', meta.get('project') or '')}"
            f"{_input('cost_center', 'Cost center', meta.get('cost_center') or '')}"
            f"{_select('environment', 'Environment', envs, env)}"
            f"{_select('template', 'Template', names, selected)}"
            f"{_input('description', 'Description', meta.get('description') or '')}"
            f"<button{klass} type=\"submit\">Save details</button>"
            "</form>"
        )

    def _action_form(self, project, action, label, primary):
        href = _action_path(self.root, project, action)
        klass = " class=\"primary\"" if primary else ""
        return (
            f"<form method=\"post\" action=\"{href}\">"
            f"{self._hidden()}"
            f"<button{klass} type=\"submit\">{esc(label)}</button>"
            "</form>"
        )

    def _hidden(self):
        return f"<input type=\"hidden\" name=\"token\" value=\"{esc(self.token)}\">"

    def _link(self, label, href, primary=False):
        klass = " class=\"primary\"" if primary else ""
        return f"<p><a{klass} href=\"{href}\">{esc(label)}</a></p>"

    def _missing(self):
        body = self._link("Back to projects", "/")
        return _response(404, _page("Not found", "go back to projects.", body))

def _init_args(root, form):
    project = _field(form, "project")
    return SimpleNamespace(
        name=(_field(form, "name") or "").strip(),
        owner=_field(form, "owner"),
        project=project if project else None,
        cost_center=_field(form, "cost_center"),
        environment=_field(form, "environment") or "dev",
        template=_field(form, "template") or "agent",
        description=_field(form, "description") or "",
        output=str(root),
        policy=None,
        force=False,
    )

def _cmd_init(args):
    from .cli import cmd_init
    return cmd_init(args)

def _cmd_validate(args):
    from .cli import cmd_validate
    return cmd_validate(args)

def _cmd_doctor(args):
    from .cli import cmd_doctor
    return cmd_doctor(args)

def _status(project):
    code, out, err = _capture(lambda: _cmd_validate(SimpleNamespace(path=str(project), policy=None)))
    _doc_code, drift, _errors, _fixed, _name = doctor(project, fix=False)
    return code == 0, drift, (err or out).strip()

def _next_line(ok, drift, result):
    if result and result["kind"] == "run" and result["code"] != 0:
        return "read the error below."
    if result and result["kind"] == "run" and result["code"] == 0:
        return "show the deploy plan."
    if result and result["kind"] == "deploy":
        return "run this project."
    if not ok:
        return "fix the details below."
    if drift:
        return "update the generated files."
    return "run this project."

def _action_path(root, project, action):
    if project.resolve() == root.resolve():
        base = "/project"
    else:
        base = "/p/" + quote(project.name)
    return f"{base}/{action}"

def _read_meta(project):
    path = project / "config" / "project.yaml"
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None

def _capture(fn):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fn()
    return code, out.getvalue(), err.getvalue()

def _joined(out, err):
    parts = [part.strip("\n") for part in (out, err) if part and part.strip("\n")]
    return "\n".join(parts)

def _field(form, key):
    if key not in form:
        return None
    value = form.get(key)
    if isinstance(value, list):
        return value[0] if value else ""
    return value

def _input(name, label, value):
    return (
        f"<label>{esc(label)}"
        f"<input name=\"{esc(name)}\" value=\"{esc(value)}\"></label>"
    )

def _select(name, label, choices, selected):
    options = []
    for choice in choices:
        mark = " selected" if str(choice) == str(selected) else ""
        options.append(f"<option value=\"{esc(choice)}\"{mark}>{esc(choice)}</option>")
    return (
        f"<label>{esc(label)}<select name=\"{esc(name)}\">"
        + "".join(options)
        + "</select></label>"
    )

def _page(title, nxt, body):
    return (
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{esc(title)}</title><style>{_CSS}</style></head><body>"
        "<nav><a href=\"/\">Projects</a> · <a href=\"/targets\">Machines</a></nav>"
        f"<h1>{esc(title)}</h1><p class=\"next\">Next: {esc(nxt)}</p>{body}</body></html>"
    )

def _response(status, body, headers=None):
    base = {"Content-Type": "text/html; charset=utf-8"}
    if headers:
        base.update(headers)
    return status, base, body

def _redirect(location):
    return 303, {"Location": location, "Content-Type": "text/html; charset=utf-8"}, ""

def esc(value):
    return html.escape(str(value), quote=True)

def _handler(ui):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_GET(self):
            self._go("GET", {})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > 65536:
                self._send(*_response(400, _page("Try again", "reload the page and try again.", "")))
                return
            raw = self.rfile.read(length).decode("utf-8", "replace")
            self._go("POST", parse_qs(raw, keep_blank_values=True))

        def _go(self, method, form):
            self._send(*ui.handle(method, self.path, form))

        def _send(self, status, headers, body):
            data = body.encode()
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler

_CSS = (
    "body{font:16px/1.45 system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem}"
    "label{display:block;margin:0.6rem 0}input,select{display:block;width:100%;margin-top:0.2rem}"
    "button,.primary{margin:0.4rem 0.4rem 0.4rem 0}"
    "pre{white-space:pre-wrap;background:#f4f4f4;padding:0.6rem}"
    ".next{font-weight:700}"
)
