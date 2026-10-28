"""Fixtures do Épico 2: infraestrutura de contratos, banco, fintech e carteira com credencial."""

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
# Dados sintéticos (CPF válido gerado para teste; não pertence a ninguém)
DADOS_KYC = {
    "nome_completo": "Maria Sintética da Silva",
    "cpf": "529.982.247-25",
    "data_nascimento": "1990-05-17",
    "renda_mensal": 4200,
    "restricao_cadastral": False,
    "score_faixa": "medio",
}


@pytest.fixture(autouse=True)
def _ambiente_isolado(monkeypatch, tmp_path):
    monkeypatch.setenv("SSI_SCRYPT_LOG2_N", "12")
    monkeypatch.setenv("SSI_DATA_DIR", str(tmp_path / "dados"))
    for var in ("SSI_DID_REGISTRY_ADDRESS",):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def infra(artefatos):
    return obter_infraestrutura(ClienteCadeia(conectar("eth-tester")), artefatos=artefatos)


@pytest.fixture
def banco(infra):
    """Emissor confiável: incluído no IssuerRegistry pelo administrador (regulador simulado)."""
    emissor = Emissor(gerar_par_de_chaves(), infra)
    infra.emissores.incluir(emissor.did)
    return emissor


@pytest.fixture
def fintech(infra):
    return Verificador(gerar_par_de_chaves(), infra)


@pytest.fixture
def dados_kyc():
    return dict(DADOS_KYC)


@pytest.fixture
def senha():
    return SENHA


@pytest.fixture
def sessao(tmp_path):
    s = SessaoCarteira.criar(SENHA, tmp_path / "dados" / "carteira.enc.json")
    aviso.aceitar(s.carteira)  # Épico 3: aceite do aviso antes de consentir
    return s


@pytest.fixture
def consentir(sessao, infra):
    """Recibo de consentimento (Épico 3) para ``atributos`` do ``pedido`` (dict)."""

    def _consentir(pedido, atributos=None, carteira=None):
        carteira = carteira or sessao.carteira
        if not aviso.aceite_vigente(carteira):
            aviso.aceitar(carteira)
        return recibos.consentir(
            carteira,
            pedido,
            atributos or pedido["atributos"],
            registro=infra.consentimentos,
            agora=infra.cliente.timestamp(),
        )

    return _consentir


@pytest.fixture
def totp():
    return lambda sessao: mfa.codigo_atual(sessao.carteira.segredo_totp)


@pytest.fixture
def emitida(banco, sessao, dados_kyc):
    """Credencial KYC emitida pelo banco e guardada na carteira do titular."""
    credencial = banco.emitir(sessao.carteira.did, dados_kyc)
    holder.armazenar_credencial(sessao, credencial)
    return credencial


@pytest.fixture
def apresentar(sessao, fintech, consentir):
    """Pede ``pedidos`` à fintech, consente e devolve a apresentação com ``revelar``
    (padrão: os pedidos)."""

    def _apresentar(pedidos, revelar=None, finalidade="análise de crédito", cred_id=None):
        pedido = fintech.criar_pedido(pedidos, finalidade).para_dict()
        recibo = consentir(pedido, revelar or pedidos)
        cid = cred_id or sessao.carteira.credenciais[-1]["id"]
        return holder.criar_apresentacao(sessao.carteira, cid, revelar or pedidos, pedido, recibo)

    return _apresentar
