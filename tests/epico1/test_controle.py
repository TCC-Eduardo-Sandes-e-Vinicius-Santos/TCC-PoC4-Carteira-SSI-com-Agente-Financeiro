"""US02 - Controle: só o titular consulta, altera, oculta ou exclui o que é seu.

Critérios:
- carteira local cifrada com AES-256-GCM e chave derivada de senha (scrypt);
- apenas o dono atual do DID altera o registro na cadeia; terceiros recebem ``revert``;
- o titular oculta ou exclui localmente qualquer atributo.
"""

from __future__ import annotations

import base64
import json
import stat

import pytest

from ssi_poc4.chain.client import TransacaoRevertida
from ssi_poc4.identity import mfa
from ssi_poc4.identity.keys import gerar_par_de_chaves
from ssi_poc4.identity.mfa import SenhaFraca, validar_senha
from ssi_poc4.identity.wallet_store import (
    PRODUCAO,
    ArquivoInvalido,
    CarteiraExistente,
    SenhaIncorreta,
    SessaoCarteira,
    TOTPInvalido,
    ler_cabecalho,
)

ATRIBUTOS = {"nome_completo": "Maria Sintética da Silva", "cpf": "529.982.247-25"}


@pytest.fixture
def sessao_com_atributos(sessao):
    for nome, valor in ATRIBUTOS.items():
        sessao.carteira.definir_atributo(nome, valor)
    sessao.carteira.disclosures["urn:uuid:cred-1"] = [
        ["sal1", "cpf", ATRIBUTOS["cpf"]],
        ["sal2", "nome_completo", ATRIBUTOS["nome_completo"]],
    ]
    sessao.salvar()
    return sessao


# --------------------------------------------------------------------------- #
# Armazenamento local cifrado
# --------------------------------------------------------------------------- #
def test_arquivo_cifrado_com_aes_256_gcm_e_scrypt(sessao_com_atributos):
    dados = sessao_com_atributos.caminho.read_bytes()
    cab = ler_cabecalho(dados)
    assert cab["cifra"]["nome"] == "AES-256-GCM"
    assert cab["kdf"]["nome"] == "scrypt"
    assert len(base64.b64decode(cab["kdf"]["sal"])) == 16
    assert len(base64.b64decode(cab["cifra"]["nonce"])) == 12


def test_nada_do_titular_aparece_em_claro_no_arquivo(sessao_com_atributos):
    carteira = sessao_com_atributos.carteira
    bruto = sessao_com_atributos.caminho.read_bytes().decode()
    segredos = [
        carteira.did,
        carteira.did.split(":")[-1].lower(),
        carteira.chave_privada[2:],
        carteira.segredo_totp,
        *ATRIBUTOS.values(),
        "nome_completo",
    ]
    for segredo in segredos:
        assert segredo not in bruto and segredo.lower() not in bruto.lower()


def test_arquivo_so_legivel_pelo_dono_do_sistema(sessao):
    modo = stat.S_IMODE(sessao.caminho.stat().st_mode)
    assert modo == 0o600


def test_senha_errada_nao_abre(sessao, totp):
    with pytest.raises(SenhaIncorreta):
        SessaoCarteira.abrir("Outra-Senha#2026x", totp(sessao), sessao.caminho)


@pytest.mark.parametrize("codigo", ["", "12345", "abcdef", "errado"])
def test_totp_mal_formado_nao_abre(sessao, senha, codigo):
    with pytest.raises(TOTPInvalido):
        SessaoCarteira.abrir(senha, codigo, sessao.caminho)


def test_totp_incorreto_nao_abre(sessao, senha):
    segredo = sessao.carteira.segredo_totp
    errado = next(
        f"{n:06d}" for n in range(1_000_000) if not mfa.verificar_codigo(segredo, f"{n:06d}")
    )
    with pytest.raises(TOTPInvalido):
        SessaoCarteira.abrir(senha, errado, sessao.caminho)


def test_senha_e_totp_corretos_abrem(sessao, senha, totp):
    aberta = SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho)
    assert aberta.carteira.did == sessao.carteira.did
    assert aberta.carteira.chave_privada == sessao.carteira.chave_privada


def test_adulterar_conteudo_ou_cabecalho_e_detectado(sessao, senha, totp):
    envelope = json.loads(sessao.caminho.read_text())

    dados = bytearray(base64.b64decode(envelope["dados"]))
    dados[0] ^= 0x01
    adulterado = {**envelope, "dados": base64.b64encode(bytes(dados)).decode()}
    sessao.caminho.write_text(json.dumps(adulterado))
    with pytest.raises(SenhaIncorreta):
        SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho)

    # Cabeçalho também é autenticado (AAD): trocar o tipo invalida a etiqueta.
    adulterado = {**envelope, "tipo": "exportacao"}
    sessao.caminho.write_text(json.dumps(adulterado))
    with pytest.raises(SenhaIncorreta):
        SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho)


