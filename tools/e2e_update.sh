#!/usr/bin/env bash
# End-to-end `update` through the real path: uv fetches the "old" version and renders the base.
# The old version (0.0.9, a different README title) is built from this checkout into a local
# folder that uv searches with --find-links, since nothing older is on PyPI yet.
# Usage: tools/e2e_update.sh NEW_WHEEL WORK_DIR
set -euo pipefail
new_wheel=$(realpath "$1")
work=$(realpath -m "$2")
repo=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$work" && mkdir -p "$work/links"

git clone -q "$repo" "$work/old"
(
  cd "$work/old"
  sed -i 's/^version = .*/version = "0.0.9"/' pyproject.toml
  sed -i 's/^template = .*/template = "0.0.9"/' example/.agent-launchpad.toml
  sed -i '1s/.*/# The old title/' example/README.md
  git -c user.name=e2e -c user.email=e2e@example.com commit -qam "old template"
  uv build -q --wheel --out-dir "$work/links"
)
export UV_FIND_LINKS="$work/links"

uv venv -q --python 3.11 "$work/old-venv"
uv pip install -q --python "$work/old-venv/bin/python" "$work"/links/*.whl
"$work/old-venv/bin/agent-launchpad" create "$work/project" --recipes guards,tracing --name my-shop >/dev/null
printf '\nMy own notes.\n' >> "$work/project/README.md"

uv venv -q --python 3.11 "$work/new-venv"
uv pip install -q --python "$work/new-venv/bin/python" "$new_wheel"
# This 0.0.9 is rebuilt every run, but uv caches by version (right for PyPI, where a version
# never changes), so update runs with an empty cache of its own.
UV_CACHE_DIR="$work/uv-cache" "$work/new-venv/bin/agent-launchpad" update --project "$work/project"

head -1 "$work/project/README.md" | grep -qv "The old title"
tail -1 "$work/project/README.md" | grep -q "My own notes."
grep -q '^name = "my-shop"' "$work/project/pyproject.toml"
grep -q '^name = "my-shop"' "$work/project/.agent-launchpad.toml"
grep -q "template = \"$("$work/new-venv/bin/python" -c 'import agent_launchpad as a; print(a.__version__)')\"" \
  "$work/project/.agent-launchpad.toml"
cd "$work/project" && uv sync --locked -q && uv run pytest -m unit -q --no-cov | tail -1
echo "e2e update: OK"
