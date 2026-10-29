"""Carteira local cifrada (US02 *Controle*, US05 *Portabilidade*).

Tudo o que é do titular (chave privada, segredo TOTP, atributos, credenciais,
*disclosures*, recibos, *vault* e histórico) fica num único arquivo local,
cifrado com **AES-256-GCM** e chave de 256 bits derivada da senha por **scrypt**.

Formato do arquivo (JSON)::

    {
      "formato": "ssi-poc4-carteira", "versao": 1, "tipo": "carteira" | "exportacao",
      "kdf":   {"nome": "scrypt", "log2_n": 17, "r": 8, "p": 1, "sal": "<b64>"},
      "cifra": {"nome": "AES-256-GCM", "nonce": "<b64>"},
      "dados": "<b64 do texto cifrado + tag>"
    }

Todo o cabeçalho (tudo menos ``dados``) entra como dado associado (AAD) do GCM:
alterar parâmetros, tipo ou versão invalida a etiqueta de autenticação.

A exportação (US05) usa o mesmo envelope, com sal e nonce novos e a senha que o
titular escolher para o arquivo exportado; a importação grava a carteira numa
instância limpa, sem sobrescrever uma carteira existente.
"""

from __future__ import annotations

import base64
import copy
import json
import os
import secrets
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from ssi_poc4 import paths
from ssi_poc4.identity import mfa
from ssi_poc4.identity.did import did_de_chaves
from ssi_poc4.identity.keys import ParDeChaves, gerar_par_de_chaves, par_de_chave_privada

FORMATO = "ssi-poc4-carteira"
VERSAO_FORMATO = 1
NOME_ARQUIVO = "carteira.enc.json"
CIFRA = "AES-256-GCM"
TAMANHO_SAL = 16
TAMANHO_NONCE = 12

# Limites aceitos ao abrir um arquivo (evita parâmetros fracos e negação de serviço).
LOG2_N_MIN, LOG2_N_MAX = 10, 20


class ErroCarteira(Exception):
    """Base dos erros da carteira."""


class SenhaIncorreta(ErroCarteira):
    """Senha errada ou arquivo adulterado (a etiqueta GCM não confere)."""


class TOTPInvalido(ErroCarteira):
    """Código TOTP ausente, incorreto ou expirado."""


class ArquivoInvalido(ErroCarteira):
    """Arquivo que não é uma carteira desta PoC ou com parâmetros fora dos limites."""


class CarteiraExistente(ErroCarteira):
    """Já existe carteira no destino; a PoC não sobrescreve sem pedido explícito."""


class CarteiraInexistente(ErroCarteira, FileNotFoundError):
    """Não há carteira no caminho informado (nunca criada ou eliminada)."""


def agora_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def caminho_padrao() -> Path:
    return paths.data_dir() / NOME_ARQUIVO


# --------------------------------------------------------------------------- #
# Parâmetros do scrypt
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ParametrosScrypt:
    """Parâmetros de produção: N = 2^17, r = 8, p = 1 (~128 MiB por derivação).

    ``SSI_SCRYPT_LOG2_N`` permite reduzir N em testes; o teste com a marca
    ``slow`` usa os parâmetros de produção.
    """

    log2_n: int = 17
    r: int = 8
    p: int = 1

    def __post_init__(self) -> None:
        if not (LOG2_N_MIN <= self.log2_n <= LOG2_N_MAX and 1 <= self.r <= 16 and 1 <= self.p <= 4):
            raise ArquivoInvalido(f"Parâmetros scrypt fora dos limites aceitos: {self}")

    @classmethod
    def padrao(cls) -> ParametrosScrypt:
        valor = os.environ.get("SSI_SCRYPT_LOG2_N")
        return cls(log2_n=int(valor)) if valor else cls()


PRODUCAO = ParametrosScrypt()


def _normalizar_senha(senha: str) -> bytes:
    return unicodedata.normalize("NFC", senha).encode("utf-8")


def derivar_chave(senha: str, sal: bytes, params: ParametrosScrypt) -> bytes:
    """Chave AES de 256 bits derivada da senha por scrypt."""
    kdf = Scrypt(salt=sal, length=32, n=2**params.log2_n, r=params.r, p=params.p)
    return kdf.derive(_normalizar_senha(senha))


def _b64(dados: bytes) -> str:
    return base64.b64encode(dados).decode("ascii")


def _de_b64(texto: str) -> bytes:
    return base64.b64decode(texto.encode("ascii"), validate=True)


