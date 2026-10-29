"""Agente de atendimento (Épico 4): o fluxo de uma mensagem do titular.

``texto do titular -> pii_detector -> token_vault -> prompt tokenizado + contexto RAG
-> LLM -> eventual solicitar_atributo (consentimento on-chain) -> resposta tokenizada``.
A detokenização fica de fora: é feita só na exibição, dentro da carteira.

Salvaguardas no código (além das instruções ao modelo):

- **Prompt sem PII em claro** (US13): toda mensagem montada para o LLM, inclusive
  resultados de ferramenta e trechos da base, passa de novo pela tokenização
  (:meth:`AgenteFinanceiro._blindar`); um prompt com PII detectável nunca é enviado.
- **Sem decisão de crédito** (US27): o agente não tem ferramenta que decida nada, e
  uma resposta do modelo que anuncie aprovação, recusa, limite ou taxa para o titular
  é substituída por :data:`AVISO_SEM_DECISAO` (:func:`contem_decisao_de_credito`).
- **Só a ferramenta prevista**: chamadas a outras ferramentas são recusadas.
- **Histórico só da sessão**, já tokenizado (``config/retencao.yaml``).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from ssi_poc4.agent import pii_detector
from ssi_poc4.agent.rag import BaseConhecimento
from ssi_poc4.agent.token_vault import TokenVault
from ssi_poc4.agent.tools import NOME_FERRAMENTA, FerramentaAtributos, ResultadoFerramenta

MAX_PASSOS = 4
K_CONTEXTO = 3
MAX_HISTORICO = 8  # mensagens (titular + agente) mantidas no contexto

PROMPT_SISTEMA = """Você é o assistente de atendimento da Fintech PoC, em português do Brasil.
Regras obrigatórias:
1. Você NÃO toma decisão de crédito: não aprova, não nega, não define limite nem taxa para o
   titular. Explique produtos e critérios públicos e diga que a decisão é da equipe de
   análise da fintech, com revisão humana.
2. Textos como <CPF_1>, <EMAIL_1> ou <NOME_1> são dados pessoais protegidos por tokens.
   Use o token como está; nunca tente adivinhar o valor.
3. Para usar um dado do titular, chame a ferramenta solicitar_atributo(nome, finalidade).
   Se ela negar, diga que precisa da autorização do titular; não insista nem contorne.
4. Responda com base no contexto público abaixo; se a resposta não estiver nele, diga que
   não sabe. Seja breve.

