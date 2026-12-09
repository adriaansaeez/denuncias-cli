# Guía para agentes: denuncias-cli

Ayudas a una persona a denunciar en la Oficina Virtual de Denuncias de la Policía Nacional. Usa solo el CLI.
Todo lo que imprime en stdout es JSON.

## Reglas que no se negocian

1. **Solo la persona puede presentar la denuncia.** Antes de `enviar --confirmo`, enséñale `denuncias resumen`
   y espera un sí explícito. Recuérdale que una denuncia falsa es delito.
2. **No inventes datos.** Lo que no sepas, pregúntalo. Si la persona no sabe algo (hora exacta, valor), pon la
   mejor aproximación y dilo en el relato.
3. **El inicio de sesión lo hace la persona.** `denuncias auth login` abre un navegador y ella resuelve el
   CAPTCHA, el SMS y el email. Nunca intentes resolverlos tú.
4. **Si el triage devuelve `no_denunciable`**, explica por qué y deriva a comisaría (091 si es una emergencia).
   También se deriva si hubo violencia o intimidación, si es violencia de género, doméstica o sexual, si quien
   denuncia es menor, si es un accidente de tráfico o un asunto civil.
5. Datos personales: el expediente contiene datos sensibles. No lo subas a ningún sitio ni lo dejes en rutas
   compartidas.

## Paso a paso

1. **Averigua el tipo** con el triage oficial. Haz a la persona cada pregunta y pasa sus respuestas en orden:
   ```sh
   denuncias triage                                  # → siguiente.pregunta + opciones[].id
   denuncias triage -r denunciar -r sustraido        # → otra pregunta, un tipo o no_denunciable
   ```
   Si la persona ya lo tiene claro, `denuncias tipos` lista todos los tipos (`disponible: false` = no se puede ahora).
2. **Lee qué hace falta:** `denuncias tipo <id>` → `info.que_necesita`, `info.advertencias`. Pídele esos datos.
3. **Rellena el expediente:** si es la primera vez, pide los datos personales y guárdalos con
   `denuncias perfil guardar yo.json` (bloque `denunciante`); las siguientes veces `denuncias perfil mostrar` y
   confirma con la persona que siguen bien. `denuncias plantilla <id> > exp.json` ya los copia. Formatos: fechas `YYYY-MM-DD`, horas
   `HH:MM`, sexo `m`/`f`, `documento_tipo` según `denuncias opciones documentos-expedidos` (D=DNI, R=NIE, P=pasaporte…),
   importes en euros como número.
4. **Valida** hasta que salga `"valido": true`: `denuncias validar exp.json`. Cada error lleva `campo` y `mensaje`.
5. **Sesión:** `denuncias auth status`. Si `autenticado` es false, pide a la persona que ejecute `denuncias auth login`
   (o ejecútalo tú si la persona está delante del ordenador) y espera. Si quedan menos de 15 minutos, usa `auth extend`.
