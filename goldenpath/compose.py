"""Check a composition of pinned modules. Does not generate infra."""
import re
import sys
from pathlib import Path
import yaml
from .schema import REQUIRED, SLUG, validate_metadata
from .templates import TemplateError, template_names

_PIN = re.compile(r"^\d+\.\d+\.\d+$")
_SECRET_KEYS = {
    "aws_access_key_id", "aws_secret_access_key", "aws_session_token",
    "secret_access_key", "access_key_id", "session_token", "password", "secret",
}
_PROFILE_FIELDS = ("account", "region", "network")


def shipped_modules_root():
    packaged = Path(__file__).resolve().parent / "builtin_modules"
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[1] / "modules"


def shipped_recipes_root():
    packaged = Path(__file__).resolve().parent / "builtin_recipes"
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[1] / "recipes"


def read_composition(path, modules_root=None, recipes_root=None):
    """Return file, data, errors, selected, code. code is 0, 1, or 2."""
    file = _locate(path)
    if not file.is_file():
        return file, None, [], [], 2
    try:
        data = yaml.safe_load(file.read_text())
    except yaml.YAMLError as exc:
        return file, None, [str(exc)], [], 2
    if not isinstance(data, dict):
        return file, data, ["composition must be a mapping"], [], 1
    errors, selected = validate_composition(
        data,
        composition_dir=file.parent,
        modules_root=modules_root,
        recipes_root=recipes_root,
    )
    return file, data, errors, selected, (1 if errors else 0)


