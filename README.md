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
uv tool install git+https://github.com/adriaansaeez/denuncias-cli
denuncias --help
```

## Flujo para un agente

```sh
denuncias triage                                   # 1. primera pregunta del triage oficial
denuncias triage -r denunciar -r perdido           #    ... hasta llegar a un tipo (o a "no denunciable")
denuncias tipo extravio                            # 2. qué es, advertencias y qué datos hacen falta
denuncias perfil guardar yo.json                   #    (una sola vez) datos del denunciante para reutilizar
denuncias plantilla extravio > exp.json            # 3. expediente, con el denunciante ya rellenado del perfil
denuncias validar exp.json                         # 4. validación local (código 6 si hay errores)
denuncias auth login                               # 5. la PERSONA inicia sesión (CAPTCHA + SMS + email)
denuncias cuestionario extravio                    # 6. preguntas del relato, leídas en vivo de la web
denuncias opciones documentos-expedidos            #    valores válidos de las listas de la web
denuncias preparar exp.json                        #    lo que se enviaría, sin enviar nada
denuncias resumen exp.json                         # 7. resumen para que la persona lo revise
denuncias enviar exp.json --confirmo --experimental  # 8. borrador en la web + PDF (no registra aún)
denuncias comisarias Madrid                        #    dónde ratificarla
denuncias cerrar --comisaria COD --confirmo --experimental  # 9. registra la denuncia (o `denuncias cancelar`)
```

La guía completa para agentes está en [AGENTS.md](AGENTS.md).

## Comandos

| Comando | Sesión | Qué hace |
|---|---|---|
| `tipos` | no | Los 23 tipos de la web (20 activos), con secciones, bloques de datos y disponibilidad actual |
| `tipo ID` | no | Detalle e información previa oficial (definición, advertencias, consejos, qué necesita) |
| `triage [-r OPCION ...]` | no | Árbol oficial de preguntas para dar con el tipo; detecta los casos no denunciables online |
| `estado` | no | Tipos desactivados ahora y límites de adjuntos |
| `perfil guardar FICHERO` / `mostrar` / `borrar` | no | Datos del denunciante guardados en local (0600) para no repetirlos |
| `plantilla ID [--sin-perfil]` | no | Expediente JSON para ese tipo, con el denunciante del perfil |
| `validar FICHERO [--para-enviar]` | no | Validación local: obligatorios, DNI/NIE, fechas, mayoría de edad, adjuntos… |
| `resumen FICHERO` | no | Texto legible para que la persona revise la denuncia |
| `auth login [--clave]` | – | Abre un navegador en la web oficial. La persona completa el acceso y el CLI guarda la sesión |
| `auth status` / `extend` / `logout` | – | Estado, ampliación y cierre de la sesión |
| `plantillas` | sí | Plantillas de cuestionario que la web tiene ahora |
| `cuestionario ID` | sí | Preguntas del relato de ese tipo (en vivo), más la plantilla original en `raw` |
| `opciones LISTA [--params P]` | sí | Listas de valores de la web (`sexos`, `documentos-expedidos`, …) |
| `api RUTA` | opcional | GET de solo lectura a `/api/v0`, para explorar |
| `preparar FICHERO` | sí | Solo lectura: la `diligencia` y las respuestas del cuestionario que se enviarían |
| `enviar FICHERO --confirmo --experimental` | sí | Genera el borrador en la web y descarga su PDF (no registra la denuncia) |
| `comisarias PROVINCIA` | sí | Comisarías donde ratificar |
| `cerrar --comisaria COD --confirmo --experimental` | sí | Registra la denuncia del borrador en curso. Irreversible |
| `cancelar` | sí | Anula el borrador en curso |
| `tramite` | no | ¿Hay un borrador en curso? |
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
| 9 | Envío no validado en real (falta `--experimental`) o tipo cuya estructura aún no está comprobada |

## Inicio de sesión

Para entrar en la Oficina Virtual hace falta **reCAPTCHA Enterprise, un código por SMS y confirmar un enlace
por email** (o Cl@ve/DNIe). El CLI no intenta saltarse nada de eso. `denuncias auth login` abre la web oficial en el
Chrome o Edge que ya tengas instalado (si no hay ninguno, descarga Chromium la primera vez), la persona completa el acceso y el CLI guarda el token en `~/.config/denuncias-cli/session.json`
(permisos 0600). Si la web bloquea ese navegador ("acceso denegado" al enviar los datos), la persona puede entrar
desde su navegador de siempre y pasar la sesión con `denuncias auth importar` (`denuncias auth importar --pasos`
explica cómo). La sesión dura como mucho 2 horas y la denuncia tiene que terminarse dentro de ella.

## Estado (v0.6)

Cada tipo se ha recorrido en la web real con datos de prueba, sin llegar a generar el borrador, y el CLI
reproduce la `diligencia` y las respuestas tal como las guarda la web.

| Tipo (`denuncias tipos`) | Estado |
|---|---|
| extravio, hurto, recuperacion-efectos | ✅ comprobado |
| robo-con-fuerza-* (domicilio, habitado, garaje, establecimiento, vivienda vacacional, hotel) | ✅ comprobado (misma familia) |
| robo-de-vehiculo, robo-vehiculo-interior, robo-vehiculo-exterior, recuperacion-vehiculo | ✅ comprobado |
| vehiculo-robo-movilidad-personal | ✅ patinete; ⏳ bicicleta, scooter, monociclo, segway y hoverboard |
| dannos-inmueble, dannos-vehiculo | ✅ comprobado |
| estafa-bancaria (cargos no autorizados) | ✅ comprobado |
| vehiculo-apropiacion-indebida, hurto-establecimiento, dannos-comunidad-propietarios | ❌ solo profesionales: la web lo tiene temporalmente no disponible |
| permiso-menores | ❌ la web lo tiene temporalmente no disponible |

Dentro de los tipos comprobados, aún salen con código 9 o con error de validación: tarjetas con número, móviles
con IMEI y documentos de identidad (hacen falta números reales), los datos de un atestado anterior y, en la
recuperación de vehículo, más de un objeto recuperado o con modelo, color o valor.

- 🧪 **Envío por la vía de comisaría (experimental).** `enviar` → `cerrar` reproduce las llamadas de la web
  (`generate-text`, `complaint-draft`, `job-status`, `download-pdf`, `complaint-receipt`, `cancel-complaint`),
  pero hechas por el CLI aún **no se han validado contra la web real**. Por eso exigen `--experimental` además
  de `--confirmo`. Sin él salen con código 9 y la persona puede presentarla en la web con `denuncias abrir`.
- ❌ Firma con Cl@ve o DNIe: fuera de alcance.

Cosas de la web que conviene saber:
- Al contestar la **última pregunta** del cuestionario la web genera el borrador sola, sin botón de confirmar.
- Cada denuncia tiene un número limitado de borradores; la web avisa cuando quedan 3.
- Una denuncia sin ratificar en comisaría en **72 horas** se elimina. Una vez cerrada, no se puede anular online.

## Desarrollo

```sh
uv sync
uv run pytest
```
