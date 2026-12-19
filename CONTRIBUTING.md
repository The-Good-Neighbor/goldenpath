# Contributing

goldenpath is Apache-2.0. Small patches are welcome. The free CLI stays the
thing a person can run on a laptop with no account.

## Dev setup

Python 3.11 or 3.12.

```bash
git clone https://github.com/The-Good-Neighbor/goldenpath.git
cd goldenpath
python3 -m pip install -e .
python3 -m unittest discover -s tests -v
```

`pip install -e .` uses the `templates/` directory in the checkout. A
non-editable install copies those templates into the package so
`goldenpath init` works from the wheel.

## Clean room

Do not commit employer code, internal templates, customer names, credentials,
tokens, or cloud account identifiers. Examples stay generic (`adam`,
`CC-1042`, `churn-model`). If a change needs a secret to demonstrate, the
change is wrong.

## Add a template

Create `templates/<name>/` (or `~/.config/goldenpath/templates/<name>/` for a
template that should not be in this repo). `<name>` is a lowercase slug and
must match `name` in `template.yaml`.

The manifest needs:

- `name` and a one-line `description`
- `variables`: a mapping of placeholder names. Each value is empty or
  `{default: "..."}`. `pkg` is filled from `name` with hyphens turned into
  underscores. `template_version` defaults to the manifest value.
- `files`: a list of `{src, dest}` entries. `src` is a file in the template
  directory. `dest` is the path written into the new project and must stay
  inside that project. Use `{{variable}}` in file contents and in `dest`.
  `config/project.yaml` is the exception: `render: metadata` and no `src`.
  The CLI writes it with PyYAML so quoting stays exact.

A user template with the same name overrides the built-in. A broken manifest
fails discovery instead of being skipped. Run the unit tests after adding one.
Do not add an MLflow (or other) dependency to the goldenpath package itself.
Generated projects may depend on whatever they need.
