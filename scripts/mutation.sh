#!/usr/bin/env bash
# Mutation testing (scripts/mutation.py) outside CI. Linux only, like
# scripts/mypy.sh: on Windows it re-runs itself in WSL.
#
#   bash scripts/mutation.sh run charging            # one group (see: groups)
#   bash scripts/mutation.sh run charging --update   # ... and lock a risen score in
#   bash scripts/mutation.sh groups
#
# mutmut rewrites pyproject.toml and fills mutants/, so it runs in a copy
# ($BAVARIANDATA_MUTATION_COPY, default ~/bd-mut/src), never in this tree. An
# --update writes the new baseline back here.

set -euo pipefail

if [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* ]]; then
  repo="$(cd "$(dirname "$0")/.." && pwd -W)"
  wsl_repo="$(MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- wslpath -a "$repo" | tr -d '\r')"
  exec env MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash "$wsl_repo/scripts/mutation.sh" "$@"
fi

repo="$(cd "$(dirname "$0")/.." && pwd)"
copy="${BAVARIANDATA_MUTATION_COPY:-$HOME/bd-mut/src}"
export PATH="$HOME/.local/bin:$PATH"

mkdir -p "$copy"
rsync -a --delete --exclude .git --exclude node_modules --exclude __pycache__ \
  --exclude .venv --exclude mutants --exclude .mypy_cache --exclude .ruff_cache \
  --exclude '.pytest_cache' --exclude 'mutation-*' "$repo/" "$copy/"
cd "$copy"
# rsync leaves excluded paths alone: clear the last run's mutants (another
# group's, maybe), which mutmut would otherwise pick up again.
rm -rf mutants
venv="${BAVARIANDATA_MUTATION_VENV:-$HOME/bd-mut/.venv}"
if [[ ! -x "$venv/bin/python" ]]; then
  echo "── creating $venv (Python 3.14)"
  uv venv -q --python 3.14 "$venv"
fi
# shellcheck disable=SC1091
. "$venv/bin/activate"
uv pip install -q -r requirements_mutation.txt

status=0
python scripts/mutation.py "$@" || status=$?
if [[ " $* " == *" --update "* ]]; then
  cp scripts/mutation_baseline.json "$repo/scripts/mutation_baseline.json"
fi
for report in mutation-*; do
  [[ -e "$report" ]] && cp "$report" "$repo/"
done
exit "$status"