def test_parametros_fracos_no_arquivo_sao_recusados(sessao, senha, totp):
    envelope = json.loads(sessao.caminho.read_text())
    envelope["kdf"]["log2_n"] = 4
    sessao.caminho.write_text(json.dumps(envelope))
    with pytest.raises(ArquivoInvalido):
        SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho)


@pytest.mark.parametrize(
    "fraca", ["curta1!A", "somenteminusculas", "123456789012", "aaaaaaaaaaaaaA1!"]
)
def test_politica_minima_de_senha(fraca, caminho_carteira):
    with pytest.raises(SenhaFraca):
        validar_senha(fraca)
    with pytest.raises(SenhaFraca):
        SessaoCarteira.criar(fraca, caminho_carteira)
    assert not caminho_carteira.exists()


def test_criar_nao_sobrescreve_carteira_existente(sessao, senha):
    with pytest.raises(CarteiraExistente):
        SessaoCarteira.criar(senha, sessao.caminho)


@pytest.mark.slow
def test_scrypt_com_parametros_de_producao(tmp_path, senha, totp):
    sessao = SessaoCarteira.criar(senha, tmp_path / "prod.enc.json", params=PRODUCAO)
    cab = ler_cabecalho(sessao.caminho.read_bytes())["kdf"]
    assert (cab["log2_n"], cab["r"], cab["p"]) == (17, 8, 1)
    assert (
        SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho).carteira.did
        == sessao.carteira.did
    )


# --------------------------------------------------------------------------- #
# Ocultar e excluir atributos localmente
# --------------------------------------------------------------------------- #
def test_ocultar_atributo_persiste_e_some_das_apresentacoes(sessao_com_atributos, senha, totp):
    sessao_com_atributos.carteira.ocultar_atributo("cpf")
    sessao_com_atributos.salvar()

    reaberta = SessaoCarteira.abrir(senha, totp(sessao_com_atributos), sessao_com_atributos.caminho)
    assert "cpf" in reaberta.carteira.atributos, "oculto não é apagado"
    assert "cpf" not in reaberta.carteira.atributos_visiveis()
    assert reaberta.carteira.atributos_visiveis()["nome_completo"] == ATRIBUTOS["nome_completo"]

    reaberta.carteira.ocultar_atributo("cpf", oculto=False)
    assert "cpf" in reaberta.carteira.atributos_visiveis()


def test_excluir_atributo_remove_valor_e_disclosures(sessao_com_atributos, senha, totp):
    sessao_com_atributos.carteira.excluir_atributo("cpf")
    sessao_com_atributos.salvar()

    reaberta = SessaoCarteira.abrir(senha, totp(sessao_com_atributos), sessao_com_atributos.caminho)
    assert "cpf" not in reaberta.carteira.atributos
    restantes = reaberta.carteira.disclosures["urn:uuid:cred-1"]
    assert [d[1] for d in restantes] == ["nome_completo"]
    assert any(e["tipo"] == "atributo_excluido" for e in reaberta.carteira.historico)
    with pytest.raises(KeyError):
        reaberta.carteira.excluir_atributo("cpf")


# --------------------------------------------------------------------------- #
# Só o dono altera o registro na cadeia
# --------------------------------------------------------------------------- #
def test_terceiro_nao_altera_o_registro(registro, sessao):
    did = sessao.carteira.did
    terceiro = gerar_par_de_chaves()
    tentativas = [
        lambda: registro.agendar_troca_de_dono(did, terceiro.endereco, terceiro),
        lambda: registro.agendar_guardioes(did, [gerar_par_de_chaves().endereco], 1, terceiro),
        lambda: registro.desativar(did, terceiro),
    ]
    for tentativa in tentativas:
        with pytest.raises(TransacaoRevertida) as exc:
            tentativa()
        assert exc.value.erro == "NotOwner"
    assert registro.dono(did) == sessao.carteira.endereco_controlador


def test_terceiro_nao_cancela_operacao_do_dono(registro, sessao):
    dono = sessao.carteira.par_de_chaves()
    op = registro.agendar_troca_de_dono(sessao.carteira.did, gerar_par_de_chaves().endereco, dono)
    with pytest.raises(TransacaoRevertida, match="NotOwner"):
        registro.cancelar(op, gerar_par_de_chaves())
    registro.cancelar(op, dono)  # o dono pode


def test_dono_altera_o_registro(registro, sessao):
    op = registro.agendar_troca_de_dono(
        sessao.carteira.did, gerar_par_de_chaves().endereco, sessao.carteira.par_de_chaves()
    )
    assert registro.estado(sessao.carteira.did).troca_de_dono_pendente == op
