"""Operações de alto nível sobre o contrato ``DIDRegistry`` (Épico 1).

Aceita o DID (``did:ethr:0x...``) ou o endereço da identidade. Toda transação é
assinada por quem tem o papel exigido pelo contrato (dono ou guardião); um
terceiro recebe :class:`~ssi_poc4.chain.client.TransacaoRevertida` (US02).
A resolução (:meth:`RegistroDID.resolver`) só lê a cadeia: qualquer verificador
resolve o DID sem consultar o emissor (US05).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from eth_utils import to_checksum_address
from web3 import Web3
from web3.logs import DISCARD

from ssi_poc4.chain.client import Assinante, ClienteCadeia
from ssi_poc4.identity.did import documento_did, endereco_do_did

ZERO = "0x0000000000000000000000000000000000000000"


class TipoOperacao(IntEnum):
    NENHUMA = 0
    TROCA_DE_DONO = 1
    GUARDIOES = 2
    RECUPERACAO = 3


class StatusOperacao(IntEnum):
    NENHUM = 0
    PENDENTE = 1
    EXECUTADA = 2
    CANCELADA = 3


@dataclass(frozen=True)
class EstadoDID:
    identidade: str
    dono: str | None  # None quando desativado
    versao: int
    limiar: int
    desativado: bool
    guardioes: tuple[str, ...]
    troca_de_dono_pendente: int
    guardioes_pendente: int
    recuperacao_pendente: int


@dataclass(frozen=True)
class Operacao:
    id: int
    identidade: str
    tipo: TipoOperacao
    status: StatusOperacao
    versao: int
    eta: int
    novo_dono: str | None
    novos_guardioes: tuple[str, ...]
    novo_limiar: int


def identidade_de(did_ou_endereco: str) -> str:
    if did_ou_endereco.startswith("did:"):
        return endereco_do_did(did_ou_endereco)
    return to_checksum_address(did_ou_endereco)


class RegistroDID:
    def __init__(self, cliente: ClienteCadeia, contrato: Any) -> None:
        self.cliente = cliente
        self.contrato = contrato

    @property
    def endereco(self) -> str:
        return self.contrato.address

    @property
    def owner_delay(self) -> int:
        return int(self.contrato.functions.OWNER_DELAY().call())

    @property
    def recovery_delay(self) -> int:
        return int(self.contrato.functions.RECOVERY_DELAY().call())

    def _enviar(self, chamada: Any, assinante: Assinante):
        return self.cliente.enviar(chamada, assinante, self.contrato.abi)

    def _evento(self, recibo: Any, nome: str) -> list[Any]:
        return list(getattr(self.contrato.events, nome)().process_receipt(recibo, errors=DISCARD))

    # -- leitura -----------------------------------------------------------
    def dono(self, did: str) -> str | None:
        dono = self.contrato.functions.identityOwner(identidade_de(did)).call()
        return None if dono == ZERO else to_checksum_address(dono)

    def estado(self, did: str) -> EstadoDID:
        identidade = identidade_de(did)
        r = self.contrato.functions.getIdentity(identidade).call()
        return EstadoDID(
            identidade=identidade,
            dono=None if r[0] == ZERO else to_checksum_address(r[0]),
            versao=int(r[1]),
            limiar=int(r[2]),
            desativado=bool(r[3]),
            guardioes=tuple(to_checksum_address(g) for g in r[4]),
            troca_de_dono_pendente=int(r[5]),
            guardioes_pendente=int(r[6]),
            recuperacao_pendente=int(r[7]),
        )

    def operacao(self, op_id: int) -> Operacao:
        r = self.contrato.functions.getOperation(int(op_id)).call()
        return Operacao(
            id=int(op_id),
            identidade=to_checksum_address(r[0]),
            tipo=TipoOperacao(r[1]),
            status=StatusOperacao(r[2]),
            versao=int(r[3]),
            eta=int(r[4]),
            novo_dono=None if r[5] == ZERO else to_checksum_address(r[5]),
            novos_guardioes=tuple(to_checksum_address(g) for g in r[6]),
            novo_limiar=int(r[7]),
        )

    def eh_guardiao(self, did: str, conta: str) -> bool:
        return bool(
            self.contrato.functions.isGuardian(
                identidade_de(did), to_checksum_address(conta)
            ).call()
        )

    def votos_recuperacao(self, did: str, candidato: str) -> int:
        return int(
            self.contrato.functions.recoveryVotes(
                identidade_de(did), to_checksum_address(candidato)
            ).call()
        )

    def votos_veto(self, op_id: int) -> int:
        return int(self.contrato.functions.vetoVotes(int(op_id)).call())

    def bloco_da_ultima_alteracao(self, did: str) -> int:
        """Bloco da última alteração do DID no registro; 0 se nunca houve nenhuma."""
        return int(self.contrato.functions.changed(identidade_de(did)).call())

    def resolver(self, did: str) -> dict[str, Any]:
        """Documento DID a partir só da cadeia (dono atual, versão, desativação).

        Pelo método ``did:ethr`` todo endereço válido já é um DID resolvível (o dono
        padrão é o próprio endereço), mesmo sem nenhuma transação. ``changedBlock`` nos
        metadados diz se o DID tem histórico no registro (0 = nunca alterado).
        """
        e = self.estado(did)
        resolucao = documento_did(
            did,
            e.dono,
            self.cliente.chain_id,
            desativado=e.desativado,
            versao=e.versao,
            guardioes=list(e.guardioes),
            limiar=e.limiar,
            registro=self.endereco,
        )
        resolucao["didDocumentMetadata"]["changedBlock"] = self.bloco_da_ultima_alteracao(did)
        return resolucao

    # -- operações do dono (com atraso) ----------------------------------
    def agendar_troca_de_dono(self, did: str, novo_dono: str, dono: Assinante) -> int:
        recibo = self._enviar(
            self.contrato.functions.scheduleChangeOwner(
                identidade_de(did), to_checksum_address(novo_dono)
            ),
            dono,
        )
        return int(self._evento(recibo, "OwnerChangeScheduled")[0]["args"]["opId"])

    def agendar_guardioes(
        self, did: str, guardioes: list[str], limiar: int, dono: Assinante
    ) -> int:
        recibo = self._enviar(
            self.contrato.functions.scheduleSetGuardians(
                identidade_de(did), [to_checksum_address(g) for g in guardioes], int(limiar)
            ),
            dono,
        )
        return int(self._evento(recibo, "GuardiansChangeScheduled")[0]["args"]["opId"])

    def cancelar(self, op_id: int, dono: Assinante) -> None:
        self._enviar(self.contrato.functions.cancel(int(op_id)), dono)

    def desativar(self, did: str, dono: Assinante) -> str:
        """Encerra o DID (irreversível). Devolve o hash da transação."""
        recibo = self._enviar(self.contrato.functions.deactivate(identidade_de(did)), dono)
        return Web3.to_hex(recibo["transactionHash"])

    # -- guardiões ---------------------------------------------------------
    def votar_recuperacao(self, did: str, novo_dono: str, guardiao: Assinante) -> int | None:
        """Voto de recuperação. Devolve o id da operação se o voto atingiu o limiar."""
        recibo = self._enviar(
            self.contrato.functions.voteRecovery(
                identidade_de(did), to_checksum_address(novo_dono)
            ),
            guardiao,
        )
        agendada = self._evento(recibo, "RecoveryScheduled")
        return int(agendada[0]["args"]["opId"]) if agendada else None

    def vetar(self, op_id: int, guardiao: Assinante) -> bool:
        """Voto de veto. Devolve ``True`` se a operação foi cancelada por este voto."""
        recibo = self._enviar(self.contrato.functions.veto(int(op_id)), guardiao)
        return bool(self._evento(recibo, "OperationCancelled"))

    # -- execução ----------------------------------------------------------
    def executar(self, op_id: int, remetente: Assinante) -> None:
        """Aplica a operação após o atraso (qualquer conta pode enviar)."""
        self._enviar(self.contrato.functions.execute(int(op_id)), remetente)
