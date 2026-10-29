"""US28 - Conformidade contínua em CI (PPSI 19.2, 19.4, 25.7).

Critérios cobertos aqui:
- falha se um campo do esquema da credencial não constar em
  ``registro-de-operacoes.yaml`` ou se um dado pessoal estiver marcado como ``on_chain``;
- os documentos de conformidade têm versão e data de revisão.

(O CI roda todos os testes dos épicos e ``tests/conformidade/``, e executa
``pip-audit`` e ``bandit`` falhando em severidade alta: ``.github/workflows/ci.yml``.)
"""

from __future__ import annotations

import re

import pytest
import yaml

from ssi_poc4 import paths
from ssi_poc4.credentials import schema

DOCUMENTOS = [
    "auditoria-nao-discriminacao.md",
    "aviso-de-privacidade.md",
    "gestao-de-incidentes.md",
    "ppsi-priorizacao.md",
    "registro-de-operacoes.md",
    "retencao-eliminacao-e-direitos-do-titular.md",
    "ripd.md",
]
RE_VERSAO = re.compile(r"\*\*Versão:\*\*\s*\d+\.\d+")
RE_REVISAO = re.compile(r"\*\*Revisão:\*\*\s*(\d{4}-\d{2}-\d{2})")


@pytest.fixture(scope="module")
def registro():
    return yaml.safe_load(
        paths.conformidade_doc("registro-de-operacoes.yaml").read_text(encoding="utf-8")
    )


def test_todo_campo_da_credencial_esta_no_registro(registro):
    declarados = {d["nome"] for d in registro["dados"]}
    faltando = set(schema.ATRIBUTOS) - declarados
    assert not faltando, f"campos da credencial fora do registro de operações: {faltando}"


def test_nenhum_dado_pessoal_on_chain(registro):
    pessoais_on_chain = [
        d["nome"] for d in registro["dados"] if d["natureza"] == "pessoal" and d["on_chain"]
    ]
    assert not pessoais_on_chain, f"dado pessoal marcado como on_chain: {pessoais_on_chain}"


def test_on_chain_so_identificadores_e_hashes(registro):
    for d in registro["dados"]:
        if d["on_chain"]:
            assert d["natureza"] == "pseudonimo" and d["classe"] in {"identificador", "tecnico"}


def test_operacoes_so_usam_dados_declarados(registro):
    declarados = {d["nome"] for d in registro["dados"]}
    for op in registro["operacoes"]:
        desconhecidos = set(op.get("dados", [])) - declarados
        assert not desconhecidos, f"{op['id']} usa dados não declarados: {desconhecidos}"
        for campo in ("finalidade", "hipotese_legal", "retencao", "descarte"):
            assert op.get(campo), f"{op['id']} sem {campo}"


def test_registro_tem_versao_e_revisao(registro):
    assert registro["versao"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(registro["revisao"]))


@pytest.mark.parametrize("nome", DOCUMENTOS)
def test_documento_tem_versao_e_data_de_revisao(nome):
    texto = paths.conformidade_doc(nome).read_text(encoding="utf-8")
    cabecalho = "\n".join(texto.splitlines()[:6])
    assert RE_VERSAO.search(cabecalho), f"{nome}: falta '**Versão:** X.Y' no cabeçalho"
    assert RE_REVISAO.search(cabecalho), f"{nome}: falta '**Revisão:** AAAA-MM-DD' no cabeçalho"


def test_decisao_de_maioridade_no_ripd_e_no_registro(registro):
    """US22 (Épico 2): a recusa a menores consta no RIPD e no registro de operações."""
    ripd = paths.conformidade_doc("ripd.md").read_text(encoding="utf-8")
    assert "US22" in ripd and "maior_de_18" in ripd
    emissao = next(op for op in registro["operacoes"] if op["id"] == "OP-02")
    assert f"idade_minima_{schema.IDADE_MINIMA}" in emissao.get("regras", [])


def test_regras_do_agente_no_registro(registro):
    """Épico 4: o atendimento pelo agente declara as salvaguardas implementadas."""
    from ssi_poc4.agent.tools import FORMA_MINIMA

    agente = next(op for op in registro["operacoes"] if op["id"] == "OP-06")
    assert {
        "tokenizacao_antes_do_llm",
        "consentimento_on_chain",
        "forma_minima",
        "inferencia_local",
        "base_rag_publica",
        "sem_decisao_de_credito",
    } <= set(agente.get("regras", []))
    # Nenhum atributo que a ferramenta nunca libera aparece entre os dados da operação
    nunca = {nome for nome, forma in FORMA_MINIMA.items() if forma is None}
    assert not nunca & set(agente["dados"])
