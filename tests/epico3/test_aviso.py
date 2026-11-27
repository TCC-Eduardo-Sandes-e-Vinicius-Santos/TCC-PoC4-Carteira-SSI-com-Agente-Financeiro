"""US23 - Aviso de privacidade na carteira.

Critérios:
- a carteira exibe o aviso antes do primeiro consentimento e permite reabri-lo;
- o recibo registra a versão do aviso (``notice_version``);
- o aviso contém finalidade, forma e duração, contato, compartilhamento,
  responsabilidades e direitos (art. 9 da LGPD), em linguagem acessível;
- uma nova versão do aviso exige novo aceite.
"""

from __future__ import annotations

import pytest

from ssi_poc4.consent import aviso, recibos


def test_sem_aceite_nao_ha_consentimento(sessao_sem_aviso, pedir, infra):
    with pytest.raises(aviso.AvisoNaoAceito, match="aviso de privacidade"):
        recibos.consentir(
            sessao_sem_aviso.carteira,
            pedir(),
            ["maior_de_18"],
            registro=infra.consentimentos,
            agora=infra.cliente.timestamp(),
        )


def test_recibo_registra_a_versao_aceita(sessao, pedir, consentir):
    recibo = consentir(pedir())
    assert (
        recibo["notice_version"] == aviso.versao_atual() == sessao.carteira.aviso_aceito["versao"]
    )


def test_nova_versao_exige_novo_aceite(sessao, pedir, consentir, monkeypatch):
    original = aviso.texto()
    nova = original.replace(f"**Versão:** {aviso.versao_atual()}", "**Versão:** 9.9", 1)
    monkeypatch.setattr(aviso, "texto", lambda: nova)
    assert aviso.versao_atual() == "9.9"
    assert not aviso.aceite_vigente(sessao.carteira)
    with pytest.raises(aviso.AvisoNaoAceito):
        consentir(pedir())
    aviso.aceitar(sessao.carteira)
    assert consentir(pedir())["notice_version"] == "9.9"


def test_aceite_fica_no_historico(sessao):
    assert any(e["tipo"] == "aviso_aceito" for e in sessao.carteira.historico)


@pytest.mark.parametrize(
    ("trecho", "elemento"),
    [
        ("Quais dados são utilizados e sua finalidade", "finalidade"),
        ("Por quanto tempo", "forma e duração"),
        ("Contato de privacidade", "contato"),
        ("Com quem compartilhamos", "compartilhamento"),
        ("Quem trata os seus dados", "responsabilidades (controladores)"),
        ("Seus direitos e como exercê-los", "direitos do titular"),
        ("base legal", "hipótese legal"),
    ],
)
def test_aviso_contem_os_elementos_do_art_9(trecho, elemento):
    assert trecho in aviso.texto(), f"o aviso deve tratar de {elemento}"


def test_aviso_tem_versao_e_esta_disponivel_para_reabrir():
    assert aviso.caminho().is_file()
    assert aviso.versao_atual()
