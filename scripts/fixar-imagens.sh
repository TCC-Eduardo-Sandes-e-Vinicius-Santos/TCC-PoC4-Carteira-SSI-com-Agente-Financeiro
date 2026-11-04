#!/usr/bin/env sh
# Fixa as imagens Docker por digest (tag@sha256:...), para builds reprodutíveis.
#
#   scripts/fixar-imagens.sh            # mostra os digests atuais
#   scripts/fixar-imagens.sh --gravar   # grava no Dockerfile e no docker-compose.yml
#
# Requer Docker com acesso aos registros. Rode de novo para atualizar as versões
# (troque a tag primeiro, se quiser uma versão nova) e faça commit do resultado.
set -eu
cd "$(dirname "$0")/.."

PYTHON_IMAGE=${PYTHON_IMAGE:-python:3.12-slim-bookworm}
FOUNDRY_IMAGE=${FOUNDRY_IMAGE:-ghcr.io/foundry-rs/foundry:v1.8.5}
OLLAMA_IMAGE=${OLLAMA_IMAGE:-ollama/ollama:0.40.3}

digest() {
    # Digest do índice multi-arquitetura (vale para amd64 e arm64)
    docker buildx imagetools inspect "$1" --format '{{.Manifest.Digest}}' \
        | grep -Eo 'sha256:[0-9a-f]{64}' | head -n1
}

fixar() {
    sem_digest=${1%@*}
    d=$(digest "$sem_digest")
    [ -n "$d" ] || { echo "Falha ao obter o digest de $sem_digest" >&2; exit 1; }
    echo "$sem_digest@$d"
}

P=$(fixar "$PYTHON_IMAGE")
F=$(fixar "$FOUNDRY_IMAGE")
O=$(fixar "$OLLAMA_IMAGE")
printf 'PYTHON_IMAGE=%s\nFOUNDRY_IMAGE=%s\nOLLAMA_IMAGE=%s\n' "$P" "$F" "$O"

if [ "${1:-}" = "--gravar" ]; then
    # Dockerfile: ARG PYTHON_IMAGE=...
    sed -i.bak "s|^ARG PYTHON_IMAGE=.*|ARG PYTHON_IMAGE=$P|" Dockerfile
    # docker-compose.yml: padrões das variáveis
    sed -i.bak \
        -e "s|\${PYTHON_IMAGE:-[^}]*}|\${PYTHON_IMAGE:-$P}|g" \
        -e "s|\${FOUNDRY_IMAGE:-[^}]*}|\${FOUNDRY_IMAGE:-$F}|g" \
        -e "s|\${OLLAMA_IMAGE:-[^}]*}|\${OLLAMA_IMAGE:-$O}|g" \
        docker-compose.yml
    rm -f Dockerfile.bak docker-compose.yml.bak
    echo "Gravado em Dockerfile e docker-compose.yml. Revise com: git diff"
fi
