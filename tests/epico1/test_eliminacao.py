"""US20 - Eliminação da identidade e dos dados locais (Proteção, PPSI 23.7).

Critérios:
- "Excluir identidade" exige senha e TOTP;
- antes de apagar, revoga consentimentos vigentes e desativa o DID na cadeia;
- remove o arquivo da carteira, as disclosures, o vault e o histórico local;
- gera comprovante (hash do DID, data, operações) sem dado pessoal;
- depois, nenhuma credencial pode ser apresentada a partir da carteira removida.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from ssi_poc4.identity import recovery
from ssi_poc4.identity.keys import verificar_assinatura
from ssi_poc4.identity.wallet_store import (
    CarteiraInexistente,
    SenhaIncorreta,
    SessaoCarteira,
    TOTPInvalido,
)
from ssi_poc4.privacy.deletion import ErroEliminacao, excluir_identidade

ATRIBUTOS = {
    "nome_completo": "João Sintético Pereira",
    "cpf": "111.444.777-35",
    "renda_faixa": "3k_5k",
}


@pytest.fixture
def sessao_populada(sessao):
    c = sessao.carteira
    for nome, valor in ATRIBUTOS.items():
        c.definir_atributo(nome, valor)
    c.credenciais.append({"id": "urn:uuid:cred-x", "_sd": ["d1"]})
    c.disclosures["urn:uuid:cred-x"] = [["sal", "cpf", ATRIBUTOS["cpf"]]]
    c.vault["<CPF_1>"] = ATRIBUTOS["cpf"]
    c.consentimentos.append(
        {"id": "rec-1", "verificador": "did:ethr:0xFintech", "status": "vigente"}
    )
    c.consentimentos.append({"id": "rec-0", "status": "revogado"})
    sessao.salvar()
    (sessao.caminho.parent / "vault.enc.json").write_text("vault cifrado (simulado)")
    return sessao


def _excluir(sessao, senha, totp, registro, tmp_path, **kw):
    return excluir_identidade(
        senha,
        totp(sessao),
        registro,
        caminho=sessao.caminho,
        pasta_comprovantes=tmp_path / "comprovantes",
        **kw,
    )


def test_exige_senha_e_totp(registro, sessao_populada, senha, totp, tmp_path):
    did = sessao_populada.carteira.did
    with pytest.raises(TOTPInvalido):
        excluir_identidade(senha, "000000x", registro, caminho=sessao_populada.caminho)
    with pytest.raises(SenhaIncorreta):
        excluir_identidade(
            "Errada#Senha2026", totp(sessao_populada), registro, caminho=sessao_populada.caminho
        )
    # Nada foi apagado nem desativado.
    assert sessao_populada.caminho.is_file()
    assert not registro.estado(did).desativado
    assert not (tmp_path / "comprovantes").exists()


def test_revoga_desativa_e_remove_tudo(registro, sessao_populada, senha, totp, tmp_path):
    did = sessao_populada.carteira.did
    pasta = sessao_populada.caminho.parent
    ordem: list[str] = []

    def revogar(sessao):
        ordem.append("revogar")
        assert not registro.estado(did).desativado, "revoga antes de desativar o DID"
        vigentes = [r for r in sessao.carteira.consentimentos if r["status"] == "vigente"]
        return len(vigentes)

    comprovante, arquivo = _excluir(
        sessao_populada,
        senha,
        totp,
        registro,
        tmp_path,
        revogar_consentimentos=revogar,
        notificar_verificador=lambda h: ordem.append(f"notificar:{h}"),
    )

    assert ordem[0] == "revogar" and ordem[1].startswith("notificar:")
    assert registro.estado(did).desativado
    assert not sessao_populada.caminho.exists()
    assert not (pasta / "vault.enc.json").exists()
    assert [p.name for p in pasta.iterdir()] == [], "nenhum arquivo do titular sobra"
    assert "consentimentos_revogados:1" in comprovante.operacoes
    assert "did_desativado" in comprovante.operacoes
    assert "removido:vault.enc.json" in comprovante.operacoes
    assert arquivo.is_file() and comprovante.tx_desativacao.startswith("0x")


def test_sem_callback_marca_recibos_locais_como_revogados(
    registro, sessao_populada, senha, totp, tmp_path
):
    comprovante, _ = _excluir(sessao_populada, senha, totp, registro, tmp_path)
    assert "consentimentos_revogados:1" in comprovante.operacoes


def test_comprovante_sem_dado_pessoal(registro, sessao_populada, senha, totp, tmp_path):
    c = sessao_populada.carteira
    proibidos = [
        c.did,
        c.endereco_controlador,
        c.endereco_controlador.lower(),
        c.endereco_controlador[2:].lower(),
        c.chave_privada[2:],
        c.segredo_totp,
        *ATRIBUTOS.values(),
        *ATRIBUTOS.keys(),
    ]
    comprovante, arquivo = _excluir(sessao_populada, senha, totp, registro, tmp_path)
    texto = arquivo.read_text(encoding="utf-8")
    for item in proibidos:
        assert item not in texto, f"comprovante contém {item!r}"

    dados = json.loads(texto)
    assert dados["tipo"] == "ComprovanteEliminacao"
    assert dados["did_sha256"] == hashlib.sha256(c.did.encode()).hexdigest()
    assert dados["data"].endswith("Z") and dados["operacoes"]
    assert dados["retencao_dias"] == 1825


def test_nada_pode_ser_apresentado_depois(registro, sessao_populada, senha, totp, tmp_path):
    did = sessao_populada.carteira.did
    chave_copiada = sessao_populada.carteira.par_de_chaves()  # ex.: memória de um atacante
    segredo = sessao_populada.carteira.segredo_totp
    _excluir(sessao_populada, senha, totp, registro, tmp_path)

    with pytest.raises(CarteiraInexistente):
        SessaoCarteira.abrir(senha, totp(segredo), sessao_populada.caminho)

    # Mesmo com uma cópia da chave, o DID desativado não tem método de verificação:
    # nenhum verificador aceita prova de controle em nome dele.
    doc = registro.resolver(did)
    assert doc["didDocumentMetadata"]["deactivated"] is True
    assert "verificationMethod" not in doc["didDocument"]
    assinatura = chave_copiada.assinar(b"challenge")
    assert verificar_assinatura(b"challenge", assinatura, chave_copiada.endereco)  # assina...
    assert registro.dono(did) is None  # ...mas não controla mais o DID


def test_sem_controle_do_did_nada_e_apagado(
    registro, sessao_populada, senha, totp, guardioes, ativar_guardioes, tmp_path
):
    """Se a chave da carteira não controla mais o DID (ex.: recuperação por guardiões),
    a eliminação é abortada antes de revogar ou apagar qualquer coisa."""
    did = sessao_populada.carteira.did
    ativar_guardioes(sessao_populada, guardioes)
    nova = recovery.preparar_recuperacao()
    for g in guardioes[:2]:
        registro.votar_recuperacao(did, nova.endereco, g)
    registro.cliente.avancar_tempo(registro.recovery_delay + 1)
    recovery.concluir_recuperacao(registro, did, nova)

    chamado = []
    with pytest.raises(ErroEliminacao):
        _excluir(
            sessao_populada,
            senha,
            totp,
            registro,
            tmp_path,
            revogar_consentimentos=lambda s: chamado.append(1) or 0,
        )
    assert chamado == []
    assert sessao_populada.caminho.is_file()
    assert not registro.estado(did).desativado
