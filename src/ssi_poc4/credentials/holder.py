"""Titular: guarda credenciais e apresenta só o necessário (US07).

- :func:`armazenar_credencial` confere que a credencial é para o DID da carteira e que
  cada disclosure bate com um digest de ``_sd``; depois guarda credencial,
  disclosures e os atributos correspondentes (com a origem) na carteira cifrada.
- :func:`criar_apresentacao` monta a resposta a um pedido do verificador com **apenas**
  as disclosures escolhidas e assina o vínculo (verificador, *challenge*, finalidade e
  hash das disclosures reveladas) com a chave da carteira. Atributos ocultos ou
  excluídos pelo titular não podem ser apresentados.
- :func:`solicitar_retificacao` monta o pedido de correção ao banco (US21), assinado.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any

from ssi_poc4.credentials import sd
from ssi_poc4.credentials.issuer import TIPO_SOLICITACAO, CredencialEmitida
from ssi_poc4.identity.wallet_store import Carteira, SessaoCarteira, agora_utc

TIPO_APRESENTACAO = "PoC4Presentation2026"


class ErroCarteiraCredencial(ValueError):
    """Credencial ou apresentação recusada pela carteira do titular."""


def _entrega(entrega: CredencialEmitida | Mapping[str, Any]) -> tuple[dict, list[str]]:
    if isinstance(entrega, CredencialEmitida):
        return entrega.credencial, list(entrega.disclosures)
    return dict(entrega["credencial"]), list(entrega["disclosures"])


def armazenar_credencial(
    sessao: SessaoCarteira,
    entrega: CredencialEmitida | Mapping[str, Any],
    *,
    substitui: str | None = None,
) -> str:
    """Guarda a credencial recebida do emissor. Devolve o id da credencial."""
    credencial, disclosures = _entrega(entrega)
    carteira = sessao.carteira
    if credencial.get("holder") != carteira.did:
        raise ErroCarteiraCredencial("A credencial foi emitida para outro DID.")
    digests = set(credencial.get("_sd", []))
    nomes: dict[str, Any] = {}
    for disclosure in disclosures:
        if sd.digest(disclosure) not in digests:
            raise ErroCarteiraCredencial("Uma disclosure recebida não corresponde à credencial.")
        _, nome, valor = sd.ler_disclosure(disclosure)
        nomes[nome] = valor

    cred_id = credencial["id"]
    if substitui:
        remover_credencial(carteira, substitui, manter_atributos=True)
    carteira.credenciais = [c for c in carteira.credenciais if c.get("id") != cred_id]
    carteira.credenciais.append(credencial)
    carteira.disclosures[cred_id] = disclosures
    for nome, valor in nomes.items():
        anterior = carteira.atributos.get(nome, {})
        carteira.atributos[nome] = {
            "valor": valor,
            "oculto": bool(anterior.get("oculto", False)),
            "atualizado_em": agora_utc(),
            "origem": cred_id,
        }
    carteira.registrar_evento(
        "credencial_recebida", credencial=cred_id, emissor=credencial.get("issuer")
    )
    sessao.salvar()
    return cred_id


def remover_credencial(carteira: Carteira, cred_id: str, *, manter_atributos: bool = False) -> None:
    carteira.credenciais = [c for c in carteira.credenciais if c.get("id") != cred_id]
    carteira.disclosures.pop(cred_id, None)
    if not manter_atributos:
        for nome in [n for n, a in carteira.atributos.items() if a.get("origem") == cred_id]:
            del carteira.atributos[nome]
    carteira.registrar_evento("credencial_removida", credencial=cred_id)


def credencial(carteira: Carteira, cred_id: str) -> dict[str, Any]:
    for c in carteira.credenciais:
        if c.get("id") == cred_id:
            return c
    raise ErroCarteiraCredencial(f"Credencial {cred_id} não está na carteira.")


def disclosures_por_nome(carteira: Carteira, cred_id: str) -> dict[str, str]:
    """Disclosures da credencial ainda presentes na carteira, por nome do atributo."""
    return {sd.ler_disclosure(d)[1]: d for d in carteira.disclosures.get(cred_id, [])}


def atributos_apresentaveis(carteira: Carteira, cred_id: str) -> list[str]:
    """Atributos da credencial que o titular pode revelar (não ocultos nem excluídos)."""
    return [
        nome
        for nome in disclosures_por_nome(carteira, cred_id)
        if not carteira.atributos.get(nome, {}).get("oculto", False)
    ]


def criar_apresentacao(
    carteira: Carteira,
    cred_id: str,
    atributos: Iterable[str],
    pedido: Mapping[str, Any],
) -> dict[str, Any]:
    """Apresentação com só as disclosures escolhidas, vinculada ao pedido e assinada."""
    escolhidos = list(dict.fromkeys(atributos))
    if not escolhidos:
        raise ErroCarteiraCredencial("Escolha ao menos um atributo para apresentar.")
    disponiveis = disclosures_por_nome(carteira, cred_id)
    for nome in escolhidos:
        if nome not in disponiveis:
            raise ErroCarteiraCredencial(f"O atributo {nome!r} não está disponível na carteira.")
        if carteira.atributos.get(nome, {}).get("oculto", False):
            raise ErroCarteiraCredencial(
                f"O atributo {nome!r} está oculto; reexiba-o para poder apresentá-lo."
            )
    cred = credencial(carteira, cred_id)
    reveladas = [disponiveis[n] for n in escolhidos]
    vinculo = {
        "holder": carteira.did,
        "aud": pedido["verificador"],
        "nonce": pedido["nonce"],
        "finalidade": pedido["finalidade"],
        "iat": int(time.time()),
        "sd_hash": sd.hash_apresentacao(sd.hash_credencial(cred), reveladas),
    }
    vinculo["signature"] = carteira.par_de_chaves().assinar(sd.canonico(vinculo))
    carteira.registrar_evento(
        "apresentacao_criada",
        credencial=cred_id,
        verificador=pedido["verificador"],
        finalidade=pedido["finalidade"],
        atributos=escolhidos,
    )
    return {
        "type": TIPO_APRESENTACAO,
        "credencial": cred,
        "disclosures": reveladas,
        "vinculo": vinculo,
    }


def solicitar_retificacao(
    carteira: Carteira, cred_id: str, correcoes: Mapping[str, Any]
) -> dict[str, Any]:
    """Pedido de correção ao banco: credencial, disclosures atuais e correções, assinado."""
    if not correcoes:
        raise ErroCarteiraCredencial("Informe ao menos uma correção.")
    cred = credencial(carteira, cred_id)
    corpo = {
        "type": TIPO_SOLICITACAO,
        "credencial": cred,
        "disclosures": list(carteira.disclosures.get(cred_id, [])),
        "correcoes": dict(correcoes),
        "iat": int(time.time()),
    }
    carteira.registrar_evento(
        "retificacao_solicitada", credencial=cred_id, atributos=sorted(correcoes)
    )
    return {**corpo, "signature": carteira.par_de_chaves().assinar(sd.canonico(corpo))}
