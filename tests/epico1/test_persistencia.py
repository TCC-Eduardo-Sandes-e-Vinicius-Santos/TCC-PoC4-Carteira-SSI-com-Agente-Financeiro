"""US04 - Persistência: troca de chave e recuperação sem refazer a identidade.

Critérios:
- rotação de chave mantendo o mesmo DID;
- com guardiões, a troca de dono é agendada quando votos distintos atingem o
  limiar (2 de 3) e só executa após ``RECOVERY_DELAY``; 1 voto não basta;
- voto repetido do mesmo guardião é rejeitado;
- alterar a lista de guardiões invalida votos pendentes;
- troca de dono e de guardiões pelo dono são agendadas (``OWNER_DELAY``) e
  vetáveis pelo limiar; executar antes do prazo reverte;
- com recuperação agendada, operações pendentes do dono são canceladas e novas
  revertem; o dono não cancela a recuperação;
- o dono não pode ser guardião de si mesmo;
- a identidade só é encerrada pelo titular (``deactivate``).
"""

from __future__ import annotations

import pytest

from ssi_poc4.chain.client import TransacaoRevertida
from ssi_poc4.chain.did_registry import StatusOperacao
from ssi_poc4.identity import recovery
from ssi_poc4.identity.did import endereco_do_did
from ssi_poc4.identity.keys import gerar_par_de_chaves


def _revert(nome, funcao, *args):
    with pytest.raises(TransacaoRevertida) as exc:
        funcao(*args)
    assert exc.value.erro == nome, f"esperado {nome}, veio {exc.value.erro}"


# --------------------------------------------------------------------------- #
# Rotação de chave
# --------------------------------------------------------------------------- #
def test_rotacao_mantem_o_did(registro, sessao):
    carteira = sessao.carteira
    did, chave_antiga = carteira.did, carteira.par_de_chaves()

    op = recovery.agendar_rotacao(sessao, registro)
    _revert("TooEarly", registro.executar, op, chave_antiga)
    assert registro.dono(did) == chave_antiga.endereco

    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    recovery.concluir_rotacao(sessao, registro)

    assert carteira.did == did, "o DID não muda com a troca de chave"
    nova = carteira.par_de_chaves()
    assert nova.endereco != chave_antiga.endereco
    assert registro.dono(did) == nova.endereco
    assert endereco_do_did(did) == chave_antiga.endereco
    vm = registro.resolver(did)["didDocument"]["verificationMethod"][0]
    assert vm["blockchainAccountId"].endswith(nova.endereco)

    # A chave antiga perdeu o controle; a nova controla.
    _revert(
        "NotOwner",
        registro.agendar_troca_de_dono,
        did,
        gerar_par_de_chaves().endereco,
        chave_antiga,
    )
    registro.agendar_troca_de_dono(did, gerar_par_de_chaves().endereco, nova)


def test_rotacao_pode_ser_cancelada_pelo_dono(registro, sessao):
    chave = sessao.carteira.chave_privada
    op = recovery.agendar_rotacao(sessao, registro)
    recovery.cancelar_rotacao(sessao, registro)
    assert registro.operacao(op).status == StatusOperacao.CANCELADA
    assert sessao.carteira.rotacao_pendente is None and sessao.carteira.chave_privada == chave


# --------------------------------------------------------------------------- #
# Recuperação social (limiar 2 de 3)
# --------------------------------------------------------------------------- #
def test_recuperacao_2_de_3_com_atraso(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes, limiar=2)
    g1, g2, _ = guardioes
    nova = recovery.preparar_recuperacao()

    assert registro.votar_recuperacao(did, nova.endereco, g1) is None, "1 voto não basta"
    assert registro.votos_recuperacao(did, nova.endereco) == 1
    assert registro.estado(did).recuperacao_pendente == 0

    op = registro.votar_recuperacao(did, nova.endereco, g2)
    assert op is not None and registro.estado(did).recuperacao_pendente == op
    _revert("TooEarly", registro.executar, op, nova)

    registro.cliente.avancar_tempo(registro.recovery_delay + 1)
    carteira = recovery.concluir_recuperacao(registro, did, nova)
    assert carteira.did == did
    assert registro.dono(did) == nova.endereco == carteira.endereco_controlador


def test_recuperacao_preserva_dados_de_uma_exportacao(
    registro, sessao, guardioes, ativar_guardioes
):
    sessao.carteira.definir_atributo("renda_faixa", "5k_10k")
    ativar_guardioes(sessao, guardioes)
    nova = recovery.preparar_recuperacao()
    for g in guardioes[:2]:
        registro.votar_recuperacao(sessao.carteira.did, nova.endereco, g)
    registro.cliente.avancar_tempo(registro.recovery_delay + 1)

    carteira = recovery.concluir_recuperacao(
        registro, sessao.carteira.did, nova, carteira=sessao.carteira
    )
    assert carteira.atributos["renda_faixa"]["valor"] == "5k_10k"
    assert carteira.par_de_chaves().endereco == nova.endereco