def run_compose(path, modules_root=None, recipes_root=None):
    """Exit 0 when goldenpath.yaml is valid, 1 when it is not, 2 when unread."""
    file, data, errors, selected, code = read_composition(
        path, modules_root=modules_root, recipes_root=recipes_root,
    )
    if not file.is_file():
        print(f"error: {file} not found", file=sys.stderr)
        return 2
    if code == 2:
        print(f"error: {file} is not valid YAML: {errors[0]}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print("error: composition must be a mapping", file=sys.stderr)
        return 1
    if errors:
        _print_invalid(errors)
        return 1
    print(_format_ok(data, selected))
    return 0


def _print_invalid(errors):
    print("error: composition is invalid:", file=sys.stderr)
    for item in errors:
        print(f"  - {item}", file=sys.stderr)


def validate_composition(data, composition_dir=".", modules_root=None, recipes_root=None):
    """Return (errors, selected modules). An empty error list is valid."""
    errors = []
    if not isinstance(data, dict):
        return ["composition must be a mapping"], []
    errors.extend(_secret_errors(data, "composition"))
    meta = data.get("metadata")
    if not isinstance(meta, dict):
        errors.append("metadata is required")
        meta = {}
    else:
        errors.extend(validate_metadata(meta, templates=_allowed_templates()))
    recipe, recipe_errors = _recipe(data, _roots(recipes_root, shipped_recipes_root()))
    errors.extend(recipe_errors)
    entries = _entries(data, recipe, errors)
    selected = []
    names = []
    roots = _roots(modules_root, shipped_modules_root())
    for entry in entries:
        module, entry_errors = _module_entry(entry, roots, Path(composition_dir))
        errors.extend(entry_errors)
        if module is None:
            continue
        names.append(module["name"])
        selected.append(module)
        errors.extend(_input_errors(module, meta))
        errors.extend(_metadata_errors(module, meta))
    if len(names) != len(set(names)):
        errors.append("a module is listed more than once")
    recipe_names = {item["name"] for item in recipe["modules"]} if recipe else None
    for module in selected:
        if recipe_names is not None and module["name"] not in recipe_names:
            errors.append(f"{module['name']} is not in recipe {recipe['name']}")
        for dep in module["requires"]:
            if dep not in names:
                errors.append(
                    f"{module['name']} requires {dep}, which is not in this composition"
                )
    errors.extend(_profile_errors(data.get("profiles")))
    return errors, selected


def _locate(path):
    file = Path(path)
    if file.is_dir():
        return file / "goldenpath.yaml"
    return file


def _roots(extra, shipped):
    roots = []
    if extra is not None:
        roots.append(Path(extra))
    roots.append(Path(shipped))
    return roots


def _allowed_templates():
    try:
        found = template_names()
    except TemplateError:
        found = ()
    from .schema import TEMPLATES
    return tuple(dict.fromkeys((*TEMPLATES, *found)))


def _pinned(value):
    return isinstance(value, str) and bool(_PIN.match(value))


def _recipe(data, roots):
    name = data.get("recipe")
    if name is None:
        return None, []
    errors = []
    if not isinstance(name, str) or not SLUG.match(name):
        return None, [f"recipe {name!r} is invalid (lowercase slug)"]
    if not _pinned(data.get("recipe_version")):
        errors.append(f"recipe {name} version is not pinned")
    found = _find(roots, name, "recipe.yaml")
    if found is None:
        errors.append(f"recipe {name} was not found")
        return None, errors
    loaded, manifest_errors = _load_recipe(found)
    errors.extend(manifest_errors)
    if loaded is None:
        return None, errors
    if loaded["name"] != name:
        errors.append(f"recipe {name} manifest name is {loaded['name']}")
    pinned = data.get("recipe_version")
    if _pinned(pinned) and loaded["version"] != pinned:
        errors.append(
            f"recipe {name} is pinned to {pinned} but the recipe is {loaded['version']}"
        )
    return loaded, errors


def _entries(data, recipe, errors):
    listed = data.get("modules") if "modules" in data else None
    if listed is None:
        if recipe is None:
            errors.append("modules are required when no recipe is set")
            return []
        return list(recipe["modules"])
    if not isinstance(listed, list) or not listed:
        errors.append("modules must be a non-empty list")
        return []
    return listed


def _module_entry(entry, roots, composition_dir):
    if not isinstance(entry, dict):
        return None, ["each module must be a mapping"]
    name = entry.get("name")
    if not isinstance(name, str) or not SLUG.match(name):
        return None, [f"module name {name!r} is invalid (lowercase slug)"]
    errors = []
    if not _pinned(entry.get("version")):
        errors.append(f"{name} version is not pinned")
    path = entry.get("path")
    manifest_path = None
    if path is not None:
        manifest_path, path_error = _entry_path(composition_dir, path, name)
        if path_error:
            errors.append(path_error)
    else:
        manifest_path = _find(roots, name, "module.yaml")
        if manifest_path is None:
            errors.append(f"{name} was not found")
    if manifest_path is None:
        return None, errors
    loaded, manifest_errors = _load_module(manifest_path)
    errors.extend(manifest_errors)
    if loaded is None:
        return None, errors
    if loaded["name"] != name:
        errors.append(f"{name} manifest name is {loaded['name']}")
        return None, errors
    if _pinned(entry.get("version")) and loaded["version"] != entry["version"]:
        errors.append(
            f"{name} is pinned to {entry['version']} but the module is {loaded['version']}"
        )
    loaded["pin"] = entry.get("version") if isinstance(entry.get("version"), str) else ""
    provided = entry.get("inputs", {})
    if provided is None:
        provided = {}
    if not isinstance(provided, dict):
        errors.append(f"{name} inputs must be a mapping")
        provided = {}
    loaded["provided"] = provided
    return loaded, errors


def _entry_path(composition_dir, path, name):
    if not isinstance(path, str) or not path.strip():
        return None, f"{name} path is invalid"
    if Path(path).is_absolute() or ".." in Path(path).parts:
        return None, f"{name} path must stay inside the composition directory"
    manifest = (composition_dir / path / "module.yaml").resolve()
    try:
        manifest.relative_to(composition_dir.resolve())
    except ValueError:
        return None, f"{name} path must stay inside the composition directory"
    if not manifest.is_file():
        return None, f"{name} was not found"
    return manifest, None


def _find(roots, name, filename):
    for root in roots:
        candidate = Path(root) / name / filename
        if candidate.is_file():
            return candidate
    return None


def _load_module(path):
    data, error = _read(path)
    if error:
        return None, [error]
    return _normalize_module(data, path)


def _load_recipe(path):
    data, error = _read(path)
    if error:
        return None, [error]
    return _normalize_recipe(data, path)


def _read(path):
    try:
        data = yaml.safe_load(Path(path).read_text())
    except OSError as exc:
        return None, f"{path} could not be read: {exc}"
    except yaml.YAMLError as exc:
        return None, f"{path} is not valid YAML: {exc}"
    if not isinstance(data, dict):
        return None, f"{path} must be a mapping"
    return data, None


def _normalize_module(data, path):
    errors = []
    name = data.get("name")
    label = name if isinstance(name, str) else path.name
    if not isinstance(name, str) or not SLUG.match(name):
        errors.append(f"{label} name is invalid (lowercase slug)")
    if Path(path).parent.name != name:
        errors.append(f"{label} directory name must match the manifest")
    if not _pinned(data.get("version")):
        errors.append(f"{label} manifest version is not pinned")
    engine = data.get("engine", "terraform")
    if engine != "terraform":
        errors.append(f"{label} engine {engine!r} is not available; this version uses terraform")
    inputs, input_errors = _interface(data.get("inputs"), f"{label} inputs", keyed=True)
    outputs, output_errors = _interface(data.get("outputs"), f"{label} outputs", keyed=True)
    errors.extend(input_errors)
    errors.extend(output_errors)
    requires = data.get("requires")
    if not isinstance(requires, list) or not all(isinstance(item, str) and SLUG.match(item) for item in requires):
        errors.append(f"{label} requires must be a list of module names")
        requires = []
    required_metadata = data.get("required_metadata")
    if (
        not isinstance(required_metadata, list)
        or not required_metadata
        or not all(isinstance(item, str) and item.strip() for item in required_metadata)
    ):
        errors.append(f"{label} required_metadata must list the metadata fields it needs")
        required_metadata = []
    capabilities = _string_list(data.get("capabilities"), f"{label} capabilities", errors)
    cost_drivers = _string_list(data.get("cost_drivers"), f"{label} cost_drivers", errors)
    infra = data.get("infra")
    if not isinstance(infra, str) or not infra.strip() or infra.startswith(("/", "\\")) or ".." in Path(infra).parts:
        errors.append(f"{label} infra must be a relative path inside the module")
        infra = ""
    if errors:
        return None, errors
    return {
        "name": name,
        "version": data["version"],
        "engine": engine,
        "inputs": inputs,
        "outputs": outputs,
        "requires": requires,
        "required_metadata": required_metadata,
        "capabilities": capabilities,
        "cost_drivers": cost_drivers,
        "infra": infra,
        "provided": {},
    }, []


def _normalize_recipe(data, path):
    errors = []
    name = data.get("name")
    if not isinstance(name, str) or not SLUG.match(name):
        errors.append(f"{path} recipe name is invalid")
    if Path(path).parent.name != name:
        errors.append(f"{name or path} directory name must match the recipe")
    if not _pinned(data.get("version")):
        errors.append(f"{name or path} recipe version is not pinned")
    modules = data.get("modules")
    if not isinstance(modules, list) or not modules:
        errors.append(f"{name or path} modules must be a non-empty list")
        modules = []
    cleaned = []
    for item in modules:
        if not isinstance(item, dict):
            errors.append(f"{name or path} module entry must be a mapping")
            continue
        module_name = item.get("name")
        if not isinstance(module_name, str) or not SLUG.match(module_name):
            errors.append(f"{name or path} lists an invalid module name")
            continue
        if not _pinned(item.get("version")):
            errors.append(f"{module_name} version is not pinned")
        inputs = item.get("inputs", {})
        if inputs is None:
            inputs = {}
        if not isinstance(inputs, dict):
            errors.append(f"{module_name} inputs must be a mapping")
            inputs = {}
        cleaned.append({"name": module_name, "version": item.get("version"), "inputs": inputs})
    if errors:
        return None, errors
    return {"name": name, "version": data["version"], "modules": cleaned}, []


def _interface(value, label, keyed):
    if value is None:
        return {}, [f"{label} are required"]
    if not isinstance(value, dict):
        return {}, [f"{label} must be a mapping"]
    cleaned = {}
    errors = []
    for name, spec in value.items():
        if not isinstance(name, str) or not SLUG.match(name):
            errors.append(f"{label} name {name!r} is invalid")
            continue
        if not isinstance(spec, dict):
            errors.append(f"{label} {name} must be a mapping")
            continue
        if keyed and not isinstance(spec.get("required"), bool):
            errors.append(f"{label} {name} required must be true or false")
        description = spec.get("description")
        if not isinstance(description, str) or not description.strip():
            errors.append(f"{label} {name} description is required")
        cleaned[name] = {
            "required": bool(spec.get("required")),
            "description": description if isinstance(description, str) else "",
        }
    return cleaned, errors


def _string_list(value, label, errors):
    if not isinstance(value, list) or not value or not all(isinstance(item, str) and item.strip() for item in value):
        errors.append(f"{label} must be a list of names")
        return []
    return list(value)


def _input_errors(module, meta):
    errors = []
    provided = module.get("provided") or {}
    for name, spec in module["inputs"].items():
        if not spec.get("required"):
            continue
        value = provided.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"{module['name']} input {name} is required")
    return errors


