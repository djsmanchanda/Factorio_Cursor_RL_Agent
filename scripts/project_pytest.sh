#!/usr/bin/env bash
# Path: scripts/project_pytest.sh | Purpose: Run pytest in this checkout with an existing project interpreter.
set -euo pipefail

CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
python="$PWD/.venv/bin/python"
if [[ ! -e .venv && ! -L .venv ]]; then
    # Git lists the main worktree first. A bare repository has no main checkout.
    mapfile -d '' -t fields < <(git worktree list --porcelain -z)
    # Check Git's status too, since mapfile can succeed on partial output.
    if wait "$!" && [[ ${fields[0]:-} == 'worktree /'* && ${fields[1]:-} == 'HEAD '* ]]; then
        python="${fields[0]#worktree }/.venv/bin/python"
    fi
fi

if [[ ! -f $python || ! -x $python ]]; then
    printf 'project_pytest: no executable project interpreter at %s\n' "$python" >&2
    exit 127
fi
exec "$python" -m pytest "$@"
