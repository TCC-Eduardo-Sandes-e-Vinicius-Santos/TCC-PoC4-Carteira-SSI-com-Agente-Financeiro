"""Ambiente isolado para as métricas de avaliação (consentimento e minimização).

Cada ambiente é uma cadeia ``eth-tester`` em memória com os cinco contratos, um banco
emissor confiável, a fintech verificadora e uma carteira com a credencial KYC
sintética, numa pasta temporária. Nada toca a cadeia nem a carteira da demonstração.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ssi_poc4 import paths
from ssi_poc4.chain.client import ClienteCadeia, conectar
from ssi_poc4.chain.compile import compile_contracts
from ssi_poc4.chain.deploy import obter_infraestrutura
from ssi_poc4.consent import aviso, recibos
from ssi_poc4.credentials import holder
from ssi_poc4.credentials.issuer import CredencialEmitida, Emissor
from ssi_poc4.credentials.verifier import Verificador
from ssi_poc4.identity.keys import gerar_par_de_chaves
from ssi_poc4.identity.wallet_store import ParametrosScrypt, SessaoCarteira

SENHA = "Metricas-PoC4#2026"
DIA = 86400
# Titular sintético (CPF fictício com DV válido); a renda exata nunca entra na credencial.
DADOS_SINTETICOS = {
    "nome_completo": "Titular Sintético das Métricas",
    "cpf": "529.982.247-25",
    "data_nascimento": "1988-03-09",
    "renda_mensal": 6100,
    "restricao_cadastral": False,
    "score_faixa": "medio",
}


@dataclass
class Ambiente:
    infra: Any
    banco: Emissor
    fintech: Verificador
    sessao: SessaoCarteira
    credencial: CredencialEmitida
    pasta: Path

    @property
    def carteira(self):
        return self.sessao.carteira

    def agora(self) -> int:
        return self.infra.cliente.timestamp()

    def pedido(self, atributos, finalidade: str, dias: int = 30, verificador=None) -> dict:
        return (
            (verificador or self.fintech)
            .criar_pedido(list(atributos), finalidade, dias)
            .para_dict()
        )

    def consentir(self, pedido: dict, atributos=None) -> dict:
        return recibos.consentir(
            self.carteira,
            pedido,
            list(atributos or pedido["atributos"]),
            registro=self.infra.consentimentos,
            agora=self.agora(),
        )

    def apresentar(self, pedido: dict, recibo: dict, atributos=None) -> dict:
        return holder.criar_apresentacao(
            self.carteira,
            self.credencial.id,
            list(atributos or pedido["atributos"]),
            pedido,
            recibo,
            agora=self.agora(),
        )

    def fluxo(self, atributos, finalidade: str, dias: int = 30, verificador=None):
        """Pedido -> consentimento -> apresentação -> verificação (registra no ConsentRegistry)."""
        verificador = verificador or self.fintech
        pedido = self.pedido(atributos, finalidade, dias, verificador)
        recibo = self.consentir(pedido)
        apresentacao = self.apresentar(pedido, recibo)
        return recibo, apresentacao, verificador.verificar(apresentacao)


def artefatos_compilados(pasta: Path) -> Path | None:
    """Usa build/contracts (ou SSI_CONTRACTS_ARTIFACTS) se houver; senão, compila em ``pasta``."""
    manifesto = paths.artifacts_dir() / "manifest.json"
    if manifesto.is_file():
        nomes = set(json.loads(manifesto.read_text(encoding="utf-8")).get("contracts", []))
        if {"ConsentRegistry", "AuditLog", "CredentialStatus", "DIDRegistry"} <= nomes:
            return None
    destino = pasta / "contracts"
    if not (destino / "manifest.json").is_file():
        compile_contracts(paths.contracts_dir(), destino)
    return destino


def montar(pasta: Path, artefatos: Path | None = None) -> Ambiente:
    pasta.mkdir(parents=True, exist_ok=True)
    infra = obter_infraestrutura(ClienteCadeia(conectar("eth-tester")), artefatos=artefatos)
    banco = Emissor(gerar_par_de_chaves(), infra)
    infra.emissores.incluir(banco.did)
    fintech = Verificador(gerar_par_de_chaves(), infra)
    sessao = SessaoCarteira.criar(
        SENHA, pasta / "carteira.enc.json", params=ParametrosScrypt(log2_n=12)
    )
    aviso.aceitar(sessao.carteira)
    credencial = banco.emitir(sessao.carteira.did, DADOS_SINTETICOS)
    holder.armazenar_credencial(sessao, credencial)
    return Ambiente(infra, banco, fintech, sessao, credencial, pasta)
