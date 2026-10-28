"""US26 - Gestão de incidentes com dados pessoais (PPSI 20.1, 25.8).

Critérios:
- o plano define funções, fases, critérios de gravidade, comunicação à ANPD e aos
  titulares e registro por no mínimo 5 anos;
- o módulo ``incident/`` executa a contenção técnica de C1, C3 e C4;
- cada simulação gera registro de incidente sem dado pessoal e rascunho de comunicação;
- os cenários rodam em teste automatizado (este arquivo).
"""

from __future__ import annotations

import json
import re

import pytest

from ssi_poc4 import paths
from ssi_poc4.incident import drill

RE_ENDERECO = re.compile(r"0x[0-9a-fA-F]{40}")
RE_HASH = re.compile(r"0x[0-9a-fA-F]{64}")


@pytest.fixture(scope="module")
def simulacoes(artefatos):
    return {c: drill.simular(c, artefatos) for c in ("C1", "C3", "C4")}


@pytest.mark.parametrize("cenario", ["C1", "C3", "C4"])
def test_contencao_executada_e_verificada(simulacoes, cenario):
    registro, _ = simulacoes[cenario]
    assert registro.cenario == cenario and registro.simulacao
    assert registro.medidas and registro.verificacoes
    assert registro.gravidade in {"baixa", "media", "alta"}
    assert registro.detectado_em <= registro.contido_em


def test_c1_chave_comprometida(simulacoes):
    registro, _ = simulacoes["C1"]
    texto = " ".join(registro.verificacoes)
    for esperado in (
        "vetada pelos guardiões",
        "nova chave controla o DID",
        "nenhum consentimento vigente",
        "credencial anterior revogada",
        "chave roubada não controla mais",
    ):
        assert esperado in texto


def test_c3_verificador(simulacoes):
    registro, _ = simulacoes["C3"]
    texto = " ".join(registro.verificacoes)
    assert "dados expurgados no verificador" in texto
    assert "recusado pela carteira" in texto


def test_c4_emissor(simulacoes):
    registro, _ = simulacoes["C4"]
    texto = " ".join(registro.verificacoes)
    assert "emissor fora do IssuerRegistry" in texto
    assert "credenciais do emissor passam a ser recusadas" in texto
    assert registro.titulares_afetados == 2


@pytest.mark.parametrize("cenario", ["C1", "C3", "C4"])
def test_registro_sem_dado_pessoal(simulacoes, cenario):
    registro, rascunho = simulacoes[cenario]
    for texto in (json.dumps(registro.para_dict(), ensure_ascii=False), rascunho):
        assert "did:ethr" not in texto
        assert not RE_ENDERECO.search(texto) and not RE_HASH.search(texto)
        for dado in drill.DADOS_SINTETICOS.values():
            assert str(dado) not in texto


@pytest.mark.parametrize("cenario", ["C1", "C3", "C4"])
def test_registro_tem_o_rol_minimo(simulacoes, cenario):
    dados = simulacoes[cenario][0].para_dict()
    for campo in (
        "id",
        "detectado_em",
        "titulo",
        "cenario",
        "gravidade",
        "categorias_dados",
        "titulares_afetados",
        "medidas",
        "causa",
        "comunicar",
        "justificativa",
        "prazos",
        "responsaveis",
    ):
        assert dados[campo] not in (None, "", [], {}), campo
    assert dados["retencao_anos"] >= 5


@pytest.mark.parametrize("cenario", ["C1", "C3", "C4"])
def test_rascunho_de_comunicacao(simulacoes, cenario):
    _, rascunho = simulacoes[cenario]
    for item in (
        "1. **O que aconteceu",
        "2. **Quais dados",
        "3. **Riscos",
        "4. **O que já fizemos",
        "5. **O que você pode fazer",
        "6. **Contato",
    ):
        assert item in rascunho
    assert "3 dias úteis" in rascunho


def test_registro_gravado_em_disco(simulacoes, tmp_path):
    registro, rascunho = simulacoes["C3"]
    arquivo = drill.salvar(registro, rascunho, tmp_path)
    assert json.loads(arquivo.read_text())["cenario"] == "C3"
    assert arquivo.with_suffix(".md").read_text().startswith("Assunto:")


def test_linha_de_comando(artefatos, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("SSI_CONTRACTS_ARTIFACTS", str(artefatos))
    assert drill.main(["--cenario", "C3", "--saida", str(tmp_path)]) == 0
    assert "[C3] contido" in capsys.readouterr().out
    assert list(tmp_path.glob("incidente-C3-*.json"))


def test_plano_de_incidentes_tem_o_conteudo_exigido():
    plano = paths.conformidade_doc("gestao-de-incidentes.md").read_text(encoding="utf-8")
    for trecho in (
        "Funções e Responsabilidades",
        "Detecção e Triagem",
        "Contenção",
        "Recuperação",
        "Pós-incidente",
        "Gravidade",
        "ANPD",
        "3 dias úteis",
        "**5 anos**",
    ):
        assert trecho in plano, trecho
