"""Cifratura AES-256-GCM con chiave da PBKDF2-SHA256 della frase segreta (JR_PAGE_KEY).

Lo stesso formato è decifrato nel browser da site/index.html con WebCrypto.
"""
from __future__ import annotations

import base64
import gzip
import json
import os

ITERAZIONI = 310_000
MIN_CHIAVE = 12


def _chiave(frase: str, sale: bytes, iterazioni: int) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=sale, iterations=iterazioni).derive(frase.encode())


def cifra(dati: object, frase: str) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if len(frase or "") < MIN_CHIAVE:
        raise SystemExit(f"JR_PAGE_KEY assente o più corta di {MIN_CHIAVE} caratteri: niente viene pubblicato")
    grezzo = gzip.compress(json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    sale, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_chiave(frase, sale, ITERAZIONI)).encrypt(iv, grezzo, None)
    b64 = lambda b: base64.b64encode(b).decode()
    return dict(v=1, alg="AES-256-GCM", kdf="PBKDF2-SHA256", iter=ITERAZIONI, salt=b64(sale), iv=b64(iv), ct=b64(ct))


def decifra(blob: dict, frase: str) -> object:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    d = base64.b64decode
    grezzo = AESGCM(_chiave(frase, d(blob["salt"]), blob["iter"])).decrypt(d(blob["iv"]), d(blob["ct"]), None)
    return json.loads(gzip.decompress(grezzo))
