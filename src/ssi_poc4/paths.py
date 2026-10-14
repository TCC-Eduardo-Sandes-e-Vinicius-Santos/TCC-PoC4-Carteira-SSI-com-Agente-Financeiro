"""Localização dos recursos do projeto que ficam FORA do pacote.

Contratos Solidity, ``config/retencao.yaml`` e os documentos lidos em tempo de
execução (aviso de privacidade e registro de operações) não fazem parte do
pacote Python. Com instalação editável (``pip install -e .``) eles estão na raiz
do repositório; na imagem Docker o pacote é instalado no venv e esses arquivos
ficam em ``/app`` (WORKDIR). Este módulo resolve a raiz nos dois casos.

Ordem de resolução da raiz:
1. variável de ambiente ``SSI_PROJECT_ROOT``;
2. raiz do repositório, quando o pacote roda a partir de ``src/``;
3. diretório de trabalho atual.

O diretório de dados (carteira, vault, ChromaDB) vem de ``SSI_DATA_DIR``.
"""

from __future__ import annotations

import os
from pathlib import Path

_MARCADOR = "contracts"


def project_root() -> Path:
    """Raiz do projeto, onde estão ``contracts/``, ``config/`` e ``docs/``."""
    env = os.environ.get("SSI_PROJECT_ROOT")
    if env:
        return Path(env).resolve()
    repo = Path(__file__).resolve().parents[2]  # src/ssi_poc4/paths.py -> raiz
    if (repo / _MARCADOR).is_dir() or (repo / "pyproject.toml").is_file():
        return repo
    return Path.cwd().resolve()


def contracts_dir() -> Path:
    """Fontes Solidity (``contracts/*.sol``)."""
    return project_root() / "contracts"


def artifacts_dir() -> Path:
    """ABI e bytecode compilados (``python -m ssi_poc4.chain.compile``).

    Na imagem Docker os contratos são compilados no build e só os artefatos vão
    para o runtime (``SSI_CONTRACTS_ARTIFACTS=/app/build/contracts``), sem solc.
    """
    env = os.environ.get("SSI_CONTRACTS_ARTIFACTS")
    return Path(env).resolve() if env else project_root() / "build" / "contracts"


def config_file(nome: str) -> Path:
    """Ex.: ``config_file("retencao.yaml")``."""
    return project_root() / "config" / nome


def conformidade_doc(nome: str) -> Path:
    """Ex.: ``conformidade_doc("registro-de-operacoes.yaml")``."""
    return project_root() / "docs" / "conformidade" / nome


def data_dir() -> Path:
    """Diretório de dados locais do titular (fora do controle de versão)."""
    return Path(os.environ.get("SSI_DATA_DIR", project_root() / ".data")).resolve()
