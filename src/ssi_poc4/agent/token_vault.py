"""Tokenização reversível de PII e *vault* local cifrado (US13).

Cada PII encontrada por :mod:`pii_detector` vira um token (``<CPF_1>``,
``<EMAIL_2>``...). O mesmo dado recebe sempre o mesmo token na sessão, para o LLM
conseguir se referir a ele ("o <CPF_1> informado").

O *vault* guarda o mapeamento token -> valor **cifrado com AES-256-GCM** sob uma
chave aleatória de sessão, que só existe na memória do processo da carteira. O
índice que reconhece um valor já tokenizado usa HMAC-SHA-256 com outra chave de
sessão, de modo que nem o índice contém o valor em claro. Conforme
``config/retencao.yaml`` (``sessao_agente.vault_expira_no_fim_da_sessao: true``), o
vault não é gravado em disco: :meth:`TokenVault.encerrar` descarta as chaves e,
com elas, qualquer possibilidade de desfazer os tokens.

A **detokenização** é feita só para exibir a resposta ao titular, dentro da
carteira (``app/agente_ui.py``); o texto que vai ao LLM, ao histórico da conversa e
ao registro do prompt fica sempre tokenizado.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from collections import Counter
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ssi_poc4.agent import pii_detector
from ssi_poc4.agent.pii_detector import Entidade

RE_TOKEN = re.compile(r"<(CPF|CNPJ|EMAIL|PIX|TELEFONE|NOME|DADO)_(\d+)>")


class VaultEncerrado(RuntimeError):
    """O vault já foi encerrado (fim da sessão): os tokens não podem mais ser desfeitos."""


@dataclass(frozen=True)
class TextoTokenizado:
    texto: str
    entidades: tuple[Entidade, ...] = ()
    tokens: tuple[str, ...] = ()

    @property
    def por_tipo(self) -> dict[str, int]:
        return dict(Counter(e.tipo for e in self.entidades))


@dataclass
class TokenVault:
    """Mapeamento token <-> PII de uma sessão, cifrado em memória."""

    _chave: bytes | None = field(default_factory=lambda: AESGCM.generate_key(bit_length=256))
    _chave_indice: bytes | None = field(default_factory=lambda: os.urandom(32))
    _cifrados: dict[str, tuple[bytes, bytes]] = field(default_factory=dict)
    _indice: dict[str, str] = field(default_factory=dict)
    _contadores: Counter = field(default_factory=Counter)

    # -- estado ------------------------------------------------------------
    @property
    def ativo(self) -> bool:
        return self._chave is not None

    def __len__(self) -> int:
        return len(self._cifrados)

    def tokens(self) -> list[str]:
        return list(self._cifrados)

    def encerrar(self) -> None:
        """Fim da sessão: descarta as chaves e o conteúdo cifrado."""
        self._chave = self._chave_indice = None
        self._cifrados.clear()
        self._indice.clear()
        self._contadores.clear()

    def _exigir_ativo(self) -> tuple[bytes, bytes]:
        if self._chave is None or self._chave_indice is None:
            raise VaultEncerrado("O vault desta sessão foi encerrado.")
        return self._chave, self._chave_indice

    # -- tokenização -------------------------------------------------------
    def token_para(self, tipo: str, valor: str) -> str:
        """Token do valor (o mesmo valor normalizado sempre recebe o mesmo token)."""
        chave, chave_indice = self._exigir_ativo()
        normal = pii_detector.normalizar(tipo, valor)
        marca = hmac.new(chave_indice, f"{tipo}\x00{normal}".encode(), hashlib.sha256).hexdigest()
        if marca in self._indice:
            return self._indice[marca]
        self._contadores[tipo] += 1
        token = f"<{tipo}_{self._contadores[tipo]}>"
        nonce = os.urandom(12)
        self._cifrados[token] = (
            nonce,
            AESGCM(chave).encrypt(nonce, valor.encode(), token.encode()),
        )
        self._indice[marca] = token
        return token

    def tokenizar(self, texto: str) -> TextoTokenizado:
        """Substitui toda PII detectada por tokens."""
        entidades = pii_detector.detectar(texto)
        partes, fim, tokens = [], 0, []
        for e in entidades:
            token = self.token_para(e.tipo, e.valor)
            partes.append(texto[fim : e.inicio])
            partes.append(token)
            tokens.append(token)
            fim = e.fim
        partes.append(texto[fim:])
        return TextoTokenizado("".join(partes), tuple(entidades), tuple(tokens))

    # -- detokenização (só para exibição ao titular) -----------------------
    def valor(self, token: str) -> str | None:
        chave, _ = self._exigir_ativo()
        item = self._cifrados.get(token)
        if item is None:
            return None
        nonce, cifrado = item
        return AESGCM(chave).decrypt(nonce, cifrado, token.encode()).decode()

    def detokenizar(self, texto: str) -> str:
        """Troca os tokens conhecidos pelos valores. Use apenas na exibição ao titular."""
        if not self.ativo:
            return texto

        def troca(m: re.Match[str]) -> str:
            v = self.valor(m.group(0))
            return v if v is not None else m.group(0)

        return RE_TOKEN.sub(troca, texto)

    def conteudo_em_memoria(self) -> bytes:
        """Bytes guardados pelo vault (para testes: nenhum valor em claro)."""
        partes = [n + c for n, c in self._cifrados.values()]
        partes += [k.encode() + v.encode() for k, v in self._indice.items()]
        return b"".join(partes)
