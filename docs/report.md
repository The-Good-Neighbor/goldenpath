# Report

`goldenpath report` prints one note per path you pass. The first line is that path, so two projects with the same name stay distinct. Then the identity fields. `template_version` and `template_stamp` are printed only when the yaml already has those keys. The last line is `policy: none`, `policy: ok`, or the rule that failed.

A missing path exits 2, and the other paths are still printed. Bad metadata or a failed rule exits 1, and the other paths are still printed. The command writes nothing, does not search past the paths you named, and does not phone home.

`examples/packs/example-org/prod-only.yaml` is a policy that allows only `prod`. Pass it with `--policy` when you want that rule on the note.
