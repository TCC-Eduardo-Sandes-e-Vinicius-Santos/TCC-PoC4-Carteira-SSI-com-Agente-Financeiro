"""Persistência da identidade (US04): rotação de chave e recuperação social.

Liga a carteira (:class:`~ssi_poc4.identity.wallet_store.SessaoCarteira`) ao
``DIDRegistry``. O DID nunca muda; muda a chave que o controla.

- **Rotação:** a carteira gera a nova chave, agenda ``scheduleChangeOwner`` com
  a chave atual e guarda a nova chave cifrada como "pendente". Após
  ``OWNER_DELAY``, :func:`concluir_rotacao` executa a troca e passa a usar a
  nova chave. Durante a janela, a rotação pode ser cancelada pelo dono ou
  vetada pelos guardiões (proteção contra roubo da chave).
- **Recuperação:** com a chave perdida, o titular gera uma nova chave
  (:func:`preparar_recuperacao`) e pede aos guardiões que votem nela. Atingido o
  limiar e passado ``RECOVERY_DELAY``, a troca é executada e a carteira adota a
  nova chave (:func:`concluir_recuperacao`).
"""

from __future__ import annotations

from ssi_poc4.chain.client import Assinante, ErroCadeia
from ssi_poc4.chain.did_registry import (
    RegistroDID,
    StatusOperacao,
    TipoOperacao,
    identidade_de,
)
from ssi_poc4.identity import mfa
from ssi_poc4.identity.did import did_de_endereco
from ssi_poc4.identity.keys import ParDeChaves, gerar_par_de_chaves
from ssi_poc4.identity.wallet_store import Carteira, SessaoCarteira


class ErroPersistencia(ErroCadeia):
    """Estado da carteira incompatível com a operação pedida."""


def agendar_rotacao(sessao: SessaoCarteira, registro: RegistroDID) -> int:
    """Gera a nova chave, agenda a troca de dono e grava a chave pendente na carteira."""
    carteira = sessao.carteira
    if carteira.rotacao_pendente:
        raise ErroPersistencia("Já existe uma rotação de chave pendente.")
    nova = gerar_par_de_chaves()
    op_id = registro.agendar_troca_de_dono(carteira.did, nova.endereco, carteira.par_de_chaves())
    carteira.rotacao_pendente = {
        "chave_privada": nova.chave_privada_hex,
        "endereco": nova.endereco,
        "operacao": op_id,
        "eta": registro.operacao(op_id).eta,
    }
    carteira.registrar_evento("rotacao_agendada", operacao=op_id, novo_controlador=nova.endereco)
    sessao.salvar()
    return op_id


def concluir_rotacao(sessao: SessaoCarteira, registro: RegistroDID) -> None:
    """Executa a troca (após ``OWNER_DELAY``) e passa a usar a nova chave. Mesmo DID."""
    carteira = sessao.carteira
    pendente = carteira.rotacao_pendente
    if not pendente:
        raise ErroPersistencia("Não há rotação de chave pendente.")
    op = registro.operacao(pendente["operacao"])
    if op.status == StatusOperacao.PENDENTE:
        registro.executar(op.id, carteira.par_de_chaves())
    elif op.status != StatusOperacao.EXECUTADA:
        carteira.rotacao_pendente = None
        carteira.registrar_evento("rotacao_descartada", operacao=op.id, motivo=op.status.name)
        sessao.salvar()
        raise ErroPersistencia("A rotação foi cancelada ou vetada; a chave atual foi mantida.")
    if registro.dono(carteira.did) != pendente["endereco"]:
        raise ErroPersistencia("O dono na cadeia não corresponde à chave pendente.")
    anterior = carteira.endereco_controlador
    carteira.chave_privada = pendente["chave_privada"]
    carteira.rotacao_pendente = None
    carteira.registrar_evento(
        "chave_rotacionada",
        operacao=op.id,
        controlador_anterior=anterior,
        novo_controlador=carteira.endereco_controlador,
    )
    sessao.salvar()


def cancelar_rotacao(sessao: SessaoCarteira, registro: RegistroDID) -> None:
    carteira = sessao.carteira
    pendente = carteira.rotacao_pendente
    if not pendente:
        raise ErroPersistencia("Não há rotação de chave pendente.")
    if registro.operacao(pendente["operacao"]).status == StatusOperacao.PENDENTE:
        registro.cancelar(pendente["operacao"], carteira.par_de_chaves())
    carteira.rotacao_pendente = None
    carteira.registrar_evento("rotacao_cancelada", operacao=pendente["operacao"])
    sessao.salvar()


def configurar_guardioes(
    sessao: SessaoCarteira, registro: RegistroDID, guardioes: list[str], limiar: int
) -> int:
    """Agenda a troca de guardiões e limiar (efeito após ``OWNER_DELAY``)."""
    carteira = sessao.carteira
    op_id = registro.agendar_guardioes(carteira.did, guardioes, limiar, carteira.par_de_chaves())
    carteira.registrar_evento(
        "guardioes_agendados", operacao=op_id, guardioes=list(guardioes), limiar=limiar
    )
    sessao.salvar()
    return op_id


def preparar_recuperacao() -> ParDeChaves:
    """Nova chave gerada no dispositivo de recuperação; o endereço vai aos guardiões."""
    return gerar_par_de_chaves()


def concluir_recuperacao(
    registro: RegistroDID,
    did: str,
    nova_chave: ParDeChaves,
    *,
    carteira: Carteira | None = None,
    remetente: Assinante | None = None,
) -> Carteira:
    """Executa a recuperação agendada (após ``RECOVERY_DELAY``) e devolve a carteira
    com a nova chave para o mesmo DID.

    Se o titular tiver uma exportação da carteira, ela é passada em ``carteira`` e
    mantém atributos e credenciais; senão, nasce uma carteira vazia para o DID.
    """
    estado = registro.estado(did)
    if estado.recuperacao_pendente:
        op = registro.operacao(estado.recuperacao_pendente)
        if op.tipo != TipoOperacao.RECUPERACAO or op.novo_dono != nova_chave.endereco:
            raise ErroPersistencia("A recuperação pendente é para outra chave.")
        registro.executar(op.id, remetente or nova_chave)
    if registro.dono(did) != nova_chave.endereco:
        raise ErroPersistencia("A nova chave ainda não é dona do DID (recuperação não concluída).")

    if carteira is None:
        carteira = Carteira(
            did=did_de_endereco(identidade_de(did)),
            chave_privada=nova_chave.chave_privada_hex,
            segredo_totp=mfa.gerar_segredo_totp(),
        )
    else:
        if carteira.did != did:
            raise ErroPersistencia("A carteira informada pertence a outro DID.")
        carteira.chave_privada = nova_chave.chave_privada_hex
        carteira.rotacao_pendente = None
    carteira.registrar_evento("identidade_recuperada", novo_controlador=nova_chave.endereco)
    return carteira
