"""US11 - Auditoria de acessos.

Critérios:
- cada acesso gera um evento cujo hash é registrado no AuditLog;
- o registro não contém valores de atributos, só metadados e hashes;
- é possível comprovar a integridade do histórico local comparando-o com a cadeia.
"""

from __future__ import annotations

import json

from ssi_poc4.consent import auditoria
from ssi_poc4.credentials import verifier as v


def test_cada_acesso_registra_um_hash_no_auditlog(sessao, infra, fluxo):
    assert infra.auditoria.total == 0
    _, r1 = fluxo()
    _, r2 = fluxo(["cpf"])
    assert r1.valido and r2.valido and v.AUDITORIA in r1.etapas
    assert infra.auditoria.total == 2
    hashes = [a["hash"] for a in sessao.carteira.acessos]
    assert len(set(hashes)) == 2
    for h in hashes:
        quem, quando = infra.auditoria.registro(h)
        assert quando > 0 and quem  # remetente: o verificador (relayer)


def test_acesso_recusado_nao_entra_na_trilha(
    sessao, infra, banco, emitida, pedir, consentir, apresentar, fintech
):
    pedido = pedir()
    ap = apresentar(pedido, consentir(pedido))
    banco.revogar(emitida.hash)
    assert not fintech.verificar(ap).valido
    assert infra.auditoria.total == 0
    linha = auditoria.conferir(sessao.carteira, infra.auditoria)[0]
    assert linha["integro"] and not linha["na_cadeia"]  # apresentado, não confirmado


def test_trilha_sem_valores_de_atributos(sessao, infra, fluxo):
    _, resultado = fluxo(["maior_de_18", "renda_faixa", "cpf"])
    assert resultado.valido
    publico = json.dumps(infra.auditoria.eventos())
    for valor in ("111.444.777-35", "5k_10k", "renda_faixa", "cpf", sessao.carteira.did):
        assert valor not in publico
    evento = sessao.carteira.acessos[0]["evento"]
    assert set(evento) == {
        "tipo",
        "verificador",
        "finalidade",
        "atributos",
        "recibo",
        "data",
        "sal",
    }
    assert "111.444.777-35" not in json.dumps(evento) and "5k_10k" not in json.dumps(evento)


def test_integridade_do_historico_local(sessao, infra, fluxo):
    fluxo()
    fluxo(["cpf"])
    assert auditoria.historico_consistente(sessao.carteira, infra.auditoria)

    # Alterar um evento local (ex.: apagar a finalidade real) é detectado.
    sessao.carteira.acessos[0]["evento"]["finalidade"] = "outra finalidade"
    linhas = auditoria.conferir(sessao.carteira, infra.auditoria)
    assert not linhas[0]["integro"] and linhas[1]["integro"]
    assert not auditoria.historico_consistente(sessao.carteira, infra.auditoria)


def test_hash_do_evento_nao_e_adivinhavel(sessao, fluxo):
    """Sem o sal, conhecer verificador, finalidade, atributos e data não reproduz o hash."""
    fluxo()
    item = sessao.carteira.acessos[0]
    sem_sal = {k: x for k, x in item["evento"].items() if k != "sal"}
    assert auditoria.hash_evento(sem_sal) != item["hash"]
