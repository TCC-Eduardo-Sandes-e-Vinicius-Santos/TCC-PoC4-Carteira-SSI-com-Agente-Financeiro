#!/usr/bin/env sh
# Regera os locks a partir dos .in, com hashes (pip install passa a exigi-los).
#
#   scripts/atualizar-locks.sh             # mantém as versões atuais sempre que possível
#   scripts/atualizar-locks.sh --upgrade   # atualiza para as versões mais novas permitidas
#
# Requer uv (https://docs.astral.sh/uv/) e acesso ao PyPI. Ordem importa: o lock
# dev inclui o de execução (-r requirements.in).
set -eu
cd "$(dirname "$0")/.."

PY=${PYTHON_VERSION:-3.10}
EXTRA=${1:-}

# shellcheck disable=SC2086
uv pip compile requirements.in --python-version "$PY" --universal --generate-hashes \
    $EXTRA -o requirements.txt
# shellcheck disable=SC2086
uv pip compile requirements-dev.in --python-version "$PY" --universal --generate-hashes \
    $EXTRA -o requirements-dev.txt

echo "Locks atualizados. Rode pip-audit antes do commit:"
echo "  pip-audit -r requirements.txt --no-deps --disable-pip"
