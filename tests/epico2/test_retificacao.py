"""US21 - Retificação de atributos por reemissão (PPSI 25.5).

Critérios:
- a carteira solicita a correção de um atributo ao banco;
- o emissor valida o novo valor (CPF com DV, domínio dos enums, coerência entre
  ``data_nascimento`` e ``maior_de_18``) antes de emitir;
- o emissor emite nova credencial e revoga o hash da anterior em ``CredentialStatus``;
- o verificador rejeita apresentações da credencial revogada;
- valores inválidos são rejeitados com mensagem clara.
"""

from __future__ import annotations

import pytest

from ssi_poc4.credentials import holder, sd
from ssi_poc4.credentials import verifier as v
from ssi_poc4.credentials.issuer import ErroEmissor
from ssi_poc4.credentials.schema import EmissaoRecusada, ErroValidacao
from ssi_poc4.identity.keys import gerar_par_de_chaves


def _corrigir(sessao, banco, emitida, correcoes):
    pedido = holder.solicitar_retificacao(sessao.carteira, emitida.id, correcoes)
    nova = banco.retificar(pedido)
    holder.armazenar_credencial(sessao, nova, substitui=emitida.id)
    return nova


def test_retificacao_reemite_e_revoga_a_anterior(sessao, banco, emitida, infra):
    nova = _corrigir(sessao, banco, emitida, {"renda_faixa": "5k_10k"})

    assert nova.id != emitida.id
    assert infra.status.estado(emitida.hash).revogada
    assert not infra.status.estado(nova.hash).revogada
    assert sessao.carteira.atributos["renda_faixa"]["valor"] == "5k_10k"
    assert sessao.carteira.atributos["renda_faixa"]["origem"] == nova.id
    assert [c["id"] for c in sessao.carteira.credenciais] == [nova.id]
    registro = banco.emissoes[emitida.hash]
    assert registro.situacao == "substituida" and registro.substituida_por == nova.id


def test_verificador_rejeita_a_credencial_anterior(sessao, banco, emitida, fintech, consentir):
    disclosures_antigas = list(sessao.carteira.disclosures[emitida.id])
    credencial_antiga = dict(emitida.credencial)
    nova = _corrigir(sessao, banco, emitida, {"score_faixa": "alto"})

    # Quem guardou a credencial antiga não consegue mais usá-la.
    sessao.carteira.credenciais.append(credencial_antiga)
    sessao.carteira.disclosures[emitida.id] = disclosures_antigas
    pedido = fintech.criar_pedido(["score_faixa"], "análise de crédito").para_dict()
    consentir(pedido)
    antiga = holder.criar_apresentacao(sessao.carteira, emitida.id, ["score_faixa"], pedido)
    resultado = fintech.verificar(antiga)
    assert not resultado.valido and resultado.codigo == v.REVOGADA

    pedido = fintech.criar_pedido(["score_faixa"], "análise de crédito").para_dict()
    consentir(pedido)
    atual = fintech.verificar(
        holder.criar_apresentacao(sessao.carteira, nova.id, ["score_faixa"], pedido)
    )
    assert atual.valido and atual.atributos == {"score_faixa": "alto"}


def test_corrigir_data_recalcula_o_predicado(sessao, banco, emitida):
    nova = _corrigir(sessao, banco, emitida, {"data_nascimento": "1985-01-31"})
    valores = dict(sd.ler_disclosure(d)[1:] for d in nova.disclosures)
    assert valores["data_nascimento"] == "1985-01-31" and valores["maior_de_18"] is True


def test_renda_exata_na_retificacao_vira_faixa(sessao, banco, emitida):
    nova = _corrigir(sessao, banco, emitida, {"renda_mensal": 12000})
    valores = dict(sd.ler_disclosure(d)[1:] for d in nova.disclosures)
    assert valores["renda_faixa"] == "10k_mais" and "renda_mensal" not in valores


@pytest.mark.parametrize(
    ("correcoes", "trecho"),
    [
        ({"cpf": "529.982.247-26"}, "dígito verificador"),
        ({"cpf": "111.111.111-11"}, "sequência repetida"),
        ({"renda_faixa": "20k"}, "fora do domínio"),
        ({"score_faixa": "excelente"}, "fora do domínio"),
        ({"maior_de_18": False}, "incoerente"),
        ({"data_nascimento": "17/05/1990"}, "AAAA-MM-DD"),
        ({"restricao_cadastral": "talvez"}, "verdadeiro ou falso"),
        ({"profissao": "dev"}, "fora do esquema"),
    ],
)
def test_valores_invalidos_sao_rejeitados_com_mensagem(
    sessao, banco, emitida, infra, correcoes, trecho
):
    with pytest.raises(ErroValidacao, match=trecho):
        _corrigir(sessao, banco, emitida, correcoes)
    assert not infra.status.estado(emitida.hash).revogada, "a credencial antiga continua valendo"
    assert [c["id"] for c in sessao.carteira.credenciais] == [emitida.id]


def test_correcao_que_tornaria_menor_e_recusada(sessao, banco, emitida, infra):
    with pytest.raises(EmissaoRecusada):
        _corrigir(sessao, banco, emitida, {"data_nascimento": "2015-01-01"})
    assert not infra.status.estado(emitida.hash).revogada


def test_solicitacao_precisa_ser_do_titular(sessao, banco, emitida):
    pedido = holder.solicitar_retificacao(sessao.carteira, emitida.id, {"score_faixa": "alto"})
    corpo = {k: x for k, x in pedido.items() if k != "signature"}
    pedido["signature"] = gerar_par_de_chaves().assinar(sd.canonico(corpo))
    with pytest.raises(ErroEmissor, match="assinada pelo titular"):
        banco.retificar(pedido)


def test_disclosure_adulterada_na_solicitacao(sessao, banco, emitida):
    pedido = holder.solicitar_retificacao(sessao.carteira, emitida.id, {"score_faixa": "alto"})
    pedido["disclosures"][0] = sd.criar_disclosure("cpf", "123.456.789-09")
    corpo = {k: x for k, x in pedido.items() if k != "signature"}
    pedido["signature"] = sessao.carteira.par_de_chaves().assinar(sd.canonico(corpo))
    with pytest.raises(ErroEmissor, match="não pertence"):
        banco.retificar(pedido)


def test_credencial_de_outro_banco_ou_revogada(sessao, banco, emitida, infra):
    from ssi_poc4.credentials.issuer import Emissor

    outro = Emissor(gerar_par_de_chaves(), infra)
    pedido = holder.solicitar_retificacao(sessao.carteira, emitida.id, {"score_faixa": "alto"})
    with pytest.raises(ErroEmissor, match="não foi emitida por este banco"):
        outro.retificar(pedido)
    banco.revogar(emitida.hash)
    with pytest.raises(ErroEmissor, match="não está vigente"):
        banco.retificar(pedido)


def test_retificacao_exige_todas_as_disclosures(sessao, banco, emitida):
    sessao.carteira.excluir_atributo("data_nascimento")
    pedido = holder.solicitar_retificacao(sessao.carteira, emitida.id, {"score_faixa": "alto"})
    with pytest.raises(ErroEmissor, match="faltam: data_nascimento"):
        banco.retificar(pedido)
