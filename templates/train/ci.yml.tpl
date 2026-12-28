name: ci
on: [push, pull_request]
env:
  GOLDENPATH_NAME: {{name}}
  GOLDENPATH_PROJECT: {{project}}
  GOLDENPATH_OWNER: {{owner}}
  GOLDENPATH_COST_CENTER: {{cost_center}}
  GOLDENPATH_ENVIRONMENT: {{environment}}
  GOLDENPATH_TEMPLATE: {{template}}
  GOLDENPATH_MANAGED_BY: goldenpath
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: The-Good-Neighbor/goldenpath@main
        with:
          path: .
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - run: pip install -e . pytest
      - run: pytest -q
