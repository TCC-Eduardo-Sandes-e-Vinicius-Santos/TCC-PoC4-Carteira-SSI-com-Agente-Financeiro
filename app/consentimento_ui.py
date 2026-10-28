"""Épico 3 na interface: subabas "Consentimentos" e "Meus dados" da Carteira e a aba
"Auditoria" (trilha pública e simulação de incidentes).
"""

from __future__ import annotations

import json

import streamlit as st

from carteira_ui import _executar, _quando, infra_ou_erro
from ssi_poc4.consent import auditoria, aviso, recibos
from ssi_poc4.credentials import schema
from ssi_poc4.privacy import export, retention


def _rotulo(nome: str) -> str:
    return schema.ROTULOS.get(nome, nome)


def _curto(texto: str | None, n: int = 10) -> str:
    return f"…{texto[-n:]}" if texto else "—"


# --------------------------------------------------------------------------- #
# Carteira → Consentimentos (US09, US10, US23)
# --------------------------------------------------------------------------- #
def aba_consentimentos(sessao) -> None:
    infra = infra_ou_erro()
    if infra is None:
        return
    c = sessao.carteira
    agora = infra.cliente.timestamp()

    aceito = c.aviso_aceito or {}
    if aviso.aceite_vigente(c):
        st.caption(
            f"Aviso de privacidade aceito: versão {aceito['versao']} em {aceito['aceito_em']}."
        )
    else:
        st.warning(
            f"Aviso de privacidade versão {aviso.versao_atual()} ainda não aceito: o aceite é "
            "pedido antes do próximo consentimento."
        )
    with st.expander("Reabrir o aviso de privacidade"):
        st.markdown(aviso.texto())

    if not c.consentimentos:
        st.info("Nenhum consentimento. Eles surgem quando você aprova um pedido da fintech.")
        return
    for item in reversed(c.consentimentos):
        recibo = item["recibo"]
        estado = infra.consentimentos.estado(item["hash"])
        if item["status"] == recibos.REVOGADO or estado.revogado:
            situacao = "revogado"
        elif agora > int(recibo["valido_ate"]):
            situacao = "expirado"
        elif estado.registrado:
            situacao = "vigente (registrado na cadeia)"
        else:
            situacao = "vigente (ainda não usado pela fintech)"
        col1, col2 = st.columns([5, 1])
        col1.markdown(
            f"**{recibo['finalidade']}** · verificador `{_curto(recibo['verificador'])}` · "
            f"{', '.join(_rotulo(a) for a in recibo['atributos'])}  \n"
            f"até {_quando(recibo['valido_ate'])} · aviso v{recibo['notice_version']} · "
            f"**{situacao}** · recibo `{_curto(item['hash'], 8)}`"
        )
        if situacao.startswith("vigente") and col2.button(
            "Revogar consentimento", key=f"rv-{item['hash']}"
        ):

            def revogar(h=item["hash"]) -> None:
                recibos.revogar(c, h, infra.consentimentos)
                sessao.salvar()

            _executar(revogar, "Consentimento revogado e registrado na cadeia.")


