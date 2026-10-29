"""Aba "Carteira" (Épico 1): identidade, atributos, chave, guardiões, portabilidade e eliminação.

A lógica fica no pacote ``ssi_poc4``; aqui só há a interação com o titular.
Guardiões são **simulados** nesta demonstração: três contas geradas localmente,
cujas chaves ficam em ``$SSI_DATA_DIR/guardioes-simulados.json`` (nunca a chave
do titular). Em uso real, cada guardião votaria da própria carteira.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import streamlit as st

from ssi_poc4 import paths
from ssi_poc4.chain.client import ClienteCadeia, ErroCadeia
from ssi_poc4.chain.credenciais import Infraestrutura
from ssi_poc4.chain.deploy import obter_infraestrutura
from ssi_poc4.chain.did_registry import RegistroDID, StatusOperacao, TipoOperacao
from ssi_poc4.identity import mfa, recovery
from ssi_poc4.identity.keys import gerar_par_de_chaves, par_de_chave_privada
from ssi_poc4.identity.wallet_store import ErroCarteira, SessaoCarteira, caminho_padrao
from ssi_poc4.privacy.deletion import ErroEliminacao, excluir_identidade

CHAVE_SESSAO = "carteira_sessao"
ARQUIVO_GUARDIOES = "guardioes-simulados.json"
ERROS_ESPERADOS = (
    ErroCarteira,
    ErroCadeia,
    ErroEliminacao,
    ValueError,
    KeyError,
    PermissionError,
)


# --------------------------------------------------------------------------- #
# Recursos compartilhados
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner="Conectando à cadeia e implantando os contratos...")
def contexto_cadeia() -> Infraestrutura:
    return obter_infraestrutura(ClienteCadeia.do_ambiente())


def infra_ou_erro() -> Infraestrutura | None:
    try:
        return contexto_cadeia()
    except (ErroCadeia, FileNotFoundError) as exc:
        st.error(f"Cadeia indisponível: {exc}")
        return None


def registro_ou_erro() -> RegistroDID | None:
    infra = infra_ou_erro()
    return infra.registro_did if infra else None


def _quando(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%d/%m/%Y %H:%M UTC")


def _executar(acao, sucesso: str | None = None) -> None:
    """Roda ``acao`` e recarrega a página. Sucesso e erro ficam na sessão para
    sobreviverem ao ``st.rerun()`` e são exibidos no topo da aba."""
    try:
        acao()
    except ERROS_ESPERADOS as exc:
        st.session_state["carteira_erro"] = str(exc) or type(exc).__name__
    else:
        if sucesso:
            st.session_state["carteira_aviso"] = sucesso
    st.rerun()


def guardioes_simulados() -> list:
    arquivo = paths.data_dir() / ARQUIVO_GUARDIOES
    if arquivo.is_file():
        return [par_de_chave_privada(k) for k in json.loads(arquivo.read_text())]
    pares = [gerar_par_de_chaves() for _ in range(3)]
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps([p.chave_privada_hex for p in pares]))
    arquivo.chmod(0o600)
    return pares


# --------------------------------------------------------------------------- #
# Sem carteira aberta
# --------------------------------------------------------------------------- #
def _tela_inicial() -> None:
    caminho = caminho_padrao()
    if caminho.is_file():
        st.subheader("Abrir carteira")
        with st.form("abrir"):
            senha = st.text_input("Senha", type="password")
            codigo = st.text_input("Código TOTP (6 dígitos)", max_chars=6)
            abrir = st.form_submit_button("Abrir", type="primary")
        if abrir:

            def abrir_carteira() -> None:
                sessao = SessaoCarteira.abrir(senha, codigo, caminho)
                infra = infra_ou_erro()
                if infra is not None:  # expurgo automático ao abrir (US25)
                    from ssi_poc4.privacy import retention

                    if retention.expurgar_carteira(sessao.carteira, infra.cliente.timestamp()):
                        sessao.salvar()
                st.session_state[CHAVE_SESSAO] = sessao

            _executar(abrir_carteira)
        st.caption("A carteira só abre com senha **e** TOTP. O TOTP é controle de interface.")
        return

    criar, importar = st.columns(2)
    with criar:
        st.subheader("Criar identidade")
        st.caption(
            "Gera localmente um par de chaves secp256k1 e o DID did:ethr, "
            "sem transação e sem terceiros."
        )
        with st.form("criar"):
            senha = st.text_input("Senha (12+ caracteres, 3 tipos)", type="password")
            confirma = st.text_input("Confirme a senha", type="password")
            if st.form_submit_button("Criar identidade", type="primary"):
                if senha != confirma:
                    st.error("As senhas não conferem.")
                else:

                    def criar_carteira() -> None:
                        sessao = SessaoCarteira.criar(senha, caminho)
                        st.session_state[CHAVE_SESSAO] = sessao
                        st.session_state["totp_novo"] = sessao.carteira.segredo_totp

                    _executar(criar_carteira, "Identidade criada.")
    with importar:
        st.subheader("Importar carteira")
        st.caption("Restaura uma exportação cifrada neste dispositivo.")
        with st.form("importar"):
            arquivo = st.file_uploader("Arquivo exportado (.enc.json)")
            senha_exp = st.text_input("Senha da exportação", type="password")
            nova = st.text_input("Nova senha (opcional)", type="password")
            if st.form_submit_button("Importar") and arquivo is not None:

                def importar_carteira() -> None:
                    st.session_state[CHAVE_SESSAO] = SessaoCarteira.importar(
                        arquivo.getvalue(), senha_exp, caminho, nova_senha=nova or None
                    )

                _executar(importar_carteira, "Carteira importada.")


# --------------------------------------------------------------------------- #
# Carteira aberta
# --------------------------------------------------------------------------- #
def _cabecalho(sessao: SessaoCarteira, registro: RegistroDID) -> None:
    c = sessao.carteira
    estado = registro.estado(c.did)
    st.markdown(f"**DID:** `{c.did}`")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Situação na cadeia", "desativado" if estado.desativado else "ativo")
    col2.metric("Versão", estado.versao)
    col3.metric(
        "Guardiões", f"{estado.limiar} de {len(estado.guardioes)}" if estado.guardioes else "nenhum"
    )
    controla = estado.dono == c.endereco_controlador
    col4.metric("Esta carteira controla o DID", "sim" if controla else "não")
    if estado.recuperacao_pendente:
        op = registro.operacao(estado.recuperacao_pendente)
        st.warning(
            f"Recuperação agendada para {_quando(op.eta)} (nova chave `{op.novo_dono}`). "
            "Se não foi você, peça aos guardiões o veto ou, em último caso, desative o DID."
        )


def _aba_identidade(sessao: SessaoCarteira, registro: RegistroDID) -> None:
    novo = st.session_state.pop("totp_novo", None)
    if novo:
        st.success(
            "Cadastre o TOTP no seu aplicativo autenticador agora; ele não será exibido de novo."
        )
        st.code(mfa.uri_provisionamento(novo, sessao.carteira.did[-12:]), language=None)
        st.caption(f"Segredo: `{novo}` · código atual (demonstração): `{mfa.codigo_atual(novo)}`")
    st.markdown("**Documento DID resolvido a partir da cadeia**")
    st.json(registro.resolver(sessao.carteira.did), expanded=False)
    st.markdown("**Histórico local** (fica só na carteira)")
    st.dataframe(list(reversed(sessao.carteira.historico)))


def _aba_atributos(sessao: SessaoCarteira) -> None:
    c = sessao.carteira
    with st.form("novo_atributo", clear_on_submit=True):
        col1, col2 = st.columns(2)
        nome = col1.text_input("Atributo")
        valor = col2.text_input("Valor")
        salvar = st.form_submit_button("Salvar atributo")
    if salvar and nome:

        def salvar_atributo() -> None:
            c.definir_atributo(nome, valor)
            sessao.salvar()

        _executar(salvar_atributo)
    if not c.atributos:
        st.info("Nenhum atributo. As credenciais do banco chegam no Épico 2.")
        return
    for nome, dados in list(c.atributos.items()):
        col1, col2, col3 = st.columns([4, 1, 1])
        origem = "credencial do banco" if dados.get("origem") else "autodeclarado"
        valor = "••••••" if dados["oculto"] else dados["valor"]
        col1.markdown(f"**{nome}**: {valor}  \n:gray[{origem}]")
        oculto = col2.toggle("Ocultar valores", value=dados["oculto"], key=f"oc-{nome}")
        if oculto != dados["oculto"]:
            c.ocultar_atributo(nome, oculto)
            sessao.salvar()
            st.rerun()
        if col3.button("Excluir", key=f"ex-{nome}"):
            c.excluir_atributo(nome)
            sessao.salvar()
            st.rerun()


def _bloco_relogio(registro: RegistroDID) -> None:
    with st.expander("Relógio da cadeia (simulação dos atrasos)"):
        st.caption(
            f"Agora na cadeia: {_quando(registro.cliente.timestamp())}. "
            f"OWNER_DELAY = {registro.owner_delay // 3600} h, "
            f"RECOVERY_DELAY = {registro.recovery_delay // 3600} h."
        )
        col1, col2 = st.columns(2)
        if col1.button("Avançar OWNER_DELAY"):
            _executar(lambda: registro.cliente.avancar_tempo(registro.owner_delay + 1))
        if col2.button("Avançar RECOVERY_DELAY"):
            _executar(lambda: registro.cliente.avancar_tempo(registro.recovery_delay + 1))


def _aba_chaves(sessao: SessaoCarteira, registro: RegistroDID) -> None:
    c = sessao.carteira
    did = c.did
    estado = registro.estado(did)
    guardioes = guardioes_simulados()
    _bloco_relogio(registro)

    st.markdown("#### Rotação de chave (mesmo DID)")
    pendente = c.rotacao_pendente
    if pendente:
        op = registro.operacao(pendente["operacao"])
        st.info(
            f"Rotação #{op.id}: {op.status.name.lower()}, executável a partir de {_quando(op.eta)}."
        )
        col1, col2 = st.columns(2)
        if col1.button("Concluir rotação", type="primary"):
            _executar(lambda: recovery.concluir_rotacao(sessao, registro), "Chave rotacionada.")
        if col2.button("Cancelar rotação"):
            _executar(lambda: recovery.cancelar_rotacao(sessao, registro), "Rotação cancelada.")
    elif st.button("Agendar rotação de chave"):
        _executar(lambda: recovery.agendar_rotacao(sessao, registro), "Rotação agendada.")

    st.markdown("#### Guardiões (recuperação social)")
    st.caption("Demonstração: três guardiões simulados, limiar 2 de 3.")
    st.table([{"guardião": f"G{i + 1}", "endereço": g.endereco} for i, g in enumerate(guardioes)])
    if estado.guardioes_pendente:
        op = registro.operacao(estado.guardioes_pendente)
        st.info(f"Troca de guardiões #{op.id} executável a partir de {_quando(op.eta)}.")
        if st.button("Executar troca de guardiões"):
            _executar(lambda: registro.executar(op.id, c.par_de_chaves()), "Guardiões ativos.")
    elif not estado.guardioes and st.button("Configurar guardiões simulados (2 de 3)"):
        _executar(
            lambda: recovery.configurar_guardioes(
                sessao, registro, [g.endereco for g in guardioes], 2
            ),
            "Configuração de guardiões agendada.",
        )

    if estado.troca_de_dono_pendente and estado.guardioes:
        st.markdown("#### Veto de guardiões")
        op_id = estado.troca_de_dono_pendente
        st.caption(f"Votos de veto na troca de dono #{op_id}: {registro.votos_veto(op_id)}")
        cols = st.columns(len(guardioes))
        for i, (col, g) in enumerate(zip(cols, guardioes, strict=True)):
            if col.button(f"G{i + 1} veta", key=f"veto-{i}"):
                _executar(lambda g=g: registro.vetar(op_id, g))

    if estado.guardioes:
        st.markdown("#### Simular perda da chave e recuperação")
        nova = st.session_state.get("chave_recuperacao")
        if nova is None:
            if st.button("Gerar nova chave no dispositivo de recuperação"):
                st.session_state["chave_recuperacao"] = recovery.preparar_recuperacao()
                st.rerun()
            return
        st.caption(f"Nova chave a aprovar: `{nova.endereco}`")
        votos = registro.votos_recuperacao(did, nova.endereco)
        st.caption(f"Votos: {votos} de {estado.limiar}")
        cols = st.columns(len(guardioes))
        for i, (col, g) in enumerate(zip(cols, guardioes, strict=True)):
            if col.button(f"G{i + 1} vota", key=f"voto-{i}"):
                _executar(lambda g=g: registro.votar_recuperacao(did, nova.endereco, g))
        if estado.recuperacao_pendente:
            op = registro.operacao(estado.recuperacao_pendente)
            pronta = op.tipo == TipoOperacao.RECUPERACAO and op.status == StatusOperacao.PENDENTE
            if pronta and st.button("Concluir recuperação", type="primary"):

                def concluir() -> None:
                    recovery.concluir_recuperacao(registro, did, nova, carteira=c)
                    sessao.salvar()
                    del st.session_state["chave_recuperacao"]

                _executar(concluir, "Identidade recuperada com a nova chave.")


def _aba_portabilidade(sessao: SessaoCarteira) -> None:
    st.caption(
        "Exporta toda a carteira (chave, DID, atributos, credenciais) num arquivo cifrado "
        "com AES-256-GCM. Importe-o em outro dispositivo pela tela inicial."
    )
    with st.form("exportar"):
        senha = st.text_input("Senha para o arquivo exportado", type="password")
        if st.form_submit_button("Gerar exportação"):
            try:
                st.session_state["exportacao"] = sessao.exportar(senha)
            except ERROS_ESPERADOS as exc:
                st.error(str(exc))
    if "exportacao" in st.session_state:
        st.download_button(
            "Baixar carteira exportada",
            st.session_state["exportacao"],
            file_name="carteira-exportada.enc.json",
            mime="application/json",
        )


def _aba_excluir(sessao: SessaoCarteira, registro: RegistroDID) -> None:
    st.warning(
        "Excluir a identidade revoga consentimentos, **desativa o DID na cadeia (irreversível)** "
        "e apaga a carteira deste dispositivo. Fica só um comprovante sem dado pessoal."
    )
    with st.form("excluir"):
        senha = st.text_input("Senha", type="password")
        codigo = st.text_input("Código TOTP", max_chars=6)
        ciente = st.checkbox("Entendo que a exclusão é definitiva")
        if st.form_submit_button("Excluir identidade", type="primary"):
            if not ciente:
                st.error("Confirme que entende que a exclusão é definitiva.")
                return

            def excluir() -> None:
                infra = infra_ou_erro()
                comprovante, _ = excluir_identidade(
                    senha,
                    codigo,
                    registro,
                    caminho=sessao.caminho,
                    consentimentos=infra.consentimentos if infra else None,
                )
                st.session_state["comprovante"] = comprovante.para_dict()
                st.session_state.pop(CHAVE_SESSAO, None)

            _executar(excluir, "Identidade eliminada.")


def renderizar() -> None:
    aviso = st.session_state.pop("carteira_aviso", None)
    if aviso:
        st.success(aviso)
    erro = st.session_state.pop("carteira_erro", None)
    if erro:
        st.error(erro)
    comprovante = st.session_state.get("comprovante")
    if comprovante:
        with st.expander("Comprovante de eliminação", expanded=True):
            st.json(comprovante)
            st.download_button(
                "Baixar comprovante",
                json.dumps(comprovante, indent=2),
                file_name="comprovante-eliminacao.json",
            )

    sessao: SessaoCarteira | None = st.session_state.get(CHAVE_SESSAO)
    if sessao is None:
        _tela_inicial()
        return
    registro = registro_ou_erro()
    if registro is None:
        return

    topo1, topo2 = st.columns([5, 1])
    with topo1:
        _cabecalho(sessao, registro)
    if topo2.button("Fechar carteira"):
        sessao.fechar()
        st.session_state.pop(CHAVE_SESSAO, None)
        st.session_state.pop("chave_recuperacao", None)
        st.rerun()

    (
        identidade,
        atributos,
        credenciais,
        consentimentos,
        meus_dados,
        chaves,
        portabilidade,
        excluir,
    ) = st.tabs(
        [
            "Identidade",
            "Atributos",
            "Credenciais",
            "Consentimentos",
            "Meus dados",
            "Chave e guardiões",
            "Portabilidade",
            "Excluir identidade",
        ]
    )
    with identidade:
        _aba_identidade(sessao, registro)
    with atributos:
        _aba_atributos(sessao)
    with chaves:
        _aba_chaves(sessao, registro)
    with portabilidade:
        _aba_portabilidade(sessao)
    with credenciais:
        import credenciais_ui  # import tardio: evita ciclo entre os módulos da interface

        credenciais_ui.aba_credenciais(sessao)
    with consentimentos:
        import consentimento_ui

        consentimento_ui.aba_consentimentos(sessao)
    with meus_dados:
        import consentimento_ui

        consentimento_ui.aba_meus_dados(sessao)
    with excluir:
        _aba_excluir(sessao, registro)


def resolver_did_ui() -> None:
    """Aba Fintech: qualquer verificador resolve o DID só pela cadeia."""
    st.subheader("Resolver DID")
    st.caption(
        "Cole o DID de um titular (ex.: o mostrado em Carteira → Identidade). A fintech lê do "
        "DIDRegistry qual chave controla esse DID hoje, se ele está ativo ou desativado e quem "
        "são os guardiões, sem consultar o banco nem o titular. É com essa chave que ela confere "
        "a assinatura do titular nas apresentações; após uma rotação ou recuperação, o "
        "documento passa a mostrar a nova chave, e um DID desativado fica sem chave válida."
    )
    did = st.text_input("DID do titular", placeholder="did:ethr:0x...")
    if did:
        registro = registro_ou_erro()
        if registro is None:
            return
        try:
            resolucao = registro.resolver(did.strip())
        except ValueError as exc:
            st.error(str(exc))
            return
        meta = resolucao["didDocumentMetadata"]
        if meta["deactivated"]:
            st.error("DID desativado: não há chave válida, e a fintech recusa apresentações dele.")
        elif meta["changedBlock"]:
            st.success(
                f"DID com histórico no DIDRegistry (última alteração no bloco "
                f"{meta['changedBlock']}, versão {meta['versionId']}): a chave abaixo é a atual."
            )
        else:
            st.warning(
                "Nenhuma alteração registrada para este DID nesta cadeia. No método did:ethr, "
                "todo endereço válido já é um DID resolvível: sem transação, o documento "
                "padrão aponta o próprio endereço como chave. Resolver com sucesso não prova "
                "que exista uma carteira com esse DID. Essa prova vem da assinatura do titular "
                "na apresentação e da credencial ancorada pelo banco."
            )
        st.json(resolucao)
