# denuncias-cli

CLI para preparar denuncias en la **Oficina Virtual de Denuncias de la Policía Nacional**
([denuncias.policia.es](https://denuncias.policia.es)) desde la terminal. Está pensado para que un agente
(Instinct, Muse, Grok o cualquier otro harness) lo use a partir de lo que le cuenta una persona. Todos los
comandos escriben JSON en stdout y los errores van a stderr con un código de salida estable.

> **No oficial.** No tiene relación con la Policía Nacional ni con el Ministerio del Interior. Usa la misma API
> web que la Oficina Virtual. Esa API no está documentada y puede cambiar sin aviso.
>
> **Una denuncia falsa es delito** (arts. 456 y 457 del Código Penal). El CLI nunca presenta nada sin la
> confirmación explícita de la persona denunciante.

## Instalar

Necesitas Python 3.12+ y [uv](https://docs.astral.sh/uv/).

```sh
uv tool install 'denuncias-cli[login] @ git+https://github.com/adriaansaeez/denuncias-cli'
playwright install chromium     # solo para `denuncias auth login`
denuncias --help
```

## Flujo para un agente

```sh
denuncias triage                                   # 1. primera pregunta del triage oficial
denuncias triage -r denunciar -r perdido           #    ... hasta llegar a un tipo (o a "no denunciable")
denuncias tipo extravio                            # 2. qué es, advertencias y qué datos hacen falta
denuncias plantilla extravio > exp.json            # 3. expediente vacío que el agente rellena
denuncias validar exp.json                         # 4. validación local (código 6 si hay errores)
denuncias auth login                               # 5. la PERSONA inicia sesión (CAPTCHA + SMS + email)
denuncias cuestionario extravio                    # 6. preguntas del relato, leídas en vivo de la web
denuncias opciones documentos-expedidos            #    valores válidos de las listas de la web
denuncias resumen exp.json                         # 7. resumen para que la persona lo revise
denuncias enviar exp.json --confirmo               # 8. solo con el sí explícito de la persona
```

La guía completa para agentes está en [AGENTS.md](AGENTS.md).

## Comandos

| Comando | Sesión | Qué hace |
|---|---|---|
| `tipos` | no | Los 23 tipos de la web (20 activos), con secciones, bloques de datos y disponibilidad actual |
| `tipo ID` | no | Detalle e información previa oficial (definición, advertencias, consejos, qué necesita) |
| `triage [-r OPCION ...]` | no | Árbol oficial de preguntas para dar con el tipo; detecta los casos no denunciables online |
| `estado` | no | Tipos desactivados ahora y límites de adjuntos |
| `plantilla ID` | no | Expediente JSON vacío para ese tipo |
| `validar FICHERO [--para-enviar]` | no | Validación local: obligatorios, DNI/NIE, fechas, mayoría de edad, adjuntos… |
| `resumen FICHERO` | no | Texto legible para que la persona revise la denuncia |
| `auth login [--clave]` | – | Abre un navegador en la web oficial. La persona completa el acceso y el CLI guarda la sesión |
| `auth status` / `extend` / `logout` | – | Estado, ampliación y cierre de la sesión |
| `plantillas` | sí | Plantillas de cuestionario que la web tiene ahora |
| `cuestionario ID` | sí | Preguntas del relato de ese tipo (en vivo), más la plantilla original en `raw` |
| `opciones LISTA [--params P]` | sí | Listas de valores de la web (`sexos`, `documentos-expedidos`, …) |
| `api RUTA` | opcional | GET de solo lectura a `/api/v0`, para explorar |
| `enviar FICHERO --confirmo` | sí | Presentación (ver *Estado*) |
| `abrir` | no | Abre la Oficina Virtual en el navegador |

### Códigos de salida

| Código | Significado |
|---|---|
| 0 | OK |
| 2 | Uso incorrecto (opción o respuesta de triage no válida) |
| 3 | Hace falta iniciar sesión, o la sesión caducó (máximo 2 horas) |
| 4 | No encontrado o tipo desactivado ahora |
| 5 | Error de la web |
| 6 | El expediente no es válido (el detalle va en stdout) |
| 7 | Bloqueado: 403, 429 o mantenimiento |
| 8 | Falta la confirmación de la persona (`--confirmo`) |
| 9 | El envío automático aún no está calibrado |

## Inicio de sesión

Para entrar en la Oficina Virtual hace falta **reCAPTCHA Enterprise, un código por SMS y confirmar un enlace
por email** (o Cl@ve/DNIe). El CLI no intenta saltarse nada de eso. `denuncias auth login` abre Chromium en
la web oficial, la persona completa el acceso y el CLI guarda el token en `~/.config/denuncias-cli/session.json`
(permisos 0600). La sesión dura como mucho 2 horas y la denuncia tiene que terminarse dentro de ella.

## Estado (v0.1)

- ✅ Catálogo completo, triage oficial, información previa, expediente y validación.
- ✅ Sesión, cuestionario en vivo y listas de opciones.
- ⏳ **Envío automático.** Los endpoints están identificados (`/a7t/compositor`, `/a7t/complaint-draft`,
  `/a7t/complaint-receipt`; ver [docs/reconocimiento-ovd.md](docs/reconocimiento-ovd.md)), pero sus cargas
  exactas solo se pueden ver presentando una denuncia real. Hasta calibrarlas, `enviar --confirmo` devuelve
  el resumen y sale con código 9, para que la persona la presente en la web con `denuncias abrir`. No se
  envían a la Policía peticiones con cargas adivinadas.

## Desarrollo

```sh
uv sync
uv run pytest
```
