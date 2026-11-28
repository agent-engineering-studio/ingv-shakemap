.PHONY: help check lint format typecheck test benchmark benchmark-record build docs docs-serve \
	images notebooks-run init data app demo docker docker-build start stop up app-up notebooks \
	cli shell health ps logs restart down clean data-dir

# Containers. Every name starts with NAME, so copies never clash:
#   make up NAME=shakemap-dev INGV_SHAKEMAP_MCP_PORT=8775
# Defaults can also go in a .env file (see .env.example).
-include .env
NAME ?= $(or $(INGV_SHAKEMAP_NAME),ingv-shakemap)
INGV_SHAKEMAP_UI_PORT ?= 3010
INGV_SHAKEMAP_JUPYTER_PORT ?= 8890
INGV_SHAKEMAP_JUPYTER_TOKEN ?= shakemap
INGV_SHAKEMAP_MCP_PORT ?= 8774
export INGV_SHAKEMAP_NAME := $(NAME)
export INGV_SHAKEMAP_UI_PORT INGV_SHAKEMAP_JUPYTER_PORT INGV_SHAKEMAP_JUPYTER_TOKEN INGV_SHAKEMAP_MCP_PORT
# The data: $(DATA_ROOT)/ingv-shakemap on this computer, the root shared with
# Limen and the other libraries. Made here, so Docker does not create it as root.
DATA_ROOT ?= ./data
export DATA_ROOT
DATA_DIR := $(DATA_ROOT)/ingv-shakemap
COMPOSE := docker compose --profile app --profile notebooks --profile tools
# The earthquakes `make init` downloads: L'Aquila 2009, Emilia 2012, Amatrice
# and Norcia 2016, Tyrrhenian Sea 2026.
EVENTS ?= 1895389 772691 7073641 8863681 47606532

help:  ## List the commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 20

# Development

check: lint typecheck test benchmark  ## ruff + mypy --strict + pytest + benchmark, the CI gate

lint:  ## ruff check and format check
	uv run ruff check
	uv run ruff format --check

format:  ## Format the code and fix what ruff can
	uv run ruff format
	uv run ruff check --fix

typecheck:  ## mypy --strict
	uv run mypy

test:  ## The tests, offline (mocked transport)
	uv run pytest --cov --cov-report=term-missing

benchmark:  ## The known earthquakes and the faithfulness set, offline (as in CI)
	uv run python -m benchmarks.run --check
	uv run python -m benchmarks.faithful --check

benchmark-record:  ## Write benchmarks/results.json again, after a change you meant
	uv run python -m benchmarks.run --record

build:  ## The wheel and sdist
	uv build

docs:  ## Build the documentation site, llms.txt and llms-full.txt
	uv run --group docs zensical build --strict
	uv run --group docs python tools/build_llms.py

docs-serve:  ## Serve the documentation site locally
	uv run --group docs zensical serve

images:  ## Draw the figures of the documentation again (the first needs the network)
	uv run --group docs python docs/make_images.py
	uv run --group docs python docs/make_trust_images.py

notebooks-run:  ## Run every notebook again and save the results (04 needs the network)
	cd notebooks && uv run --group examples jupyter nbconvert --to notebook --execute --inplace \
		--ExecutePreprocessor.timeout=600 *.ipynb

init: data  ## Install everything (uv) and download the maps of five known earthquakes
	uv sync --all-extras --group app --group examples
	sh app/vendor.sh

data: data-dir  ## Download the current ShakeMap of EVENTS into $(DATA_ROOT)/ingv-shakemap (about 60 MB)
	DATA_ROOT=$(DATA_ROOT) uv run ingv-shakemap fetch $(EVENTS)

app: data-dir  ## The page for a municipality, here: http://127.0.0.1:3010
	sh app/vendor.sh
	DATA_ROOT=$(DATA_ROOT) uv run --group app uvicorn --factory app.api:create_app \
		--host 127.0.0.1 --port $(INGV_SHAKEMAP_UI_PORT)

# Containers

demo: app-up  ## The same as app-up: the page for a municipality in a container

docker: docker-build  ## The same as docker-build: build the images

docker-build:  ## Build the images
	$(COMPOSE) build

start: docker-build up app-up notebooks  ## Build every image and start everything: MCP, page, Jupyter
	@echo ""
	@echo "MCP server: http://localhost:$(INGV_SHAKEMAP_MCP_PORT)/mcp"
	@echo "Page:       http://localhost:$(INGV_SHAKEMAP_UI_PORT)"
	@echo "Jupyter:    http://localhost:$(INGV_SHAKEMAP_JUPYTER_PORT)/lab?token=$(INGV_SHAKEMAP_JUPYTER_TOKEN)"

stop: down  ## Stop everything started by make start (the data stays)

up: data-dir  ## Start the MCP server: http://localhost:8774/mcp
	docker compose up --build --detach --wait mcp
	@echo "MCP server: http://localhost:$(INGV_SHAKEMAP_MCP_PORT)/mcp (container $(NAME)-mcp)"

app-up: data-dir  ## The page for a municipality in a container: http://localhost:3010
	docker compose --profile app up --build --detach ui
	@echo "Page: http://localhost:$(INGV_SHAKEMAP_UI_PORT) (container $(NAME)-ui)"

notebooks: data-dir  ## Start Jupyter with the example notebooks: http://localhost:8890
	docker compose --profile notebooks up --build --detach notebooks
	@echo "Jupyter: http://localhost:$(INGV_SHAKEMAP_JUPYTER_PORT)/lab?token=$(INGV_SHAKEMAP_JUPYTER_TOKEN) (container $(NAME)-notebooks)"

cli: data-dir  ## Run the command in a container: make cli ARGS="places Amatrice"
	docker compose --profile tools run --rm --name $(NAME)-cli-$$$$ cli $(ARGS)

shell:  ## A shell in the MCP server container
	docker compose exec mcp bash

health:  ## Ask the MCP server if it is up
	@curl -fsS http://localhost:$(INGV_SHAKEMAP_MCP_PORT)/health && echo

ps:  ## The containers of this copy
	$(COMPOSE) ps

logs:  ## Follow the logs
	$(COMPOSE) logs --follow

restart: down up  ## Stop, then start the MCP server again

down:  ## Stop and remove the containers (the data stays)
	$(COMPOSE) down --remove-orphans

clean:  ## Remove the containers and images of this copy (the data in DATA_ROOT stays)
	$(COMPOSE) down --rmi local

data-dir:
	@mkdir -p $(DATA_DIR)