def _aad(cabecalho: dict[str, Any]) -> bytes:
    return json.dumps(cabecalho, sort_keys=True, separators=(",", ":")).encode("utf-8")


# --------------------------------------------------------------------------- #
# Conteúdo da carteira
# --------------------------------------------------------------------------- #
@dataclass
class Carteira:
    """Conteúdo decifrado da carteira. Só existe em memória, na máquina do titular."""

    did: str
    chave_privada: str = field(repr=False)
    segredo_totp: str = field(repr=False)
    criada_em: str = field(default_factory=agora_utc)
    # nome -> {"valor": ..., "oculto": bool, "atualizado_em": str}
    atributos: dict[str, dict[str, Any]] = field(default_factory=dict)
    credenciais: list[dict[str, Any]] = field(default_factory=list)  # Épico 2
    disclosures: dict[str, list[Any]] = field(default_factory=dict)  # Épico 2
    consentimentos: list[dict[str, Any]] = field(default_factory=list)  # Épico 3: recibos
    acessos: list[dict[str, Any]] = field(default_factory=list)  # Épico 3: eventos de acesso
    aviso_aceito: dict[str, Any] | None = None  # Épico 3: {"versao", "aceito_em"}
    verificadores_bloqueados: list[str] = field(default_factory=list)  # Épico 3 (incidente C3)
    vault: dict[str, Any] = field(default_factory=dict)  # Épico 4
    historico: list[dict[str, Any]] = field(default_factory=list)
    # Rotação agendada no DIDRegistry: {"chave_privada", "endereco", "operacao", "eta"}
    rotacao_pendente: dict[str, Any] | None = field(default=None, repr=False)
    versao_formato: int = VERSAO_FORMATO

    # -- chaves ------------------------------------------------------------
    def par_de_chaves(self) -> ParDeChaves:
        return par_de_chave_privada(self.chave_privada)

    @property
    def endereco_controlador(self) -> str:
        """Endereço da chave que a carteira usa hoje (pode diferir do DID após rotação)."""
        return self.par_de_chaves().endereco

    # -- histórico local ---------------------------------------------------
    def registrar_evento(self, tipo: str, **detalhes: Any) -> None:
        self.historico.append({"tipo": tipo, "data": agora_utc(), **detalhes})

    # -- atributos (Controle: consultar, atualizar, ocultar, excluir) ------
    def definir_atributo(self, nome: str, valor: Any) -> None:
        nome = nome.strip()
        if not nome:
            raise ValueError("O nome do atributo não pode ser vazio.")
        anterior = self.atributos.get(nome, {})
        self.atributos[nome] = {
            "valor": valor,
            "oculto": bool(anterior.get("oculto", False)),
            "atualizado_em": agora_utc(),
        }
        self.registrar_evento("atributo_definido", atributo=nome)

    def ocultar_atributo(self, nome: str, oculto: bool = True) -> None:
        """Atributo oculto continua na carteira, mas não é oferecido em apresentações."""
        if nome not in self.atributos:
            raise KeyError(nome)
        self.atributos[nome]["oculto"] = oculto

    def excluir_atributo(self, nome: str) -> None:
        """Remove o atributo da carteira (e as *disclosures* com esse nome)."""
        if nome not in self.atributos:
            raise KeyError(nome)
        del self.atributos[nome]
        for cred_id, lista in self.disclosures.items():
            self.disclosures[cred_id] = [d for d in lista if _nome_disclosure(d) != nome]
        self.registrar_evento("atributo_excluido", atributo=nome)

    def atributos_visiveis(self) -> dict[str, Any]:
        return {n: a["valor"] for n, a in self.atributos.items() if not a.get("oculto")}

    # -- serialização ------------------------------------------------------
    def para_dict(self) -> dict[str, Any]:
        return copy.deepcopy(asdict(self))

    @classmethod
    def de_dict(cls, dados: dict[str, Any]) -> Carteira:
        conhecidos = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in dados.items() if k in conhecidos})


