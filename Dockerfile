# ingv-shakemap in a container: the library, the `ingv-shakemap` command and
# the `ingv-shakemap-mcp` server (target "app"), Jupyter with the example
# notebooks (target "notebooks") and the page for a municipality (target
# "web"). Built from this folder, so it runs the code you see.
#
#   make up          the MCP server on http://localhost:8774/mcp
#   make notebooks   Jupyter on http://localhost:8890
#   make app-up      the page for a municipality on http://localhost:3010

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DATA_ROOT=/data

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --extra mcp

RUN useradd --create-home --uid 1000 shakemap \
    && mkdir -p /data/ingv-shakemap \
    && chown shakemap /data/ingv-shakemap
USER shakemap
WORKDIR /home/shakemap

EXPOSE 8774
CMD ["ingv-shakemap-mcp"]


FROM app AS notebooks

USER root
WORKDIR /app
RUN uv sync --locked --no-dev --no-editable --extra mcp --group examples
# The notebooks read the maps of the benchmark, at the same relative path.
COPY benchmarks /home/shakemap/benchmarks
COPY notebooks /home/shakemap/notebooks
RUN chown -R shakemap /home/shakemap
USER shakemap
WORKDIR /home/shakemap/notebooks

EXPOSE 8888
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--port=8888", "--no-browser"]


FROM app AS web

USER root
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN uv sync --locked --no-dev --no-editable --extra mcp --group app
COPY app ./app
RUN sh app/vendor.sh && chown -R shakemap /app/app
USER shakemap

EXPOSE 3010
CMD ["uvicorn", "--factory", "app.api:create_app", "--host", "0.0.0.0", "--port", "3010"]
