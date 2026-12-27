# Cost

`goldenpath cost` prints the project tags as Prometheus labels, then a Grafana panel. The panel expression groups by `goldenpath_cost_center`. Label keys replace `:` and `-` with `_`. Values are not rewritten. `CC-1042` stays `CC-1042`.

The command writes nothing. It does not query Prometheus, start Grafana, or read a billing export.