def _nome_disclosure(disclosure: Any) -> str | None:
    """Nome do atributo numa disclosure: string base64url do SD-JWT (formato da
    credencial, ver ``credentials.sd``), array ``[sal, nome, valor]`` ou ``{"nome": ...}``."""
    if isinstance(disclosure, str):
        try:
            texto = base64.urlsafe_b64decode(disclosure + "=" * (-len(disclosure) % 4))
            disclosure = json.loads(texto.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
    if isinstance(disclosure, (list, tuple)) and len(disclosure) == 3:
        return disclosure[1]
    if isinstance(disclosure, dict):
        return disclosure.get("nome")
    return None


def nova_carteira(par: ParDeChaves | None = None, segredo_totp: str | None = None) -> Carteira:
    """Cria a identidade localmente: chave secp256k1, DID e segredo TOTP. Sem rede."""
    par = par or gerar_par_de_chaves()
    carteira = Carteira(
        did=did_de_chaves(par),
        chave_privada=par.chave_privada_hex,
        segredo_totp=segredo_totp or mfa.gerar_segredo_totp(),
    )
    carteira.registrar_evento("identidade_criada")
    return carteira


# --------------------------------------------------------------------------- #
# Cifra (AES-256-GCM) do envelope
# --------------------------------------------------------------------------- #
def _cifrar_com_chave(
    carteira: Carteira, chave: bytes, sal: bytes, params: ParametrosScrypt, tipo: str
) -> bytes:
    cabecalho = {
        "formato": FORMATO,
        "versao": VERSAO_FORMATO,
        "tipo": tipo,
        "kdf": {
            "nome": "scrypt",
            "log2_n": params.log2_n,
            "r": params.r,
            "p": params.p,
            "sal": _b64(sal),
        },
        "cifra": {"nome": CIFRA, "nonce": _b64(secrets.token_bytes(TAMANHO_NONCE))},
    }
    texto = json.dumps(carteira.para_dict(), ensure_ascii=False).encode("utf-8")
    cifrado = AESGCM(chave).encrypt(_de_b64(cabecalho["cifra"]["nonce"]), texto, _aad(cabecalho))
    return (json.dumps({**cabecalho, "dados": _b64(cifrado)}, indent=2) + "\n").encode("utf-8")


def ler_cabecalho(dados: bytes) -> dict[str, Any]:
    """Cabeçalho público do envelope (sem decifrar). Valida formato e limites."""
    try:
        envelope = json.loads(dados.decode("utf-8"))
        kdf, cifra = envelope["kdf"], envelope["cifra"]
        if envelope["formato"] != FORMATO or envelope["versao"] != VERSAO_FORMATO:
            raise ArquivoInvalido("Formato ou versão de carteira não suportados.")
        if kdf["nome"] != "scrypt" or cifra["nome"] != CIFRA:
            raise ArquivoInvalido("A carteira deve usar scrypt e AES-256-GCM.")
        ParametrosScrypt(kdf["log2_n"], kdf["r"], kdf["p"])
        for campo in (kdf["sal"], cifra["nonce"], envelope["dados"]):
            _de_b64(campo)
    except ArquivoInvalido:
        raise
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise ArquivoInvalido("Arquivo não é uma carteira válida da PoC4.") from exc
    return envelope


def _decifrar(dados: bytes, senha: str) -> tuple[Carteira, bytes, bytes, ParametrosScrypt, str]:
    envelope = ler_cabecalho(dados)
    kdf = envelope["kdf"]
    params = ParametrosScrypt(kdf["log2_n"], kdf["r"], kdf["p"])
    sal = _de_b64(kdf["sal"])
    chave = derivar_chave(senha, sal, params)
    cabecalho = {k: v for k, v in envelope.items() if k != "dados"}
    try:
        texto = AESGCM(chave).decrypt(
            _de_b64(envelope["cifra"]["nonce"]), _de_b64(envelope["dados"]), _aad(cabecalho)
        )
    except InvalidTag as exc:
        raise SenhaIncorreta("Senha incorreta ou arquivo da carteira adulterado.") from exc
    carteira = Carteira.de_dict(json.loads(texto.decode("utf-8")))
    return carteira, chave, sal, params, envelope["tipo"]


def cifrar(
    carteira: Carteira, senha: str, params: ParametrosScrypt | None = None, tipo: str = "carteira"
) -> bytes:
    """Envelope cifrado com sal e nonce novos."""
    params = params or ParametrosScrypt.padrao()
    sal = secrets.token_bytes(TAMANHO_SAL)
    return _cifrar_com_chave(carteira, derivar_chave(senha, sal, params), sal, params, tipo)


def decifrar(dados: bytes, senha: str) -> Carteira:
    return _decifrar(dados, senha)[0]


# --------------------------------------------------------------------------- #
# Arquivos
# --------------------------------------------------------------------------- #
def _gravar_atomico(caminho: Path, dados: bytes) -> None:
    """Grava em arquivo temporário (0600) e troca de nome: nunca deixa meio arquivo."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(f".{caminho.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(dados)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, caminho)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def apagar_com_sobrescrita(caminho: Path) -> bool:
    """Sobrescreve o arquivo com bytes aleatórios e o remove.

    Limite (ver ``retencao-eliminacao-e-direitos-do-titular.md``): em SSD e em
    sistemas com *journaling* a sobrescrita não garante apagamento físico; o
    que torna o conteúdo irrecuperável é a cifra, cuja chave depende da senha.
    """
    caminho = Path(caminho)
    if not caminho.is_file():
        return False
    tamanho = caminho.stat().st_size
    with open(caminho, "r+b") as f:
        f.write(secrets.token_bytes(max(tamanho, 1)))
        f.flush()
        os.fsync(f.fileno())
    caminho.unlink()
    return True


class SessaoCarteira:
    """Carteira aberta: conteúdo em memória + chave derivada (evita repetir o scrypt
    a cada gravação). Use :meth:`criar`, :meth:`abrir` ou :meth:`importar`."""

    def __init__(
        self, carteira: Carteira, caminho: Path, chave: bytes, sal: bytes, params: ParametrosScrypt
    ) -> None:
        self.carteira = carteira
        self.caminho = Path(caminho)
        self._chave = chave
        self._sal = sal
        self._params = params

    def __repr__(self) -> str:
        return f"SessaoCarteira(did={self.carteira.did!r}, caminho={str(self.caminho)!r})"

    # -- ciclo de vida -----------------------------------------------------
    @classmethod
    def criar(
        cls,
        senha: str,
        caminho: Path | None = None,
        *,
        carteira: Carteira | None = None,
        params: ParametrosScrypt | None = None,
    ) -> SessaoCarteira:
        """Cria a identidade (se ``carteira`` não for dada) e grava o arquivo cifrado."""
        mfa.validar_senha(senha)
        caminho = Path(caminho or caminho_padrao())
        if caminho.exists():
            raise CarteiraExistente(f"Já existe uma carteira em {caminho}.")
        params = params or ParametrosScrypt.padrao()
        sal = secrets.token_bytes(TAMANHO_SAL)
        sessao = cls(
            carteira or nova_carteira(), caminho, derivar_chave(senha, sal, params), sal, params
        )
        sessao.salvar()
        return sessao

    @classmethod
    def abrir(cls, senha: str, codigo_totp: str, caminho: Path | None = None) -> SessaoCarteira:
        """Abre com senha **e** TOTP.

        Senha errada: :class:`SenhaIncorreta`; código errado: :class:`TOTPInvalido`.
        """
        caminho = Path(caminho or caminho_padrao())
        if not caminho.is_file():
            raise CarteiraInexistente(f"Nenhuma carteira em {caminho}.")
        carteira, chave, sal, params, tipo = _decifrar(caminho.read_bytes(), senha)
        if tipo != "carteira":
            raise ArquivoInvalido("Este arquivo é uma exportação; use importar().")
        if not mfa.verificar_codigo(carteira.segredo_totp, codigo_totp):
            raise TOTPInvalido("Código TOTP incorreto ou expirado.")
        return cls(carteira, caminho, chave, sal, params)

    def salvar(self) -> None:
        dados = _cifrar_com_chave(self.carteira, self._chave, self._sal, self._params, "carteira")
        _gravar_atomico(self.caminho, dados)

    def fechar(self) -> None:
        """Descarta a chave derivada e o conteúdo em memória."""
        self._chave = b""
        self.carteira = None  # type: ignore[assignment]

    # -- portabilidade (US05) ----------------------------------------------
    def exportar(self, senha_exportacao: str, params: ParametrosScrypt | None = None) -> bytes:
        """Arquivo cifrado com a senha escolhida para a exportação (sal e nonce novos)."""
        mfa.validar_senha(senha_exportacao)
        self.carteira.registrar_evento("carteira_exportada")
        self.salvar()
        return cifrar(self.carteira, senha_exportacao, params or self._params, tipo="exportacao")

    @classmethod
    def importar(
        cls,
        dados: bytes,
        senha_exportacao: str,
        caminho: Path | None = None,
        *,
        nova_senha: str | None = None,
        params: ParametrosScrypt | None = None,
    ) -> SessaoCarteira:
        """Grava a carteira exportada numa instância limpa (não sobrescreve).

        O DID, a chave, o segredo TOTP, os atributos e as credenciais são os
        mesmos do arquivo exportado. A carteira importada fica protegida por
        ``nova_senha`` (ou pela própria senha da exportação).
        """
        carteira = decifrar(dados, senha_exportacao)
        senha = nova_senha or senha_exportacao
        carteira.registrar_evento("carteira_importada")
        return cls.criar(senha, caminho, carteira=carteira, params=params)
