"""Old case ids keep working: a merged case is rewritten to its account's expediente before any handler runs.

The frontend stores a ``caseId`` per conversation, and every store and endpoint takes ``case_id``. After the merge
(``fusion.py``) those ids are aliases. Rather than teach dozens of endpoints about them, this ASGI middleware rewrites
the three places a case id travels — the path (``/cases/{id}/…``), the query (``?case_id=``) and a JSON body's
top-level ``case_id`` — so every endpoint sees the account's id and the ownership check runs on it. It only reads
the body of JSON writes that mention ``case_id``, and does nothing while no case has been merged.

Temporary by design: once the frontend asks for the account (``GET /cuenta``) and stops sending per-conversation
ids, it can go (docs/adr/0010-lo-personal-es-de-la-cuenta.md).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
import json
import logging
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode

from asistente.plataforma.cuenta.expediente import hay_alias, resolver

logger = logging.getLogger(__name__)

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_RUTA = re.compile(r"^/cases/([^/]+)(/.*)?$")
_MAX_CUERPO = 8 * 1024 * 1024


class AliasDeCasos:
    """ASGI middleware. ``db_path`` is read per request (the tests and the API swap databases)."""

    def __init__(self, app: ASGIApp, *, db_path: Callable[[], str]) -> None:
        self.app = app
        self.db_path = db_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            ruta_db = self.db_path()
            activo = bool(ruta_db) and hay_alias(ruta_db)
        except Exception:  # a database that cannot be opened must not take the API down with it
            logger.exception("case aliases unavailable")
            activo = False
        if not activo:
            await self.app(scope, receive, send)
            return
        scope = dict(scope)
        self._ruta(scope, ruta_db)
        self._query(scope, ruta_db)
        cabeceras = {k.lower(): v for k, v in scope.get("headers") or []}
        es_json = cabeceras.get(b"content-type", b"").split(b";")[0].strip() == b"application/json"
        if scope.get("method") not in ("POST", "PUT", "PATCH") or not es_json:
            await self.app(scope, receive, send)
            return
        cuerpo, mas = await _leer(receive)
        if mas or b'"case_id"' not in cuerpo:
            await self.app(scope, _repetir(cuerpo, receive, mas), send)
            return
        nuevo = _reescribir_cuerpo(cuerpo, ruta_db)
        if nuevo is not cuerpo:
            scope["headers"] = [
                (k, str(len(nuevo)).encode() if k.lower() == b"content-length" else v) for k, v in scope["headers"]
            ]
        await self.app(scope, _repetir(nuevo, receive, False), send)

    @staticmethod
    def _ruta(scope: Scope, ruta_db: str) -> None:
        encontrada = _RUTA.match(scope.get("path") or "")
        if encontrada is None:
            return
        cuenta = resolver(ruta_db, encontrada.group(1))
        if cuenta != encontrada.group(1):
            scope["path"] = f"/cases/{cuenta}{encontrada.group(2) or ''}"
            scope["raw_path"] = scope["path"].encode()

    @staticmethod
    def _query(scope: Scope, ruta_db: str) -> None:
        crudo = scope.get("query_string") or b""
        if b"case_id=" not in crudo:
            return
        pares = parse_qsl(crudo.decode("latin-1"), keep_blank_values=True)
        cambiados = [(k, resolver(ruta_db, v) if k == "case_id" else v) for k, v in pares]
        if cambiados != pares:
            scope["query_string"] = urlencode(cambiados).encode("latin-1")


async def _leer(receive: Receive) -> tuple[bytes, bool]:
    """The whole body, or what was read before it grew past the cap (then ``mas`` is True: passed on untouched)."""
    trozos: list[bytes] = []
    total = 0
    while True:
        mensaje = await receive()
        if mensaje["type"] != "http.request":
            return b"".join(trozos), False
        trozo = mensaje.get("body", b"")
        trozos.append(trozo)
        total += len(trozo)
        if not mensaje.get("more_body"):
            return b"".join(trozos), False
        if total > _MAX_CUERPO:
            return b"".join(trozos), True


def _repetir(cuerpo: bytes, receive: Receive, mas: bool) -> Receive:
    enviado = False

    async def recibir() -> Message:
        nonlocal enviado
        if not enviado:
            enviado = True
            return {"type": "http.request", "body": cuerpo, "more_body": mas}
        return await receive()

    return recibir


def _reescribir_cuerpo(cuerpo: bytes, ruta_db: str) -> bytes:
    try:
        datos = json.loads(cuerpo)
    except ValueError:
        return cuerpo
    if not isinstance(datos, dict) or not isinstance(datos.get("case_id"), str):
        return cuerpo
    cuenta = resolver(ruta_db, datos["case_id"])
    if cuenta == datos["case_id"]:
        return cuerpo
    datos["case_id"] = cuenta
    return json.dumps(datos, ensure_ascii=False).encode("utf-8")


__all__ = ["AliasDeCasos"]
