"""Modelo de chat **simulado** (``SSI_LLM_BACKEND=mock``), determinístico e com *tool calling*.

Serve ao CI e à demonstração sem Ollama, exercitando o mesmo caminho do LLM real:
recebe só mensagens tokenizadas, decide chamar ``solicitar_atributo`` por regras
simples sobre a pergunta e redige a resposta com o resultado da ferramenta e o
trecho público recuperado (RAG). Não toma decisão de crédito.

Regras de intenção (sobre o texto já tokenizado, sem acentos):

- pergunta sobre crédito/empréstimo/cartão/limite: pede ``maior_de_18`` e ``renda_faixa``;
- "minha renda", "meu score", "restrição", "maior de idade", "meu nome", "meu CPF",
  "data de nascimento": pede o atributo correspondente;
- demais perguntas: responde só com a base pública.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Sequence
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

from ssi_poc4.agent.token_vault import RE_TOKEN
from ssi_poc4.credentials import schema

FINALIDADE = "análise de crédito"
INTENCOES: list[tuple[str, tuple[str, ...]]] = [
    (r"\b(credito|emprestimo|cartao|limite|financiamento)\b", ("maior_de_18", "renda_faixa")),
    (r"\b(minha|qual (e )?a) (faixa de )?renda\b", ("renda_faixa",)),
    (r"\bscore\b", ("score_faixa",)),
    (r"\brestric", ("restricao_cadastral",)),
    (r"\b(maior de idade|maioridade|maior de 18)\b", ("maior_de_18",)),
    (r"\b(data de nascimento|quando nasci|minha idade)\b", ("data_nascimento",)),
    (r"\b(meu nome|nome completo)\b", ("nome_completo",)),
    (r"\b(qual|consulte|confira|verifique)\b.*\bmeu cpf\b", ("cpf",)),
]
VALORES_LEGIVEIS = {
    "ate_3k": "até R$ 3 mil",
    "3k_5k": "de R$ 3 mil a R$ 5 mil",
    "5k_10k": "de R$ 5 mil a R$ 10 mil",
    "10k_mais": "acima de R$ 10 mil",
    "baixo": "baixo",
    "medio": "médio",
    "alto": "alto",
}
RE_BLOCO = re.compile(r"^\[\d+\] \(fonte: ([^)]+)\)$", re.M)


def _simples(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def intencoes(texto: str) -> list[str]:
    alvo = _simples(RE_TOKEN.sub(" ", texto))
    atributos: list[str] = []
    for padrao, nomes in INTENCOES:
        if re.search(padrao, alvo):
            atributos += [n for n in nomes if n not in atributos]
    return atributos


def _legivel(nome: str, valor: Any) -> str:
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    return VALORES_LEGIVEIS.get(str(valor), str(valor))


def _secoes(sistema: str) -> list[tuple[str, str, str]]:
    """(fonte, título da seção, parágrafo) de cada bloco do contexto público."""
    partes = RE_BLOCO.split(sistema.split("### Contexto", 1)[-1])
    secoes = []
    for fonte, corpo in zip(partes[1::2], partes[2::2], strict=False):
        titulo = ""
        for bloco in re.split(r"\n\s*\n", corpo.strip()):
            linhas = [linha.strip() for linha in bloco.splitlines() if linha.strip()]
            while linhas and linhas[0].startswith("#"):
                titulo = linhas.pop(0).lstrip("# ").strip()
            if linhas:
                secoes.append((fonte, titulo, " ".join(linhas)))
    return secoes


def melhor_trecho(sistema: str, pergunta: str) -> tuple[str, str, str] | None:
    """Seção do contexto com mais palavras em comum com a pergunta."""
    termos = _termos(pergunta)
    if not termos:
        return None

    def pontos(secao: tuple[str, str, str]) -> int:
        return len(termos & _termos(secao[1] + " " + secao[2])) + len(termos & _termos(secao[1]))

    secoes = _secoes(sistema)
    melhor = max(secoes, key=pontos, default=None)
    return melhor if melhor and pontos(melhor) > 0 else None


def _termos(texto: str) -> set[str]:
    return {p[:6] for p in re.findall(r"[a-z0-9]{4,}", _simples(texto))}


def _resumo(paragrafo: str, pergunta: str = "", frases: int = 2, titulo: str = "") -> str:
    """As ``frases`` do parágrafo mais ligadas à pergunta, na ordem original. Palavras
    que já estão no título da seção não desempatam (todas as frases tratam delas)."""
    partes = [f for f in re.split(r"(?<=[.!?])\s+", " ".join(paragrafo.split())) if f]
    alvo = _termos(pergunta) - _termos(titulo)
    ordem = sorted(range(len(partes)), key=lambda i: (-len(alvo & _termos(partes[i])), i))
    return " ".join(partes[i] for i in sorted(ordem[:frases])).strip()


class ModeloSimulado(BaseChatModel):
    """Chat model determinístico; ``bind_tools`` habilita as chamadas de ferramenta."""

    @property
    def _llm_type(self) -> str:
        return "ssi-poc4-simulado"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any):
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools], **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        tools: list[dict] | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        mensagem = self._responder(messages, {t["function"]["name"] for t in tools or []})
        return ChatResult(generations=[ChatGeneration(message=mensagem)])

    # ------------------------------------------------------------------ #
    def _responder(self, messages: list[BaseMessage], ferramentas: set[str]) -> AIMessage:
        ultima = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        pergunta = str(messages[ultima].content)
        resultados = [m for m in messages[ultima + 1 :] if isinstance(m, ToolMessage)]
        pedidos = intencoes(pergunta)
        if pedidos and not resultados and "solicitar_atributo" in ferramentas:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "solicitar_atributo",
                        "args": {"nome": nome, "finalidade": FINALIDADE},
                        "id": f"chamada_{i + 1}",
                        "type": "tool_call",
                    }
                    for i, nome in enumerate(pedidos)
                ],
            )
        return AIMessage(content=self._redigir(messages, pergunta, resultados))

    def _redigir(self, messages: list[BaseMessage], pergunta: str, resultados) -> str:
        partes: list[str] = []
        tokens = RE_TOKEN.findall(pergunta)
        if tokens:
            lista = ", ".join(f"<{t}_{n}>" for t, n in dict.fromkeys(tokens))
            partes.append(
                f"Recebi {lista}, mas não preciso desse dado para responder; evite enviar "
                "dados pessoais no chat."
            )
        negados = []
        for msg in resultados:
            try:
                r = json.loads(str(msg.content))
            except ValueError:
                continue
            if not r.get("atributo"):
                continue
            rotulo = schema.ROTULOS.get(r.get("atributo"), r.get("atributo"))
            if r.get("status") == "liberado":
                valor = _legivel(r["atributo"], r.get("valor"))
                partes.append(f"Com a sua autorização, consultei: {rotulo} = {valor}.")
            else:
                negados.append(rotulo)
        if negados:
            partes.append(
                f"Não tenho autorização para consultar {', '.join(negados)}. Para isso, é "
                "preciso que você autorize na carteira quando a fintech pedir."
            )
        sistema = next((str(m.content) for m in messages if isinstance(m, SystemMessage)), "")
        trecho = melhor_trecho(sistema, RE_TOKEN.sub(" ", pergunta))
        if trecho:
            fonte, titulo, paragrafo = trecho
            secao = f", “{titulo}”" if titulo else ""
            partes.append(
                f"Pela base pública ({fonte}{secao}): "
                f"{_resumo(paragrafo, RE_TOKEN.sub(' ', pergunta), titulo=titulo)}"
            )
        if re.search(r"\b(credito|emprestimo|cartao|limite|aprovad)", _simples(pergunta)):
            partes.append(
                "Não tomo decisões de crédito: a análise é feita pela equipe da fintech, com "
                "revisão humana."
            )
        if not partes:
            partes.append("Não encontrei essa informação na base pública da fintech.")
        return " ".join(partes)
