"""Fixtures do Épico 1: contratos compilados, cadeia em memória e carteira."""

from __future__ import annotations

import pytest

from ssi_poc4 import paths
from ssi_poc4.chain.client import ClienteCadeia, conectar
from ssi_poc4.chain.compile import compile_contracts
from ssi_poc4.chain.deploy import obter_did_registry
from ssi_poc4.identity import mfa
from ssi_poc4.identity.keys import gerar_par_de_chaves
from ssi_poc4.identity.wallet_store import SessaoCarteira

OWNER_DELAY = 48 * 3600
RECOVERY_DELAY = 24 * 3600
SENHA = "Carteira-Forte#2026"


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
    assert "DIDRegistry" in nomes
    return destino


@pytest.fixture(autouse=True)
def _ambiente_isolado(monkeypatch, tmp_path):
    # scrypt reduzido nos testes funcionais; o teste 'slow' usa os parâmetros de produção
    monkeypatch.setenv("SSI_SCRYPT_LOG2_N", "12")
    monkeypatch.setenv("SSI_DATA_DIR", str(tmp_path / "dados"))
    monkeypatch.delenv("SSI_DID_REGISTRY_ADDRESS", raising=False)


@pytest.fixture
def cliente():
    return ClienteCadeia(conectar("eth-tester"))


@pytest.fixture
def registro(cliente, artefatos):
    return obter_did_registry(
        cliente, owner_delay=OWNER_DELAY, recovery_delay=RECOVERY_DELAY, artefatos=artefatos
    )


@pytest.fixture
def caminho_carteira(tmp_path):
    return tmp_path / "dados" / "carteira.enc.json"


@pytest.fixture
def sessao(caminho_carteira):
    return SessaoCarteira.criar(SENHA, caminho_carteira)


@pytest.fixture
def guardioes():
    return [gerar_par_de_chaves() for _ in range(3)]


def _totp(sessao_ou_segredo) -> str:
    carteira = getattr(sessao_ou_segredo, "carteira", None)
    return mfa.codigo_atual(carteira.segredo_totp if carteira else sessao_ou_segredo)


@pytest.fixture
def totp():
    """Código TOTP vigente de uma sessão (ou de um segredo)."""
    return _totp


@pytest.fixture
def ativar_guardioes(registro):
    """Agenda e executa (após OWNER_DELAY) a configuração de guardiões da carteira."""
    from ssi_poc4.identity.recovery import configurar_guardioes

    def _ativar(sessao, guardioes, limiar=2):
        op = configurar_guardioes(sessao, registro, [g.endereco for g in guardioes], limiar)
        registro.cliente.avancar_tempo(OWNER_DELAY + 1)
        registro.executar(op, sessao.carteira.par_de_chaves())
        return op

    return _ativar


@pytest.fixture
def senha():
    return SENHA
