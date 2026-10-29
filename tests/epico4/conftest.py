"""Fixtures do Épico 4: as do Épico 3 (titular, banco, fintech, consentimento) e o agente."""

from __future__ import annotations

import pytest

from ssi_poc4.chain.client import ClienteCadeia, conectar
from ssi_poc4.chain.deploy import obter_infraestrutura
from ssi_poc4.consent import aviso, recibos
from ssi_poc4.credentials import holder
from ssi_poc4.credentials.issuer import Emissor
from ssi_poc4.credentials.verifier import Verificador
from ssi_poc4.identity import mfa
from ssi_poc4.identity.keys import gerar_par_de_chaves
from ssi_poc4.identity.wallet_store import SessaoCarteira

SENHA = "Carteira-Forte#2026"
DADOS_KYC = {
    "nome_completo": "Joana Sintética Ramos",
    "cpf": "111.444.777-35",
    "data_nascimento": "1992-11-03",
    "renda_mensal": 7300,
    "restricao_cadastral": False,
    "score_faixa": "alto",
}
DIA = 86400


@pytest.fixture(autouse=True)
def _ambiente_isolado(monkeypatch, tmp_path):
    monkeypatch.setenv("SSI_SCRYPT_LOG2_N", "12")
    monkeypatch.setenv("SSI_DATA_DIR", str(tmp_path / "dados"))
    monkeypatch.delenv("SSI_DID_REGISTRY_ADDRESS", raising=False)


@pytest.fixture
def infra(artefatos):
    return obter_infraestrutura(ClienteCadeia(conectar("eth-tester")), artefatos=artefatos)


@pytest.fixture
def banco(infra):
    emissor = Emissor(gerar_par_de_chaves(), infra)
    infra.emissores.incluir(emissor.did)
    return emissor


@pytest.fixture
def fintech(infra):
    return Verificador(gerar_par_de_chaves(), infra)


@pytest.fixture
def senha():
    return SENHA


@pytest.fixture
def totp():
    return lambda sessao: mfa.codigo_atual(sessao.carteira.segredo_totp)


@pytest.fixture
def sessao_sem_aviso(tmp_path):
    return SessaoCarteira.criar(SENHA, tmp_path / "dados" / "carteira.enc.json")


@pytest.fixture
def sessao(sessao_sem_aviso):
    aviso.aceitar(sessao_sem_aviso.carteira)
    sessao_sem_aviso.salvar()
    return sessao_sem_aviso


@pytest.fixture
def emitida(banco, sessao):
    credencial = banco.emitir(sessao.carteira.did, DADOS_KYC)
    holder.armazenar_credencial(sessao, credencial)
    return credencial


@pytest.fixture
def pedir(fintech):
    def _pedir(atributos=("maior_de_18", "renda_faixa"), finalidade="análise de crédito", dias=30):
        return fintech.criar_pedido(list(atributos), finalidade, dias).para_dict()

    return _pedir


@pytest.fixture
def consentir(sessao, infra):
    def _consentir(pedido, atributos=None, carteira=None):
        return recibos.consentir(
            carteira or sessao.carteira,
            pedido,
            atributos or pedido["atributos"],
            registro=infra.consentimentos,
            agora=infra.cliente.timestamp(),
        )

    return _consentir


@pytest.fixture
def apresentar(sessao, emitida, infra):
    """Apresentação para ``pedido`` usando ``recibo`` (ou um recibo vigente da carteira)."""

    def _apresentar(pedido, recibo=None, atributos=None):
        return holder.criar_apresentacao(
            sessao.carteira,
            emitida.id,
            atributos or pedido["atributos"],
            pedido,
            recibo,
            agora=infra.cliente.timestamp(),
        )

    return _apresentar


@pytest.fixture
def fluxo(pedir, consentir, apresentar, fintech):
    """Pedido -> consentimento -> apresentação -> verificação. Devolve (recibo, resultado)."""

    def _fluxo(atributos=("maior_de_18", "renda_faixa"), dias=30):
        pedido = pedir(atributos, dias=dias)
        recibo = consentir(pedido)
        return recibo, fintech.verificar(apresentar(pedido, recibo))

    return _fluxo


# --------------------------------------------------------------------------- #
# Agente (Épico 4)
# --------------------------------------------------------------------------- #
@pytest.fixture
def base_publica():
    from ssi_poc4.agent.rag import EmbeddingLocal, criar_base

    return criar_base(EmbeddingLocal(), store="memoria")


@pytest.fixture
def vault():
    from ssi_poc4.agent.token_vault import TokenVault

    return TokenVault()


@pytest.fixture
def ferramenta(sessao, fintech, infra, vault):
    from ssi_poc4.agent.tools import FerramentaAtributos

    return FerramentaAtributos(sessao.carteira, fintech.did, infra, vault)


@pytest.fixture
def agente(ferramenta, base_publica, vault):
    from ssi_poc4.agent.agente import AgenteFinanceiro
    from ssi_poc4.agent.simulado import ModeloSimulado

    return AgenteFinanceiro(ModeloSimulado(), base_publica, ferramenta, vault)
