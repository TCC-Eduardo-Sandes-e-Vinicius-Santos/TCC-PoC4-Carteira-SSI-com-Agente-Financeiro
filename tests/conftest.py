"""Fixtures compartilhadas por todos os épicos."""

from __future__ import annotations

import pytest

from ssi_poc4 import paths
from ssi_poc4.chain.compile import compile_contracts

CONTRATOS = {"DIDRegistry", "IssuerRegistry", "CredentialStatus", "ConsentRegistry", "AuditLog"}


@pytest.fixture(scope="session")
def artefatos(tmp_path_factory):
    """Compila contracts/*.sol uma vez por sessão (requer solc 0.8.24 instalado)."""
    destino = tmp_path_factory.mktemp("contracts-build")
    try:
        nomes = compile_contracts(paths.contracts_dir(), destino)
    except Exception as exc:  # solc ausente: falha com instrução, não pula
        pytest.fail(
            f"Não foi possível compilar os contratos ({exc}). "
            "Instale o solc: python -c \"import solcx; solcx.install_solc('0.8.24')\""
        )
    assert set(nomes) >= CONTRATOS
    return destino
