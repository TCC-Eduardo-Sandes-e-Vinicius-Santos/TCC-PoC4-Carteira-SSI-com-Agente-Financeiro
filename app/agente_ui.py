"""Épico 4 na interface: aba "Agente" (atendimento pelo agente de IA local).

O chat roda na carteira aberta. O texto do titular é tokenizado antes de ir ao LLM;
a resposta chega tokenizada e só é **detokenizada aqui, na exibição** (US13). O
expansor de cada resposta mostra exatamente o que o modelo recebeu, as consultas à
ferramenta ``solicitar_atributo`` (com o resultado da checagem no ConsentRegistry,
US14) e as fontes públicas usadas (US16). Conversa e *vault* existem só nesta sessão:
fechar a carteira ou encerrar o atendimento descarta os dois (``config/retencao.yaml``).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from carteira_ui import CHAVE_SESSAO, infra_ou_erro
from ssi_poc4 import paths
from ssi_poc4.agent import llm
from ssi_poc4.credentials import schema

AGENTE = "agente"
CHAT = "agente_chat"


@st.cache_resource(show_spinner="Indexando a base de conhecimento pública...")
def base_publica(backend: str, store: str, pasta: str):
    from ssi_poc4.agent.rag import criar_base

    return criar_base(llm.criar_embeddings(backend), store=store, pasta_dados=Path(pasta))


def encerrar_sessao_do_agente() -> None:
    agente = st.session_state.pop(AGENTE, None)
    if agente is not None:
        agente.vault.encerrar()
    st.session_state.pop(CHAT, None)


def _agente_da_sessao(sessao):
    """Agente já criado para esta carteira (ou ``None``). Carteira trocada encerra o antigo."""
    atual = st.session_state.get(AGENTE)
    if atual is not None and atual.ferramenta.carteira is not sessao.carteira:
        encerrar_sessao_do_agente()
        return None
    return atual


def _criar_agente(sessao, fintech, infra):
    """Criado só na primeira mensagem: indexar a base e preparar o LLM tem custo."""
    from ssi_poc4.agent.agente import criar_agente

    backend = llm.backend_configurado()
    base = base_publica(backend, os.environ.get("SSI_RAG_STORE", "chroma"), str(paths.data_dir()))
    agente = criar_agente(sessao.carteira, fintech.did, infra, backend=backend, base=base)
    st.session_state[AGENTE] = agente
    st.session_state[CHAT] = []
    return agente


def _detalhes(item: dict) -> None:
    with st.expander("O que o LLM recebeu (tokenizado) e consultas à ferramenta"):
        if item["pii_substituida"]:
            st.caption(
                "PII trocada por tokens na sua mensagem: "
                + ", ".join(f"{n} {t}" for t, n in item["pii_substituida"].items())
            )
        for chamada in item["chamadas"]:
            rotulo = schema.ROTULOS.get(chamada["atributo"], chamada["atributo"])
            if chamada["status"] == "liberado":
                st.success(
                    f"solicitar_atributo({chamada['atributo']}): **liberado** "
                    f"({chamada['forma']}) - consentimento vigente no ConsentRegistry"
                )
            else:
                st.warning(f"solicitar_atributo({rotulo}): **negado** - {chamada['motivo']}")
        if item["decisao_filtrada"]:
            st.info("A resposta do modelo anunciava uma decisão de crédito e foi bloqueada.")
        if item["fontes"]:
            st.caption("Fontes públicas: " + ", ".join(item["fontes"]))
        st.code(json.dumps(item["prompt"], ensure_ascii=False, indent=2), language="json")


def agente_ui() -> None:
    st.subheader("Agente de atendimento (IA local)")
    st.caption(
        f"Modelo: {llm.descricao()}. Antes de chegar ao modelo, CPF, CNPJ, telefone, e-mail, "
        "chave Pix e o seu nome (quando você se apresenta) são trocados por tokens; os "
        "valores ficam cifrados só nesta sessão da carteira. O agente só consulta um "
        "atributo seu com consentimento vigente para a fintech e recebe a forma mínima "
        "(faixa, sim/não ou token). Ele não toma decisão de crédito."
    )
    sessao = st.session_state.get(CHAVE_SESSAO)
    if sessao is None:
        encerrar_sessao_do_agente()
        st.info("Abra a carteira (aba Carteira) para conversar com o agente.")
        return
    infra = infra_ou_erro()
    if infra is None:
        return
    import credenciais_ui

    atores = credenciais_ui._atores()
    if atores is None:
        return
    _, fintech = atores
    agente = _agente_da_sessao(sessao)

    for item in st.session_state.get(CHAT, []) if agente else []:
        with st.chat_message("user"):
            st.markdown(agente.vault.detokenizar(item["pergunta"]))
        with st.chat_message("assistant"):
            st.markdown(agente.vault.detokenizar(item["resposta"]))
            _detalhes(item)

    col1, col2 = st.columns([4, 1])
    col1.caption(
        "Experimente: “Meu CPF é 123.456.789-09, posso pedir crédito?” ou “Qual é o meu "
        "score?”. Sem consentimento, o agente nega e pede autorização."
    )
    if agente is not None and col2.button("Encerrar atendimento"):
        encerrar_sessao_do_agente()
        st.rerun()

    pergunta = st.chat_input("Escreva sua pergunta ao agente")
    if pergunta:
        with st.spinner("O agente está respondendo..."):
            try:
                agente = agente or _criar_agente(sessao, fintech, infra)
            except Exception as exc:  # Ollama fora do ar, modelo não baixado, endpoint externo
                st.error(f"Agente indisponível: {type(exc).__name__}: {exc}")
                return
            try:
                r = agente.responder(pergunta)
            except Exception as exc:  # LLM indisponível, modelo sem tools etc.
                st.error(f"Falha no agente: {type(exc).__name__}: {exc}")
                return
        sessao.salvar()  # eventos de consulta ao atributo no histórico local (sem valores)
        st.session_state[CHAT].append(
            {
                "pergunta": r.pergunta,
                "resposta": r.texto,
                "prompt": r.prompt,
                "chamadas": [
                    {
                        "atributo": c.atributo,
                        "status": c.status,
                        "forma": c.forma,
                        "motivo": c.motivo,
                    }
                    for c in r.chamadas
                ],
                "fontes": r.fontes,
                "pii_substituida": r.pii_substituida,
                "decisao_filtrada": r.decisao_filtrada,
            }
        )
        st.rerun()
