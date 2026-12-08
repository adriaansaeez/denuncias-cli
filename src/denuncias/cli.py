"""Punto de entrada: `denuncias ...`. stdout siempre es JSON; errores en stderr con código de salida."""

from __future__ import annotations

import sys
import webbrowser
from functools import wraps
from typing import Any, Callable, Optional

import typer

from . import BASE_URL, __version__, auth, catalog, expediente, public, questionnaire, submit, triage
from .client import Client
from .errors import CLIError, UsageError
from .output import emit, emit_error

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="CLI JSON para preparar denuncias en la Oficina Virtual de Denuncias de la Policía Nacional "
         "(denuncias.policia.es). Pensado para agentes: stdout siempre es JSON.",
)
auth_app = typer.Typer(help="Sesión en la Oficina Virtual (el inicio de sesión lo hace una persona).", no_args_is_help=True)
app.add_typer(auth_app, name="auth")


def command(fn: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(fn)
    def wrapper(*a: Any, **kw: Any) -> None:
        try:
            result = fn(*a, **kw)
        except CLIError as e:
            emit_error(e)
            raise typer.Exit(e.exit_code)
        except KeyboardInterrupt:
            raise typer.Exit(130)
        if result is not None:
            emit(result)
    return wrapper


@app.command()
@command
def version() -> dict:
    """Versión del CLI."""
    return {"version": __version__}


@app.command()
@command
def tipos(
    disponibilidad: bool = typer.Option(True, help="Consulta en la web qué tipos están desactivados ahora."),
) -> dict:
    """Todos los tipos de denuncia de la Oficina Virtual, con sus secciones y bloques de datos."""
    off: list[str] = []
    aviso = None
    if disponibilidad:
        try:
            with Client() as c:
                off = public.availability(c)["no_disponibles"]
        except CLIError as e:
            aviso = f"No se pudo consultar la disponibilidad: {e.message}"
    items = []
    for t in catalog.TIPOS:
        d = t.to_dict()
        d["disponible"] = not t.planificado and t.id_logic not in off
        items.append(d)
    return {"count": len(items), "tipos": items, "no_denunciables_online": catalog.NO_DENUNCIABLES,
            "limites": catalog.LIMITES, "aviso": aviso}


@app.command()
@command
def tipo(tipo_id: str = typer.Argument(..., help="Id del tipo (ver `denuncias tipos`).")) -> dict:
    """Detalle de un tipo y la información previa oficial (qué es, advertencias, qué datos hacen falta)."""
    t = catalog.get(tipo_id)
    with Client() as c:
        info = public.info(c, t)
    return {**t.to_dict(), "info": info}


@app.command("triage")
@command
def triage_cmd(
    respuesta: list[str] = typer.Option([], "--respuesta", "-r",
                                        help="Id de la opción elegida en cada pregunta, en orden. Repetible."),
) -> dict:
    """Árbol oficial de preguntas para averiguar el tipo de denuncia. Sin respuestas devuelve la primera pregunta."""
    return triage.advance(respuesta)


@app.command()
@command
def estado() -> dict:
    """Estado público de la Oficina Virtual: tipos desactivados y límites de adjuntos."""
    with Client() as c:
        return {"disponibilidad": public.availability(c), "config": public.config(c)}


@app.command()
@command
def plantilla(tipo_id: str = typer.Argument(..., help="Id del tipo.")) -> dict:
    """Expediente JSON vacío para ese tipo, listo para que el agente lo rellene."""
    return expediente.skeleton(catalog.get(tipo_id))


@app.command()
@command
def validar(fichero: str = typer.Argument(..., help="Expediente JSON (o - para stdin)."),
            para_enviar: bool = typer.Option(False, "--para-enviar", help="Exige también las declaraciones de la persona.")) -> dict:
    """Valida un expediente sin enviar nada. Sale con código 6 si hay errores."""
    res = expediente.validate(expediente.load(fichero), for_submit=para_enviar)
    if not res["valido"]:
        emit(res)
        raise typer.Exit(6)
    return res


@app.command()
@command
def resumen(fichero: str = typer.Argument(..., help="Expediente JSON (o - para stdin).")) -> dict:
    """Resumen legible para que la persona revise la denuncia antes de presentarla."""
    return submit.resumen(expediente.load(fichero))


@app.command()
@command
def cuestionario(
    tipo_id: str = typer.Argument(..., help="Id del tipo."),
    raw: bool = typer.Option(True, help="Incluir la plantilla original de la web."),
) -> dict:
    """Preguntas del relato de ese tipo, leídas en vivo de la web (requiere sesión)."""
    with Client() as c:
        return questionnaire.questionnaire(c, catalog.get(tipo_id), include_raw=raw)


@app.command()
@command
def plantillas() -> dict:
    """Plantillas de cuestionario que la web tiene ahora (requiere sesión)."""
    with Client() as c:
        items = questionnaire.templates(c)
    return {"count": len(items), "plantillas": items}


@app.command()
@command
def opciones(lista: str = typer.Argument(..., help="Nombre de la lista, p. ej. sexos, documentos-expedidos."),
             params: Optional[str] = typer.Option(None, help="Parámetro de la lista (p. ej. código de provincia).")) -> dict:
    """Valores válidos de una lista de la web (requiere sesión)."""
    with Client() as c:
        return questionnaire.options(c, lista, params)


@app.command()
@command
def enviar(fichero: str = typer.Argument(..., help="Expediente JSON."),
           confirmo: bool = typer.Option(False, "--confirmo", help="La persona ha revisado el resumen y confirma presentar la denuncia.")) -> dict:
    """Presenta la denuncia. Sin --confirmo nunca envía nada (código 8)."""
    return submit.enviar(expediente.load(fichero), confirmo=confirmo)


@app.command()
@command
def abrir(imprimir: bool = typer.Option(False, "--imprimir", help="Solo imprime la URL.")) -> dict:
    """Abre la Oficina Virtual en el navegador."""
    url = BASE_URL + "/home"
    if not imprimir:
        webbrowser.open(url)
    return {"url": url}


@app.command()
@command
def api(ruta: str = typer.Argument(..., help="Ruta bajo /api/v0, p. ej. /a7t/templates/es"),
        sin_sesion: bool = typer.Option(False, "--sin-sesion", help="No enviar el token.")) -> Any:
    """GET de solo lectura a la API de la web, para explorar (no permite escribir)."""
    if not ruta.startswith("/"):
        raise UsageError("La ruta debe empezar por /")
    with Client() as c:
        return c.get(ruta, auth=not sin_sesion, raw=True)


@auth_app.command("login")
@command
def auth_login(timeout: int = typer.Option(20, help="Minutos de espera."),
               clave: bool = typer.Option(False, "--clave", help="Entrar con Cl@ve/DNIe en vez de SMS+email.")) -> dict:
    """Abre un navegador en la web oficial para que la PERSONA inicie sesión (CAPTCHA, SMS y email)."""
    sys.stderr.write("Abriendo denuncias.policia.es. Completa el acceso en el navegador; el CLI esperará.\n")
    return auth.login(timeout_min=timeout, clave=clave)


@auth_app.command("status")
@command
def auth_status() -> dict:
    """¿Hay sesión válida y cuánto le queda?"""
    return auth.status()


@auth_app.command("extend")
@command
def auth_extend() -> dict:
    """Pide a la web alargar la sesión."""
    return auth.extend()


@auth_app.command("logout")
@command
def auth_logout() -> dict:
    """Cierra la sesión y borra el token guardado."""
    return auth.logout()


def main() -> None:
    app()


if __name__ == "__main__":
    main()
