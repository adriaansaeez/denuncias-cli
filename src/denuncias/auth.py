"""Inicio de sesión: siempre lo hace una persona.

La Oficina Virtual exige reCAPTCHA Enterprise, un código por SMS y confirmar un enlace por email.
El CLI no intenta resolver nada de eso: abre un navegador visible en la web oficial, la persona
completa el acceso, y el CLI guarda el token de sesión que la web recibe al terminar.
"""

from __future__ import annotations

import time
from typing import Any

from . import BASE_URL
from . import session as sess
from .client import Client, unwrap
from .errors import AuthRequired, CLIError, UsageError

LOGIN_URL = BASE_URL + "/verify-contact?digital-sign=false"
LOGIN_URL_CLAVE = BASE_URL + "/home"


def _extract_token(body: Any) -> dict | None:
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        return None
    tok = data.get("token") if isinstance(data.get("token"), dict) else data
    return tok if isinstance(tok, dict) and tok.get("access") else None


def login(*, timeout_min: int = 20, clave: bool = False) -> dict:
    from playwright.sync_api import sync_playwright

    captured: dict[str, Any] = {}

    def on_response(resp: Any) -> None:
        url = resp.url
        if "/auth/ovd/" not in url or resp.request.method != "POST":
            return
        if not (url.endswith("/auth/ovd/login") or url.endswith("/forward-complaint/login")
                or "/saml/" in url or url.endswith("/auth/ovd/extend")):
            return
        try:
            tok = _extract_token(resp.json())
        except Exception:
            return
        if tok:
            captured["token"] = tok

    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(locale="es-ES")
        page.on("response", on_response)
        page.goto(LOGIN_URL_CLAVE if clave else LOGIN_URL)
        deadline = time.time() + timeout_min * 60
        while "token" not in captured:
            if time.time() > deadline:
                browser.close()
                raise AuthRequired(f"No se completó el inicio de sesión en {timeout_min} minutos.")
            if page.is_closed():
                raise AuthRequired("Se cerró el navegador antes de terminar el inicio de sesión.")
            page.wait_for_timeout(500)
        ls = page.evaluate("() => ({u: localStorage.getItem('userOvd'), s: localStorage.getItem('session')})")
        browser.close()

    def _clean(v: Any) -> str | None:
        return v.strip('"') if isinstance(v, str) else None

    s = sess.from_token(captured["token"], user_id=_clean(ls.get("u")), session_id=_clean(ls.get("s")))
    path = sess.save(s)
    return {**s.public(), "guardada_en": str(path)}


def _launch(p: Any) -> Any:
    """Usa el Chrome o Edge que ya tenga la persona; si no hay ninguno, descarga Chromium una vez."""
    for channel in ("chrome", "msedge"):
        try:
            return p.chromium.launch(headless=False, channel=channel)
        except Exception:
            continue
    try:
        return p.chromium.launch(headless=False)
    except Exception:
        import subprocess
        import sys

        sys.stderr.write("No hay Chrome ni Edge instalados: descargando Chromium (solo la primera vez)...\n")
        r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                           stdout=sys.stderr, stderr=sys.stderr)
        if r.returncode != 0:
            raise UsageError("No se pudo preparar un navegador para iniciar sesión.",
                             hint="Instala Google Chrome y vuelve a ejecutar `denuncias auth login`.")
        return p.chromium.launch(headless=False)


def status() -> dict:
    s = sess.load(required=False)
    if s is None:
        return {"autenticado": False}
    return s.public()


def extend() -> dict:
    s = sess.load(required=True)
    assert s is not None
    if not (s.user_id and s.session_id):
        raise CLIError("La sesión guardada no tiene userId/sessionId; no se puede extender.")
    with Client(s) as c:
        body = c.post("/auth/ovd/extend", {"userId": s.user_id, "sessionId": s.session_id, "extendedByUser": True},
                      auth=True)
    tok = _extract_token(body) or (unwrap(body) if isinstance(unwrap(body), dict) else None)
    if tok and tok.get("access"):
        s = sess.from_token(tok, user_id=s.user_id, session_id=s.session_id)
        sess.save(s)
    return s.public()


def logout() -> dict:
    s = sess.load(required=False)
    remote = False
    if s is not None and not s.expired:
        try:
            with Client(s) as c:
                c.post("/auth/ovd/logout", {}, auth=True, raw=True)
                remote = True
        except CLIError:
            remote = False
    return {"sesion_borrada": sess.clear(), "logout_remoto": remote}
