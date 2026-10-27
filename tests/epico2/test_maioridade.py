"""US22 - Emissão apenas a maiores de idade (PPSI 23.5).

Critérios:
- o emissor recusa a emissão quando ``maior_de_18`` for falso;
- teste automatizado com data de nascimento de menor;
- a decisão consta no RIPD e no registro de operações.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from ssi_poc4.credentials.schema import EmissaoRecusada, ErroValidacao


def _data_com_idade(banco, anos: int, dias_a_mais: int = 0) -> str:
    hoje = datetime.fromtimestamp(banco.agora(), timezone.utc).date()
    try:
        alvo = hoje.replace(year=hoje.year - anos)
    except ValueError:  # 29/02
        alvo = hoje.replace(year=hoje.year - anos, day=28)
    return alvo.fromordinal(alvo.toordinal() + dias_a_mais).isoformat()


def test_menor_de_idade_e_recusado(banco, sessao, dados_kyc, infra):
    bloco = infra.cliente.w3.eth.block_number
    dados_kyc["data_nascimento"] = _data_com_idade(banco, 15)
    with pytest.raises(EmissaoRecusada, match="maiores de 18"):
        banco.emitir(sessao.carteira.did, dados_kyc)
    assert banco.emissoes == {}
    assert infra.cliente.w3.eth.block_number == bloco, "nada é ancorado na cadeia"


def test_limite_exato_de_18_anos(banco, sessao, dados_kyc):
    dados_kyc["data_nascimento"] = _data_com_idade(banco, 18, dias_a_mais=1)  # faz 18 amanhã
    with pytest.raises(EmissaoRecusada):
        banco.emitir(sessao.carteira.did, dados_kyc)
    dados_kyc["data_nascimento"] = _data_com_idade(banco, 18)  # faz 18 hoje
    assert banco.emitir(sessao.carteira.did, dados_kyc).credencial


def test_maior_de_18_informado_nao_substitui_o_calculo(banco, sessao, dados_kyc):
    dados_kyc["data_nascimento"] = _data_com_idade(banco, 16)
    dados_kyc["maior_de_18"] = True  # tentativa de declarar maioridade
    with pytest.raises(ErroValidacao, match="incoerente"):
        banco.emitir(sessao.carteira.did, dados_kyc)


def test_data_no_futuro_e_rejeitada(banco, sessao, dados_kyc):
    dados_kyc["data_nascimento"] = "2999-01-01"
    with pytest.raises(ErroValidacao, match="futuro"):
        banco.emitir(sessao.carteira.did, dados_kyc)
