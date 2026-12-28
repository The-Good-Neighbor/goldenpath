# example-org

Copy `policy.yaml` or `prod-only.yaml` to `goldenpath-policy.yaml`, or pass
the file with `--policy`. `prod-only.yaml` allows the environment `prod`
only. Every other field matches `policy.yaml`, including `name: example-org`
and the project pattern.

`templates.txt` names the built-in templates this org allows. `eval`,
`compare`, and `train` are built-ins. This pack does not allow them. Do not copy a
template directory from this folder. There is not one here. An empty
`template.yaml` would hide the real template.
