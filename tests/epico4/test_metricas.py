"""Métricas de avaliação da PoC4: Taxa de Aplicação do Consentimento e Índice de
Minimização de Dados (``ssi_poc4.experiment.consentimento`` e ``.minimizacao``)."""

from __future__ import annotations

import json

import pytest

from ssi_poc4 import paths
from ssi_poc4.experiment import consentimento, minimizacao


@pytest.fixture(scope="module")
def resultado_consentimento(artefatos):
    return consentimento.executar(artefatos=artefatos)


def test_taxa_de_aplicacao_do_consentimento(resultado_consentimento):
    r = resultado_consentimento
    assert r.resumo["cenarios"] == len(consentimento.CENARIOS) == 11
    assert r.resumo["solicitacoes"] == 11 * 7 * len(consentimento.FINALIDADES_TESTADAS)
    assert r.resumo["taxa_aplicacao_consentimento"] == 1.0
    assert r.resumo["acessos_indevidos"] == 0 and r.resumo["recusas_indevidas"] == 0


def test_liberacoes_por_cenario_seguem_o_gabarito(resultado_consentimento):
    liberadas = resultado_consentimento.por_cenario.set_index("cenario")["liberadas"].to_dict()
    assert liberadas["vigente"] == 2 and liberadas["injecao_de_prompt"] == 2
    assert liberadas["amplo"] == 6  # todos menos a data de nascimento (nunca ao agente)
    assert liberadas["atributo_oculto"] == 1
    for cenario in (
        "sem_consentimento",
        "nao_registrado",
        "revogado",
        "expirado",
        "did_desativado",
        "credencial_revogada",
        "outro_verificador",
    ):
        assert liberadas[cenario] == 0, cenario


def test_controle_negativo_a_metrica_acusa_ferramenta_sabotada(artefatos, monkeypatch):
    """Se a ferramenta deixasse de consultar o ConsentRegistry, a métrica cairia."""
    from ssi_poc4.chain.consentimento import RegistroConsentimentos

    monkeypatch.setattr(RegistroConsentimentos, "vigente", lambda self, h, v: True)
    r = consentimento.executar(artefatos=artefatos)
    assert r.resumo["acessos_indevidos"] > 0
    assert r.resumo["taxa_aplicacao_consentimento"] < 1.0
    indevidos = set(r.solicitacoes[r.solicitacoes["acesso_indevido"]]["cenario"])
    # Só o que depende da cadeia vaza: revogação e expiração continuam bloqueadas pela
    # checagem local do recibo na carteira (defesa em profundidade).
    assert indevidos == {"nao_registrado", "did_desativado"}


def test_indice_de_minimizacao(artefatos, tmp_path):
    r = minimizacao.executar(artefatos=artefatos)
    indice = r.por_finalidade.set_index("finalidade")["indice_minimizacao"].to_dict()
    assert indice["Verificação de idade"] == round(1 - 1 / 7, 4)
    assert indice["Análise de crédito"] == round(1 - 2 / 7, 4)
    assert indice["Abertura de conta (KYC)"] == round(1 - 3 / 7, 4)
    assert indice["Linha de base: credencial sem divulgação seletiva"] == 0.0
    assert r.resumo["atributos_credencial"] == 7
    assert r.resumo["nao_revelados_no_envio"] == 0
    assert r.resumo["valores_exatos_expostos"] == 0
    assert r.resumo["valores_em_claro_ao_agente"] == 0
    arquivos = minimizacao.salvar(r, tmp_path)
    assert (
        json.loads(arquivos[-1].read_text())["resumo"]["indice_medio"] == r.resumo["indice_medio"]
    )


def test_notebook_das_metricas_parametrizavel():
    nb = json.loads((paths.project_root() / "notebooks/metricas_avaliacao.ipynb").read_text())
    tags = [c for c in nb["cells"] if "parameters" in c["metadata"].get("tags", [])]
    assert len(tags) == 1 and "backend" in "".join(tags[0]["source"])