def test_voto_repetido_do_mesmo_guardiao_e_rejeitado(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    nova, outra = gerar_par_de_chaves(), gerar_par_de_chaves()
    registro.votar_recuperacao(did, nova.endereco, guardioes[0])
    _revert("AlreadyVoted", registro.votar_recuperacao, did, nova.endereco, guardioes[0])
    # Nem votando em outro candidato o mesmo guardião conta duas vezes.
    _revert("AlreadyVoted", registro.votar_recuperacao, did, outra.endereco, guardioes[0])
    assert registro.votos_recuperacao(did, nova.endereco) == 1


def test_quem_nao_e_guardiao_nao_vota(registro, sessao, guardioes, ativar_guardioes):
    ativar_guardioes(sessao, guardioes)
    intruso = gerar_par_de_chaves()
    _revert(
        "NotGuardian", registro.votar_recuperacao, sessao.carteira.did, intruso.endereco, intruso
    )


def test_trocar_guardioes_invalida_votos_pendentes(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    candidato = gerar_par_de_chaves()
    registro.votar_recuperacao(did, candidato.endereco, guardioes[0])
    assert registro.votos_recuperacao(did, candidato.endereco) == 1

    novo_g = gerar_par_de_chaves()
    ativar_guardioes(sessao, [guardioes[0], guardioes[1], novo_g])

    assert registro.votos_recuperacao(did, candidato.endereco) == 0
    # O mesmo guardião pode votar de novo na nova versão; um voto ainda não basta.
    assert registro.votar_recuperacao(did, candidato.endereco, guardioes[0]) is None


# --------------------------------------------------------------------------- #
# Operações do dono: atraso e veto
# --------------------------------------------------------------------------- #
def test_troca_de_dono_e_agendada_e_vetavel(registro, sessao, guardioes, ativar_guardioes):
    ativar_guardioes(sessao, guardioes)
    op = recovery.agendar_rotacao(sessao, registro)
    _revert("TooEarly", registro.executar, op, sessao.carteira.par_de_chaves())

    assert registro.vetar(op, guardioes[0]) is False, "1 veto não basta"
    _revert("AlreadyVoted", registro.vetar, op, guardioes[0])
    assert registro.vetar(op, guardioes[1]) is True
    assert registro.operacao(op).status == StatusOperacao.CANCELADA

    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    _revert("OperationNotPending", registro.executar, op, sessao.carteira.par_de_chaves())
    with pytest.raises(recovery.ErroPersistencia):
        recovery.concluir_rotacao(sessao, registro)
    assert sessao.carteira.rotacao_pendente is None
    assert registro.dono(sessao.carteira.did) == sessao.carteira.endereco_controlador


def test_troca_de_guardioes_e_agendada_e_vetavel(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    dono = sessao.carteira.par_de_chaves()
    # Atacante com a chave tenta trocar os guardiões por contas dele.
    contas_do_atacante = [gerar_par_de_chaves().endereco for _ in range(2)]
    op = registro.agendar_guardioes(did, contas_do_atacante, 1, dono)
    _revert("TooEarly", registro.executar, op, dono)
    registro.vetar(op, guardioes[1])
    registro.vetar(op, guardioes[2])
    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    _revert("OperationNotPending", registro.executar, op, dono)
    assert set(registro.estado(did).guardioes) == {g.endereco for g in guardioes}


def test_guardioes_so_valem_apos_o_atraso(registro, sessao, guardioes):
    did = sessao.carteira.did
    op = recovery.configurar_guardioes(sessao, registro, [g.endereco for g in guardioes], 2)
    assert registro.estado(did).guardioes == ()
    _revert(
        "NotGuardian", registro.votar_recuperacao, did, gerar_par_de_chaves().endereco, guardioes[0]
    )
    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    registro.executar(op, guardioes[0])  # qualquer conta pode executar após o prazo
    assert registro.estado(did).limiar == 2


# --------------------------------------------------------------------------- #
# Recuperação tem precedência sobre o dono (roubo de chave)
# --------------------------------------------------------------------------- #
def test_recuperacao_cancela_e_bloqueia_operacoes_do_dono(
    registro, sessao, guardioes, ativar_guardioes
):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    ladrao = sessao.carteira.par_de_chaves()  # quem roubou a chave tem a mesma chave do dono
    op_ladrao = registro.agendar_troca_de_dono(did, gerar_par_de_chaves().endereco, ladrao)
    op_guard = registro.agendar_guardioes(did, [gerar_par_de_chaves().endereco], 1, ladrao)

    nova = recovery.preparar_recuperacao()
    registro.votar_recuperacao(did, nova.endereco, guardioes[0])
    op_rec = registro.votar_recuperacao(did, nova.endereco, guardioes[2])

    assert registro.operacao(op_ladrao).status == StatusOperacao.CANCELADA
    assert registro.operacao(op_guard).status == StatusOperacao.CANCELADA
    _revert(
        "RecoveryPending",
        registro.agendar_troca_de_dono,
        did,
        gerar_par_de_chaves().endereco,
        ladrao,
    )
    _revert(
        "RecoveryPending",
        registro.agendar_guardioes,
        did,
        [gerar_par_de_chaves().endereco],
        1,
        ladrao,
    )
    _revert("NotCancellable", registro.cancelar, op_rec, ladrao)

    registro.cliente.avancar_tempo(max(registro.owner_delay, registro.recovery_delay) + 1)
    _revert("OperationNotPending", registro.executar, op_ladrao, ladrao)
    registro.executar(op_rec, nova)
    assert registro.dono(did) == nova.endereco


def test_recuperacao_vetada_zera_os_votos(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    candidato = gerar_par_de_chaves()
    registro.votar_recuperacao(did, candidato.endereco, guardioes[0])
    op = registro.votar_recuperacao(did, candidato.endereco, guardioes[1])
    registro.vetar(op, guardioes[2])
    assert registro.vetar(op, guardioes[0]) is True
    assert registro.estado(did).recuperacao_pendente == 0
    assert registro.votos_recuperacao(did, candidato.endereco) == 0


# --------------------------------------------------------------------------- #
# Regras de guardiões
# --------------------------------------------------------------------------- #
def test_dono_nao_pode_ser_guardiao_de_si_mesmo(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    dono = sessao.carteira.par_de_chaves()
    outros = [g.endereco for g in guardioes[:2]]
    _revert(
        "OwnerCannotBeGuardian", registro.agendar_guardioes, did, [*outros, dono.endereco], 2, dono
    )

    # Depois da rotação, nem o dono novo nem a chave original do DID podem ser guardiões.
    recovery.agendar_rotacao(sessao, registro)
    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    recovery.concluir_rotacao(sessao, registro)
    novo_dono = sessao.carteira.par_de_chaves()
    for proibido in (novo_dono.endereco, endereco_do_did(did)):
        _revert(
            "OwnerCannotBeGuardian",
            registro.agendar_guardioes,
            did,
            [*outros, proibido],
            2,
            novo_dono,
        )

    # Guardião também não pode ser indicado como novo dono.
    ativar_guardioes(sessao, guardioes)
    _revert(
        "OwnerCannotBeGuardian",
        registro.votar_recuperacao,
        did,
        guardioes[1].endereco,
        guardioes[0],
    )


@pytest.mark.parametrize("limiar", [0, 4])
def test_limiar_deve_estar_entre_1_e_n(registro, sessao, guardioes, limiar):
    dono = sessao.carteira.par_de_chaves()
    enderecos = [g.endereco for g in guardioes]
    _revert(
        "InvalidGuardians", registro.agendar_guardioes, sessao.carteira.did, enderecos, limiar, dono
    )


def test_guardiao_duplicado_e_rejeitado(registro, sessao, guardioes):
    dono = sessao.carteira.par_de_chaves()
    g = guardioes[0].endereco
    _revert("InvalidGuardians", registro.agendar_guardioes, sessao.carteira.did, [g, g], 1, dono)


# --------------------------------------------------------------------------- #
# Encerramento só pelo titular
# --------------------------------------------------------------------------- #
def test_so_o_titular_desativa(registro, sessao, guardioes, ativar_guardioes):
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    for g in guardioes:
        _revert("NotOwner", registro.desativar, did, g)
    assert not registro.estado(did).desativado

    registro.desativar(did, sessao.carteira.par_de_chaves())
    resolucao = registro.resolver(did)
    assert resolucao["didDocumentMetadata"]["deactivated"] is True
    assert "verificationMethod" not in resolucao["didDocument"]
    assert registro.dono(did) is None

    # Irreversível: nada mais altera a identidade.
    dono = sessao.carteira.par_de_chaves()
    _revert(
        "Deactivated", registro.agendar_troca_de_dono, did, gerar_par_de_chaves().endereco, dono
    )
    _revert(
        "Deactivated", registro.votar_recuperacao, did, gerar_par_de_chaves().endereco, guardioes[0]
    )
    _revert("Deactivated", registro.desativar, did, dono)


def test_titular_pode_desativar_durante_recuperacao_maliciosa(
    registro, sessao, guardioes, ativar_guardioes
):
    """Último recurso contra conluio de guardiões: o titular encerra o DID."""
    did = sessao.carteira.did
    ativar_guardioes(sessao, guardioes)
    atacante = gerar_par_de_chaves()
    registro.votar_recuperacao(did, atacante.endereco, guardioes[0])
    op = registro.votar_recuperacao(did, atacante.endereco, guardioes[1])
    registro.desativar(did, sessao.carteira.par_de_chaves())
    registro.cliente.avancar_tempo(registro.recovery_delay + 1)
    _revert("OperationNotPending", registro.executar, op, atacante)
    assert registro.dono(did) is None
