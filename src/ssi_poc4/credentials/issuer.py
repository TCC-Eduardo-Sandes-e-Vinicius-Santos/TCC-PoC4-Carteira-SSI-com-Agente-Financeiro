"""Emissor (banco): credencial KYC no modelo W3C VC 2.0 com disclosures SD-JWT (US06).

Fluxo de :meth:`Emissor.emitir`:

1. valida e normaliza os dados (:func:`schema.montar_claims`): CPF, enums, data;
   calcula ``maior_de_18`` e **recusa menores** (US22); renda exata vira faixa;
2. gera uma disclosure ``[sal, nome, valor]`` por atributo, com sal de 16 bytes;
3. monta a credencial só com os digests (``_sd``, ordenados);
4. assina o hash canônico da credencial com a chave que controla o DID do banco;
5. ancora o hash em ``CredentialStatus`` (o contrato exige emissor confiável);
6. entrega credencial + disclosures ao titular e **descarta os sais**: o registro do
   emissor guarda só id, hash, DID do titular, datas e situação (PPSI 23.6).

Retificação (US21): o titular envia a credencial, as disclosures atuais e as
correções, tudo assinado com a chave da carteira. O banco confere que a credencial é
dele e está vigente, que as disclosures batem com os digests, revalida os dados
corrigidos, emite nova credencial e revoga a anterior.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from ssi_poc4 import paths
from ssi_poc4.chain.credenciais import Infraestrutura
from ssi_poc4.chain.did_registry import identidade_de
from ssi_poc4.credentials import schema, sd
from ssi_poc4.identity.did import did_de_chaves
from ssi_poc4.identity.keys import ParDeChaves, verificar_assinatura

CONTEXTO_VC2 = "https://www.w3.org/ns/credentials/v2"
TIPO_CREDENCIAL = "KYCFinanceiroCredential"
TIPO_PROVA = "PoC4Secp256k1Signature2026"
TIPO_STATUS = "PoC4CredentialStatus2026"
TIPO_SOLICITACAO = "PoC4SolicitacaoRetificacao2026"


class ErroEmissor(ValueError):
    """Pedido ao emissor recusado (credencial alheia, revogada, assinatura inválida...)."""


def iso(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def de_iso(texto: str) -> int:
    return int(
        datetime.strptime(texto, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    )


def validade_padrao_dias() -> int:
    try:
        config = yaml.safe_load(paths.config_file("retencao.yaml").read_text(encoding="utf-8"))
        return int(config["prazos_dias"]["credencial_validade"])
    except (OSError, KeyError, TypeError, ValueError):
        return 365


@dataclass
class CredencialEmitida:
    """O que o titular recebe: a credencial assinada e as disclosures (com os sais)."""

    credencial: dict[str, Any]
    disclosures: list[str]
    hash: str

    @property
    def id(self) -> str:
        return self.credencial["id"]

    def para_entrega(self) -> dict[str, Any]:
        return {"credencial": self.credencial, "disclosures": list(self.disclosures)}


@dataclass
class RegistroEmissao:
    """O que o emissor guarda: nada de valores, sais ou disclosures."""

    id: str
    hash: str
    titular: str
    emitida_em: int
    valida_ate: int
    situacao: str = "ativa"  # ativa | revogada | substituida
    substituida_por: str | None = None
    motivo: str | None = None


@dataclass
class Emissor:
    """Banco emissor. ``chave`` deve controlar hoje o DID ``did`` no ``DIDRegistry``."""

    chave: ParDeChaves
    infra: Infraestrutura
    did: str | None = None
    validade_dias: int = field(default_factory=validade_padrao_dias)
    relogio: Callable[[], int] | None = None
    arquivo: Path | None = None  # persistência opcional do registro de emissões
    emissoes: dict[str, RegistroEmissao] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.did = self.did or did_de_chaves(self.chave)
        if self.arquivo and Path(self.arquivo).is_file():
            dados = json.loads(Path(self.arquivo).read_text(encoding="utf-8"))
            self.emissoes = {h: RegistroEmissao(**r) for h, r in dados.items()}

    # -- utilidades --------------------------------------------------------
    def agora(self) -> int:
        return int(self.relogio() if self.relogio else self.infra.cliente.timestamp())

    def _persistir(self) -> None:
        if not self.arquivo:
            return
        destino = Path(self.arquivo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        dados = {h: r.__dict__ for h, r in self.emissoes.items()}
        destino.write_text(json.dumps(dados, indent=2) + "\n", encoding="utf-8")

    def _assinar(self, hash_cred: str) -> str:
        return self.chave.assinar(bytes.fromhex(hash_cred[2:]))

    # -- emissão -----------------------------------------------------------
    def emitir(self, titular_did: str, dados: Mapping[str, Any]) -> CredencialEmitida:
        """Valida, assina, ancora e devolve a credencial. Levanta ``ErroValidacao``."""
        identidade_de(titular_did)  # DID bem formado
        agora = self.agora()
        referencia = datetime.fromtimestamp(agora, timezone.utc).date()
        claims = schema.montar_claims(dados, referencia)

        disclosures = [sd.criar_disclosure(nome, claims[nome]) for nome in schema.ATRIBUTOS]
        valida_ate = int(
            (datetime.fromtimestamp(agora, timezone.utc) + timedelta(days=self.validade_dias))
            .replace(microsecond=0)
            .timestamp()
        )
        credencial: dict[str, Any] = {
            "@context": [CONTEXTO_VC2],
            "type": ["VerifiableCredential", TIPO_CREDENCIAL],
            "id": f"urn:uuid:{uuid.uuid4()}",
            "issuer": self.did,
            "holder": titular_did,
            "validFrom": iso(agora),
            "validUntil": iso(valida_ate),
            "credentialSubject": {"id": titular_did},
            "credentialStatus": {
                "id": f"eip155:{self.infra.cliente.chain_id}:{self.infra.status.endereco}",
                "type": TIPO_STATUS,
            },
            "_sd_alg": sd.ALGORITMO,
            "_sd": sorted(sd.digest(d) for d in disclosures),
        }
        hash_cred = sd.hash_credencial(credencial)
        credencial["proof"] = {
            "type": TIPO_PROVA,
            "created": iso(agora),
            "verificationMethod": f"{self.did}#controller",
            "proofPurpose": "assertionMethod",
            "signature": self._assinar(hash_cred),
        }
        self.infra.status.ancorar(self.did, hash_cred, valida_ate, self.chave)

        self.emissoes[hash_cred] = RegistroEmissao(
            id=credencial["id"],
            hash=hash_cred,
            titular=titular_did,
            emitida_em=agora,
            valida_ate=valida_ate,
        )
        self._persistir()
        # Os sais só existem dentro de `disclosures`, que vão ao titular e não ficam aqui.
        return CredencialEmitida(credencial, disclosures, hash_cred)

    # -- revogação ---------------------------------------------------------
    def revogar(self, hash_cred: str, motivo: str = "revogada pelo emissor") -> None:
        self.infra.status.revogar(hash_cred, self.chave)
        registro = self.emissoes.get(hash_cred)
        if registro:
            registro.situacao = "revogada" if registro.situacao == "ativa" else registro.situacao
            registro.motivo = motivo
            self._persistir()

    # -- retificação (US21) ------------------------------------------------
    def reemitir(self, solicitacao: Mapping[str, Any]) -> CredencialEmitida:
        """Reemissão sem correções (ex.: chave do titular comprometida, incidente C1):
        mesmas validações da retificação, nova credencial e revogação da anterior."""
        return self.retificar(solicitacao, reemissao=True)

    def retificar(
        self, solicitacao: Mapping[str, Any], *, reemissao: bool = False
    ) -> CredencialEmitida:
        """Atende uma solicitação de correção criada pela carteira do titular.

        Valida a solicitação e os novos valores (``ErroValidacao`` com mensagem
        clara), emite a nova credencial e revoga a anterior em ``CredentialStatus``.
        """
        credencial = solicitacao.get("credencial") or {}
        disclosures = list(solicitacao.get("disclosures") or [])
        correcoes = dict(solicitacao.get("correcoes") or {})
        if solicitacao.get("type") != TIPO_SOLICITACAO or (not correcoes and not reemissao):
            raise ErroEmissor("Solicitação de retificação mal formada ou sem correções.")

        hash_antigo = sd.hash_credencial(credencial)
        if credencial.get("issuer") != self.did:
            raise ErroEmissor("A credencial não foi emitida por este banco.")
        estado = self.infra.status.estado(hash_antigo)
        if not estado.ancorada or estado.revogada:
            raise ErroEmissor("A credencial não está vigente (não ancorada ou já revogada).")
        assinatura = (credencial.get("proof") or {}).get("signature", "")
        if not verificar_assinatura(bytes.fromhex(hash_antigo[2:]), assinatura, estado.assinante):
            raise ErroEmissor("Assinatura da credencial não confere.")

        # O pedido deve vir do titular: assinatura com a chave que controla o DID dele.
        titular = credencial.get("holder", "")
        dono = self.infra.registro_did.dono(titular)
        corpo = {k: v for k, v in solicitacao.items() if k != "signature"}
        if dono is None or not verificar_assinatura(
            sd.canonico(corpo), solicitacao.get("signature", ""), dono
        ):
            raise ErroEmissor("A solicitação não foi assinada pelo titular da credencial.")

        atuais: dict[str, Any] = {}
        for disclosure in disclosures:
            if sd.digest(disclosure) not in credencial.get("_sd", []):
                raise ErroEmissor("Uma disclosure enviada não pertence à credencial.")
            _, nome, valor = sd.ler_disclosure(disclosure)
            atuais[nome] = valor
        faltando = [n for n in schema.ATRIBUTOS if n not in atuais]
        if faltando:
            raise ErroEmissor(
                "Para reemitir, envie as disclosures de todos os atributos (faltam: "
                + ", ".join(faltando)
                + ")."
            )

        novos = {**atuais}
        for nome, valor in correcoes.items():
            if nome == "renda_mensal":
                novos["renda_faixa"] = schema.faixa_de_renda(valor)
                continue
            novos[nome] = schema.converter_valor(nome, valor)
        if "data_nascimento" in correcoes and "maior_de_18" not in correcoes:
            novos.pop("maior_de_18", None)  # o emissor recalcula a partir da nova data

        nova = self.emitir(titular, novos)  # revalida tudo (CPF, enums, coerência, US22)
        self.revogar(
            hash_antigo,
            motivo="substituída por reemissão" if reemissao else "substituída por retificação",
        )
        registro = self.emissoes.get(hash_antigo)
        if registro:
            registro.situacao = "substituida"
            registro.substituida_por = nova.id
            self._persistir()
        return nova