# --------------------------------------------------------------------------- #
# Carteira → Meus dados (US03, US24, US25)
# --------------------------------------------------------------------------- #
def aba_meus_dados(sessao) -> None:
    infra = infra_ou_erro()
    if infra is None:
        return
    c = sessao.carteira
    dados = export.meus_dados(c)

    st.markdown("#### Atributos")
    st.table(
        [
            {
                "atributo": _rotulo(a["nome"]),
                "valor": "••••••" if a["oculto"] else str(a["valor"]),
                "origem": "credencial" if a["origem"] != "autodeclarado" else "autodeclarado",
            }
            for a in dados["atributos"]
        ]
        or [{"atributo": "—", "valor": "—", "origem": "—"}]
    )
    st.markdown(f"#### Credenciais ({len(dados['credenciais'])})")
    for item in dados["credenciais"]:
        cred = item["credencial"]
        st.caption(
            f"`{cred['id']}` · emissor `{_curto(cred['issuer'])}` · até {cred['validUntil'][:10]}"
        )

    st.markdown(f"#### Recibos de consentimento ({len(dados['consentimentos'])})")
    st.caption("Detalhes e revogação na subaba Consentimentos.")

    st.markdown("#### Histórico de acessos")
    linhas = auditoria.conferir(c, infra.auditoria)
    if linhas:
        st.table(
            [
                {
                    "data": x["data"],
                    "verificador": _curto(x["verificador"]),
                    "finalidade": x["finalidade"],
                    "atributos": ", ".join(_rotulo(a) for a in x["atributos"]),
                    "AuditLog": "confirmado" if x["na_cadeia"] else "não confirmado",
                    "íntegro": "sim" if x["integro"] else "NÃO",
                }
                for x in reversed(linhas)
            ]
        )
        if all(x["integro"] for x in linhas):
            st.success(
                "Histórico local íntegro: os hashes conferem com os registrados no AuditLog."
            )
        else:
            st.error("Há eventos do histórico local alterados (hash diferente do AuditLog).")
    else:
        st.caption("Nenhum acesso registrado.")

    st.markdown("#### Como seus dados são tratados")
    st.table(
        [
            {
                "operação": op["nome"],
                "finalidade": op["finalidade"],
                "base legal": op["hipotese_legal"],
                "retenção": op["retencao"],
            }
            for op in dados["tratamentos"]
        ]
    )

    col1, col2 = st.columns(2)
    col1.download_button(
        "Exportar tudo (JSON, W3C VC 2.0)",
        export.exportar_json(c),
        file_name="meus-dados.json",
        mime="application/json",
    )
    col1.caption("Gratuito. Sem chave privada nem segredo TOTP (use a exportação cifrada).")
    if col2.button("Executar expurgo agora"):

        def expurgar() -> None:
            eventos = retention.expurgar_carteira(c, infra.cliente.timestamp())
            sessao.salvar()
            st.session_state["carteira_aviso_expurgo"] = (
                f"Expurgo: {sum(e['quantidade'] for e in eventos)} item(ns) "
                "fora do prazo apagado(s)."
            )

        _executar(expurgar, None)
    aviso_expurgo = st.session_state.pop("carteira_aviso_expurgo", None)
    if aviso_expurgo:
        st.success(aviso_expurgo)
    col2.caption("Também roda ao abrir a carteira. Prazos em config/retencao.yaml.")


# --------------------------------------------------------------------------- #
# Aba Auditoria (US11, US26)
# --------------------------------------------------------------------------- #
def auditoria_ui() -> None:
    infra = infra_ou_erro()
    if infra is None:
        return
    st.subheader("Trilha pública de acessos (AuditLog)")
    st.caption(
        "O auditor vê só hashes, remetente (verificador) e data: nenhum valor de atributo nem o "
        "DID do titular. O titular comprova o próprio histórico em Carteira → Meus dados."
    )
    eventos = infra.auditoria.eventos()
    if eventos:
        st.table(
            [
                {
                    "hash do evento": _curto(e["hash"], 16),
                    "registrado por": _curto(e["remetente"]),
                    "quando": _quando(e["registrado_em"]),
                }
                for e in reversed(eventos)
            ]
        )
    else:
        st.caption("Nenhum acesso registrado ainda.")

    st.subheader("Simulação de incidentes")
    st.caption(
        "Cada simulação roda em uma cadeia isolada, com dados sintéticos, e não afeta esta "
        "demonstração (docs/conformidade/gestao-de-incidentes.md)."
    )
    rotulos = {
        "C1": "C1 · chave do titular comprometida",
        "C3": "C3 · verificador retém ou vaza dados",
        "C4": "C4 · emissor comprometido",
    }
    cenario = st.selectbox("Cenário", list(rotulos), format_func=rotulos.get)
    if st.button("Simular incidente"):
        from ssi_poc4.incident import drill

        with st.spinner("Simulando contenção..."):
            try:
                registro, rascunho = drill.simular(cenario)
                drill.salvar(registro, rascunho)
                st.session_state["incidente"] = (registro.para_dict(), rascunho)
            except (drill.FalhaContencao, RuntimeError, ValueError) as exc:
                st.error(f"A simulação falhou: {exc}")
    if "incidente" in st.session_state:
        registro, rascunho = st.session_state["incidente"]
        st.success(
            f"{registro['cenario']} contido: {len(registro['medidas'])} medida(s), "
            f"{len(registro['verificacoes'])} verificação(ões)."
        )
        st.markdown("**Rascunho de comunicação ao titular**")
        st.markdown(rascunho)
        with st.expander("Registro do incidente (sem dado pessoal)"):
            st.json(registro)
        st.download_button(
            "Baixar registro (JSON)",
            json.dumps(registro, ensure_ascii=False, indent=2),
            file_name=f"incidente-{registro['cenario']}.json",
        )
