"""US07 - Divulgação seletiva (Minimalização).

Critérios:
- a carteira escolhe quais disclosures incluir na apresentação;
- o verificador valida os atributos revelados sem receber os demais;
- existem o predicado ``maior_de_18`` e a faixa ``renda_faixa`` (sem data de
  nascimento nem renda exata);
- os hashes não permitem deduzir os valores dos atributos não revelados.
"""

from __future__ import annotations

import json

import pytest

from ssi_poc4.credentials import holder, schema, sd
from ssi_poc4.credentials.holder import ErroCarteiraCredencial


def test_carteira_escolhe_as_disclosures(emitida, apresentar):
    ap = apresentar(["maior_de_18", "renda_faixa", "cpf"], revelar=["maior_de_18", "renda_faixa"])
    nomes = [sd.ler_disclosure(d)[1] for d in ap["disclosures"]]
    assert nomes == ["maior_de_18", "renda_faixa"]


def test_verificador_valida_so_o_revelado(emitida, fintech, apresentar, dados_kyc):
    ap = apresentar(["maior_de_18", "renda_faixa"])
    resultado = fintech.verificar(ap)
    assert resultado.valido, resultado.motivo
    assert resultado.atributos == {"maior_de_18": True, "renda_faixa": "3k_5k"}

    enviado = json.dumps(ap, ensure_ascii=False)
    for nao_revelado in (
        dados_kyc["nome_completo"],
        dados_kyc["cpf"],
        dados_kyc["data_nascimento"],
    ):
        assert nao_revelado not in enviado
    # Os outros atributos seguem só como digests opacos dentro da credencial.
    assert len(ap["credencial"]["_sd"]) == len(schema.ATRIBUTOS)
    assert len(ap["disclosures"]) == 2


def test_maioridade_sem_data_de_nascimento_e_renda_sem_valor_exato(emitida, fintech, apresentar):
    resultado = fintech.verificar(apresentar(["maior_de_18"]))
    assert resultado.atributos == {"maior_de_18": True}
    assert "data_nascimento" not in resultado.atributos
    resultado = fintech.verificar(apresentar(["renda_faixa"]))
    assert resultado.atributos["renda_faixa"] in schema.RENDA_FAIXAS


def test_hashes_nao_revelam_valores_nao_revelados(emitida, apresentar):
    """Atributos de baixa entropia (booleano, faixa) não são descobertos por força bruta
    sem o sal de 128 bits que só o titular tem."""
    ap = apresentar(["cpf"])
    digests = set(ap["credencial"]["_sd"])
    candidatos = (
        [("maior_de_18", v) for v in (True, False)]
        + [("renda_faixa", f) for f in schema.RENDA_FAIXAS]
        + [("restricao_cadastral", v) for v in (True, False)]
        + [("score_faixa", f) for f in schema.SCORE_FAIXAS]
    )
    for nome, valor in candidatos:
        for sal in ("", "0", "AAAAAAAAAAAAAAAAAAAAAA", sd.gerar_sal()):
            assert sd.digest(sd.criar_disclosure(nome, valor, sal or "x")) not in digests


def test_mesmos_valores_geram_digests_diferentes(banco, sessao, dados_kyc):
    """Duas emissões com os mesmos dados não compartilham digest (sem ligação por valor)."""
    a = banco.emitir(sessao.carteira.did, dados_kyc)
    b = banco.emitir(sessao.carteira.did, dados_kyc)
    assert not set(a.credencial["_sd"]) & set(b.credencial["_sd"])


def test_atributo_oculto_nao_pode_ser_apresentado(emitida, sessao, apresentar):
    sessao.carteira.ocultar_atributo("cpf")
    cid = emitida.id
    assert "cpf" not in holder.atributos_apresentaveis(sessao.carteira, cid)
    with pytest.raises(ErroCarteiraCredencial, match="oculto"):
        apresentar(["cpf"])
    sessao.carteira.ocultar_atributo("cpf", oculto=False)
    assert apresentar(["cpf"])["disclosures"]


def test_atributo_excluido_nao_pode_ser_apresentado(emitida, sessao, apresentar):
    sessao.carteira.excluir_atributo("data_nascimento")
    assert "data_nascimento" not in holder.atributos_apresentaveis(sessao.carteira, emitida.id)
    with pytest.raises(ErroCarteiraCredencial, match="não está disponível"):
        apresentar(["data_nascimento"])


def test_apresentacao_vazia_e_recusada_pela_carteira(emitida, sessao, fintech):
    pedido = fintech.criar_pedido(["cpf"], "x").para_dict()
    with pytest.raises(ErroCarteiraCredencial):
        holder.criar_apresentacao(sessao.carteira, emitida.id, [], pedido)
