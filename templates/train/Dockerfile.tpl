FROM python:3.12-slim
LABEL goldenpath.name="{{name}}"
LABEL goldenpath.project="{{project}}"
LABEL goldenpath.owner="{{owner}}"
LABEL goldenpath.cost-center="{{cost_center}}"
LABEL goldenpath.environment="{{environment}}"
LABEL goldenpath.template="{{template}}"
LABEL goldenpath.managed-by="goldenpath"
WORKDIR /app
COPY pyproject.toml ./
COPY config/ ./config/
COPY src/ ./src/
COPY fixtures/ ./fixtures/
RUN pip install --no-cache-dir .
CMD ["python","-m","{{pkg}}.main"]
