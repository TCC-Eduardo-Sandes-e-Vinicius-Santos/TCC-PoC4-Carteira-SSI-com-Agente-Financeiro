"""Recibos de consentimento (US09) e revogação (US10).

Ao aprovar um pedido, a carteira monta o recibo (titular, verificador, atributos,
finalidade, prazo, versão do aviso aceito e um nonce aleatório), calcula o hash
canônico e o assina com a chave do titular numa autorização EIP-712 ``Consent``.
O recibo fica na carteira; o verificador o recebe junto da apresentação e registra
o hash no ``ConsentRegistry`` (*relayer*). Sem recibo vigente, nada é liberado, e
recibo expirado é tratado como inexistente.

A revogação é assinada pelo titular (EIP-712 ``Revocation``) e registrada na cadeia
por um *relayer*. Se o verificador ainda não tinha registrado o recibo, a carteira
o registra antes de revogar, para que a autorização não possa ser usada depois.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from ssi_poc4.chain.client import Assinante
from ssi_poc4.chain.consentimento import (
    RegistroConsentimentos,
    assinar_consentimento,
    assinar_revogacao,
)
from ssi_poc4.consent import aviso
from ssi_poc4.credentials import sd
from ssi_poc4.identity.wallet_store import Carteira, agora_utc

TIPO_RECIBO = "PoC4ReciboConsentimento2026"
VIGENTE, REVOGADO = "vigente", "revogado"
DIA = 86400
VALIDADE_PADRAO_DIAS = 30


class ConsentimentoNegado(PermissionError):
    """Sem recibo vigente, verificador bloqueado ou pedido incompatível."""


def hash_recibo(recibo: Mapping[str, Any]) -> str:
    """``0x`` + sha256 do recibo canônico, sem a assinatura."""
    corpo = {k: v for k, v in recibo.items() if k != "assinatura"}
    return "0x" + hashlib.sha256(sd.canonico(corpo)).hexdigest()


def consentir(
    carteira: Carteira,
    pedido: Mapping[str, Any],
    atributos: Iterable[str],
    *,
    registro: RegistroConsentimentos,
    agora: int,
) -> dict[str, Any]:
    """Emite e guarda o recibo de consentimento para ``atributos`` do ``pedido``."""
    versao = aviso.exigir_aceite(carteira)
    verificador = pedido["verificador"]
    if verificador in carteira.verificadores_bloqueados:
        raise ConsentimentoNegado("Este verificador está bloqueado na sua carteira.")
    escolhidos = sorted(dict.fromkeys(atributos))
    if not escolhidos:
        raise ConsentimentoNegado("Escolha ao menos um atributo para consentir.")
    fora = sorted(set(escolhidos) - set(pedido["atributos"]))
    if fora:
        raise ConsentimentoNegado(f"Atributos não solicitados no pedido: {', '.join(fora)}.")
    dias = int(pedido.get("validade_dias") or VALIDADE_PADRAO_DIAS)
    if dias <= 0:
        raise ConsentimentoNegado("O prazo do consentimento deve ser positivo.")

    recibo: dict[str, Any] = {
        "type": TIPO_RECIBO,
        "id": f"urn:uuid:{uuid.uuid4()}",
        "holder": carteira.did,
        "verificador": verificador,
        "atributos": escolhidos,
        "finalidade": pedido["finalidade"],
        "pedido": pedido.get("id"),
        "emitido_em": int(agora),
        "valido_ate": int(agora) + dias * DIA,
        "nonce": sd.gerar_sal(),
        "notice_version": versao,
    }
    h = hash_recibo(recibo)
    recibo["assinatura"] = assinar_consentimento(
        carteira.par_de_chaves(),
        chain_id=registro.cliente.chain_id,
        contrato=registro.endereco,
        titular=carteira.did,
        verificador=verificador,
        hash_recibo=h,
        valido_ate=recibo["valido_ate"],
    )
    carteira.consentimentos.append({"hash": h, "recibo": recibo, "status": VIGENTE})
    carteira.registrar_evento(
        "consentimento_concedido",
        recibo=h,
        verificador=verificador,
        finalidade=recibo["finalidade"],
        atributos=escolhidos,
    )
    return recibo


def entrada(carteira: Carteira, hash_rec: str) -> dict[str, Any]:
    for item in carteira.consentimentos:
        if item.get("hash") == hash_rec:
            return item
    raise KeyError(hash_rec)


def vigente_localmente(item: Mapping[str, Any], agora: int) -> bool:
    """Vigente na carteira: não revogado e no prazo (expirado = inexistente)."""
    recibo = item.get("recibo") or {}
    return item.get("status") == VIGENTE and int(agora) <= int(recibo.get("valido_ate", 0))


def recibo_para(
    carteira: Carteira,
    verificador: str,
    finalidade: str,
    atributos: Iterable[str],
    agora: int,
) -> dict[str, Any] | None:
    """Recibo vigente que cobre os atributos para o verificador e a finalidade."""
    pedidos = set(atributos)
    for item in reversed(carteira.consentimentos):
        r = item.get("recibo") or {}
        if (
            vigente_localmente(item, agora)
            and r.get("verificador") == verificador
            and r.get("finalidade") == finalidade
            and pedidos <= set(r.get("atributos", []))
        ):
            return r
    return None


def revogar(
    carteira: Carteira,
    hash_rec: str,
    registro: RegistroConsentimentos,
    *,
    relayer: Assinante | None = None,
) -> None:
    """Revoga o consentimento na cadeia e na carteira."""
    item = entrada(carteira, hash_rec)
    if item.get("status") == REVOGADO:
        return
    recibo = item["recibo"]
    estado = registro.estado(hash_rec)
    if not estado.registrado and int(recibo["valido_ate"]) > registro.cliente.timestamp():
        # Ainda não registrado pelo verificador: registra com a própria autorização do
        # titular, para a revogação ficar na cadeia e a autorização não ser reaproveitada.
        registro.registrar(
            recibo["holder"],
            recibo["verificador"],
            hash_rec,
            recibo["valido_ate"],
            recibo["assinatura"],
            relayer,
        )
        estado = registro.estado(hash_rec)
    if estado.registrado and not estado.revogado:
        assinatura = assinar_revogacao(
            carteira.par_de_chaves(),
            chain_id=registro.cliente.chain_id,
            contrato=registro.endereco,
            hash_recibo=hash_rec,
        )
        registro.revogar(hash_rec, assinatura, relayer)
    item["status"] = REVOGADO
    item["revogado_em"] = agora_utc()
    carteira.registrar_evento(
        "consentimento_revogado", recibo=hash_rec, verificador=recibo["verificador"]
    )


def revogar_todos(
    carteira: Carteira,
    registro: RegistroConsentimentos,
    *,
    verificador: str | None = None,
    relayer: Assinante | None = None,
) -> int:
    """Revoga os consentimentos vigentes (todos, ou só os de ``verificador``)."""
    agora = registro.cliente.timestamp()
    alvos = [
        item["hash"]
        for item in carteira.consentimentos
        if vigente_localmente(item, agora)
        and (verificador is None or item["recibo"]["verificador"] == verificador)
    ]
    for h in alvos:
        revogar(carteira, h, registro, relayer=relayer)
    return len(alvos)
