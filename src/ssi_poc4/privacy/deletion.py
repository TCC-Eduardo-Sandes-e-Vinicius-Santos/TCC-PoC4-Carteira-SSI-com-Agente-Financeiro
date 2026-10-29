"""Eliminação da identidade e dos dados locais (US20, PPSI 23.7).

Executa, nesta ordem, os passos de
``docs/conformidade/retencao-eliminacao-e-direitos-do-titular.md`` (seção 2.1):

1. confirmar a intenção com senha **e** TOTP (abre a carteira);
2. revogar os consentimentos vigentes: com ``consentimentos`` (``ConsentRegistry``,
   Épico 3), cada revogação é assinada pelo titular e registrada na cadeia; sem ele,
   os recibos locais são só marcados como revogados;
3. desativar o DID na cadeia (``DIDRegistry.deactivate``);
4. sobrescrever e remover o arquivo da carteira (chaves, *disclosures*, *vault*
   e histórico ficam todos nele) e os demais arquivos locais do titular;
5. gerar o **comprovante de eliminação** sem dado pessoal: hash do DID, data,
   operações executadas e a transação de desativação;
6. notificar o verificador simulado (*callback*, Épico 3) para expurgar dados.

Se a desativação falhar (por exemplo, a chave da carteira não é mais a dona do
DID), nada é apagado: a eliminação não deixa a identidade "meio removida".
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ssi_poc4 import paths
from ssi_poc4.chain.did_registry import RegistroDID
from ssi_poc4.identity.wallet_store import (
    SessaoCarteira,
    agora_utc,
    apagar_com_sobrescrita,
    caminho_padrao,
)

TIPO_COMPROVANTE = "ComprovanteEliminacao"
PASTA_COMPROVANTES = "comprovantes"
# Arquivos locais do titular fora do arquivo da carteira (épicos seguintes), se existirem.
ARQUIVOS_LOCAIS = ("vault.enc.json", "historico.jsonl", "disclosures.enc.json", "chroma-sessao")

RevogarConsentimentos = Callable[[SessaoCarteira], int]
NotificarVerificador = Callable[[str], None]


class ErroEliminacao(RuntimeError):
    """A eliminação não pôde ser concluída; nenhum dado local foi apagado."""


@dataclass
class ComprovanteEliminacao:
    """Evidência da eliminação. Não contém DID, endereço, chave nem atributo."""

    did_sha256: str
    data: str
    operacoes: list[str]
    rede: str
    tx_desativacao: str | None
    retencao_dias: int
    tipo: str = TIPO_COMPROVANTE
    versao: int = 1
    id: str = field(default_factory=lambda: f"urn:uuid:{uuid.uuid4()}")

    def para_dict(self) -> dict[str, Any]:
        return asdict(self)


def hash_do_did(did: str) -> str:
    return hashlib.sha256(did.encode("utf-8")).hexdigest()


def _retencao_comprovante_dias() -> int:
    try:
        config = yaml.safe_load(paths.config_file("retencao.yaml").read_text(encoding="utf-8"))
        return int(config["prazos_dias"]["comprovante_eliminacao"])
    except (OSError, KeyError, TypeError, ValueError):
        return 1825


def _revogar_recibos_locais(sessao: SessaoCarteira) -> int:
    n = 0
    for recibo in sessao.carteira.consentimentos:
        if recibo.get("status", "vigente") == "vigente":
            recibo["status"] = "revogado"
            recibo["revogado_em"] = agora_utc()
            n += 1
    return n


def excluir_identidade(
    senha: str,
    codigo_totp: str,
    registro: RegistroDID,
    *,
    caminho: Path | None = None,
    revogar_consentimentos: RevogarConsentimentos | None = None,
    notificar_verificador: NotificarVerificador | None = None,
    pasta_comprovantes: Path | None = None,
    consentimentos: Any = None,
) -> tuple[ComprovanteEliminacao, Path]:
    """Elimina a identidade do titular. Devolve o comprovante e onde foi gravado.

    Exige senha e TOTP (lança ``SenhaIncorreta``/``TOTPInvalido`` sem apagar nada).
    """
    caminho = Path(caminho or caminho_padrao())
    sessao = SessaoCarteira.abrir(senha, codigo_totp, caminho)  # passo 1
    carteira = sessao.carteira
    did = carteira.did
    operacoes: list[str] = ["autenticacao_senha_totp"]

    # Pré-condição: a chave da carteira ainda controla o DID (senão, nada é alterado).
    estado = registro.estado(did)
    if not estado.desativado and estado.dono != carteira.endereco_controlador:
        raise ErroEliminacao(
            "A chave desta carteira não controla mais o DID; a desativação não é possível. "
            "Nada foi apagado."
        )

    # Passo 2: consentimentos
    if revogar_consentimentos is None and consentimentos is not None:
        # Épico 3: revogação assinada pelo titular e registrada no ConsentRegistry.
        from ssi_poc4.consent import recibos

        def revogar_consentimentos(s: SessaoCarteira) -> int:
            return recibos.revogar_todos(s.carteira, consentimentos)

    revogados = (revogar_consentimentos or _revogar_recibos_locais)(sessao)
    operacoes.append(f"consentimentos_revogados:{revogados}")

    # Passo 3: desativar o DID (antes de apagar qualquer coisa)
    tx_desativacao = None
    if estado.desativado:
        operacoes.append("did_ja_desativado")
    else:
        tx_desativacao = registro.desativar(did, carteira.par_de_chaves())
        operacoes.append("did_desativado")

    # Passo 4: dados locais
    sessao.fechar()
    apagar_com_sobrescrita(caminho)
    operacoes.append("carteira_sobrescrita_e_removida")
    operacoes.append("chaves_disclosures_vault_historico_removidos")
    for nome in ARQUIVOS_LOCAIS:
        alvo = caminho.parent / nome
        if alvo.is_file() and apagar_com_sobrescrita(alvo):
            operacoes.append(f"removido:{nome}")

    # Passo 6: verificador simulado (Épico 3)
    if notificar_verificador is not None:
        notificar_verificador(hash_do_did(did))
        operacoes.append("verificador_notificado")

    # Passo 5: comprovante sem dado pessoal
    comprovante = ComprovanteEliminacao(
        did_sha256=hash_do_did(did),
        data=agora_utc(),
        operacoes=operacoes,
        rede=f"eip155:{registro.cliente.chain_id}",
        tx_desativacao=tx_desativacao,
        retencao_dias=_retencao_comprovante_dias(),
    )
    pasta = Path(pasta_comprovantes or paths.data_dir() / PASTA_COMPROVANTES)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"eliminacao-{comprovante.data.replace(':', '')}-{secrets.token_hex(3)}.json"
    destino.write_text(
        json.dumps(comprovante.para_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return comprovante, destino
