"""Base de conhecimento **pública** do agente (RAG com ChromaDB, US16).

Só entram na base os documentos ``*.md`` de ``config/conhecimento/`` (produtos,
política de crédito e perguntas frequentes da fintech simulada). A indexação
(:meth:`BaseConhecimento.indexar`) recusa qualquer documento que não venha dessa
pasta ou que contenha PII detectada, e não há caminho no código para indexar
mensagens do titular, respostas do agente ou atributos. A consulta usa o texto já
tokenizado, e o ChromaDB não guarda as consultas.

A base fica em ``$SSI_DATA_DIR/chroma`` (ChromaDB embarcado, telemetria desligada),
numa coleção por modelo de *embeddings*. Um manifesto com o hash dos documentos faz
a base ser reconstruída quando eles mudam. ``SSI_RAG_STORE=memoria`` usa o
``InMemoryVectorStore`` do LangChain (testes e ambientes sem ChromaDB).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ssi_poc4 import paths
from ssi_poc4.agent import pii_detector
from ssi_poc4.agent.local import desativar_telemetria

PASTA = "conhecimento"
COLECAO = "conhecimento_publico"
NAO_INDEXAR = {"README.md"}
TAMANHO_TRECHO = 700
SOBREPOSICAO = 80


class DocumentoNaoPublico(ValueError):
    """Documento fora da base pública ou com dado pessoal: não pode ser indexado."""


# --------------------------------------------------------------------------- #
# Embeddings locais do modo mock
# --------------------------------------------------------------------------- #
def _palavras(texto: str) -> list[str]:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return [p for p in re.findall(r"[a-z0-9]+", sem_acento) if len(p) >= 3]


class EmbeddingLocal(Embeddings):
    """*Hashing* de palavras e radicais (5 letras) em 512 dimensões, normalizado.

    Determinístico, sem rede e sem modelo: suficiente para recuperar o trecho certo
    nos testes e no modo ``mock``. Com ``SSI_LLM_BACKEND=ollama`` usa-se o
    ``nomic-embed-text``.
    """

    dimensoes = 512

    def _vetor(self, texto: str) -> list[float]:
        v = [0.0] * self.dimensoes
        v[0] = 1e-3  # nunca o vetor nulo (texto sem palavras indexáveis, ex.: "oi")
        for p in _palavras(texto):
            for termo, peso in ((p, 1.0), (p[:5], 0.5)):
                h = int.from_bytes(hashlib.blake2b(termo.encode(), digest_size=8).digest(), "big")
                v[h % self.dimensoes] += peso
        norma = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norma for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vetor(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vetor(text)


# --------------------------------------------------------------------------- #
# Documentos públicos
# --------------------------------------------------------------------------- #
def pasta_publica() -> Path:
    return paths.config_file(PASTA)


def arquivos_publicos(pasta: Path | None = None) -> list[Path]:
    base = pasta or pasta_publica()
    return sorted(p for p in base.glob("*.md") if p.name not in NAO_INDEXAR)


def _dividir(texto: str) -> list[str]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    divisor = RecursiveCharacterTextSplitter(
        chunk_size=TAMANHO_TRECHO,
        chunk_overlap=SOBREPOSICAO,
        separators=["\n## ", "\n\n", "\n", ". ", " "],
    )
    return [t.strip() for t in divisor.split_text(texto) if t.strip()]


def carregar_documentos_publicos(pasta: Path | None = None) -> list[Document]:
    """Trechos dos documentos públicos, com ``fonte`` e ``publico=True`` nos metadados."""
    docs = []
    for arquivo in arquivos_publicos(pasta):
        titulo = arquivo.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
        for i, trecho in enumerate(_dividir(arquivo.read_text(encoding="utf-8"))):
            docs.append(
                Document(
                    page_content=trecho,
                    metadata={
                        "fonte": arquivo.name,
                        "titulo": titulo,
                        "trecho": i,
                        "publico": True,
                    },
                )
            )
    return docs


def hash_documentos(docs: Sequence[Document]) -> str:
    h = hashlib.sha256()
    for d in docs:
        h.update(json.dumps([d.metadata.get("fonte"), d.page_content], ensure_ascii=False).encode())
    return h.hexdigest()


def validar_publico(doc: Document, pasta: Path | None = None) -> None:
    """Recusa o que não for trecho de documento público sem PII."""
    fontes = {p.name for p in arquivos_publicos(pasta)}
    if doc.metadata.get("publico") is not True or doc.metadata.get("fonte") not in fontes:
        raise DocumentoNaoPublico(
            "Só trechos dos documentos públicos de config/conhecimento/ podem ser indexados."
        )
    achados = pii_detector.detectar(doc.page_content)
    if achados:
        tipos = ", ".join(sorted({e.tipo for e in achados}))
        raise DocumentoNaoPublico(
            f"Trecho de {doc.metadata['fonte']} contém dado pessoal ({tipos}); não indexado."
        )


# --------------------------------------------------------------------------- #
# Base vetorial
# --------------------------------------------------------------------------- #
class BaseConhecimento:
    """Fachada sobre o *vector store* (ChromaDB ou memória)."""

    def __init__(self, store: Any, pasta: Path | None = None) -> None:
        self.store = store
        self.pasta = pasta

    def indexar(self, docs: Iterable[Document]) -> int:
        lista = list(docs)
        for d in lista:
            validar_publico(d, self.pasta)
        if not lista:
            return 0
        ids = [
            hashlib.sha256(
                f"{d.metadata['fonte']}#{d.metadata.get('trecho')}#{d.page_content}".encode()
            ).hexdigest()[:32]
            for d in lista
        ]
        self.store.add_documents(lista, ids=ids)
        return len(lista)

    def buscar(self, consulta: str, k: int = 3) -> list[Document]:
        """Trechos mais próximos da consulta. PII residual é mascarada antes da busca."""
        texto = consulta
        for e in reversed(pii_detector.detectar(consulta)):
            texto = texto[: e.inicio] + f"[{e.tipo}]" + texto[e.fim :]
        return self.store.similarity_search(texto, k=k)

    def conteudo(self) -> list[str]:
        """Todos os textos indexados (para auditoria e testes)."""
        if hasattr(self.store, "get") and callable(self.store.get):
            try:
                return list(self.store.get(include=["documents"])["documents"])
            except TypeError:
                pass
        return [item["text"] for item in getattr(self.store, "store", {}).values()]

    def __len__(self) -> int:
        return len(self.conteudo())


def _id_embeddings(embeddings: Embeddings) -> str:
    nome = getattr(embeddings, "model", None) or type(embeddings).__name__
    return re.sub(r"[^a-zA-Z0-9_-]", "_", str(nome)).strip("_").lower()


def criar_base(
    embeddings: Embeddings | None = None,
    *,
    store: str | None = None,
    pasta_dados: Path | None = None,
    pasta_documentos: Path | None = None,
) -> BaseConhecimento:
    """Base pública pronta para consulta (indexa ou reindexa quando preciso)."""
    from ssi_poc4.agent.llm import criar_embeddings

    desativar_telemetria()
    embeddings = embeddings or criar_embeddings()
    tipo = (store or os.environ.get("SSI_RAG_STORE", "chroma")).lower()
    docs = carregar_documentos_publicos(pasta_documentos)

    if tipo == "memoria":
        from langchain_core.vectorstores import InMemoryVectorStore

        base = BaseConhecimento(InMemoryVectorStore(embeddings), pasta_documentos)
        base.indexar(docs)
        return base
    if tipo != "chroma":
        raise ValueError(f"SSI_RAG_STORE={tipo!r} inválido (use chroma | memoria).")

    import chromadb
    from langchain_chroma import Chroma

    destino = (pasta_dados or paths.data_dir()) / "chroma"
    destino.mkdir(parents=True, exist_ok=True)
    colecao = f"{COLECAO}_{_id_embeddings(embeddings)}"[:63]
    cliente = chromadb.PersistentClient(
        path=str(destino),
        settings=chromadb.config.Settings(anonymized_telemetry=False, allow_reset=False),
    )
    store_chroma = Chroma(collection_name=colecao, embedding_function=embeddings, client=cliente)
    base = BaseConhecimento(store_chroma, pasta_documentos)
    manifesto = destino / f"{colecao}.manifesto.json"
    assinatura = hash_documentos(docs)
    atual = json.loads(manifesto.read_text()) if manifesto.is_file() else {}
    if atual.get("hash") != assinatura or len(base) != len(docs):
        store_chroma.reset_collection()
        base.indexar(docs)
        manifesto.write_text(json.dumps({"hash": assinatura, "trechos": len(docs)}))
    return base
