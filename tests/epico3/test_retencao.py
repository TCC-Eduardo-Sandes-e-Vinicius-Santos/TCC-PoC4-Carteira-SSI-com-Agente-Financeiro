"""US25 - Retenção e expurgo automático (PPSI 23.7).

Critérios:
- prazos configuráveis em ``config/retencao.yaml``;
- ``privacy/retention.py`` remove recibos, histórico e dados do verificador fora do prazo;
- dados ligados a consentimento revogado ou expirado são expurgados no verificador simulado;
- cada expurgo gera um evento sem dado pessoal.
"""

from __future__ import annotations

import json

import yaml

from ssi_poc4 import paths
from ssi_poc4.consent import recibos
from ssi_poc4.privacy import retention

DIA = 86400


def test_prazos_vem_do_arquivo_de_configuracao():
    config = yaml.safe_load(paths.config_file("retencao.yaml").read_text())
    prazos = retention.carregar_prazos()
    for chave in ("recibo_consentimento_pos_expiracao", "historico_acessos"):
        assert prazos[chave] == config["prazos_dias"][chave]
    assert prazos["dados_no_verificador_apos_fim_do_consentimento"] == 0


def test_verificador_expurga_ao_revogar(sessao, infra, fintech, fluxo):
    recibo, _ = fluxo()
    assert len(fintech.dados_recebidos) == 1
    assert retention.expurgar_verificador(fintech) == []  # consentimento vigente: nada sai
    recibos.revogar(sessao.carteira, recibos.hash_recibo(recibo), infra.consentimentos)
    eventos = retention.expurgar_verificador(fintech)
    assert fintech.dados_recebidos == []
    assert eventos[0]["motivo"] == "consentimento_revogado" and eventos[0]["quantidade"] == 1
    assert fintech.eventos_expurgo == eventos


def test_verificador_expurga_ao_expirar(infra, fintech, fluxo):
    fluxo(dias=1)
    infra.cliente.avancar_tempo(DIA + 1)
    eventos = retention.expurgar_verificador(fintech)
    assert fintech.dados_recebidos == [] and eventos[0]["motivo"] == "consentimento_expirado"


def test_verificador_expurga_se_o_did_for_desativado(sessao, infra, fintech, fluxo):
    fluxo()
    infra.registro_did.desativar(sessao.carteira.did, sessao.carteira.par_de_chaves())
    eventos = retention.expurgar_verificador(fintech)
    assert fintech.dados_recebidos == [] and eventos[0]["motivo"] == "titular_desativado"


def test_carteira_expurga_recibos_e_historico_fora_do_prazo(sessao, infra, fluxo):
    recibo, _ = fluxo(dias=1)
    recibos.revogar(sessao.carteira, recibos.hash_recibo(recibo), infra.consentimentos)
    agora = infra.cliente.timestamp()
    assert retention.expurgar_carteira(sessao.carteira, agora) == []  # ainda no prazo

    depois = agora + 366 * DIA
    eventos = retention.expurgar_carteira(sessao.carteira, depois)
    categorias = {e["categoria"]: e["quantidade"] for e in eventos}
    assert categorias["recibos_consentimento"] == 1
    assert categorias["historico_acessos"] == 1
    assert "historico_local" in categorias
    assert sessao.carteira.consentimentos == [] and sessao.carteira.acessos == []
    # O histórico local guarda só os eventos de expurgo (que também têm prazo).
    assert all(h["tipo"] == "expurgo" for h in sessao.carteira.historico)


def test_recibo_vigente_nunca_e_expurgado(sessao, infra, fluxo):
    fluxo(dias=400)
    eventos = retention.expurgar_carteira(sessao.carteira, infra.cliente.timestamp() + 370 * DIA)
    assert len(sessao.carteira.consentimentos) == 1
    assert "recibos_consentimento" not in {e["categoria"] for e in eventos}


def test_prazo_configuravel(sessao, infra, fluxo):
    recibo, _ = fluxo(dias=1)
    infra.cliente.avancar_tempo(2 * DIA)
    prazos = {**retention.carregar_prazos(), "recibo_consentimento_pos_expiracao": 0}
    retention.expurgar_carteira(sessao.carteira, infra.cliente.timestamp(), prazos)
    assert sessao.carteira.consentimentos == []


def test_eventos_de_expurgo_sem_dado_pessoal(sessao, infra, fintech, fluxo):
    recibo, _ = fluxo()
    recibos.revogar(sessao.carteira, recibos.hash_recibo(recibo), infra.consentimentos)
    eventos = retention.expurgar_verificador(fintech) + retention.expurgar_carteira(
        sessao.carteira, infra.cliente.timestamp() + 400 * DIA
    )
    texto = json.dumps(eventos, ensure_ascii=False)
    for proibido in (
        sessao.carteira.did,
        recibos.hash_recibo(recibo),
        "111.444.777-35",
        "5k_10k",
        "renda_faixa",
    ):
        assert proibido not in texto
    for e in eventos:
        assert set(e) <= {"tipo", "categoria", "quantidade", "regra", "data", "motivo"}