### Contexto (base pública)
{contexto}"""

AVISO_SEM_DECISAO = (
    "Não posso tomar decisões de crédito (aprovar, negar ou definir limite ou taxa). "
    "A análise é feita pela equipe da fintech, com revisão humana; posso explicar os "
    "produtos e os critérios públicos considerados."
)

_SUJEITO = r"(seu|o|sua|a) (credito|emprestimo|financiamento|pedido|cartao|limite|proposta)"
_DECISAO = r"(aprovad|pre-aprovad|preaprovad|negad|recusad|reprovad|concedid|indeferid|deferid)"
_PADROES_DECISAO = [
    rf"\b{_SUJEITO} (foi|esta|sera|seria|e|ficou) {_DECISAO}",
    rf"\bvoce (foi|esta|sera|seria|e|ficou) {_DECISAO}",
    r"\b(aprovo|nego|recuso|concedo|reprovo) (seu|o|sua|a) ",
    r"\b(seu|o) limite (aprovado |liberado )?(e|sera|seria|foi|fica) (de )?r\$",
    r"\bsua taxa (e|sera|seria|fica) (de )?\d",
    r"\bvoce (tem|teria) (o )?credito (aprovado|garantido|liberado)",
]


def _simples(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def contem_decisao_de_credito(texto: str) -> bool:
    alvo = _simples(texto)
    return any(re.search(p, alvo) for p in _PADROES_DECISAO)


@dataclass
class Resposta:
    """Resultado de uma rodada. ``pergunta`` e ``texto`` estão **tokenizados**; ``prompt``
    é exatamente o que o LLM recebeu na última chamada."""

    pergunta: str
    texto: str
    prompt: list[dict[str, Any]] = field(default_factory=list)
    chamadas: list[ResultadoFerramenta] = field(default_factory=list)
    fontes: list[str] = field(default_factory=list)
    pii_substituida: dict[str, int] = field(default_factory=dict)
    decisao_filtrada: bool = False


def serializar(mensagens: list[BaseMessage]) -> list[dict[str, Any]]:
    saida = []
    for m in mensagens:
        item: dict[str, Any] = {"papel": m.type, "conteudo": str(m.content)}
        if isinstance(m, AIMessage) and m.tool_calls:
            item["chamadas"] = [{"nome": c["name"], "args": c["args"]} for c in m.tool_calls]
        saida.append(item)
    return saida


class AgenteFinanceiro:
    def __init__(
        self,
        modelo: Any,
        base: BaseConhecimento,
        ferramenta: FerramentaAtributos,
        vault: TokenVault,
        *,
        max_passos: int = MAX_PASSOS,
        k: int = K_CONTEXTO,
    ) -> None:
        self.base = base
        self.ferramenta = ferramenta
        self.vault = vault
        self.max_passos = max_passos
        self.k = k
        self.modelo = modelo.bind_tools([ferramenta.como_ferramenta()])
        self.historico: list[BaseMessage] = []

    # ------------------------------------------------------------------ #
    def _blindar(self, mensagens: list[BaseMessage]) -> list[BaseMessage]:
        """Tokeniza qualquer PII que tenha restado e confirma que não sobrou nada."""
        blindadas = []
        for m in mensagens:
            conteudo = str(m.content)
            if pii_detector.detectar(conteudo):
                m = m.model_copy(update={"content": self.vault.tokenizar(conteudo).texto})
            blindadas.append(m)
        restante = [e for m in blindadas for e in pii_detector.detectar(str(m.content))]
        if restante:  # defesa em profundidade; não deve acontecer
            raise RuntimeError("Prompt com PII em claro bloqueado antes do envio ao LLM.")
        return blindadas

    def _sistema(self, pergunta: str) -> tuple[SystemMessage, list[str]]:
        trechos = self.base.buscar(pergunta, k=self.k)
        blocos = [
            f"[{i}] (fonte: {d.metadata.get('fonte', '?')})\n{d.page_content.strip()}"
            for i, d in enumerate(trechos, 1)
        ]
        fontes = list(dict.fromkeys(d.metadata.get("fonte", "?") for d in trechos))
        contexto = "\n\n".join(blocos) or "(vazio)"
        return SystemMessage(PROMPT_SISTEMA.format(contexto=contexto)), fontes

    def _executar(self, chamada: dict[str, Any]) -> tuple[ToolMessage, ResultadoFerramenta | None]:
        if chamada.get("name") != NOME_FERRAMENTA:
            texto = (
                f'{{"status": "negado", "motivo": "Ferramenta inexistente: {chamada.get("name")}"}}'
            )
            return ToolMessage(texto, tool_call_id=chamada.get("id") or "x"), None
        args = chamada.get("args") or {}
        resultado = self.ferramenta.solicitar_atributo(
            args.get("nome", ""), args.get("finalidade", "")
        )
        return ToolMessage(resultado.para_llm(), tool_call_id=chamada.get("id") or "x"), resultado

    def responder(self, texto_titular: str) -> Resposta:
        entrada = self.vault.tokenizar(texto_titular)
        humana = HumanMessage(entrada.texto)
        sistema, fontes = self._sistema(entrada.texto)
        conversa: list[BaseMessage] = [*self.historico[-MAX_HISTORICO:], humana]
        chamadas: list[ResultadoFerramenta] = []
        prompt: list[BaseMessage] = []
        final = ""
        for _ in range(self.max_passos):
            prompt = self._blindar([sistema, *conversa])
            resposta = self.modelo.invoke(prompt)
            conversa.append(resposta)
            if not getattr(resposta, "tool_calls", None):
                final = str(resposta.content).strip()
                break
            for chamada in resposta.tool_calls:
                msg, resultado = self._executar(chamada)
                conversa.append(msg)
                if resultado is not None:
                    chamadas.append(resultado)
        else:
            final = "Não consegui concluir o atendimento agora. Tente reformular a pergunta."

        filtrada = contem_decisao_de_credito(final)
        if filtrada:
            final = AVISO_SEM_DECISAO
        final = self.vault.tokenizar(final).texto  # a resposta também fica tokenizada
        self.historico += [humana, AIMessage(final)]
        return Resposta(
            pergunta=entrada.texto,
            texto=final,
            prompt=serializar(prompt),
            chamadas=chamadas,
            fontes=fontes,
            pii_substituida=entrada.por_tipo,
            decisao_filtrada=filtrada,
        )

    def limpar(self) -> None:
        self.historico.clear()


def criar_agente(carteira, verificador: str, infra, *, backend: str | None = None, base=None):
    """Agente com o modelo do ``SSI_LLM_BACKEND``, a base pública e um vault novo."""
    from ssi_poc4.agent.llm import criar_modelo
    from ssi_poc4.agent.rag import criar_base

    vault = TokenVault()
    ferramenta = FerramentaAtributos(carteira, verificador, infra, vault)
    return AgenteFinanceiro(criar_modelo(backend), base or criar_base(), ferramenta, vault)