def _metadata_errors(module, meta):
    errors = []
    for field in module["required_metadata"]:
        if field in REQUIRED:
            continue
        value = meta.get(field) if isinstance(meta, dict) else None
        if value is None or (isinstance(value, str) and not str(value).strip()):
            errors.append(f"{module['name']} requires metadata {field}")
    return errors


def _profile_errors(profiles):
    if not isinstance(profiles, dict) or not profiles:
        return ["profiles are required"]
    errors = []
    for name, body in profiles.items():
        if not isinstance(name, str) or not SLUG.match(name):
            errors.append(f"profile {name!r} is invalid (lowercase slug)")
            continue
        if not isinstance(body, dict):
            errors.append(f"profile {name} must be a mapping")
            continue
        for field in _PROFILE_FIELDS:
            value = body.get(field)
            if not isinstance(value, str) or not SLUG.match(value.strip()):
                errors.append(f"profile {name} {field} is required")
    return errors


def _secret_errors(value, where):
    found = []

    def walk(node):
        if isinstance(node, dict):
            for key, item in node.items():
                normalized = str(key).lower().replace("-", "_")
                if normalized in _SECRET_KEYS:
                    found.append(f"{where} refuses to store {key}")
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str) and node.startswith(("AKIA", "ASIA")):
            found.append(f"{where} refuses a secret value")

    walk(value)
    return found


def _format_ok(data, selected):
    title = data.get("recipe") or "modules"
    lines = [f"OK: {title}"]
    for module in selected:
        lines.append(f"  {module['name']} {module['version']}")
    lines.append("profiles: " + ", ".join(data.get("profiles") or ()))
    lines.append("Next: pins are in this file. Infra is not generated yet.")
    lines.append("Next: goldenpath compose --write  # thin root only. It does not apply.")
    return "\n".join(lines)
