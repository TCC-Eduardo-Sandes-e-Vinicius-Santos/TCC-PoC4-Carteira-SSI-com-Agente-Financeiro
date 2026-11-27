from __future__ import annotations

import json
import os

import streamlit as st

import agente_ui
import carteira_ui  # mesmo diretório (app/), que o Streamlit põe no sys.path
import consentimento_ui
import credenciais_ui
import ssi_poc4
from ssi_poc4 import paths

st.set_page_config(page_title="Carteira SSI", page_icon="O", layout="wide")


@st.cache_data(ttl=10)
def estado_cadeia() -> str:
    backend = os.environ.get("SSI_CHAIN_BACKEND", "rpc")
    if backend != "rpc":
        return f"{backend} (em memória)"
    from web3 import Web3

    url = os.environ.get("CHAIN_RPC_URL", "http://localhost:8545")
    w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 3}))
    try:
        return f"{url} | chainId {w3.eth.chain_id} | bloco {w3.eth.block_number}"
    except Exception as exc:
        return f"indisponível em {url} ({type(exc).__name__})"


def contratos_compilados() -> list[str]:
    manifesto = paths.artifacts_dir() / "manifest.json"
    if not manifesto.is_file():
        return []
    return json.loads(manifesto.read_text(encoding="utf-8")).get("contracts", [])


st.title("Carteira SSI com Agente Financeiro")
st.caption(f"ssi_poc4 {ssi_poc4.__version__} | dados sintéticos | papéis simulados")

with st.sidebar:
    st.subheader("Ambiente")
    st.write("**Cadeia:**", estado_cadeia())
    llm = os.environ.get("SSI_LLM_BACKEND", "mock")
    modelo = os.environ.get("OLLAMA_MODEL", "llama3.1:8b")
    st.write("**LLM:**", f"{llm} ({modelo})" if llm == "ollama" else llm)
    st.write("**Contratos:**", ", ".join(contratos_compilados()) or "nenhum compilado ainda")

    aviso = paths.conformidade_doc("aviso-de-privacidade.md")
    if aviso.is_file():
        with st.expander("Aviso de privacidade"):
            st.markdown(aviso.read_text(encoding="utf-8"))

carteira, banco, fintech, agente, auditoria = st.tabs(
    ["Carteira", "Banco", "Fintech", "Agente", "Auditoria"]
)
with carteira:
    carteira_ui.renderizar()
with banco:
    credenciais_ui.banco_ui()
with fintech:
    credenciais_ui.fintech_ui()
    st.divider()
    carteira_ui.resolver_did_ui()
with agente:
    agente_ui.agente_ui()
with auditoria:
    consentimento_ui.auditoria_ui()
