"""Cliente HTTP de la API de la Oficina Virtual (/api/v0)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from . import API, __version__
from . import session as sess
from .errors import AuthRequired, Blocked, NotFound, UpstreamError

USER_AGENT = f"denuncias-cli/{__version__} (+https://github.com/adriaansaeez/denuncias-cli)"
TIMEOUT = httpx.Timeout(25.0, connect=10.0)


class Client:
    def __init__(self, session: sess.Session | None = None, *, transport: httpx.BaseTransport | None = None,
                 base_url: str = API):
        self.session = session
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json", "locale": "es"}
        self._http = httpx.Client(base_url=base_url, headers=headers, timeout=TIMEOUT, transport=transport,
                                  follow_redirects=False)
        self.retries: list[dict] = []
        self.last_headers: dict[str, str] = {}

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _headers(self, auth: bool) -> dict:
        if not auth:
            return {}
        if self.session is None:
            self.session = sess.load(required=True)
        return {"Authorization": f"Bearer {self.session.access}"}

    def request(self, method: str, path: str, *, auth: bool = False, json: Any = None,
                params: dict | None = None, raw: bool = False, headers: dict | None = None) -> Any:
        tries = 0
        errors: list[str] = []
        while True:
            tries += 1
            try:
                r = self._http.request(method, path, json=json, params=params, headers={**self._headers(auth), **(headers or {})})
            except httpx.TransportError as e:
                errors.append(f"conexión ({type(e).__name__})")
                if tries < 3 and method == "GET":
                    time.sleep(tries)
                    continue
                raise UpstreamError(f"No se pudo conectar con denuncias.policia.es: {e}",
                                    details={"tries": tries, "errors": errors}) from e
            if r.status_code in (502, 500) and method == "GET" and tries < 3:
                errors.append(f"server error ({r.status_code})")
                time.sleep(tries)
                continue
            if tries > 1:
                self.retries.append({"request": f"{method} {path}", "tries": tries, "errors": errors,
                                     "recovered": r.status_code < 400})
            self.last_headers = {k.lower(): v for k, v in r.headers.items()}
            return self._handle(r, raw)

    def _handle(self, r: httpx.Response, raw: bool) -> Any:
        body: Any
        try:
            body = r.json()
        except ValueError:
            body = r.text[:500]
        code = body.get("code") if isinstance(body, dict) else None
        if r.status_code == 401:
            raise AuthRequired("La Oficina Virtual rechaza la sesión (401).",
                               hint="Ejecuta `denuncias auth login`.")
        if r.status_code == 403 and code == "CLAVE_REQUIRED":
            raise AuthRequired("Este trámite exige identificación con Cl@ve o DNIe.", details=body)
        if r.status_code == 403:
            raise Blocked("Acceso denegado por la Oficina Virtual (403).", details=body)
        if r.status_code == 404:
            raise NotFound("Recurso no encontrado en la Oficina Virtual.", details={"path": str(r.url.path)})
        if r.status_code == 429:
            raise Blocked("Demasiadas peticiones (429). Espera antes de reintentar.",
                          details={"retry_after": r.headers.get("Retry-After")})
        if r.status_code == 503:
            raise Blocked("Servicio en mantenimiento o no disponible (503).", details=body)
        if r.status_code >= 400:
            raise UpstreamError(f"Error {r.status_code} de la Oficina Virtual.", details=body)
        if raw:
            return body
        if isinstance(body, dict) and body.get("error") is True:
            raise UpstreamError(body.get("message") or "La Oficina Virtual devolvió un error.", details=body)
        return body

    def get(self, path: str, **kw: Any) -> Any:
        return self.request("GET", path, **kw)

    def post(self, path: str, body: Any = None, **kw: Any) -> Any:
        return self.request("POST", path, json=body if body is not None else {}, **kw)


def unwrap(body: Any) -> Any:
    """La API envuelve casi todo en {"error": false, "data": ...} o {"ok": true, "data": ...}."""
    if isinstance(body, dict) and "data" in body and ("error" in body or "ok" in body):
        return body["data"]
    return body
