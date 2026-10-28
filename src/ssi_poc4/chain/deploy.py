"""Implantação dos contratos a partir dos artefatos compilados (ABI + bytecode).

Uso::

    python -m ssi_poc4.chain.deploy   # implanta (ou reaproveita) os cinco contratos

Com ``SSI_CHAIN_BACKEND=rpc`` o endereço implantado é guardado em
``$SSI_DATA_DIR/implantacoes.json`` (por ``chainId``) e reaproveitado enquanto
houver código naquele endereço, o que mantém carteira e cadeia coerentes entre
reinícios. ``SSI_DID_REGISTRY_ADDRESS`` força um endereço já implantado.

Atrasos do ``DIDRegistry`` (segundos): ``SSI_OWNER_DELAY`` (padrão 48 h) e
``SSI_RECOVERY_DELAY`` (padrão 24 h).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from eth_utils import to_checksum_address

from ssi_poc4 import paths
from ssi_poc4.chain.client import Assinante, ClienteCadeia, ErroCadeia
from ssi_poc4.chain.compile import load_artifact

OWNER_DELAY_PADRAO = 48 * 3600
RECOVERY_DELAY_PADRAO = 24 * 3600
ARQUIVO_IMPLANTACOES = "implantacoes.json"


def implantar(
    cliente: ClienteCadeia,
    nome: str,
    *args: Any,
    remetente: Assinante | None = None,
    artefatos: Path | None = None,
):
    """Implanta ``nome`` com os argumentos do construtor e devolve o ``Contract``."""
    artefato = load_artifact(nome, artefatos)
    fabrica = cliente.w3.eth.contract(abi=artefato["abi"], bytecode=artefato["bytecode"])
    recibo = cliente.enviar(
        fabrica.constructor(*args), remetente or cliente.conta_de_teste(0), artefato["abi"]
    )
    return cliente.w3.eth.contract(address=recibo["contractAddress"], abi=artefato["abi"])


def contrato_em(cliente: ClienteCadeia, nome: str, endereco: str, artefatos: Path | None = None):
    artefato = load_artifact(nome, artefatos)
    return cliente.w3.eth.contract(address=to_checksum_address(endereco), abi=artefato["abi"])


def atrasos_do_ambiente() -> tuple[int, int]:
    return (
        int(os.environ.get("SSI_OWNER_DELAY", OWNER_DELAY_PADRAO)),
        int(os.environ.get("SSI_RECOVERY_DELAY", RECOVERY_DELAY_PADRAO)),
    )


def _registro_implantacoes() -> Path:
    return paths.data_dir() / ARQUIVO_IMPLANTACOES


def _ler_implantacoes() -> dict[str, dict[str, str]]:
    arquivo = _registro_implantacoes()
    if not arquivo.is_file():
        return {}
    return json.loads(arquivo.read_text(encoding="utf-8"))


def _gravar_implantacao(chain_id: int, nome: str, endereco: str) -> None:
    dados = _ler_implantacoes()
    dados.setdefault(str(chain_id), {})[nome] = endereco
    arquivo = _registro_implantacoes()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps(dados, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def obter_did_registry(
    cliente: ClienteCadeia,
    *,
    owner_delay: int | None = None,
    recovery_delay: int | None = None,
    artefatos: Path | None = None,
):
    """``RegistroDID`` pronto para uso: reaproveita a implantação ou implanta um novo."""
    from ssi_poc4.chain.did_registry import RegistroDID

    nome = "DIDRegistry"
    fixo = os.environ.get("SSI_DID_REGISTRY_ADDRESS")
    if fixo:
        return RegistroDID(cliente, contrato_em(cliente, nome, fixo, artefatos))

    if not cliente.eh_eth_tester:
        salvo = _ler_implantacoes().get(str(cliente.chain_id), {}).get(nome)
        if salvo and cliente.w3.eth.get_code(to_checksum_address(salvo)):
            return RegistroDID(cliente, contrato_em(cliente, nome, salvo, artefatos))

    padrao_owner, padrao_recovery = atrasos_do_ambiente()
    contrato = implantar(
        cliente,
        nome,
        padrao_owner if owner_delay is None else owner_delay,
        padrao_recovery if recovery_delay is None else recovery_delay,
        artefatos=artefatos,
    )
    if not cliente.eh_eth_tester:
        _gravar_implantacao(cliente.chain_id, nome, contrato.address)
    return RegistroDID(cliente, contrato)


def _salvo_valido(cliente: ClienteCadeia, nome: str) -> str | None:
    salvo = _ler_implantacoes().get(str(cliente.chain_id), {}).get(nome)
    if salvo and cliente.w3.eth.get_code(to_checksum_address(salvo)):
        return to_checksum_address(salvo)
    return None


def obter_infraestrutura(
    cliente: ClienteCadeia,
    *,
    owner_delay: int | None = None,
    recovery_delay: int | None = None,
    artefatos: Path | None = None,
):
    """``DIDRegistry``, ``IssuerRegistry``, ``CredentialStatus``, ``ConsentRegistry`` e
    ``AuditLog`` ligados entre si.

    Com nó persistente, reaproveita as implantações salvas enquanto o
    ``CredentialStatus`` apontar para os mesmos registros; senão, reimplanta o que
    for preciso. O administrador do ``IssuerRegistry`` é a conta que implanta
    (conta de desenvolvimento do nó: papel de regulador simulado).
    """
    from ssi_poc4.chain.consentimento import LogAuditoria, RegistroConsentimentos
    from ssi_poc4.chain.credenciais import Infraestrutura, RegistroEmissores, StatusCredenciais

    registro = obter_did_registry(
        cliente, owner_delay=owner_delay, recovery_delay=recovery_delay, artefatos=artefatos
    )
    persistente = not cliente.eh_eth_tester

    endereco = _salvo_valido(cliente, "IssuerRegistry") if persistente else None
    if endereco:
        emissores = contrato_em(cliente, "IssuerRegistry", endereco, artefatos)
    else:
        emissores = implantar(cliente, "IssuerRegistry", artefatos=artefatos)
        if persistente:
            _gravar_implantacao(cliente.chain_id, "IssuerRegistry", emissores.address)

    endereco = _salvo_valido(cliente, "CredentialStatus") if persistente else None
    status = contrato_em(cliente, "CredentialStatus", endereco, artefatos) if endereco else None
    if status is None or (
        status.functions.dids().call() != registro.endereco
        or status.functions.issuers().call() != emissores.address
    ):
        status = implantar(
            cliente, "CredentialStatus", emissores.address, registro.endereco, artefatos=artefatos
        )
        if persistente:
            _gravar_implantacao(cliente.chain_id, "CredentialStatus", status.address)

    endereco = _salvo_valido(cliente, "ConsentRegistry") if persistente else None
    consent = contrato_em(cliente, "ConsentRegistry", endereco, artefatos) if endereco else None
    if consent is None or consent.functions.dids().call() != registro.endereco:
        consent = implantar(cliente, "ConsentRegistry", registro.endereco, artefatos=artefatos)
        if persistente:
            _gravar_implantacao(cliente.chain_id, "ConsentRegistry", consent.address)

    endereco = _salvo_valido(cliente, "AuditLog") if persistente else None
    if endereco:
        auditoria = contrato_em(cliente, "AuditLog", endereco, artefatos)
    else:
        auditoria = implantar(cliente, "AuditLog", artefatos=artefatos)
        if persistente:
            _gravar_implantacao(cliente.chain_id, "AuditLog", auditoria.address)

    return Infraestrutura(
        registro_did=registro,
        emissores=RegistroEmissores(cliente, emissores),
        status=StatusCredenciais(cliente, status),
        consentimentos=RegistroConsentimentos(cliente, consent),
        auditoria=LogAuditoria(cliente, auditoria),
    )


def main() -> int:
    try:
        infra = obter_infraestrutura(ClienteCadeia.do_ambiente())
    except (ErroCadeia, FileNotFoundError) as exc:
        print(f"Falha na implantação: {exc}", file=sys.stderr)
        return 1
    registro = infra.registro_did
    print(
        f"DIDRegistry em {registro.endereco} (chainId {registro.cliente.chain_id}, "
        f"OWNER_DELAY={registro.owner_delay}s, RECOVERY_DELAY={registro.recovery_delay}s)"
    )
    print(f"IssuerRegistry em {infra.emissores.endereco}")
    print(f"CredentialStatus em {infra.status.endereco}")
    print(f"ConsentRegistry em {infra.consentimentos.endereco}")
    print(f"AuditLog em {infra.auditoria.endereco}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
