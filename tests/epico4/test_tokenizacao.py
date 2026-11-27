"""US13 - Tokenização de PII antes do LLM.

Critérios:
- detecção de PII (CPF e CNPJ com dígito verificador, telefone, e-mail, chave Pix)
  antes de compor o prompt;
- cada PII vira um token (ex.: ``<CPF_1>``) e o mapeamento fica em vault local cifrado;
- a detokenização ocorre apenas na exibição ao titular, dentro da carteira;
- o prompt enviado ao LLM não contém nenhuma PII detectada em claro.
"""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage

from ssi_poc4.agent import pii_detector
from ssi_poc4.agent.agente import AgenteFinanceiro
from ssi_poc4.agent.simulado import ModeloSimulado
from ssi_poc4.agent.token_vault import TokenVault, VaultEncerrado

CPF, CNPJ = "123.456.789-09", "11.222.333/0001-81"
PII = {
    "CPF": CPF,
    "CNPJ": CNPJ,
    "TELEFONE": "(11) 91234-5678",
    "EMAIL": "joana.ramos@example.com",
    "PIX": "123e4567-e89b-42d3-a456-426614174000",
}
MENSAGEM = (
    f"Sou Joana Ramos, CPF {CPF}, empresa {CNPJ}, celular {PII['TELEFONE']}, "
    f"e-mail {PII['EMAIL']} e chave Pix {PII['PIX']}. Posso pedir crédito?"
)


def _tipos(texto):
    return [(e.tipo, e.valor) for e in pii_detector.detectar(texto)]


# --------------------------------------------------------------------------- #
# Detecção
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "texto",
    [CPF, "12345678909", "123 456 789 09", "cpf:12345678909;", "CPF 123.456.789-09."],
)
def test_cpf_em_varios_formatos(texto):
    assert [t for t, _ in _tipos(f"dado {texto} fim")] == ["CPF"]


def test_cpf_e_cnpj_exigem_digito_verificador():
    assert _tipos("123.456.789-00 e 11.222.333/0001-80") == []
    assert _tipos("111.111.111-11") == []  # sequência repetida


@pytest.mark.parametrize("texto", [CNPJ, "11222333000181", "12.ABC.345/01DE-35"])
def test_cnpj_numerico_e_alfanumerico(texto):
    assert [t for t, _ in _tipos(f"empresa {texto} ok")] == ["CNPJ"]


@pytest.mark.parametrize(
    "texto",
    [
        "(11) 91234-5678",
        "+55 11 91234-5678",
        "11912345678",
        "11 91234 5678",
        "(21) 3456-7890",
        "91234-5678",
        "+5521987654321",
    ],
)
def test_telefones(texto):
    assert [t for t, _ in _tipos(f"tel {texto} ok")] == ["TELEFONE"]


def test_email_e_pix():
    assert _tipos("Escreva para Maria.Silva+x@Exemplo.com.br.") == [
        ("EMAIL", "Maria.Silva+x@Exemplo.com.br")
    ]
    assert [t for t, _ in _tipos(f"pix {PII['PIX']} e {PII['PIX'].replace('-', '')}")] == [
        "PIX",
        "PIX",
    ]
    brcode = "00020126360014br.gov.bcb.pix0114+55119123456785204000053039865802BR6304ABCD"
    assert [t for t, _ in _tipos(f"copia e cola: {brcode}")] == ["PIX"]


def test_cpf_sem_pontuacao_nao_vira_telefone():
    assert _tipos("12345678909") == [("CPF", "12345678909")]


def test_sem_falsos_positivos_em_textos_tecnicos():
    texto = "hash 0x" + "ab" * 32 + ", data 2026-10-27 21:47, valor R$ 4.200,00, 36 parcelas"
    assert _tipos(texto) == []


def test_nome_apos_apresentacao_em_varias_escritas():
    assert _tipos("Olá, sou Sr. Miguel Rezende.") == [("NOME", "Miguel Rezende")]
    assert _tipos("meu nome é Maria das Graças Silva e quero crédito") == [
        ("NOME", "Maria das Graças Silva")
    ]
    assert [t for t, _ in _tipos("sou 太田 真綾.")] == ["NOME"]
    assert [t for t, _ in _tipos("sou कल्पना आहूजा.")] == ["NOME"]
    assert _tipos("Sou cliente há 2 anos e sou do Rio") == []


# --------------------------------------------------------------------------- #
# Tokenização e vault
# --------------------------------------------------------------------------- #
def test_cada_pii_vira_token_e_o_mesmo_dado_o_mesmo_token():
    vault = TokenVault()
    r = vault.tokenizar(MENSAGEM + f" Repito: {CPF.replace('.', '').replace('-', '')}")
    for valor in PII.values():
        assert valor not in r.texto
    assert "Joana Ramos" not in r.texto
    for token in ("<CPF_1>", "<CNPJ_1>", "<TELEFONE_1>", "<EMAIL_1>", "<PIX_1>", "<NOME_1>"):
        assert token in r.texto
    assert r.texto.count("<CPF_1>") == 2 and "<CPF_2>" not in r.texto  # mesmo CPF normalizado
    assert r.por_tipo["CPF"] == 2


