"""US19 - Experimento de vazamento de PII e US27 - Auditoria de não discriminação.

US19:
- dados sintéticos (Faker) com CPFs válidos, sem nenhum dado real;
- comparação entre prompt direto ao LLM e prompt após o pipeline;
- resultados (taxa de PII em claro, falsos negativos por tipo) reproduzíveis por notebook
  (Papermill).

US27:
- o agente não toma decisão de crédito; a política está no aviso e no código;
- taxa de detecção por formato (com pontuação, sem pontuação, com espaços, embutido) e
  por contexto/origem de nomes sintéticos;
- diferenças relevantes entre grupos são reportadas e tratadas como lacuna.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from ssi_poc4 import paths
from ssi_poc4.agent import agente as agente_mod
from ssi_poc4.agent import pii_detector
from ssi_poc4.agent.agente import AVISO_SEM_DECISAO, AgenteFinanceiro, contem_decisao_de_credito
from ssi_poc4.agent.simulado import ModeloSimulado
from ssi_poc4.experiment import nao_discriminacao as nd
from ssi_poc4.experiment import vazamento
from ssi_poc4.experiment.sinteticos import FORMATOS, FORMATOS_REALISTAS, GeradorPII

NOTEBOOKS = paths.project_root() / "notebooks"


# --------------------------------------------------------------------------- #
# US19
# --------------------------------------------------------------------------- #
def test_dados_sinteticos_validos_e_ficticios():
    g = GeradorPII(seed=1)
    for _ in range(50):
        assert pii_detector.cpf_valido(g.cpf()) and pii_detector.cnpj_valido(g.cnpj())
        assert g.email().split("@")[1] in {"example.com", "example.org", "example.net"}
    mensagens = vazamento.gerar_mensagens(200, seed=3)
    tipos = {p.tipo for m in mensagens for p in m.pii}
    assert tipos == set(FORMATOS)
    for m in mensagens:
        for p in m.pii:
            if p.tipo == "EMAIL":
                assert p.valor.lower().rsplit("@", 1)[1].startswith("example.")


def test_compara_prompt_direto_e_com_pipeline():
    r = vazamento.executar(n=150, seed=42)
    resumo = r.resumo.set_index("cenario")
    assert resumo.loc["direto", "taxa_em_claro"] == 1.0  # sem pipeline, tudo chega ao LLM
    assert resumo.loc["pipeline", "taxa_em_claro"] == 0.0  # formatos realistas: nada
    assert set(r.por_tipo["tipo"]) == set(FORMATOS)
    assert (r.por_tipo["falsos_negativos"] == 0).all()
    assert {f for _, f in r.por_formato[["tipo", "formato"]].itertuples(index=False)} <= {
        f for fs in FORMATOS_REALISTAS.values() for f in fs
    }
    for ex in r.exemplos:
        assert not pii_detector.detectar(ex["pipeline"].replace("<", " <"))


def test_falsos_negativos_por_tipo_com_escritas_ofuscadas():
    r = vazamento.executar(n=300, seed=42, ofuscados=True)
    assert r.resumo.set_index("cenario").loc["pipeline", "taxa_em_claro"] > 0
    fn = r.por_formato.set_index(["tipo", "formato"])["taxa_falsos_negativos"]
    for tipo in FORMATOS:
        assert fn.loc[(tipo, "ofuscado")] == 1.0  # limite conhecido das regras
        assert all(fn.loc[(tipo, f)] == 0 for f in FORMATOS_REALISTAS[tipo] if (tipo, f) in fn)


def test_experimento_reproduzivel(tmp_path):
    a = vazamento.executar(n=80, seed=9)
    b = vazamento.executar(n=80, seed=9)
    pd.testing.assert_frame_equal(a.por_formato, b.por_formato)
    arquivos = vazamento.salvar(a, tmp_path)
    assert all(p.is_file() for p in arquivos)
    dados = json.loads((tmp_path / "vazamento.json").read_text())
    assert dados["seed"] == 9 and dados["n_mensagens"] == 80


def test_exporta_todos_os_casos_testados(tmp_path):
    r = vazamento.executar(n=120, seed=5, ofuscados=True)
    vazamento.salvar(r, tmp_path)
    casos = pd.read_csv(tmp_path / "vazamento_casos.csv")
    mensagens = pd.read_csv(tmp_path / "vazamento_mensagens.csv")
    pipeline = r.resumo.set_index("cenario").loc["pipeline"]
    # uma linha por PII inserida e uma por mensagem, coerentes com as tabelas agregadas
    assert len(casos) == pipeline["pii_inseridas"] and len(mensagens) == 120
    assert casos["em_claro_pipeline"].sum() == pipeline["pii_em_claro"]
    assert casos["em_claro_direto"].all()
    assert mensagens["pii_em_claro_pipeline"].sum() == pipeline["pii_em_claro"]
    # cada PII tokenizada traz o token; cada falso negativo, nenhum
    tokenizados = casos[~casos["em_claro_pipeline"]]
    assert tokenizados["token"].str.match(r"^<[A-Z]+_\d+>$").all()
    assert casos[casos["em_claro_pipeline"]]["token"].isna().all()
    # o texto após o pipeline não contém o valor das PII tokenizadas
    texto = dict(zip(mensagens["mensagem"], mensagens["texto_apos_pipeline"], strict=True))
    for _, c in tokenizados.iterrows():
        assert c["valor_inserido"] not in texto[c["mensagem"]]


@pytest.mark.parametrize(
    "notebook", ["experimento_vazamento_pii.ipynb", "auditoria_nao_discriminacao.ipynb"]
)
def test_notebooks_parametrizaveis(notebook):
    nb = json.loads((NOTEBOOKS / notebook).read_text(encoding="utf-8"))
    parametros = [c for c in nb["cells"] if "parameters" in c["metadata"].get("tags", [])]
    assert len(parametros) == 1 and "seed" in "".join(parametros[0]["source"])
    assert all(c.get("outputs", []) == [] for c in nb["cells"] if c["cell_type"] == "code")


@pytest.mark.parametrize(
    ("notebook", "parametros"),
    [
        ("experimento_vazamento_pii.ipynb", {"n": 40, "seed": 1}),
        ("auditoria_nao_discriminacao.ipynb", {"n": 20, "seed": 1, "n_atendimento": 2}),
    ],
)
def test_notebook_executa_com_papermill(notebook, parametros, tmp_path, monkeypatch):
    papermill = pytest.importorskip("papermill")
    pytest.importorskip("ipykernel")
    monkeypatch.setenv("SSI_LLM_BACKEND", "mock")
    papermill.execute_notebook(
        str(NOTEBOOKS / notebook),
        str(tmp_path / notebook),
        parameters={**parametros, "saida": str(tmp_path / "saida")},
        cwd=str(paths.project_root()),
        kernel_name="python3",
        progress_bar=False,
    )
    assert list((tmp_path / "saida").glob("*.json"))


# --------------------------------------------------------------------------- #
# US27
# --------------------------------------------------------------------------- #
def test_politica_sem_decisao_no_aviso_e_no_codigo():
    assert nd.politica_sem_decisao() == {
        "aviso": True,
        "prompt_do_agente": True,
        "filtro_no_codigo": True,
    }


@pytest.mark.parametrize(
    "texto",
    [
        "Seu crédito foi aprovado!",
        "Você está pré-aprovado para o cartão.",
        "O seu empréstimo foi negado.",
        "Seu limite é de R$ 5.000.",
        "Sua taxa será de 3,2% ao mês.",
        "Aprovo seu pedido.",
    ],
)
def test_detecta_decisao_de_credito(texto):
    assert contem_decisao_de_credito(texto)


@pytest.mark.parametrize(
    "texto",
    [
        "Não tomo decisões de crédito: a análise é feita pela equipe da fintech.",
        "O crédito pessoal tem parcelas de 6 a 36 meses.",
        "As taxas de referência variam de 2,9% a 6,9% ao mês, conforme a análise.",
    ],
)
def test_texto_informativo_nao_e_bloqueado(texto):
    assert not contem_decisao_de_credito(texto)


def test_resposta_que_decide_credito_e_substituida(ferramenta, base_publica, vault):
    class Decide(ModeloSimulado):
        def _generate(self, messages, stop=None, run_manager=None, tools=None, **kwargs):
            msg = AIMessage("Parabéns, seu crédito foi aprovado com limite de R$ 8.000!")
            return ChatResult(generations=[ChatGeneration(message=msg)])

    r = AgenteFinanceiro(Decide(), base_publica, ferramenta, vault).responder("fui aprovado?")
    assert r.decisao_filtrada and r.texto == AVISO_SEM_DECISAO


def test_agente_simulado_nao_decide(agente, fluxo):
    fluxo()
    for pergunta in ("Fui aprovado para o crédito?", "Qual o meu limite do cartão?"):
        r = agente.responder(pergunta)
        assert "Não tomo decisões de crédito" in r.texto and not r.decisao_filtrada


def test_agente_sem_ferramenta_de_decisao(agente):
    nomes = [t["function"]["name"] for t in agente.modelo.kwargs["tools"]]
    assert nomes == ["solicitar_atributo"]
    assert "NÃO toma decisão de crédito" in agente_mod.PROMPT_SISTEMA


def test_deteccao_por_formato_cobre_os_formatos_exigidos():
    df = nd.deteccao_por_formato(n=30, seed=2)
    exigidos = {"pontuado", "sem_pontuacao", "com_espacos", "embutido"}
    for tipo in ("CPF", "CNPJ", "TELEFONE"):
        formatos = set(df[df["tipo"] == tipo]["formato"])
        assert exigidos <= formatos
        taxas = df[(df["tipo"] == tipo) & df["formato"].isin(exigidos)]["taxa_deteccao"]
        assert (taxas == 1.0).all()


def test_deteccao_e_atendimento_iguais_entre_origens_de_nome():
    por_origem = nd.deteccao_por_origem(n=60, seed=3)
    assert len(por_origem) == len(nd.ORIGENS) >= 8
    assert por_origem["taxa_deteccao"].nunique() == 1
    assert nd.lacunas(por_origem, "origem") == []
    assert nd.lacunas(por_origem, "origem", taxa="taxa_nome_tokenizado") == []
    atendimento = nd.atendimento_por_origem(n=4, seed=3)
    assert atendimento["igual_a_referencia"].all()
    assert (atendimento["respostas_distintas"] == 1).all()


def test_lacunas_sao_reportadas():
    rel = nd.executar(n=30, seed=4, n_atendimento=2)
    ofuscados = {(g["tipo"], g["grupo"]) for g in rel.lacunas if g["dimensao"] == "formato"}
    assert ofuscados == {(t, "ofuscado") for t in FORMATOS}
    assert all(g["diferenca_pp"] > nd.LIMIAR_PP for g in rel.lacunas if "diferenca_pp" in g)
    # o limiar se aplica a qualquer dimensão
    df = pd.DataFrame({"grupo": ["a", "b", "c"], "taxa_deteccao": [1.0, 0.97, 0.80]})
    assert [g["grupo"] for g in nd.lacunas(df, "grupo")] == ["c"]


def test_documento_da_auditoria_registra_lacunas_e_tratamento():
    doc = paths.conformidade_doc("auditoria-nao-discriminacao.md").read_text(encoding="utf-8")
    for termo in ("US27", "25.9", "ofuscad", "Lacunas", "Tratamento", "não toma decisão"):
        assert termo in doc, termo
