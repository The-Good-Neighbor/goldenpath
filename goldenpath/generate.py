"""Render a discovered template directory into a project."""
from pathlib import Path
import yaml
from .templates import TemplateError, load_template, render_context, render_text, template_stamp

def generate(meta, dest, force=False, home=None):
    dest = Path(dest)
    try:
        directory, spec = load_template(meta["template"], home=home)
    except TemplateError:
        raise
    if dest.exists() and any(dest.iterdir()) and not force:
        raise FileExistsError(f"{dest} exists and is not empty (use --force)")
    ctx = render_context(meta, spec.get("variables") or {})
    recorded = dict(meta)
    recorded["template_stamp"] = template_stamp(directory, spec)
    written = []
    for entry in spec["files"]:
        dest_rel = render_text(entry["dest"], ctx)
        target = dest / dest_rel
        if dest.resolve() not in target.resolve().parents:
            raise TemplateError([f"dest {dest_rel!r} escapes the project"])
        if entry.get("render") == "metadata":
            content = yaml.safe_dump(recorded, sort_keys=False)
        else:
            content = render_text((directory / entry["src"]).read_text(), ctx)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        written.append(dest_rel)
    return written
