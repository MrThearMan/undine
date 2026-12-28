# List all available commands
help:
    @just -l

# Write the public API snapshots from the contract
api:
    @uv run python manage.py public_api

# Check the code against the public API snapshots
api-check:
    @uv run python manage.py public_api --check

# Start the development server in async mode
async port="8000":
    @uv run python async.py --port {{port}}

# Check undine is installed correctly
check:
    @uv run python manage.py check undine

# Run Apollo's subgraph compatibility suite
compliance:
    @cd tests/test_federation/compatibility \
      && just up \
      && just compliance \
      && just down

# Run all tests with coverage and show coverage report
coverage:
    @uv run coverage run -m pytest .
    @uv run coverage report

# Show files without test coverage
coverage-missing:
    @uv run coverage report --skip-covered --show-missing

# Print the required versions of main dependencies
deps:
    @uv run python manage.py get_core_dependencies

# Print top level dependencies
deps-top:
    @uv tree --depth 1 --no-default-groups

# Print all outdated dependencies
deps-out:
    @uv pip list --outdated

# Print all dependencies as a tree
deps-tree:
    @uv tree --all-groups

# Start the development server in sync mode
dev port="8000":
    @uv run python manage.py runserver localhost:{{port}}

# Start a zensical server
docs port="8080":
    @just docs-build
    @echo "Note: the server rebuilds the site on start and on every edit. \
      A page loaded during a rebuild shows the 404 page. \
      If this happens, hard reload once the rebuild is done."
    @uv run zensical serve -a localhost:{{port}} -o

# Build the zensical docs, including the service worker
docs-build:
    @uv run python build_docs.py

# Download a pygments code highlighting theme
docs-theme style="fruity":
    @uv run pygmentize -f html -S {{style}} -a .highlight > docs/css/pygments.css

# Generate testing data for local development
generate:
    @uv run python manage.py create_test_data

# Install pre-commit hooks
hook:
    @uv run prek install

# Update all pre-commit hooks
hook-update:
    @uv run prek update

# Install all dependencies & make sure they are up to date
install:
    @uv sync

# Update GraphiQL import map
importmap:
    @uv run python manage.py update_import_map

# Run pre-commit hooks on all files
lint:
    @uv run prek run --all-files

# Generate a new dependency lock file
lock:
    @uv lock

# Run migrations
migrate:
    @uv run python manage.py migrate

# Create new migrations
migrations:
    @uv run python manage.py makemigrations

# Run mypy
mypy dir=".":
    @uv run mypy {{dir}}

# Generate mypy tests
mypy-test-gen:
    @uv run python manage.py generate_test_mypy_yml

# Clear mypy cache
mypy-cache-clear:
    @rm -rf .mypy_cache

# Run tests in all supported python and core dependency versions using nox
nox:
    @uv run nox

# List all available nox sessions
nox-list:
    @uv run nox --list

# Run all nox sessions concurrently (jobs: number or "N%" of CPU cores)
nox-parallel jobs="100%":
    @example_project/scripts/nox_parallel.sh "{{jobs}}"

# Run a single nox session
nox-one name:
    @uv run nox -s "{{name}}"

# Run py-spy to profiler on a given process
profile pid:
    @uv run py-spy --threads --subprocesses --output profile.svg --pid "{{pid}}"

# Find all converter implementations for a given ref
ref-find name:
    @rg -UP '\.register.*\ndef .*\([^)]*(?<!\w)\Q{{name}}\E(?!\w)' undine/converters/impl/

# Run a command in python with django setup
[positional-arguments]
run-python cmd:
    @DJANGO_SETTINGS_MODULE=example_project.project.settings uv run python -c 'import sys; import django; django.setup(); exec(sys.argv[1])' "$1"

# Run Python code from stdin with django setup
run-python-stdin:
    @DJANGO_SETTINGS_MODULE=example_project.project.settings uv run python -c 'import sys; import django; django.setup(); exec(sys.stdin.read())'

# List open issues that have no open blocking issues
issues-ready:
    @python .github/scripts/ready_issues.py

# Sync the "ready to start" label on issues with their blocking issues (use "--dry-run" to only print changes)
issues-sync *args:
    @python .github/scripts/ready_issues.py --sync {{args}}

