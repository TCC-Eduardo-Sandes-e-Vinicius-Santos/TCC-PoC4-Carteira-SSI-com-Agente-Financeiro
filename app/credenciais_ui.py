"""Épico 2 na interface: abas Banco (emissor) e Fintech (verificador) e a subaba
"Credenciais" da Carteira (titular).

Banco e fintech são **atores simulados** no mesmo aplicativo: as chaves deles ficam
em ``$SSI_DATA_DIR/atores/`` (nunca a do titular). A troca de mensagens entre os
três (pedido, apresentação, solicitação de correção) passa pela sessão do Streamlit,
fazendo o papel do canal de comunicação.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import streamlit as st

from carteira_ui import CHAVE_SESSAO, _executar, _quando, infra_ou_erro
from ssi_poc4 import paths
from ssi_poc4.consent import aviso, recibos
from ssi_poc4.credentials import holder, schema, sd
from ssi_poc4.credentials.issuer import Emissor
from ssi_poc4.credentials.verifier import Verificador
from ssi_poc4.identity.keys import ParDeChaves, gerar_par_de_chaves, par_de_chave_privada

PEDIDO = "pedido_fintech"
APRESENTACAO = "apresentacao"
RESULTADO = "resultado_verificacao"
SOLICITACOES = "solicitacoes_banco"
ENTREGA = "entrega_pendente"

# Situação do pedido da fintech no "canal" (sessão): só o pendente aparece na Carteira.
PENDENTE, RESPONDIDO, RECUSADO = "pendente", "respondido", "recusado"

EXEMPLO = {
    "nome_completo": "Maria Sintética da Silva",
    "cpf": "529.982.247-25",
    "data_nascimento": "1990-05-17",
    "renda_mensal": 4200,
    "restricao_cadastral": False,
    "score_faixa": "medio",
}


def _rotulo(nome: str) -> str:
    return schema.ROTULOS.get(nome, nome)


# --------------------------------------------------------------------------- #
# Atores simulados
# --------------------------------------------------------------------------- #
def _chave(arquivo: Path) -> tuple[ParDeChaves, bool]:
    if arquivo.is_file():
        return par_de_chave_privada(json.loads(arquivo.read_text())["chave"]), False
    par = gerar_par_de_chaves()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps({"chave": par.chave_privada_hex}))
    arquivo.chmod(0o600)
    return par, True


@st.cache_resource(show_spinner=False)
def atores(pasta: str) -> tuple[Emissor, Verificador]:
    """Banco (registrado no IssuerRegistry na primeira execução) e fintech."""
    infra = infra_ou_erro()
    base = Path(pasta) / "atores"
    chave_banco, nova = _chave(base / "banco.json")
    banco = Emissor(chave_banco, infra, arquivo=base / "emissoes-banco.json")
    if nova and not infra.emissores.confiavel(banco.did):
        infra.emissores.incluir(banco.did)  # administrador = regulador simulado
    fintech = Verificador(_chave(base / "fintech.json")[0], infra)
    return banco, fintech


def _atores() -> tuple[Emissor, Verificador] | None:
    if infra_ou_erro() is None:
        return None
    return atores(str(paths.data_dir()))


def _dados_sinteticos() -> dict:
    try:
        from faker import Faker

        f = Faker("pt_BR")
        return {
            "nome_completo": f.name(),
            "cpf": f.cpf(),
            "data_nascimento": f.date_of_birth(minimum_age=18, maximum_age=80).isoformat(),
            "renda_mensal": f.random_int(1500, 20000),
            "restricao_cadastral": f.boolean(chance_of_getting_true=15),
            "score_faixa": f.random_element(schema.SCORE_FAIXAS),
        }
    except ImportError:  # Faker é dependência do projeto; o fallback só protege a demo
        return dict(EXEMPLO)


def _entregar(emitida, substitui: str | None = None) -> str:
    """Entrega à carteira aberta, se for do titular; senão, deixa para download."""
    sessao = st.session_state.get(CHAVE_SESSAO)
    if sessao is not None and sessao.carteira.did == emitida.credencial["holder"]:
        holder.armazenar_credencial(sessao, emitida, substitui=substitui)
        return "Credencial emitida e entregue à carteira aberta."
    st.session_state[ENTREGA] = emitida.para_entrega()
    return "Credencial emitida. A carteira do titular não está aberta: baixe o arquivo abaixo."


# --------------------------------------------------------------------------- #
# Aba Banco
# --------------------------------------------------------------------------- #
def banco_ui() -> None:
    contexto = _atores()
    if contexto is None:
        return
    banco, _ = contexto
    infra = banco.infra
    st.subheader("Banco emissor")
    st.markdown(f"**DID do banco:** `{banco.did}`")
    confiavel = infra.emissores.confiavel(banco.did)
    col1, col2 = st.columns([3, 2])
    col1.write(
        "IssuerRegistry: **emissor confiável**"
        if confiavel
        else "IssuerRegistry: **não registrado** (credenciais dele são recusadas)"
    )
    if confiavel and col2.button("Remover do IssuerRegistry (simulação)"):
        _executar(lambda: infra.emissores.remover(banco.did), "Banco removido do registro.")
    if not confiavel and col2.button("Incluir no IssuerRegistry"):
        _executar(lambda: infra.emissores.incluir(banco.did), "Banco incluído no registro.")

    st.markdown("#### Emitir credencial KYC")
    st.caption(
        "O banco calcula `maior_de_18`, converte a renda em faixa, recusa menores de 18 anos, "
        "assina, ancora o hash em CredentialStatus e descarta os sais após a entrega."
    )
    if st.button("Preencher com dados sintéticos"):
        st.session_state["dados_sinteticos"] = _dados_sinteticos()
    d = st.session_state.get("dados_sinteticos", EXEMPLO)
    sessao = st.session_state.get(CHAVE_SESSAO)
    with st.form("emitir"):
        titular = st.text_input("DID do titular", value=sessao.carteira.did if sessao else "")
        col1, col2 = st.columns(2)
        nome = col1.text_input("Nome completo", value=d["nome_completo"])
        cpf = col2.text_input("CPF", value=d["cpf"])
        nascimento = col1.text_input("Data de nascimento (AAAA-MM-DD)", value=d["data_nascimento"])
        renda = col2.number_input("Renda mensal (R$)", min_value=0, value=int(d["renda_mensal"]))
        score = col1.selectbox(
            "Faixa de score", schema.SCORE_FAIXAS, index=schema.SCORE_FAIXAS.index(d["score_faixa"])
        )
        restricao = col2.checkbox("Restrição cadastral", value=d["restricao_cadastral"])
        emitir = st.form_submit_button("Emitir credencial", type="primary")
    if emitir:
        dados = {
            "nome_completo": nome,
            "cpf": cpf,
            "data_nascimento": nascimento,
            "renda_mensal": renda,
            "restricao_cadastral": restricao,
            "score_faixa": score,
        }
        st.session_state.pop(ENTREGA, None)

        def emitir_credencial() -> None:
            st.session_state["carteira_aviso_banco"] = _entregar(
                banco.emitir(titular.strip(), dados)
            )

        _executar(emitir_credencial, None)

    aviso = st.session_state.pop("carteira_aviso_banco", None)
    if aviso:
        st.success(aviso)
    if ENTREGA in st.session_state:
        st.download_button(
            "Baixar credencial (para importar na carteira)",
            json.dumps(st.session_state[ENTREGA], ensure_ascii=False, indent=2),
            file_name="credencial-kyc.json",
            mime="application/json",
        )

    _emissoes(banco)
    _solicitacoes(banco)


def _emissoes(banco: Emissor) -> None:
    st.markdown("#### Credenciais emitidas")
    st.caption("O banco guarda só id, hash, titular, datas e situação: nenhum valor nem sal.")
    if not banco.emissoes:
        st.info("Nenhuma credencial emitida ainda.")
        return
    for registro in reversed(list(banco.emissoes.values())):
        col1, col2 = st.columns([5, 1])
        col1.markdown(
            f"`{registro.id[9:17]}…` · titular `{registro.titular[-8:]}` · "
            f"**{registro.situacao}** · válida até {_quando(registro.valida_ate)}"
        )
        if registro.situacao == "ativa" and col2.button("Revogar", key=f"rev-{registro.hash}"):
            _executar(lambda r=registro: banco.revogar(r.hash), "Credencial revogada.")


def _solicitacoes(banco: Emissor) -> None:
    pendentes = st.session_state.get(SOLICITACOES, [])
    if not pendentes:
        return
    st.markdown("#### Solicitações de retificação")
    for i, pedido in enumerate(list(pendentes)):
        correcoes = ", ".join(f"{_rotulo(k)} → {v}" for k, v in pedido["correcoes"].items())
        col1, col2, col3 = st.columns([4, 1, 1])
        col1.markdown(f"Titular `{pedido['credencial']['holder'][-8:]}`: {correcoes}")
        if col2.button("Atender", key=f"ret-{i}"):

            def atender(p=pedido) -> None:
                pendentes.remove(p)
                nova = banco.retificar(p)
                st.session_state["carteira_aviso_banco"] = (
                    "Nova credencial emitida e a anterior revogada. "
                    + _entregar(nova, substitui=p["credencial"]["id"])
                )

            _executar(atender, None)
        if col3.button("Recusar", key=f"rec-{i}"):
            pendentes.remove(pedido)
            st.rerun()


# --------------------------------------------------------------------------- #
# Aba Fintech
# --------------------------------------------------------------------------- #
def fintech_ui() -> None:
    contexto = _atores()
    if contexto is None:
        return
    _, fintech = contexto
    st.subheader("Fintech verificadora")
    st.markdown(f"**DID da fintech:** `{fintech.did}`")
    with st.form("pedido"):
        atributos = st.multiselect(
            "Atributos solicitados",
            schema.ATRIBUTOS,
            default=["maior_de_18", "renda_faixa"],
            format_func=_rotulo,
        )
        finalidade = st.text_input("Finalidade", value="Análise de crédito")
        dias = st.number_input("Prazo do consentimento (dias)", min_value=1, value=30)
        enviar = st.form_submit_button("Enviar pedido ao titular", type="primary")
    if enviar:

        def criar() -> None:
            pedido = fintech.criar_pedido(atributos, finalidade, int(dias)).para_dict()
            st.session_state[PEDIDO] = {**pedido, "situacao": PENDENTE}
            st.session_state.pop(APRESENTACAO, None)
            st.session_state.pop(RESULTADO, None)

        _executar(criar, "Pedido enviado. O titular responde na aba Carteira → Credenciais.")

    pedido = st.session_state.get(PEDIDO)
    if pedido:
        situacao = {
            PENDENTE: "aguardando o titular",
            RESPONDIDO: "respondido pelo titular",
            RECUSADO: "recusado pelo titular",
        }[pedido.get("situacao", PENDENTE)]
        st.caption(
            f"Pedido: {', '.join(_rotulo(a) for a in pedido['atributos'])} · "
            f"finalidade “{pedido['finalidade']}” · **{situacao}** · "
            f"challenge válido até {_quando(pedido['expira_em'])}"
        )
    apresentacao = st.session_state.get(APRESENTACAO)
    if pedido and pedido.get("situacao") == RECUSADO:
        st.warning("O titular recusou o pedido: nenhum dado foi compartilhado.")
    elif apresentacao:
        col1, col2 = st.columns(2)
        if col1.button("Verificar apresentação", type="primary"):
            st.session_state[RESULTADO] = asdict(fintech.verificar(apresentacao))
        if col2.button("Reenviar a mesma apresentação (teste de replay)"):
            st.session_state[RESULTADO] = asdict(fintech.verificar(apresentacao))
        with st.expander("O que a fintech recebeu"):
            st.json(apresentacao, expanded=False)
    elif pedido:
        st.info("Aguardando a apresentação do titular.")

    resultado = st.session_state.get(RESULTADO)
    if resultado:
        if resultado["valido"]:
            st.success("Apresentação **válida**.")
            st.table(
                [
                    {"atributo": _rotulo(k), "valor": str(v)}
                    for k, v in resultado["atributos"].items()
                ]
            )
        else:
            st.error(f"Apresentação **recusada** ({resultado['codigo']}): {resultado['motivo']}")
        st.caption("Etapas aprovadas: " + (", ".join(resultado["etapas"]) or "nenhuma"))

    _dados_da_fintech(fintech)


def _situacao_consentimento(fintech: Verificador, hash_recibo: str, valido_ate: int) -> str:
    consentimentos = fintech.infra.consentimentos
    if consentimentos.vigente(hash_recibo, fintech.did):
        return "vigente"
    if consentimentos.estado(hash_recibo).revogado:
        return "revogado"
    if fintech.agora() > valido_ate:
        return "expirado"
    return "titular desativado"


def _dados_da_fintech(fintech: Verificador) -> None:
    """O que a fintech guarda e o expurgo ao fim do consentimento (US25)."""
    st.markdown("#### Dados guardados pela fintech")
    st.caption(
        "Atributos que a fintech recebeu em verificações válidas. O expurgo apaga os registros "
        "cujo consentimento acabou (revogado pelo titular, expirado ou DID desativado), após o "
        "prazo `dados_no_verificador_apos_fim_do_consentimento` de config/retencao.yaml "
        "(0 dias = imediato). Enquanto o consentimento estiver vigente, nada é apagado."
    )
    if fintech.dados_recebidos:
        st.table(
            [
                {
                    "atributos": ", ".join(_rotulo(a) for a in d.atributos),
                    "recebido em": _quando(d.recebido_em),
                    "consentimento até": _quando(d.valido_ate),
                    "consentimento": _situacao_consentimento(fintech, d.recibo, d.valido_ate),
                }
                for d in fintech.dados_recebidos
            ]
        )
    else:
        st.caption("Nenhum dado guardado.")
    if st.button("Executar expurgo (retenção)"):
        from ssi_poc4.privacy import retention

        antes = len(fintech.dados_recebidos)
        eventos = retention.expurgar_verificador(fintech)
        apagados = sum(e["quantidade"] for e in eventos)
        if apagados:
            motivos = ", ".join(f"{e['quantidade']} por {e['motivo']}" for e in eventos)
            st.session_state["fintech_expurgo"] = (
                "ok",
                f"Expurgo: {apagados} registro(s) apagado(s) ({motivos}).",
            )
        elif antes:
            st.session_state["fintech_expurgo"] = (
                "info",
                f"Nada a expurgar: os {antes} registro(s) guardados têm consentimento vigente. "
                "Revogue o consentimento na Carteira (ou espere o prazo vencer) e tente de novo.",
            )
        else:
            st.session_state["fintech_expurgo"] = (
                "info",
                "Nada a expurgar: a fintech não guarda dados.",
            )
        st.rerun()
    resultado = st.session_state.pop("fintech_expurgo", None)
    if resultado:
        (st.success if resultado[0] == "ok" else st.info)(resultado[1])
    if fintech.eventos_expurgo:
        with st.expander("Eventos de expurgo (sem dado pessoal)"):
            st.json(fintech.eventos_expurgo)


# --------------------------------------------------------------------------- #
# Carteira → Credenciais
# --------------------------------------------------------------------------- #
def aba_credenciais(sessao) -> None:
    infra = infra_ou_erro()
    if infra is None:
        return
    c = sessao.carteira
    if not c.credenciais:
        st.info("Nenhuma credencial. Peça a emissão na aba Banco ou importe o arquivo recebido.")
    for cred in c.credenciais:
        estado = infra.status.estado(sd.hash_credencial(cred))
        situacao = (
            "revogada" if estado.revogada else ("vigente" if estado.ancorada else "não ancorada")
        )
        st.markdown(
            f"**KYC** `{cred['id'][9:17]}…` · emissor `{cred['issuer'][-8:]}` · "
            f"válida até {cred['validUntil'][:10]} · **{situacao}**"
        )

    if c.credenciais:
        _responder_pedido(sessao)
        _solicitar_correcao(sessao)
    _importar_credencial(sessao)


def _responder_pedido(sessao) -> None:
    pedido = st.session_state.get(PEDIDO)
    if not pedido or pedido.get("situacao", PENDENTE) != PENDENTE:
        return  # nenhum pedido, ou já respondido/recusado: some da Carteira
    c = sessao.carteira
    cred_id = c.credenciais[-1]["id"]
    st.markdown("#### Pedido de dados recebido")
    st.markdown(
        f"Verificador `{pedido['verificador']}` · finalidade **{pedido['finalidade']}** · "
        f"pede: {', '.join(_rotulo(a) for a in pedido['atributos'])}"
    )
    st.markdown(
        f"Prazo do consentimento: **{pedido.get('validade_dias', 30)} dias**. "
        "Você pode revogá-lo a qualquer momento em **Consentimentos**."
    )
    if not aviso.aceite_vigente(c):
        st.warning(
            f"Antes de consentir, leia o aviso de privacidade (versão {aviso.versao_atual()})."
        )
        with st.expander("Aviso de privacidade", expanded=True):
            st.markdown(aviso.texto())
        col1, col2 = st.columns(2)
        if col1.button(f"Li e aceito o aviso (versão {aviso.versao_atual()})", type="primary"):

            def aceitar() -> None:
                aviso.aceitar(c)
                sessao.salvar()

            _executar(aceitar, "Aviso aceito.")
    else:
        opcoes = holder.atributos_apresentaveis(c, cred_id)
        padrao = [a for a in pedido["atributos"] if a in opcoes]
        escolhidos = st.multiselect(
            "Atributos que você aceita revelar", opcoes, default=padrao, format_func=_rotulo
        )
        st.caption(
            "Só as disclosures escolhidas saem da carteira; atributos ocultos não aparecem aqui. "
            "Ao consentir, a carteira assina um recibo (finalidade, atributos e prazo) cujo hash "
            "a fintech registra no ConsentRegistry."
        )
        col1, col2 = st.columns(2)
        if col1.button("Consentir e apresentar", type="primary"):

            def apresentar() -> None:
                infra = infra_ou_erro()
                agora = infra.cliente.timestamp()
                recibo = recibos.consentir(
                    c, pedido, escolhidos, registro=infra.consentimentos, agora=agora
                )
                st.session_state[APRESENTACAO] = holder.criar_apresentacao(
                    c, cred_id, escolhidos, pedido, recibo, agora=agora
                )
                st.session_state[PEDIDO] = {**pedido, "situacao": RESPONDIDO}
                st.session_state.pop(RESULTADO, None)
                sessao.salvar()

            _executar(apresentar, "Consentimento registrado e apresentação enviada à fintech.")
    if col2.button("Recusar pedido"):

        def recusar() -> None:
            st.session_state[PEDIDO] = {**pedido, "situacao": RECUSADO}
            st.session_state.pop(APRESENTACAO, None)
            st.session_state.pop(RESULTADO, None)
            c.registrar_evento(
                "pedido_recusado",
                verificador=pedido["verificador"],
                finalidade=pedido["finalidade"],
                atributos=list(pedido["atributos"]),
            )
            sessao.salvar()

        _executar(recusar, "Pedido recusado. Nenhum dado foi enviado à fintech.")


def _solicitar_correcao(sessao) -> None:
    c = sessao.carteira
    with st.expander("Solicitar correção de um atributo ao banco"):
        with st.form("retificar"):
            corrigiveis = [a for a in schema.ATRIBUTOS if a != "maior_de_18"]
            atributo = st.selectbox("Atributo", corrigiveis, format_func=_rotulo)
            valor = st.text_input("Valor correto")
            enviar = st.form_submit_button("Enviar solicitação")
        st.caption("`maior_de_18` não é corrigido diretamente: o banco recalcula pela data.")
        if enviar:

            def solicitar() -> None:
                pedido = holder.solicitar_retificacao(c, c.credenciais[-1]["id"], {atributo: valor})
                st.session_state.setdefault(SOLICITACOES, []).append(pedido)
                sessao.salvar()

            _executar(solicitar, "Solicitação enviada ao banco (aba Banco).")


def _importar_credencial(sessao) -> None:
    with st.expander("Importar credencial recebida em arquivo"):
        arquivo = st.file_uploader("credencial-kyc.json", type=["json"], key="up-cred")
        if arquivo is not None and st.button("Guardar credencial"):
            _executar(
                lambda: holder.armazenar_credencial(sessao, json.loads(arquivo.getvalue())),
                "Credencial guardada na carteira.",
            )
