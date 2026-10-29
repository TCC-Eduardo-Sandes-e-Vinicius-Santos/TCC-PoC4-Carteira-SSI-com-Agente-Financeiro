"""Simulação de incidentes com dados pessoais (US26, PPSI 20.1 e 25.8).

Uso::

    python -m ssi_poc4.incident.drill --cenario C1      # ou C3, C4, todos
    python -m ssi_poc4.incident.drill --cenario todos --saida ./incidentes

Cada cenário monta um ambiente **isolado** (cadeia ``eth-tester`` em memória, carteira
temporária, banco e fintech simulados, dados sintéticos), provoca o incidente, executa
a contenção técnica descrita em ``docs/conformidade/gestao-de-incidentes.md`` com os
componentes reais da PoC e confere o resultado. Gera:

- um **registro do incidente** em JSON, sem dado pessoal (nem DIDs, endereços ou
  hashes): cenário, gravidade, categorias de dados, quantidade de titulares, medidas,
  verificações, decisão de comunicar e prazos (art. 48 da LGPD; Res. CD/ANPD 15/2024);
- um **rascunho de comunicação** ao titular, no modelo da seção 5 do plano.

Cenários: C1 (chave do titular comprometida), C3 (verificador retém ou vaza dados) e
C4 (emissor comprometido).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ssi_poc4 import paths
from ssi_poc4.chain.client import ClienteCadeia, TransacaoRevertida, conectar
from ssi_poc4.chain.compile import compile_contracts
from ssi_poc4.chain.deploy import obter_infraestrutura
from ssi_poc4.chain.did_registry import StatusOperacao
from ssi_poc4.consent import aviso, recibos
from ssi_poc4.credentials import holder, sd
from ssi_poc4.credentials.issuer import Emissor
from ssi_poc4.credentials.verifier import EMISSOR_NAO_REGISTRADO, Verificador
from ssi_poc4.identity import recovery
from ssi_poc4.identity.keys import gerar_par_de_chaves
from ssi_poc4.identity.wallet_store import ParametrosScrypt, SessaoCarteira
from ssi_poc4.privacy import retention

OWNER_DELAY = 48 * 3600
RECOVERY_DELAY = 24 * 3600
SENHA_SIMULACAO = "Simulacao-Incidente#2026"
DADOS_SINTETICOS = {
    "nome_completo": "Titular Sintético da Simulação",
    "cpf": "529.982.247-25",
    "data_nascimento": "1988-03-09",
    "renda_mensal": 6100,
    "restricao_cadastral": False,
    "score_faixa": "medio",
}
RESPONSAVEIS = {
    "responsavel_incidente": "Autor 1 (simulado)",
    "lider_tecnico": "Autor 2 (simulado)",
    "contato_privacidade": "Autor 1 (simulado)",
    "revisor": "Orientador (simulado)",
}
PRAZOS = {
    "comunicacao_anpd_e_titulares": "3 dias úteis do conhecimento (em dobro para pequeno porte)",
    "complementacao": "até 20 dias úteis da comunicação inicial",
}
RETENCAO_ANOS = 5


class FalhaContencao(RuntimeError):
    """A contenção não produziu o efeito esperado (a simulação falhou)."""


@dataclass
class RegistroIncidente:
    """Registro sem dado pessoal (plano, seção 6; Res. CD/ANPD 15/2024, art. 10)."""

    cenario: str
    titulo: str
    gravidade: str
    categorias_dados: list[str]
    titulares_afetados: int
    medidas: list[str]
    verificacoes: list[str]
    comunicar: bool
    justificativa: str
    causa: str
    id: str = field(default_factory=lambda: f"urn:uuid:{uuid.uuid4()}")
    detectado_em: str = ""
    contido_em: str = ""
    prazos: dict[str, str] = field(default_factory=lambda: dict(PRAZOS))
    retencao_anos: int = RETENCAO_ANOS
    responsaveis: dict[str, str] = field(default_factory=lambda: dict(RESPONSAVEIS))
    base_normativa: list[str] = field(
        default_factory=lambda: ["LGPD, art. 48", "Resolução CD/ANPD nº 15/2024"]
    )
    simulacao: bool = True

    def para_dict(self) -> dict[str, Any]:
        return asdict(self)


def _agora_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conferir(condicao: bool, descricao: str, verificacoes: list[str]) -> None:
    if not condicao:
        raise FalhaContencao(f"Verificação falhou: {descricao}")
    verificacoes.append(descricao)


# --------------------------------------------------------------------------- #
# Ambiente isolado
# --------------------------------------------------------------------------- #
@dataclass
class Ambiente:
    infra: Any
    banco: Emissor
    fintech: Verificador
    sessao: SessaoCarteira
    pasta: Path

    def apresentar(self, atributos: list[str]) -> Any:
        pedido = self.fintech.criar_pedido(atributos, "análise de crédito").para_dict()
        recibo = recibos.consentir(
            self.sessao.carteira,
            pedido,
            atributos,
            registro=self.infra.consentimentos,
            agora=self.infra.cliente.timestamp(),
        )
        cred_id = self.sessao.carteira.credenciais[-1]["id"]
        ap = holder.criar_apresentacao(self.sessao.carteira, cred_id, atributos, pedido, recibo)
        return self.fintech.verificar(ap)


def _artefatos(pasta: Path) -> Path | None:
    """Artefatos compilados (build/contracts ou SSI_CONTRACTS_ARTIFACTS); senão, compila."""
    manifesto = paths.artifacts_dir() / "manifest.json"
    if manifesto.is_file():
        nomes = set(json.loads(manifesto.read_text(encoding="utf-8")).get("contracts", []))
        if {"ConsentRegistry", "AuditLog", "CredentialStatus"} <= nomes:
            return None  # usa o diretório padrão
    destino = pasta / "contracts"
    compile_contracts(paths.contracts_dir(), destino)
    return destino


def montar_ambiente(pasta: Path, artefatos: Path | None = None) -> Ambiente:
    """Titular com credencial KYC e consentimento já usado pela fintech."""
    artefatos = artefatos if artefatos is not None else _artefatos(pasta)
    infra = obter_infraestrutura(
        ClienteCadeia(conectar("eth-tester")),
        owner_delay=OWNER_DELAY,
        recovery_delay=RECOVERY_DELAY,
        artefatos=artefatos,
    )
    banco = Emissor(gerar_par_de_chaves(), infra)
    infra.emissores.incluir(banco.did)
    fintech = Verificador(gerar_par_de_chaves(), infra)
    sessao = SessaoCarteira.criar(
        SENHA_SIMULACAO, pasta / "carteira.enc.json", params=ParametrosScrypt(log2_n=12)
    )
    aviso.aceitar(sessao.carteira)
    holder.armazenar_credencial(sessao, banco.emitir(sessao.carteira.did, DADOS_SINTETICOS))
    amb = Ambiente(infra, banco, fintech, sessao, pasta)
    if not amb.apresentar(["maior_de_18", "renda_faixa", "score_faixa"]).valido:
        raise FalhaContencao("Ambiente inicial inválido: a apresentação de referência falhou.")
    return amb


# --------------------------------------------------------------------------- #
# Cenários
# --------------------------------------------------------------------------- #
def cenario_c1(amb: Ambiente) -> RegistroIncidente:
    """C1 - Chave privada do titular comprometida."""
    medidas: list[str] = []
    verificacoes: list[str] = []
    infra, sessao = amb.infra, amb.sessao
    registro, did = infra.registro_did, sessao.carteira.did
    cliente = infra.cliente

    guardioes = [gerar_par_de_chaves() for _ in range(3)]
    op = recovery.configurar_guardioes(sessao, registro, [g.endereco for g in guardioes], 2)
    cliente.avancar_tempo(OWNER_DELAY + 1)
    registro.executar(op, sessao.carteira.par_de_chaves())

    # Incidente: o atacante, com a chave copiada, agenda a troca do dono para ele.
    chave_roubada = sessao.carteira.par_de_chaves()
    atacante = gerar_par_de_chaves()
    op_atacante = registro.agendar_troca_de_dono(did, atacante.endereco, chave_roubada)
    detectado = _agora_iso()

    for g in guardioes[:2]:
        registro.vetar(op_atacante, g)
    _conferir(
        registro.operacao(op_atacante).status == StatusOperacao.CANCELADA,
        "troca de dono agendada pelo atacante foi vetada pelos guardiões",
        verificacoes,
    )
    medidas.append("Guardiões vetaram a operação do dono pendente (atacante).")

    nova = recovery.preparar_recuperacao()
    for g in guardioes[:2]:
        registro.votar_recuperacao(did, nova.endereco, g)
    medidas.append("Guardiões agendaram a recuperação para uma nova chave (2 de 3).")
    cliente.avancar_tempo(RECOVERY_DELAY + 1)
    recovery.concluir_recuperacao(registro, did, nova, carteira=sessao.carteira)
    sessao.salvar()
    _conferir(registro.dono(did) == nova.endereco, "nova chave controla o DID", verificacoes)
    medidas.append("Recuperação executada; a carteira adotou a nova chave (mesmo DID).")

    n = recibos.revogar_todos(sessao.carteira, infra.consentimentos)
    sessao.salvar()
    _conferir(
        not any(
            recibos.vigente_localmente(i, cliente.timestamp())
            for i in sessao.carteira.consentimentos
        ),
        "nenhum consentimento vigente após a revogação",
        verificacoes,
    )
    medidas.append(f"Revogados {n} consentimento(s) vigente(s) no ConsentRegistry.")

    antiga = sessao.carteira.credenciais[-1]
    pedido = holder.solicitar_reemissao(sessao.carteira, antiga["id"], "chave comprometida")
    nova_cred = amb.banco.reemitir(pedido)
    holder.armazenar_credencial(sessao, nova_cred, substitui=antiga["id"])
    _conferir(
        infra.status.estado(sd.hash_credencial(antiga)).revogada,
        "credencial anterior revogada em CredentialStatus",
        verificacoes,
    )
    medidas.append("Banco reemitiu a credencial ao titular e revogou a anterior.")
    try:
        registro.agendar_troca_de_dono(did, atacante.endereco, chave_roubada)
        chave_inutil = False
    except TransacaoRevertida as exc:
        chave_inutil = exc.erro == "NotOwner"
    _conferir(chave_inutil, "chave roubada não controla mais o DID", verificacoes)
    _conferir(
        amb.apresentar(["maior_de_18"]).valido,
        "titular volta a apresentar com novo consentimento e nova credencial",
        verificacoes,
    )
    return RegistroIncidente(
        cenario="C1",
        titulo="Chave privada do titular comprometida",
        gravidade="alta",
        categorias_dados=["autenticacao (chave privada)", "cadastrais", "financeiros"],
        titulares_afetados=1,
        medidas=medidas,
        verificacoes=verificacoes,
        comunicar=True,
        justificativa=(
            "Exposição de dado de autenticação com possibilidade de uso indevido da identidade "
            "e dos atributos financeiros: risco relevante ao titular."
        ),
        causa="Cópia da chave privada do titular (simulada).",
        detectado_em=detectado,
        contido_em=_agora_iso(),
    )


def cenario_c3(amb: Ambiente) -> RegistroIncidente:
    """C3 - Verificador retém ou vaza as disclosures recebidas."""
    medidas: list[str] = []
    verificacoes: list[str] = []
    infra, sessao, fintech = amb.infra, amb.sessao, amb.fintech
    detectado = _agora_iso()
    _conferir(bool(fintech.dados_recebidos), "verificador mantinha dados recebidos", verificacoes)

    n = recibos.revogar_todos(sessao.carteira, infra.consentimentos, verificador=fintech.did)
    medidas.append(f"Titular revogou {n} consentimento(s) dados ao verificador.")
    sessao.carteira.verificadores_bloqueados.append(fintech.did)
    sessao.carteira.registrar_evento("verificador_bloqueado", motivo="incidente C3")
    sessao.salvar()
    medidas.append("Verificador bloqueado na carteira: novos pedidos dele são recusados.")

    eventos = retention.expurgar_verificador(fintech)
    _conferir(not fintech.dados_recebidos, "dados expurgados no verificador", verificacoes)
    medidas.append(f"Expurgo no verificador ({sum(e['quantidade'] for e in eventos)} registro(s)).")

    try:
        amb.apresentar(["maior_de_18"])
        bloqueado = False
    except recibos.ConsentimentoNegado:
        bloqueado = True
    _conferir(bloqueado, "novo consentimento ao verificador é recusado pela carteira", verificacoes)
    return RegistroIncidente(
        cenario="C3",
        titulo="Verificador retém ou vaza disclosures recebidas",
        gravidade="alta",
        categorias_dados=["cadastrais (predicado de maioridade)", "financeiros"],
        titulares_afetados=1,
        medidas=medidas,
        verificacoes=verificacoes,
        comunicar=True,
        justificativa=(
            "Atributos financeiros (faixa de renda e de score) fora do controle do titular: "
            "risco de perfilagem e de dano relevante."
        ),
        causa="Retenção indevida pelo verificador após a finalidade (simulada).",
        detectado_em=detectado,
        contido_em=_agora_iso(),
    )


def cenario_c4(amb: Ambiente) -> RegistroIncidente:
    """C4 - Emissor comprometido."""
    medidas: list[str] = []
    verificacoes: list[str] = []
    infra, banco = amb.infra, amb.banco
    outro_titular = f"did:ethr:{gerar_par_de_chaves().endereco}"
    banco.emitir(outro_titular, DADOS_SINTETICOS)  # segundo titular afetado
    detectado = _agora_iso()

    infra.emissores.remover(banco.did)
    _conferir(
        not infra.emissores.confiavel(banco.did), "emissor fora do IssuerRegistry", verificacoes
    )
    medidas.append("Emissor removido do IssuerRegistry pelo administrador.")
    resultado = amb.fintech.verificar(_apresentacao_bruta(amb))
    _conferir(
        not resultado.valido and resultado.codigo == EMISSOR_NAO_REGISTRADO,
        "credenciais do emissor passam a ser recusadas na verificação",
        verificacoes,
    )

    ativas = [r for r in banco.emissoes.values() if r.situacao == "ativa"]
    for r in ativas:
        banco.revogar(r.hash, motivo="incidente C4: emissor comprometido")
    _conferir(
        all(infra.status.estado(r.hash).revogada for r in ativas),
        "todas as credenciais ativas do emissor revogadas",
        verificacoes,
    )
    medidas.append(f"Revogadas {len(ativas)} credencial(is) emitida(s) pelo emissor.")
    titulares = len({r.titular for r in banco.emissoes.values()})
    return RegistroIncidente(
        cenario="C4",
        titulo="Emissor comprometido",
        gravidade="alta",
        categorias_dados=["cadastrais", "financeiros"],
        titulares_afetados=titulares,
        medidas=medidas,
        verificacoes=verificacoes,
        comunicar=True,
        justificativa=(
            "Credenciais de vários titulares podem ter sido emitidas ou alteradas indevidamente: "
            "risco relevante e de escala."
        ),
        causa="Comprometimento da chave ou do sistema do emissor (simulado).",
        detectado_em=detectado,
        contido_em=_agora_iso(),
    )


def _apresentacao_bruta(amb: Ambiente) -> Any:
    pedido = amb.fintech.criar_pedido(["maior_de_18"], "análise de crédito").para_dict()
    recibo = recibos.consentir(
        amb.sessao.carteira,
        pedido,
        ["maior_de_18"],
        registro=amb.infra.consentimentos,
        agora=amb.infra.cliente.timestamp(),
    )
    cred_id = amb.sessao.carteira.credenciais[-1]["id"]
    return holder.criar_apresentacao(amb.sessao.carteira, cred_id, ["maior_de_18"], pedido, recibo)


CENARIOS: dict[str, Callable[[Ambiente], RegistroIncidente]] = {
    "C1": cenario_c1,
    "C3": cenario_c3,
    "C4": cenario_c4,
}


# --------------------------------------------------------------------------- #
# Comunicação, gravação e CLI
# --------------------------------------------------------------------------- #
def rascunho_comunicacao(registro: RegistroIncidente) -> str:
    """Comunicação ao titular no modelo do plano (seção 5), em linguagem simples."""
    medidas = "\n".join(f"   - {m}" for m in registro.medidas)
    return (
        "Assunto: Aviso de incidente de segurança envolvendo seus dados (SIMULAÇÃO)\n\n"
        f"1. **O que aconteceu e quando:** {registro.titulo}; conhecimento em "
        f"{registro.detectado_em}.\n"
        f"2. **Quais dados foram afetados:** {', '.join(registro.categorias_dados)}.\n"
        f"3. **Riscos para você:** {registro.justificativa}\n"
        f"4. **O que já fizemos:**\n{medidas}\n"
        "5. **O que você pode fazer:** revise seus consentimentos na carteira, revogue os que "
        'não reconhecer e confira o histórico de acessos em "Meus dados".\n'
        "6. **Contato:** canal de privacidade indicado no aviso de privacidade.\n\n"
        f"Prazo de comunicação: {registro.prazos['comunicacao_anpd_e_titulares']}. "
        f"Registro mantido por {registro.retencao_anos} anos."
    )


def simular(cenario: str, artefatos: Path | None = None) -> tuple[RegistroIncidente, str]:
    """Executa um cenário em ambiente isolado. Devolve (registro, rascunho)."""
    if cenario not in CENARIOS:
        raise ValueError(f"Cenário desconhecido: {cenario} (use {', '.join(CENARIOS)}).")
    with tempfile.TemporaryDirectory(prefix="ssi-incidente-") as pasta:
        amb = montar_ambiente(Path(pasta), artefatos)
        registro = CENARIOS[cenario](amb)
    return registro, rascunho_comunicacao(registro)


def salvar(registro: RegistroIncidente, rascunho: str, pasta: Path | None = None) -> Path:
    pasta = Path(pasta or paths.data_dir() / "incidentes")
    pasta.mkdir(parents=True, exist_ok=True)
    base = pasta / f"incidente-{registro.cenario}-{registro.id.rsplit(':', 1)[-1][:8]}"
    base.with_suffix(".json").write_text(
        json.dumps(registro.para_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    base.with_suffix(".md").write_text(rascunho + "\n", encoding="utf-8")
    return base.with_suffix(".json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Simulação de incidentes (US26).")
    parser.add_argument("--cenario", required=True, choices=[*CENARIOS, "todos"])
    parser.add_argument("--saida", type=Path, default=None)
    args = parser.parse_args(argv)
    escolhidos = list(CENARIOS) if args.cenario == "todos" else [args.cenario]
    for cenario in escolhidos:
        try:
            registro, rascunho = simular(cenario)
        except FalhaContencao as exc:
            print(f"[{cenario}] FALHOU: {exc}", file=sys.stderr)
            return 1
        arquivo = salvar(registro, rascunho, args.saida)
        print(f"[{cenario}] contido: {len(registro.medidas)} medida(s); registro em {arquivo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