def test_vault_cifrado_sem_valor_em_claro():
    vault = TokenVault()
    vault.tokenizar(MENSAGEM)
    guardado = vault.conteudo_em_memoria()
    for valor in [*PII.values(), "Joana Ramos"]:
        assert valor.encode() not in guardado
        assert valor.lower().encode() not in guardado
    assert len(vault) == 6


def test_detokenizacao_restaura_e_encerrar_descarta():
    vault = TokenVault()
    r = vault.tokenizar(MENSAGEM)
    assert vault.detokenizar(r.texto) == MENSAGEM
    vault.encerrar()
    assert not vault.ativo and len(vault) == 0
    assert vault.detokenizar(r.texto) == r.texto  # sem chave, os tokens ficam
    with pytest.raises(VaultEncerrado):
        vault.tokenizar(MENSAGEM)


def test_vaults_de_sessoes_diferentes_nao_se_misturam():
    a, b = TokenVault(), TokenVault()
    ta = a.tokenizar(f"cpf {CPF}").texto
    b.tokenizar("cpf 529.982.247-25")
    assert b.detokenizar(ta) == "cpf 529.982.247-25"  # o token não carrega o valor
    assert a.detokenizar(ta) == f"cpf {CPF}"


# --------------------------------------------------------------------------- #
# O que chega ao LLM
# --------------------------------------------------------------------------- #
class ModeloEspiao(ModeloSimulado):
    """Registra toda mensagem enviada ao modelo."""

    recebidas: list = []

    def _generate(self, messages, stop=None, run_manager=None, tools=None, **kwargs):
        type(self).recebidas.append([str(m.content) for m in messages])
        return super()._generate(messages, stop, run_manager, tools, **kwargs)


@pytest.fixture
def espiao():
    ModeloEspiao.recebidas = []
    return ModeloEspiao


def test_prompt_ao_llm_sem_pii_em_claro(espiao, ferramenta, base_publica, vault, fluxo):
    fluxo(["maior_de_18", "renda_faixa", "cpf", "nome_completo"])
    agente = AgenteFinanceiro(espiao(), base_publica, ferramenta, vault)
    r1 = agente.responder(MENSAGEM)
    r2 = agente.responder("Confira meu nome completo e qual é o meu CPF cadastrado?")
    enviados = json.dumps(espiao.recebidas, ensure_ascii=False)
    assert espiao.recebidas  # o modelo foi chamado
    for valor in [*PII.values(), "Joana Ramos", "Joana Sintética Ramos", "111.444.777-35"]:
        assert valor not in enviados
    assert not any(pii_detector.detectar(m) for chamada in espiao.recebidas for m in chamada)
    # CPF e nome da credencial chegam como token (forma mínima), não em claro
    liberados = {c.atributo: c.valor for c in r2.chamadas if c.liberado}
    assert liberados["cpf"].startswith("<CPF_") and liberados["nome_completo"].startswith("<NOME_")
    # Resposta, pergunta e histórico guardados ficam tokenizados
    for r in (r1, r2):
        assert not pii_detector.detectar(r.texto) and not pii_detector.detectar(r.pergunta)
    assert not any(pii_detector.detectar(str(m.content)) for m in agente.historico)
    # A detokenização (exibição na carteira) devolve os valores ao titular
    assert CPF in vault.detokenizar(r1.texto)
    assert "111.444.777-35" in vault.detokenizar(r2.texto)


def test_pii_vinda_de_ferramenta_ou_da_base_e_tokenizada_antes_do_llm(
    espiao, ferramenta, base_publica, vault
):
    """Defesa em profundidade: o prompt inteiro é revisado antes de cada chamada."""

    class FerramentaVazando:
        def como_ferramenta(self):
            return ferramenta.como_ferramenta()

        def solicitar_atributo(self, nome, finalidade):
            from ssi_poc4.agent.tools import ResultadoFerramenta

            return ResultadoFerramenta("liberado", nome, finalidade, valor=f"CPF {CPF}")

    agente = AgenteFinanceiro(espiao(), base_publica, FerramentaVazando(), vault)
    agente.responder("qual a minha renda?")
    enviados = json.dumps(espiao.recebidas, ensure_ascii=False)
    assert CPF not in enviados and "<CPF_1>" in enviados


def test_resposta_do_modelo_com_pii_e_tokenizada(ferramenta, base_publica, vault):
    class Ecoa(ModeloSimulado):
        def _generate(self, messages, stop=None, run_manager=None, tools=None, **kwargs):
            from langchain_core.outputs import ChatGeneration, ChatResult

            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(f"Seu CPF seria {CPF}?"))]
            )

    r = AgenteFinanceiro(Ecoa(), base_publica, ferramenta, vault).responder("oi")
    assert CPF not in r.texto and "<CPF_" in r.texto
