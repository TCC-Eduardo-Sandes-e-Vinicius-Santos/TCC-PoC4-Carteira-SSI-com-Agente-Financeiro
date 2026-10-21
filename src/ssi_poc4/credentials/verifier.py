"""Verificador (fintech): pede atributos e valida a apresentação (US08).

:meth:`Verificador.criar_pedido` gera um *challenge* (nonce) de uso único, com prazo,
ligado aos atributos e à finalidade. :meth:`Verificador.verificar` nunca levanta
exceção por apresentação inválida: devolve :class:`ResultadoVerificacao` com o
motivo da recusa. Passos, na ordem:

1. **formato** da apresentação e da credencial (W3C VC 2.0);
2. **challenge**: emitido por este verificador, ainda não usado, no prazo e
   endereçado a ele (``aud``). É consumido na primeira tentativa, válida ou não;
3. **assinatura do emissor** sobre o hash canônico, conferida contra a chave que
   ancorou a credencial em ``CredentialStatus`` (credencial não ancorada é recusada);
4. **emissor registrado** no ``IssuerRegistry``;
5. **validade** (``validFrom``/``validUntil``);
6. **revogação** em ``CredentialStatus``;
7. **disclosures**: cada digest está em ``_sd``, sem repetição de atributo;
8. **consentimento**: só atributos pedidos, para a finalidade do pedido; e, se
   configurada, a consulta ao ``ConsentRegistry`` (Épico 3);
9. **titular**: assinatura do vínculo pela chave que controla hoje o DID do titular,
   que deve estar ativo.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ssi_poc4.chain.credenciais import Infraestrutura
from ssi_poc4.chain.did_registry import identidade_de
from ssi_poc4.credentials import schema, sd
from ssi_poc4.credentials.holder import TIPO_APRESENTACAO
from ssi_poc4.credentials.issuer import CONTEXTO_VC2, TIPO_CREDENCIAL, TIPO_PROVA, de_iso
from ssi_poc4.identity.did import DIDInvalido, did_de_chaves
from ssi_poc4.identity.keys import ParDeChaves, verificar_assinatura

PRAZO_PEDIDO = 300  # segundos de validade do challenge

# Códigos de recusa (estáveis, usados nos testes e na interface)
FORMATO = "formato"
CHALLENGE = "challenge"
ASSINATURA_EMISSOR = "assinatura_emissor"
EMISSOR_NAO_REGISTRADO = "emissor_nao_registrado"
VALIDADE = "validade"
REVOGADA = "revogada"
DISCLOSURE = "disclosure"
CONSENTIMENTO = "consentimento"
TITULAR = "titular"

# Consulta extra de consentimento (Épico 3): devolve None se vigente, ou o motivo da recusa.
ConsultaConsentimento = Callable[[Mapping[str, Any], "Pedido"], "str | None"]


class Recusa(Exception):
    def __init__(self, codigo: str, motivo: str) -> None:
        self.codigo = codigo
        self.motivo = motivo
        super().__init__(motivo)


@dataclass(frozen=True)
class Pedido:
    id: str
    verificador: str
    atributos: tuple[str, ...]
    finalidade: str
    nonce: str
    criado_em: int
    expira_em: int

    def para_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "verificador": self.verificador,
            "atributos": list(self.atributos),
            "finalidade": self.finalidade,
            "nonce": self.nonce,
            "criado_em": self.criado_em,
            "expira_em": self.expira_em,
        }


@dataclass
class ResultadoVerificacao:
    valido: bool
    codigo: str | None = None
    motivo: str | None = None
    atributos: dict[str, Any] = field(default_factory=dict)
    emissor: str | None = None
    titular: str | None = None
    hash_credencial: str | None = None
    etapas: list[str] = field(default_factory=list)


@dataclass
class Verificador:
    chave: ParDeChaves
    infra: Infraestrutura
    did: str | None = None
    prazo_pedido: int = PRAZO_PEDIDO
    relogio: Callable[[], int] | None = None
    consulta_consentimento: ConsultaConsentimento | None = None
    _pendentes: dict[str, Pedido] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.did = self.did or did_de_chaves(self.chave)

    def agora(self) -> int:
        return int(self.relogio() if self.relogio else self.infra.cliente.timestamp())

    # -- pedido ------------------------------------------------------------
    def criar_pedido(self, atributos: Iterable[str], finalidade: str) -> Pedido:
        atributos = tuple(dict.fromkeys(atributos))
        if not atributos:
            raise ValueError("Peça ao menos um atributo.")
        fora = [a for a in atributos if a not in schema.ATRIBUTOS]
        if fora:
            raise ValueError(f"Atributos fora do esquema: {', '.join(fora)}")
        if not finalidade.strip():
            raise ValueError("Informe a finalidade do pedido.")
        agora = self.agora()
        pedido = Pedido(
            id=f"urn:uuid:{secrets.token_hex(16)}",
            verificador=self.did,
            atributos=atributos,
            finalidade=finalidade.strip(),
            nonce=sd.b64url(secrets.token_bytes(32)),
            criado_em=agora,
            expira_em=agora + self.prazo_pedido,
        )
        self._pendentes[pedido.nonce] = pedido
        return pedido

    # -- verificação -------------------------------------------------------
    def verificar(self, apresentacao: Mapping[str, Any]) -> ResultadoVerificacao:
        resultado = ResultadoVerificacao(valido=False)
        try:
            self._verificar(apresentacao, resultado)
        except Recusa as recusa:
            resultado.codigo, resultado.motivo = recusa.codigo, recusa.motivo
            resultado.atributos = {}
            return resultado
        resultado.valido = True
        return resultado

    def _verificar(self, ap: Mapping[str, Any], r: ResultadoVerificacao) -> None:
        # 1. Formato
        if not isinstance(ap, Mapping) or ap.get("type") != TIPO_APRESENTACAO:
            raise Recusa(FORMATO, "Apresentação em formato desconhecido.")
        cred, disclosures, vinculo = ap.get("credencial"), ap.get("disclosures"), ap.get("vinculo")
        if not (
            isinstance(cred, Mapping)
            and isinstance(disclosures, list)
            and isinstance(vinculo, Mapping)
        ):
            raise Recusa(FORMATO, "A apresentação deve ter credencial, disclosures e vínculo.")
        exigidos = (
            "@context",
            "type",
            "id",
            "issuer",
            "holder",
            "validFrom",
            "validUntil",
            "_sd",
            "proof",
        )
        faltando = [c for c in exigidos if c not in cred]
        if faltando:
            raise Recusa(FORMATO, f"Credencial sem os campos: {', '.join(faltando)}.")
        if CONTEXTO_VC2 not in cred["@context"] or TIPO_CREDENCIAL not in cred["type"]:
            raise Recusa(FORMATO, "A credencial não é uma KYCFinanceiroCredential W3C VC 2.0.")
        if cred.get("_sd_alg", sd.ALGORITMO) != sd.ALGORITMO:
            raise Recusa(FORMATO, "Algoritmo de digest não suportado.")
        try:
            emissor = identidade_de(cred["issuer"])
            titular_id = identidade_de(cred["holder"])
        except (DIDInvalido, ValueError) as exc:
            raise Recusa(FORMATO, "Emissor ou titular com DID inválido.") from exc
        r.emissor, r.titular = cred["issuer"], cred["holder"]
        r.etapas.append(FORMATO)

        # 2. Challenge (consumido já na primeira tentativa: impede reutilização)
        pedido = self._pendentes.pop(str(vinculo.get("nonce", "")), None)
        if pedido is None:
            raise Recusa(
                CHALLENGE, "Challenge desconhecido ou já utilizado (possível reutilização)."
            )
        if self.agora() > pedido.expira_em:
            raise Recusa(CHALLENGE, "Challenge expirado: peça uma nova apresentação.")
        if vinculo.get("aud") != self.did:
            raise Recusa(CHALLENGE, "A apresentação foi feita para outro verificador.")
        r.etapas.append(CHALLENGE)

        # 3. Assinatura do emissor (contra a chave que ancorou o hash)
        hash_cred = sd.hash_credencial(dict(cred))
        r.hash_credencial = hash_cred
        estado = self.infra.status.estado(hash_cred)
        if not estado.ancorada:
            raise Recusa(
                ASSINATURA_EMISSOR,
                "Credencial não ancorada em CredentialStatus (adulterada ou não emitida).",
            )
        prova = cred["proof"]
        if (
            prova.get("type") != TIPO_PROVA
            or estado.emissor != emissor
            or not verificar_assinatura(
                bytes.fromhex(hash_cred[2:]), prova.get("signature", ""), estado.assinante
            )
        ):
            raise Recusa(ASSINATURA_EMISSOR, "Assinatura do emissor inválida.")
        r.etapas.append(ASSINATURA_EMISSOR)

        # 4. Emissor registrado
        if not self.infra.emissores.confiavel(emissor):
            raise Recusa(EMISSOR_NAO_REGISTRADO, "O emissor não consta no IssuerRegistry.")
        r.etapas.append(EMISSOR_NAO_REGISTRADO)

        # 5. Validade
        agora = self.agora()
        try:
            inicio, fim = de_iso(cred["validFrom"]), de_iso(cred["validUntil"])
        except (TypeError, ValueError) as exc:
            raise Recusa(VALIDADE, "Datas de validade mal formadas.") from exc
        if agora < inicio:
            raise Recusa(VALIDADE, "A credencial ainda não é válida.")
        if agora > fim or agora > estado.valida_ate:
            raise Recusa(VALIDADE, "A credencial expirou.")
        r.etapas.append(VALIDADE)

        # 6. Revogação
        if estado.revogada:
            raise Recusa(REVOGADA, "A credencial foi revogada pelo emissor.")
        r.etapas.append(REVOGADA)

        # 7. Disclosures
        digests = set(cred["_sd"])
        atributos: dict[str, Any] = {}
        for disclosure in disclosures:
            if not isinstance(disclosure, str) or sd.digest(disclosure) not in digests:
                raise Recusa(
                    DISCLOSURE, "Disclosure não corresponde a nenhum digest da credencial."
                )
            try:
                _, nome, valor = sd.ler_disclosure(disclosure)
            except ValueError as exc:
                raise Recusa(DISCLOSURE, f"Disclosure mal formada: {exc}") from exc
            if nome in atributos:
                raise Recusa(DISCLOSURE, f"Atributo {nome!r} revelado mais de uma vez.")
            atributos[nome] = valor
        if not atributos:
            raise Recusa(DISCLOSURE, "Nenhum atributo revelado.")
        r.etapas.append(DISCLOSURE)

        # 8. Consentimento
        excedentes = sorted(set(atributos) - set(pedido.atributos))
        if excedentes:
            raise Recusa(CONSENTIMENTO, f"Atributos não solicitados: {', '.join(excedentes)}.")
        if vinculo.get("finalidade") != pedido.finalidade:
            raise Recusa(CONSENTIMENTO, "Finalidade diferente da do pedido.")
        if self.consulta_consentimento is not None:
            motivo = self.consulta_consentimento(ap, pedido)
            if motivo:
                raise Recusa(CONSENTIMENTO, motivo)
        r.etapas.append(CONSENTIMENTO)

        # 9. Titular (chave que controla hoje o DID; DID ativo)
        if vinculo.get("holder") != cred["holder"]:
            raise Recusa(TITULAR, "O vínculo é de outro titular.")
        if vinculo.get("sd_hash") != sd.hash_apresentacao(hash_cred, list(disclosures)):
            raise Recusa(TITULAR, "O vínculo não corresponde às disclosures apresentadas.")
        dono = self.infra.registro_did.dono(titular_id)
        if dono is None:
            raise Recusa(TITULAR, "O DID do titular está desativado.")
        corpo = {k: v for k, v in vinculo.items() if k != "signature"}
        if not verificar_assinatura(sd.canonico(corpo), vinculo.get("signature", ""), dono):
            raise Recusa(TITULAR, "Assinatura do titular sobre o challenge inválida.")
        r.etapas.append(TITULAR)
        r.atributos = atributos