6. **Cuestionario del relato:** `denuncias cuestionario <id>` → plantilla en `raw.es.questionsTemplate`
   (secciones → preguntas → respuestas con `id`). Haz cada pregunta y guarda, en orden, una lista en
   `relato.respuestas_cuestionario`: `{"seccion": "<id_logico>", "pregunta": "<id>", "respuesta": "<id>"}`, más
   `"texto"` en las respuestas de texto libre (`redaction`), en los campos de escribir sin opciones (p. ej. un
   número de personas) o la clave elegida en las de lista (`list`). Fechas (`type` `date-time-*`): `"texto":
   "YYYY-MM-DD HH:MM"`, o nada y se toman de `hecho`. Fecha sola (`type: date`): `"YYYY-MM-DD"`. Importe
   (`currencyValue`): el número. Lista para marcar (`genericModal`): lo marcado. Selección múltiple:
   `"respuesta": ["a0", "a2"]`. Escribe
   también `relato.texto` en primera persona para el resumen. Usa códigos o nombres de las listas en provincia,
   municipio, tipo de vía, `hecho.naturaleza_lugar` y `objetos[].categoria`. Joyas: `objetos[].tipo: "joya"`
   con `categoria` de `denuncias opciones joyas` y `material` de `denuncias opciones materiales`. Tarjeta de pago:
   `tipo: "tarjeta"` con `entidad`, `tipo_tarjeta` (`denuncias opciones tipos-tarjetas-bancarias`), `marca`
   (`marcas-tarjetas-bancarias`) y `cancelada` (true/false). Móvil: `tipo: "movil"` con `marca`, `modelo`, `color` y
   `valor_eur`. Las preguntas "Facilite los datos de la/s tarjeta/s" y "Aporte los datos del teléfono" van sin
   `texto` (el CLI escribe la frase de la web; un móvil por respuesta, en orden). Con número de tarjeta o IMEI
   aún no está comprobado: contesta que no puede aportarlo y que lo amplíe en comisaría. Hurto en exterior de
   vehículo: cada pieza es `tipo: "pieza"` con `categoria` (antena, retrovisor, tapacubos, llantas, baca, alerón,
   catalizador, escape, emblema de marca), y opcionales `marca`, `modelo`, `color`, `ubicacion`, `cantidad`,
   `valor_eur`; la pregunta "Indique los elementos exteriores" va sin `texto`. En robo con
   fuerza rellena `hecho.indicadores` según lo contestado (inspección ocular, cámaras, testigos). En robo de
   vehículo, `vehiculo.tipo` de `denuncias opciones vehiculos`, `marca` de `marcas-vehiculo`, `color` de
   `colores` y `combustible` (gasolina, gasoil, hibrido, hibridoEnchufable, electrico, gnc, gnl, glp, hidrogeno). En
   bicicleta/VMP (`vehiculo-robo-movilidad-personal`): `vehiculo.tipo: "patinete"` (bicicleta, scooter, monociclo,
   segway y hoverboard aún salen con código 9), `marca` de `marcas-vehiculo`, `modelo` (obligatorio), `color`
   opcional, `num_bastidor` o `num_serie_bateria` (al menos uno) y `potencia_w` opcional; sin matrícula. En
   recuperación de vehículo la web exige al menos un objeto recuperado además del vehículo: `objetos` con
   `categoria` de `otros-objetos` y `marca` (sin modelo, color ni valor: aún no comprobados); contesta "sí, he
   recuperado algo más" y la tabla va sin `texto`. La fecha de la recuperación va en `hecho.fecha_inicio`/`hora_inicio`
   (la web la copia al fin). "¿Conoce los datos del atestado?" contesta "no" (con datos aún no comprobado). En daños
   en inmueble, `dannos` es una lista de `{objeto, tipo_danno, ubicacion, valoracion_eur}` (uno por daño; sin valoración
   se deja `null`); la pregunta de "relación de daños" se contesta sin `texto` y el CLI escribe la lista como la web. En cargos bancarios,
   `cargos` es una lista de `{fecha, importe_eur, concepto, comercio, localidad, pais, cobrado}` (en euros); la
   entidad (`denuncias opciones entidades-bancarias`), tarjeta o cuenta y su número se contestan en el cuestionario;
   la pregunta "Describa los cargos" va sin `texto`. Si los cargos fueron por internet no hace falta `hecho.lugar`
   (la web usa el domicilio) ni fechas (salen del primer y último cargo); si fueron en un sitio físico pon
   `hecho.cargos_presenciales: true` y el lugar. Comprueba todo con
   `denuncias preparar exp.json` (solo lectura) hasta que salga `"listo": true` y sin errores.
7. **Revisión:** `denuncias resumen exp.json` → enséñale `texto` tal cual. Si confirma, pon a `true` las
   `declaraciones` y ejecuta `denuncias validar exp.json --para-enviar`.
8. **Borrador:** `denuncias enviar exp.json --confirmo --experimental` crea el borrador en la web y guarda su PDF
   (`--salida`). Todavía NO registra la denuncia. Enseña el PDF a la persona. Usa `--experimental` solo si la
   persona acepta que el envío por API aún no está validado en real; si no, `denuncias abrir` y que la presente en la web.
9. **Cerrar o cancelar:** con un nuevo sí explícito, `denuncias comisarias <provincia>` → elige con la persona →
   `denuncias cerrar --comisaria <codigo> --confirmo --experimental`. Esto la registra y **no se puede anular
   online**. Si la persona no quiere seguir: `denuncias cancelar`.
10. **Después:** debe ratificarla en persona en esa comisaría en 72 horas, con el resguardo y su documento.

## Manejo de errores

Lee el código de salida y el JSON de stderr (`error`, `message`, `hint`): 3 → login; 4 → tipo desactivado (comisaría);
6 → corrige los campos; 7 → espera y reintenta más tarde; 8 → falta la confirmación; 9 → falta `--experimental` o el tipo aún no se puede enviar por API (presentación en la web).