# Print Apollo Federation versions and directives that Undine does not support (use "--create" to open issues, "--dry-run" to only print)
federation-versions *args:
    @python .github/scripts/federation_versions.py {{args}}

# Start the release pipeline on GitHub for a new version (e.g. "just release 1.2.3")
release version:
    @gh workflow run release.yml --ref main --field version="{{version}}"

# Print the GraphQL schema
schema:
    @uv run python manage.py print_schema

# Collect static files
static:
    @uv run python manage.py collectstatic --no-input

# Set up local config files
setup-local-configs:
    @uv run python manage.py setup_local_configs

# Print directory structure
structure dir=".":
    @uv run python manage.py generate_project_structure "{{dir}}"

# Run all tests with coverage
test dir=".":
    @uv run pytest {{dir}}

# Run mypy tests
test-mypy name="*":
    @uv run python manage.py generate_test_mypy_yml --silent
    @RUN_MYPY_TESTS=1 uv run pytest tests/test_mypy/cases/test_{{name}}.yml

# Run a specific test(s) by keyword (pytest "-k" option)
test-one name:
    @uv run pytest -k "{{name}}"

# Start the development server with OpenTelemetry tracing enabled (needs "just otel-trace-up")
otel-dev port="8000" otlp_port="4318":
    @OTEL_TRACING=true OTLP_PORT={{otlp_port}} uv run python manage.py runserver localhost:{{port}}

# Start the async development server with OpenTelemetry tracing enabled (needs "just otel-trace-up")
otel-dev-async port="8000" otlp_port="4318":
    @OTEL_TRACING=true OTLP_PORT={{otlp_port}} uv run python async.py --port {{port}}

# Stop the local OpenTelemetry tracing backend
otel-down:
    @docker rm --force undine-jaeger

# Start a local Jaeger to receive traces, with its UI on the given port
otel-up ui_port="16686" otlp_port="4318":
    @docker run --detach --rm --name undine-jaeger \
        --env COLLECTOR_OTLP_ENABLED=true \
        --publish {{otlp_port}}:4318 \
        --publish {{ui_port}}:16686 \
        jaegertracing/all-in-one:1.60
    @echo "Jaeger UI: http://localhost:{{ui_port}}"

# Start the development server with Datadog tracing enabled (needs "just dd-trace-up")
dd-dev port="8000" dd_port="8126":
    @DATADOG_TRACING=true DD_TRACE_AGENT_PORT={{dd_port}} uv run python manage.py runserver localhost:{{port}}

# Start the async development server with Datadog tracing enabled (needs "just dd-trace-up")
dd-dev-async port="8000" dd_port="8126":
    @DATADOG_TRACING=true DD_TRACE_AGENT_PORT={{dd_port}} uv run python async.py --port {{port}}

# Stop the local Datadog test agent
dd-down:
    @docker rm --force undine-dd-test-agent

# Start a local Datadog test agent to receive traces, its API on the given port
dd-up dd_port="8126":
    @docker run --detach --rm --name undine-dd-test-agent \
        --publish {{dd_port}}:8126 \
        ghcr.io/datadog/dd-apm-test-agent/ddapm-test-agent:latest
    @echo "Datadog test agent traces: http://localhost:{{dd_port}}/test/session/traces"

# Start the development server with Sentry enabled (needs "just sentry-up")
sentry-dev port="8000" spotlight_port="8969":
    @SENTRY_TRACING=true SPOTLIGHT_PORT={{spotlight_port}} uv run python manage.py runserver localhost:{{port}}

# Start the async development server with Sentry enabled (needs "just sentry-up")
sentry-dev-async port="8000" spotlight_port="8969":
    @SENTRY_TRACING=true SPOTLIGHT_PORT={{spotlight_port}} uv run python async.py --port {{port}}

# Stop the local Sentry Spotlight sidecar
sentry-down:
    @docker rm --force undine-spotlight

# Start a local Sentry Spotlight sidecar to receive events, with its UI on the given port
sentry-up spotlight_port="8969":
    @docker run --detach --rm --name undine-spotlight \
        --publish {{spotlight_port}}:8969 \
        ghcr.io/getsentry/spotlight:latest
    @echo "Spotlight UI: http://localhost:{{spotlight_port}}"
