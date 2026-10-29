"""US16 - Atendimento com base de conhecimento pública (RAG).

Critérios:
- o ChromaDB indexa apenas documentos públicos (produtos, política de crédito, FAQ);
- nenhum dado pessoal do titular é indexado ou persistido na base vetorial.

Os testes de comportamento rodam com o ``InMemoryVectorStore`` (mesma fachada
``BaseConhecimento``); os de persistência rodam no ChromaDB real (embarcado).
"""

from __future__ import annotations

import pytest
from langchain_core.documents import Document

from ssi_poc4.agent import pii_detector
from ssi_poc4.agent.rag import (
    DocumentoNaoPublico,
    EmbeddingLocal,
    arquivos_publicos,
    carregar_documentos_publicos,
    criar_base,
    pasta_publica,
)

CPF = "123.456.789-09"
SEGREDOS = (CPF, "12345678909", "joana@example.com", "Joana Ramos", "111.444.777-35")


def test_so_documentos_publicos_da_pasta():
    nomes = [p.name for p in arquivos_publicos()]
    assert nomes == ["faq.md", "politica-de-credito.md", "produtos.md"]
    docs = carregar_documentos_publicos()
    assert {d.metadata["fonte"] for d in docs} == set(nomes)
    assert all(d.metadata["publico"] is True for d in docs)


def test_documentos_publicos_sem_pii():
    for arquivo in pasta_publica().glob("*.md"):
        assert pii_detector.detectar(arquivo.read_text(encoding="utf-8")) == [], arquivo.name


def test_base_contem_exatamente_os_trechos_publicos(base_publica):
    esperados = sorted(d.page_content for d in carregar_documentos_publicos())
    assert sorted(base_publica.conteudo()) == esperados


@pytest.mark.parametrize(
    "doc",
    [
        Document(
            f"Cliente com CPF {CPF} pediu crédito.", metadata={"fonte": "faq.md", "publico": True}
        ),
        Document("Mensagem do titular", metadata={"fonte": "conversa", "publico": True}),
        Document("Trecho sem marcação", metadata={"fonte": "faq.md"}),
    ],
)
def test_indexacao_recusa_o_que_nao_e_publico(base_publica, doc):
    antes = len(base_publica)
    with pytest.raises(DocumentoNaoPublico):
        base_publica.indexar([doc])
    assert len(base_publica) == antes


def test_documento_publico_com_pii_nao_e_indexado(tmp_path):
    (tmp_path / "faq.md").write_text(f"# FAQ\n\nLigue para (11) 91234-5678 ou {CPF}.\n")
    with pytest.raises(DocumentoNaoPublico, match="dado pessoal"):
        criar_base(EmbeddingLocal(), store="memoria", pasta_documentos=tmp_path)


def test_recuperacao_fundamenta_a_resposta(base_publica, agente):
    assert base_publica.buscar("Como retiro uma autorização?", k=1)[0].metadata["fonte"] == "faq.md"
    trecho = base_publica.buscar("taxa do crédito pessoal parcelas", k=1)[0]
    assert trecho.metadata["fonte"] == "produtos.md"
    r = agente.responder("Quais são as taxas do crédito pessoal?")
    assert "produtos.md" in r.fontes and "2,9%" in r.texto


def test_conversa_com_pii_nao_altera_a_base(base_publica, agente, fluxo):
    antes = sorted(base_publica.conteudo())
    fluxo()
    agente.responder(f"Sou Joana Ramos, CPF {CPF}, e-mail joana@example.com. Posso pedir crédito?")
    agente.responder("Qual é a minha renda?")
    depois = base_publica.conteudo()
    assert sorted(depois) == antes
    assert not any(s in t for s in SEGREDOS for t in depois)


def test_consulta_com_pii_e_mascarada(base_publica, monkeypatch):
    vistas = []
    original = base_publica.store.similarity_search

    def espiao(consulta, k=4, **kw):
        vistas.append(consulta)
        return original(consulta, k=k, **kw)

    monkeypatch.setattr(base_publica.store, "similarity_search", espiao)
    base_publica.buscar(f"meu CPF {CPF} e crédito")
    assert CPF not in vistas[0] and "[CPF]" in vistas[0]


# --------------------------------------------------------------------------- #
# ChromaDB real (persistente)
# --------------------------------------------------------------------------- #
@pytest.fixture
def chroma(tmp_path):
    pytest.importorskip("chromadb")
    pytest.importorskip("langchain_chroma")
    return tmp_path / "dados"


def test_chroma_persistente_indexa_so_o_publico(chroma):
    base = criar_base(EmbeddingLocal(), store="chroma", pasta_dados=chroma)
    assert sorted(base.conteudo()) == sorted(d.page_content for d in carregar_documentos_publicos())
    assert (chroma / "chroma").is_dir()
    # Reabrir não duplica (manifesto) e mantém o conteúdo
    reaberta = criar_base(EmbeddingLocal(), store="chroma", pasta_dados=chroma)
    assert len(reaberta) == len(base)


def test_chroma_reindexa_quando_os_documentos_mudam(chroma, tmp_path):
    pasta = tmp_path / "docs"
    pasta.mkdir()
    (pasta / "faq.md").write_text("# FAQ\n\n## Pergunta\n\nResposta pública.\n")
    a = criar_base(EmbeddingLocal(), store="chroma", pasta_dados=chroma, pasta_documentos=pasta)
    (pasta / "produtos.md").write_text("# Produtos\n\n## Conta\n\nConta digital sem tarifa.\n")
    b = criar_base(EmbeddingLocal(), store="chroma", pasta_dados=chroma, pasta_documentos=pasta)
    assert len(b) == len(a) + 1


def test_nenhuma_pii_persistida_no_chroma(chroma, ferramenta, vault, fluxo):
    from ssi_poc4.agent.agente import AgenteFinanceiro
    from ssi_poc4.agent.simulado import ModeloSimulado

    base = criar_base(EmbeddingLocal(), store="chroma", pasta_dados=chroma)
    fluxo()
    agente = AgenteFinanceiro(ModeloSimulado(), base, ferramenta, vault)
    agente.responder(f"Sou Joana Ramos, CPF {CPF}, e-mail joana@example.com. Posso pedir crédito?")
    agente.responder("Qual é a minha faixa de renda?")
    gravado = b"".join(p.read_bytes() for p in (chroma / "chroma").rglob("*") if p.is_file())
    assert gravado  # a base existe em disco
    for segredo in (*SEGREDOS, "5k_10k"):
        assert segredo.encode() not in gravado
