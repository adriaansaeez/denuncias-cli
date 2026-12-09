# Reconocimiento de denuncias.policia.es (Oficina Virtual de Denuncias)

Fecha: 2026-12-08. Fuente: navegación pública + análisis del bundle JS (Angular SPA). No se ha iniciado sesión ni enviado nada.

## 1. Arquitectura

- SPA Angular. Base API: `/api/v0` (`window.env.URI_PROXY_ENTRY_WAN_OVD`).
- Tres prefijos lógicos:
  - `API_PROXY` = `/api/v0`
  - Auth: `/api/v0/auth/ovd`
  - Motor de cuestionarios "Assistext": `API_ASSISTEXT` = `/api/v0/a7t`
- Respuestas tipo `{"error":false,"data":{...}}`. Peticiones con `withCredentials` y token Bearer (access/refresh, `sessionExpiresIn`), cabecera `locale`.
- Notificaciones de jobs largos (borrador, PDF, firma) por **socket.io** en `/api/socket.io` (auth por token). Eventos: `confirm-email`, `pdf-ready`, `job-progress`, `job-failed`, `verifications-ready`, `prepare-sign-ready`.

### Endpoints públicos (sin sesión)
| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/v0/config/ovd` | `maxFiles:10`, `maxSize:10MB`, `maxTotalSize:6MB`, `langSwitch`, `draftCorrections` |
| GET | `/api/v0/public/complaint-availability` | Tipos desactivados ahora: `vehiculo-apropiacion-indebida`, `permiso-menores`. También `officeSignOnly` |
| GET | `/assets/i18n/{es,en,...}.json` | Todos los textos (≈270 KB): TRIAGE, CHOOSE, FORM, VALIDATION, ASSISTEXT… |

### Autenticación (sin certificado digital)
1. Cliente genera `userId` = UUID propio (`userOvd`).
2. `POST /auth/ovd/captcha {userId}` → `{sessionId, provider, siteKey|imagen}`. **provider = `recaptcha-enterprise` o `local` (imagen)**.
3. `POST /auth/ovd/captcha/validate {email, phone, captchaResolved | token reCAPTCHA, ...}`.
4. `POST /auth/ovd/login/confirm {email, phone, userId, sessionId}` → envía **SMS con código de 5 dígitos** + **email con enlace mágico**; devuelve `exp`.
5. Poll `GET /auth/ovd/email-status?sessionId=` hasta `emailConfirmed` (máx 15 min).
6. `POST /auth/ovd/login {email, phone, keycode, userId, sessionId}` → `{access, refresh, sessionExpiresIn}`.
- Extender: `POST /auth/ovd/extend {userId, sessionId, extendedByUser}`; logout `POST /auth/ovd/logout`.
- Errores: 403 `CLAVE_REQUIRED` (ese tipo exige Cl@ve), 422 → forbidden, 429 demasiados intentos, 400 código/teléfono inválido (`PHONE_DESTINATION_NOT_ALLOWED`).
- Con certificado: SAML Cl@ve (`/auth/ovd/saml/login`), `GET /auth/ovd/identity/me`, `/dni/me`.

> Implicación: el login requiere **CAPTCHA + SMS + clic en email**, todo del usuario humano. El CLI no puede ni debe saltarse el CAPTCHA: el login será un paso humano (abrir navegador / mostrar captcha) y el CLI reutiliza el token.

### Cuestionario y denuncia (requiere sesión; `/a7t` devuelve 401 sin token)
| Método | Ruta | Uso |
|---|---|---|
| GET | `/a7t/templates/{lang}` | Lista de plantillas |
| GET | `/a7t/templates/{lang}/{headerId}` | Plantilla del cuestionario de un tipo |
| POST | `/a7t/templates/generate-text` | Genera el relato a partir de respuestas `{headerTemplate, activeSection, idActiveSection, answersPicked, globalVars, externalData, language}` |
| POST | `/a7t/compositor/{lang}/{formName}` | Valida/compone un formulario (denunciante, hecho, vehículo…) |
| GET | `/a7t/options?listName=&params=` | Listas de valores (provincias, municipios, tipos de vía, objetos…) |
| GET | `/countries`, `/countries/{CC}`, POST `/countries/validate/{CC}` | Países y validación de teléfono |
| POST | `/a7t/attachments-async?dirName=pdf/attachments/{ref}` | Adjuntos (PDF/PNG/JPG, ≤10 ficheros, ≤6 MB) + `/scan-status/batch` |
| POST | `/a7t/complaint-draft` | Genera borrador + PDF (job asíncrono) |
| GET | `/a7t/download-pdf/{token}` | Descarga PDF |
| POST | `/auth/ovd/verifications`, `/a7t/prepare-sign`, `/a7t/complaint-signed` | Firma digital |
| POST | `/a7t/complaint-receipt` | Cierre "firma en comisaría": genera PDFs, sube a SIDENPOL, envía email |
| POST | `/a7t/cancel-complaint {diligencia}` | Cancelar |
| GET | `/a7t/recovery-pdf?csv=&keyCode=&email=` | Recuperar justificante |

### Flujo de pantallas
`verify-contact` → `complaint/choose` (triage) → `complaint/info` → `complaint/fill/complainant` → `confirm-identity` → `when-where-event` → [`vehicle` + `vehicle-summary` | `personal-mobility-vehicle`] → `description-event` (cuestionario Assistext) → `complaint/draft` → `complaint/offices` (firma presencial) o `complaint/signature` (firma digital).
Permiso de menores: `appearer` → `confirm-identity` → …

## 2. Catálogo de tipos (todos los de la web)

| headerId | idLogic | Asunto | tipoDiligencia | Pasos extra |
|---|---|---|---|---|
| 1 | extravio | Extravío de documentos y/o efectos | C8 | objetos |
| 2 | hurto | Hurto de documentos y/o efectos | C1 | objetos |
| 3 | recuperacion-efectos | Recuperación de efectos y/o documentos | C5 | objetos |
| 4 | vehiculo-apropiacion-indebida | Apropiación indebida de vehículo (empresas) | V0 | vehículo · **desactivado** |
| 5 | robo-de-vehiculo | Robo/Hurto de uso de vehículo matriculado | V0 | vehículo |
| 6 | vehiculo-robo-movilidad-personal | Robo de VMP/bicicleta | V0 | VMP |
| 7 | recuperacion-vehiculo | Recuperación de vehículo | V1 | vehículo |
| 8 | robo-vehiculo-interior | Robo en interior de vehículo | V2 | vehículo |
| 9 | robo-vehiculo-exterior | Hurto en exterior de vehículo | V2 | vehículo |
| 10 | dannos-vehiculo | Daños intencionados en vehículo | D0 | vehículo |
| 11 | dannos-inmueble | Daños en inmuebles | D0 | daños |
| 12 | robo-con-fuerza-domicilio | Robo con fuerza en domicilio (sin moradores) | C2 | objetos |
| 13 | robo-con-fuerza-domicilio-habitado | Robo con fuerza en domicilio (con moradores) | C2 | objetos |
| 14 | robo-con-fuerza-garaje | Robo con fuerza en garaje/trastero | C2 | objetos |
| 15 | robo-con-fuerza-establecimiento | Robo con fuerza en establecimiento | C2 | objetos |
| 16 | robo-con-fuerza-domicilio | Robo en apartamento turístico/casa rural (vacío) | C2 | objetos |
| 17 | robo-con-fuerza-domicilio | Robo en apartamento turístico/casa rural (ocupado) | C2 | objetos |
| 18 | robo-con-fuerza-hotel | Robo con fuerza en hotel (sin huéspedes) | C2 | objetos |
| 19 | robo-con-fuerza-hotel-habitado | Robo con fuerza en hotel (con huéspedes) | C2 | objetos |
| 20 | estafa-bancaria | Cargos bancarios no autorizados | T0 | cargos (`internet.cargosNoAutorizados`) |
| – | permiso-menores | Autorización de viaje de menores | B0 | compareciente, menor, viaje · **desactivado** |
| – | hurto-establecimiento | Hurto en establecimiento (profesionales) | – | *planned* |
| – | dannos-comunidad-propietarios | Daños en comunidad (administradores) | – | *planned* |

El triage oficial (árbol de preguntas: ¿perdido/sustraído/dañado/cargos/recuperado? → ¿de encima/recinto/vehículo? → ¿con violencia? → ¿había gente dentro?) está en el bundle y lleva a esos `headerId`. Violencia/intimidación = **dead end** (no denunciable online).

## 3. Modelo de datos (clases del bundle)

- **Persona (denunciante)**: nacionalidad, nombre, apellido1, apellido2, sexo, fechaNacimiento, paisNacimiento, provinciaNacimiento, municipioNacimiento, nombrePadres, domicilio, paisDomicilio, provinciaDomicilio, municipioDomicilio, codigoCalle, tipoViaDomicilio, nombreViaDomicilio, numeroDomicilio, escaleraPisoDomicilio, email, telefono, telefono1, documento. (`sujetoPasivo="1"`, `enCalidadDe="2"`).
- **Hecho**: paisComision, naturalezaLugar, grupoNaturalezaLugar, direccion{provincia, municipio, tipoVia, nombreVia, numero, escaleraPiso, restoDireccion}, fechaHoraInicio, fechaHoraFin, horaInicio, horaFin, localizacion, lugarPercatado.
- **Objetos**: sustraidoRecuperado (1 sustraído, 2 recuperado, 4 ambos), valorObjetoUnsigned, armas[], drogas[], artes[], docExps[], joyas[], objNums[], otros[]; valoraciones `{aportaValoracion: SI|NO, valoracion}`.
- **Vehículo**: aseguradora, caracteristicas, color, combustible, combustibleDetalle, tipoVmpDetalle, documentos, llaves, marca, matricula, modalidadSeguro, modelo, numBastidor, observaciones, pais, placas, tipo, tipoSustraccion.
- **Daños**: objeto, dannos, valoracion. **Autores**: lista.
- **Viaje menores**: fechaSalida, fechaRegreso, paises[], lugar, acompanantes[], consentimientoC2, numDocumentosAportados, otraDocumentacion.

## 4. Restricciones (web)
- Solo mayores de edad. Sin violencia/intimidación, ni violencia de género/doméstica/sexual. Accidentes de tráfico y asuntos civiles no.
- Firma: digital (Cl@ve/DNIe) o **ratificación presencial en comisaría** (sin certificado).
- Adjuntos: PDF/PNG/JPG sin contraseña, máx 10 ficheros, 6 MB total.

## 5. Pendiente (necesita sesión autenticada)
- Contenido real de las plantillas `/a7t/templates/es/{headerId}` (preguntas del relato por tipo).
- Listas de `/a7t/options` (provincias, municipios, tipos de vía, categorías de objetos).
- Payloads exactos de `compositor`, `complaint-draft` y `complaint-receipt`.

## 6. Hallazgos con sesión iniciada (2026-12-08, 23:10)

- Orden real del login observado: `captcha` → `captcha/validate` (202) → poll `email-status` → `login/confirm` → `login` (202) → `GET /a7t/templates/es` (200).
- Proveedor de CAPTCHA en producción: **`recaptcha-enterprise`** (siteKey pública en la respuesta). El CLI no puede resolverlo: el login tiene que hacerlo una persona en un navegador.
- El token **no** está en localStorage/sessionStorage ni en cookies (un `fetch` con `credentials: include` da 401). Vive en memoria del cliente Angular y se manda como `Authorization: Bearer`.
- `GET /a7t/templates/es` → `allTitles[]` con `{id (ObjectId Mongo), id_logic, title, available, legals[]}`:

| id | id_logic | available |
|---|---|---|
| 639c78d40c12a187b2e1aac1 | extravio | sí |
| 63d67a6779c0bbf6527d774c | recuperacion-efectos | sí |
| 63d6a0864388617bbdf5ee2e | estafa-bancaria | sí |
| 6409dc766ab842a3d032455b | robo-de-vehiculo | sí |
| 640b3acfe85e3b08dbf58111 | robo-con-fuerza-domicilio | sí |
| 6421d01ad5b4fe606a74ecee | hurto | sí |
| 646dc819c6df9b58f9cafb14 | dannos-vehiculo | sí |
| 646dc82fc6df9b58f9cafb19 | recuperacion-vehiculo | sí |
| 646dc82fc6df9b58f9cafb1c | recuperacion-vmp | sí (no aparece en el triage) |
| 646dc872c6df9b58f9cafb23 | robo-vehiculo-interior | sí |
| 646dc88ec6df9b58f9cafb28 | vehiculo-apropiacion-indebida | no |
| 646dc8aec6df9b58f9cafb2d | vehiculo-robo-movilidad-personal | sí |
| 646df996c6df9b58f9cd247c | robo-vehiculo-exterior | sí |
| 6473d955f655d724ad395108 | robo-con-fuerza-hotel | sí |
| 64749bf9f655d724ad3ca644 | robo-con-fuerza-establecimiento | sí |
| 6474ba09f655d724ad3e2885 | robo-con-fuerza-garaje | sí |
| 647b61c0defc6279616f2f27 | dannos-inmueble | sí |
| 6501ae596d230e6f7d79a201 | robo-con-fuerza-domicilio-habitado | sí |
| 6501bf456d230e6f7d79a2e5 | robo-con-fuerza-hotel-habitado | sí |
| 6641e2f9f9277bba940bcbaf | permiso-menores | no |

- Listas de opciones (`GET /a7t/options?listName=`), respuesta `{ok, data:[{key,value}], dataPrimaryLang:[...]}`:
  - `documentos-expedidos`: D=DNI, R=NIE, C=permiso de conducción español, M=tarjeta de marino mercante, E=carta nacional de identidad, P=pasaporte español, X=otro documento.
  - `sexos`: m=masculino, f=femenino.
- Página `complaint/info` (por tipo): definición, ejemplo, advertencias, consejos, "qué necesita" y reglas. **Una sola sesión, máximo 2 horas, no se puede guardar.**
- Formulario `fill/complainant`: progresivo. Pide primero documento (tipo + número), nombre, primer y segundo apellido y sexo. Al elegir el documento aparecen más campos.
- Durante el triage, el botón de continuar solo aparece con un viewport ancho (≥1280px). En móvil o con el panel estrecho queda oculto.

## 7. Cierre por la vía de comisaría (bundle JS, 2026-12-09)

Mismo build que el día 8 (`main-VQ4UYJMD.js`).

### Estado de la denuncia en el cliente
- Todo el estado vive en `sessionStorage` (`browserStorageService`). Claves: `complaint` (id_logic), `headerComplaintId`, `specificDiligenciaAttributeName` (p. ej. `comparecenciaEspecificaExtravioOSubstraccion`), `diligencia` (objeto grande con la denuncia), `legalsText`, `calidadDenuncianteCompound`, `reference`, `rights`, `rightsOptionEnabled`, `isAllowed`, `isDemarcacionAuto`, `hashSignature`, `hashTransaction`, `cargosBancarios`, `filiaciones`, `valoraciones`…
- `reference` = hex aleatorio generado en el cliente (`utilsService.randHex()`).
- `diligencia` = {`fechaHoraDiligencia`, `plantilla`, `textoLibre`, `textoLibreTranslated`, `numAtestado`, `numDiligencia`, `tipoDiligencia`, `asunto`, `asuntoSecondaryLang`, …, `<specificDiligenciaAttributeName>`: {denunciante, hecho, objetos|vehiculo|dannos|internet, autores…}}. Lo rellena el cliente sección a sección (`complaintService.save(formName, valores)`); `numAtestado`/`numDiligencia`/`plantilla` vienen del servidor.
- `POST /a7t/compositor/{lang}/{calidad}-{persona}` (p. ej. `denunciante-fisica`) compone los formularios dinámicos de datos personales. Calidades: denunciante, propietario, rep-menor-edad, abogado, administrador-finca, figura-colegiada, mandatario-verbal, arrendatario, inquilino, presidente-comunidad, seguridad-privada, conductor-vehiculo, conductor-vehiculo-alquiler, propietario-empresa-alquiler.

### Borrador: `POST /a7t/complaint-draft`
Cabeceras: `x-async-draft: true`, `x-hash-signature`, `x-hash-transaction` (las dos últimas salen de cabeceras de respuestas anteriores; pueden ir vacías).
```json
{
  "primaryLang":   {"header": "...", "footer": "...", "calidadDenuncianteCompound": {...}},
  "secondaryLang": {"header": "...", "footer": "...", "calidadDenuncianteCompound": {...}},
  "diligencia": {...}, "reference": "<hex>", "files": [...], "complaintType": "...",
  "cargosBancarios": [...], "rights": ..., "rightsOptionsEnabled": ...
}
```
Responde con `verificationsJobId` y `pdfJobId`. Por socket.io llegan `verifications-ready` (`isAllowed`, `isDemarcacionAuto`) y `pdf-ready` (`pdfToken`, `reference`, `rights`). Después se descarga con `GET /a7t/download-pdf/{pdfToken}`.
**El borrador se procesa en el servidor ligado a la sesión (teléfono y email verificados) y lanza verificaciones sobre los datos de la persona.**

### Cierre "firma en comisaría": `POST /a7t/complaint-receipt`
Cabeceras: `x-async-receipt: true`, `x-hash-signature`, `x-hash-transaction`.
```json
{
  "primaryLang": {...}, "secondaryLang": {...},
  "reference": "<hex>", "diligencia": {...}, "files": [...],
  "rights": ..., "rightsOptionsEnabled": ...,
  "email": "<email verificado>", "complaintType": "receipt"
}
```
(`complaintType: "receiptRevision"` cuando va a revisión.) Responde `{jobId}`. Fases por socket: generación de PDFs → **subida a SIDENPOL** (sistema policial) → envío de email. `pdf-ready` trae `pdfToken` y `reference` = número de atestado.
Si la denuncia se reenvió: `{numAtestado, plantilla}`.

### Cancelación: `POST /a7t/cancel-complaint`
```json
{"diligencia": {"plantilla": "...", "numAtestado": "...", "numDiligencia": "..."}}
```
La web la llama al pulsar "cancelar" en la pantalla de firma (`navigateToCancelled`), es decir, antes del cierre. No hay ningún flujo que cancele una denuncia ya registrada en SIDENPOL: el usuario no puede anularla online.

## 8. Flujo real con sesión (2026-12-09), datos del denunciante

Pasos de `fill/complainant`: (1) identificación: tipo y número de documento, nombre, apellidos, sexo; (2) nacionalidad, fecha y país de nacimiento (si es España, también provincia y municipio) y nombre de los padres; (3) domicilio y contacto. Después viene `fill/confirm-identity`, una pantalla de revisión: **"Una vez confirmados, sus datos serán cotejados con los registros oficiales y no podrán modificarse"**.

Listas que carga la web: `documentos-expedidos`, `sexos`, `nacionalidad`, `paises`, `provincias`, `municipios-por-provincia&params=<cod provincia>`, `vias`, `documentos`. Además, `GET /countries`, `/countries/ES` y `POST /countries/validate/ES` (teléfono).
Hasta la confirmación **no hay llamadas a `compositor`**: la validación se hace en el cliente.

`sessionStorage.diligencia` tras rellenar el denunciante (estructura, sin valores):
```json
{
  "asunto": "str", "asuntoSecondaryLang": "str", "tipoDiligencia": "C8", "idLogic": "extravio",
  "comparecenciaEspecificaExtravioOSubstraccion": {
    "denunciante": {
      "nacionalidad": "109", "nombre": "", "apellido1": "", "apellido2": "", "apellidos": "",
      "sexo": "<1 letra>", "fechaNacimiento": "str", "paisNacimiento": "109", "provinciaNacimiento": "<cod INE>",
      "municipioNacimiento": "<cod municipio>", "nombrePadres": "", "domicilio": "CALLE NOMBRE, NUM, PISO",
      "paisDomicilio": "109", "provinciaDomicilio": "<cod INE>", "municipioDomicilio": "<cod municipio>",
      "tipoViaDomicilio": "CA", "nombreViaDomicilio": "", "numeroDomicilio": "<num>", "escaleraPisoDomicilio": "<piso>",
      "email": "", "telefono": "+34...", "telefono1": "",
      "documento": {"tipoDocumento": "D", "numeroDocumento": ""},
      "sujetoPasivo": "1", "enCalidadDe": "2"
    },
    "hecho": {"direccion": {}},
    "objetos": {"valorObjetoUnsigned": "", "armas": [], "drogas": [], "artes": [], "docExps": [], "joyas": [], "objNums": [], "otros": []},
    "autores": []
  }
}
```
- Los países y nacionalidades van con código numérico (España = `109`). Las provincias, con código INE de 2 dígitos (`03`). Los municipios, con el código de la lista `municipios-por-provincia`. Los tipos de vía, con un código (`CA` = calle). `domicilio` es el texto compuesto "TIPOVIA NOMBRE, NUM, PISO".
- `legalsText` y `calidadDenuncianteCompound` siguen vacíos en este punto: se rellenan más adelante.

## 9. Cuándo y dónde, cuestionario y borrador (2026-12-09, datos de prueba)

### `fill/when-where-event`
Solo cliente (sin POST). Listas: `grupo-naturaleza-lugar`, `naturaleza-lugar`, `provincias`, `municipios-por-provincia`, `vias`. Resultado en `diligencia.<especifica>.hecho`:
```json
{"paisComision": "109", "lugarPercatado": false, "naturalezaLugar": "201",
 "direccion": {"provincia": "03", "municipio": "<cod>", "tipoVia": "CA", "nombreVia": "MAYOR", "numero": "1", "escaleraPiso": "", "restoDireccion": ""},
 "fechaHoraInicio": "2026-12-08T10:00:00.000+02:00", "horaInicio": "10:00", "fechaHoraFin": "", "horaFin": ""}
```
(La web mete `+02:00` aunque sea diciembre; el CLI debe copiar ese formato ISO con milisegundos.)

### `fill/description-event` (motor Assistext)
- Plantilla del tipo (`GET /a7t/templates/es/{id}`) = `questionsTemplate[]` (secciones con `id`, `id_logico`, `requirementsToBeShown`, `questions[]`). Cada respuesta puede llevar `value` (fragmento del relato), `hint`, `beforeText` + `redaction` (texto libre con `maxLength`, `placeholder`, `firstUpperCase`, `notDotEnd`), `list` (desplegable de opciones), `calidadDenunciante {calidad, persona}`, `objectSidenpol {type: docExps|bankCard|..., data}`, `clearModalData`, `updateDiligencia`.
- Las respuestas se guardan en `sessionStorage.assistext_answers_backup` (v2.1.0): por sección, `answers[] {questionId, answerId, indexArray, levelTree, text (= value si existe), isRadio, requirementsSet, varsSet}`, `hints[]` y `review[] {question, answer}`.
- Extravío: calidad del denunciante → circunstancias → documentos de identidad / tarjetas de pago / móviles → otros objetos → adjuntos (No / Sí pero no ahora / Sí) → seguro (Lo desconoce / No / Sí).
- Modal de documentos (`docExps`): tipoDocumento (DNI, NIE, permiso de conducción español, tarjeta de marino mercante, carta nacional de identidad, pasaporte español, otro), numeroDocumento, nombre, apellido1, apellido2?, fechaNacimiento, duplicado.
- Modal de objetos (`otros`), listas `otros-objetos` y `colores`. Ejemplo guardado:
```json
{"codigoObjeto": "1022", "cantidad": "1", "marca": "Prueba", "modelo": "", "color": "", "ubicacion": "",
 "aportaValoracion": "NO", "descripcion": "CARTERA, de la marca Prueba, cuyo valor económico no puede determinar en este momento",
 "idTempData": "<hex>", "_modalMetadata": {"objectType": "ovdTable", "sourceSectionId": "...", "sourceQuestionId": "a1a", "sourceAnswerId": "a1a0", "sourceSectionIndex": 3, "createdAt": 0}}
```

### ¡Contestar la última pregunta genera el borrador!
No hay botón de confirmación. Al contestar la última pregunta, la web hace en cadena:
1. `POST /a7t/templates/generate-text` (en realidad se llama **al terminar cada sección**, no solo al final; no crea nada en el servidor): devuelve los textos legales **firmados por el servidor** (`<!-- SIGNATURE: 1:<sha256> | DATE: ... -->`): `headText` (denuncia-falsa), `finalText` (denuncia-resguardo, archivo-72h, proteccion-datos, recuperacion-efectos…), `dynamicText`; para `es` y `userLang`.
2. `POST /a7t/complaint-draft` → **202** `{"status":"queued","jobs":{"verifications":{"jobId":"678","pollUrl":"/job-status/678"},"pdf":{"jobId":"679","pollUrl":"/job-status/679"}}}`. Se puede seguir por `GET /job-status/{id}` sin socket.
3. `GET /a7t/download-pdf/{pdfToken}` y navegación a `/complaint/draft` (visor PDF con "Volver al cuestionario" y "Siguiente" → firma).

### Salir del borrador y anular (comprobado en real, 2026-12-09)
- En `/complaint/draft`: casilla "He leído y entendido las advertencias legales" → Siguiente → diálogo "¿Desea continuar?" → `router.navigate(SIGNATURE)`. **Sin llamadas al servidor.**
- `/complaint/signature`: opción "Firma en dependencias policiales" (botón "Seleccionar comisaría" → `/complaint/offices`) u opción "Finalmente no deseo presentar la denuncia" → botón "Anular denuncia" → `POST /a7t/cancel-complaint` `{diligencia:{plantilla, numAtestado, numDiligencia}}` → `{"ok":true}` y página `/cancelled` ("Proceso de denuncia anulado… eliminados, sin posibilidad de recuperación").
- Texto de la web: si no se ratifica en comisaría en **72 horas** desde la tramitación telemática, el sistema la elimina automáticamente; sin firma presencial no tiene validez.
- Mapa tipo → atributo específico de `diligencia` (bundle): extravio, recuperacion-efectos, hurto → `comparecenciaEspecificaExtravioOSubstraccion`; robo-con-fuerza-* → `comparecenciaEspecificaSubstraccion`; dannos-* → `comparecenciaEspecificaDannos`; vehículos → `comparecenciaEspecificaVehiculo`; estafa-bancaria → `comparecenciaEspecificaFraudeInformatico`; permiso-menores → `autorizacionMenor`.
- `generate-text` cuerpo: `{headerTemplate, activeSection, idActiveSection, answersPicked, globalVars, externalData, language}`; devuelve `generateTextsByLang`. Cabecera/pie = textos ordenados por `rank`, unidos con `</br> `. El relato es HTML `<header class="wig-header">…</header><section class="wig-section" …>…</section><footer class="wig-footer">…</footer>`.


## 10. Robo con fuerza en domicilio (2026-12-09, datos de prueba, sin borrador)
- Recorrido completo hasta la pregunta del seguro (última, no contestada). Ningún `complaint-draft`; `draftNavigation.draftGenerated` siguió en false.
- `tipoDiligencia` C2, `asunto` "Robo con fuerza en domicilio", atributo `comparecenciaEspecificaSubstraccion` = `{denunciante, hecho, objetos, autores: []}` con la misma forma que extravío. En la raíz de la diligencia: `hasKnownAuthor`, `hasSuspectData`, `hasWitnessData`, `witnessProvidesInfo`, `hasInspOcular` (true en la prueba), `hasSurveillanceCameras`.
- El paso de cuándo y dónde solo pide el lugar (Viviendas → Chalet/Piso/Piso turístico/Otra; piso = `naturalezaLugar` 502). Las fechas salen del cuestionario: respuestas con `type` `date-time-start-complaint` (→ `fechaHoraInicio`, texto "el día DD/MM/YYYY a las HH:MM horas") y `date-time-time-first-end-complaint` (→ `fechaHoraFin`, "a las HH:MM horas del día DD/MM/YYYY"); en el backup llevan `dateParts {date, time}`.
- Secciones: calidad del denunciante, datos del hecho, actuación policial, inspección ocular, medidas de seguridad, datos de interés, documentos/teléfonos/tarjetas, otros objetos, adjuntos, testigos, sospecha o conoce al autor, compañía aseguradora (última).
- Selección múltiple (quién tiene llaves): `answerId` = primera elegida y `multiOptions[] {answerId, text, textPrimaryLang, requirementsSet}`.
- Campo de escribir (nº de autores vistos; datos identificativos del autor): respuesta con `text` vacío y no radio; el backup guarda lo escrito en `text`.
- Joyas (listas `joyas`, `materiales`): `{tipoJoya: "02JA00", marca, modelo, valor: 100, inscripcion1, inscripcion2, material, color, peso, descripcion, ubicacion, aportaValoracion: "SI", idTempData, _modalMetadata}`.
- Otras listas vistas: `objetos-numerados` (04TTM0 = teléfono móvil, 04ITB0 = tablet, 04IPCP = portátil…), `fabricantes-telefonos`, `entidades-bancarias`, `tipos-tarjetas-bancarias`, `documentos-expedidos` (D, R, C, M, E, P, X).

## 11. Robo de vehículo completo (2026-12-09, datos de prueba, sin borrador)
- "Cambiar tipo de denuncia" (botón inferior) avisa de que se borran los datos de la denuncia actual, pero **conserva los datos del denunciante**: tras elegir otro tipo solo hay que pasar las pantallas con Siguiente y confirmar identidad.
- "Autorizar el viaje de un menor" y "Denuncias para profesionales" aparecen como **temporalmente no disponibles**.
- Triaje: Denunciar algo → Me han quitado algo → Vehículo, patinete, VMP o bicicleta → El vehículo completo → ¿Había alguien? No → Vehículo a motor con matrícula → "Robo/Hurto de uso de vehículo" (`robo-de-vehiculo`, plantilla 6409dc766ab842a3d032455b, `tipoDiligencia` V0).
- Cuándo y dónde: lugar + fecha/hora de inicio (fin opcional), como extravío.
- Paso `/complaint/fill/vehicle` → `/vehicle-summary`. `comparecenciaEspecificaVehiculo.vehiculo` = `{color: "BL0", combustible: "0", combustibleDetalle: "gasolina", documentos: "0", llaves: "0", marca: "00002A", matricula: "9999ZZZ", modelo, numBastidor: "", pais: "109", placas: "1", tipo: "09V400"}`. Listas `vehiculos`, `marcas-vehiculo`, `colores`. Combustible (bundle): gasolina 0, gasoil 1, resto 2 (hibrido, hibridoEnchufable, electrico, gnc, gnl, glp, hidrogeno). Clase del bundle: también `aseguradora`, `modalidadSeguro`, `caracteristicas`, `observaciones`, `tipoSustraccion`, `tipoVmpDetalle` (VMP: 09V100, 09V110).
- Orden de claves: `{denunciante, hecho, vehiculo, objetos, autores}`. Raíz: `hasKnownAuthor`, `hasSuspectData`, `hasWitnessData`, `hasSurveillanceCameras` (sin `hasInspOcular`).
- Secciones: calidad, datos del contrato (solo informativa si no hay alquiler/renting), datos del vehículo (distintivos, km `type: car-kilometers`, combustible `list: deposito-combustible`, seguridad, valor `currencyValue` → modal importe/moneda, texto "5.000 euros (EUR)"), datos generales del hecho, documentación y llaves, [documentos/tarjetas/móviles y otros objetos si había algo dentro], actuación policial (`list: cuerpos-policiales`), cámaras, otros datos de interés (llaves: `genericModal: vehiculoLlaves`; fecha `type: date` → "01/06/2026"; `multiSelect {varId, min}` con respuestas no radio → texto unido por ", "), testigos, autor (aviso legal "Entendido" antes de "sospecha de alguien"), **compañía aseguradora** (no contestada), adjuntos, resúmenes.
- **`updateDiligencia`** en respuestas: escriben en la diligencia. Visto en real: "¿Documentación original dentro?" Sí → `vehiculo.documentos = "V"` (No → ""). En el seguro: aseguradora (de `list: aseguradoras`) y `modalidadSeguro` (1 todo riesgo/terceros ampliado, 0 resto).
- Una pregunta puede tener su propio `requirementsToBeShown` (p. ej. "¿En qué fecha ocurrió?" solo si `vehiculo-llaves-perdidas`).

## 12. Daños en inmueble (2026-12-09, datos de prueba, sin borrador)
- Se llega con "Cambiar tipo de denuncia" → Daños en inmueble (`dannos-inmueble`, plantilla 647b61c0defc6279616f2f27, `tipoDiligencia` D0, `asunto` "Daños en inmuebles").
- Cuándo y dónde: solo lugar (Viviendas → Piso = `naturalezaLugar` 502). Las fechas salen del cuestionario (`date-time-time-first-start-complaint` / `...-end-complaint`) y la web las copia a `hecho.fechaHoraInicio/Fin` y `horaInicio/Fin`.
- Diligencia: `comparecenciaEspecificaDannos = {denunciante, hecho, dannos: {}, autor: []}` (ojo: `autor` en singular; `dannos` queda vacío, la lista va en el relato). Raíz: `hasKnownAuthor`, `hasSuspectData`, `hasWitnessData`, `hasSurveillanceCameras`.
- Secciones: calidad-denunciante-dannos-inmueble, datos-hecho-dannos-inmueble, relacion-dannos-inmueble, datos-interes-dannos-inmueble (origen e intencionalidad, pruebas, si se han reparado), personacion-policia, camaras-vigilancia-inmueble (medidas de seguridad), testigos, autor-sospechoso (aviso legal "Entendido"), **cobertura-seguro (índice 8, no contestada)**, hide-last-section-default.
- Relación de daños: respuesta `dannosSidenpol {type: inmuebleDannos}` → modal con objeto afectado, tipo de daño, ubicación, "¿Puede valorar?" y valoración. Hay una pregunta hija `type: number`.
- Texto que guarda la web (servicio `dannos-listado`, chunk del bundle `formToString`/`dannosToString`, textos `ASSISTEXT.FORM_TO_STRING_SERVICE.MODAL_DANNOS` de es.json): `<article id="listado-dannos" class="listado-dannos"><ul class="hover-modal"><li>Objeto afectado: <strong>{Objeto}</strong>. Tipo de daño: <strong>{tipo}</strong>[, Ubicación: <strong>{Ubicación}</strong>], con una valoración económica aproximada de: <strong>{1.234} euros</strong>.</li>…</ul><div id="listado-dannos-valor-total">-- La estimación … <u>TOTAL DE {n} EUROS</u>, sin perjuicio …</div></article>`. Sin valoración: ", no pudiendo determinar su valoración económica en este momento." y, si ningún daño tiene valor, el total dice "-- En estos momentos no puede aportar una valoración económica total …". Primera letra en mayúscula en objeto y ubicación; números con punto de miles y coma decimal.
- `exchangeData = {provider: "dannos-listado", data, dataPrimaryLang, dannosListado: {records: [{objeto, tipoDanno, ubicacion, aportaValoracion: "Sí", valoracion: 150, id}]}}`.
- Cargos bancarios (para estafa, visto en el mismo bundle): `cargosToString` agrupa por tarjeta ("En la tarjeta número X señala los siguientes cargos:"), cada cargo con fecha, importe ("un importe de 1.234,50"), moneda, concepto entre comillas, comercio, localidad, país y `charged`; total "-- El <strong>IMPORTE TOTAL</strong> de los cargos no autorizados asciende a <u>…</u>". Los cargos se guardan también en el servidor (`complaintService.save` / `deleteCargoBancarioById`).

## 13. Cargos bancarios no autorizados (2026-12-09, datos de prueba, sin borrador)
- Triaje: Denunciar algo → "Han realizado operaciones o cargos que no autoricé" → `estafa-bancaria` (plantilla 63d6a0864388617bbdf5ee2e, `tipoDiligencia` T0, asunto "Cargos bancarios no autorizados"). Info previa con advertencias en 2 páginas (si fue un engaño, va a otra denuncia; si robaron la tarjeta, a hurto/extravío).
- Lugar: "¿Algún cargo presencial en un sitio físico?" No → la web pone el **domicilio del denunciante** como lugar (`naturalezaLugar` 599). No hay paso de fechas: la web las pone al guardar cargos (`fechaHoraInicio` = primer cargo, `fechaHoraFin` = último, ambas a las 00:01).
- Diligencia: `comparecenciaEspecificaFraudeInformatico = {denunciante, hecho, objetos (vacío), autores: [], internet: {cargosNoAutorizados: [...]}}`. Sin banderas `has*` en la raíz.
- Cuestionario (secciones): calidad, datos-bancarios-estafa (entidad `list: entidades-bancarias` `type: text-uppercase`; cuenta o tarjeta con `requirementsToSet soporte-estafa`; tipo de tarjeta; número con máscara "0000-0000-0000-0000" o IBAN "UU00 0000 …", se guarda solo con dígitos; IBAN asociado; "Describa los cargos" `bank: true`), datos-interes-estafa-bancaria (≈18 preguntas, varias con aviso "Entendido"; `filiation: filiacionMultiple`, `genericModal` (datosAtestadoAnterior, fechaWeb, fechaLugarAproximado, urlAppName, tiposDatosPersonalesBancariosFacilitadosEspecifico, suscripcionesDigitales, datosIndividuoCompraVenta, funcionamientoDispositivo), `type: bothPhone`, `list: paises-literal`, `list: dispositivos-app`), documentacion-adjunta (certificado/documento con `upload` o "los aporta en comisaría"), **entidad-estafa-bancaria (última, no contestada)**, resumen-cargos (oculta), hide-last-section-default.
- `updateBankCard {property, value}` en respuestas: escribe en `exchangeData` provider `bankCard` = `{bank, chargeType, numeration, linkedBankAccount}` (sessionStorage `commonOvd`).
- Modal de cargos: fecha*, importe*, moneda* (lista `monedas`, euros = "12"), concepto*, comercio, país*, "¿Se ha materializado el cargo?" (Sí/No). Se guarda en sessionStorage `cargosBancarios` `[{fecha: "06/12/2026", importe: 49.9, moneda: "12", conceptoOperacion, comercio, pais: "ESPAÑA", localidad: "", charged: "assistext.modal.cargo_bancario.charged.true", id}]` y en la diligencia `internet.cargosNoAutorizados` `[{id, tipoOrigen: "tarjeta", entidadBancaria, numeroOrigenPago, cuentaAsociada, fechaCargo, comercioCargo, conceptoCargo, importeCargos, _modalMetadata}]`. La web pasó el comercio a "Tienda de Prueba" (mayúsculas por palabra).
- Respuesta de la pregunta `bank`: texto fijo "-- Se relacionan los cargos bancarios no autorizados en el resumen final del atestado.". La lista va en la sección oculta resumen-cargos: respuesta `a0` con el HTML de `cargosToString` (ver §12). El borrador manda también `cargosBancarios` = la lista de sessionStorage.

## 14. Daños intencionados en vehículo (2026-12-09, datos de prueba, sin borrador)
- Triaje: Denunciar algo → Me han causado daños → Un vehículo a motor → ¿Se llevaron algo? No → `dannos-vehiculo` (plantilla 646dc819c6df9b58f9cafb14, D0, asunto "Daños intencionados en vehículo"). Con "Sí" va a robo en el interior del vehículo.
- Pasos: lugar (+ tipo de lugar y dirección) → fecha y hora (inicio obligatorio, fin opcional) → vehículo (mismo formulario que robo de vehículo) → resumen "Los datos son correctos" → cuestionario.
- Diligencia: `comparecenciaEspecificaDannos = {denunciante, hecho, dannos: {}, autor: []}` como en inmueble, y el vehículo **en la raíz** como `vehiculoOvd` `{color, combustible, combustibleDetalle, marca, matricula, modelo, numBastidor, pais, tipo}` (sin documentos/llaves/placas). Raíz: hasKnownAuthor, hasSuspectData, hasWitnessData, hasSurveillanceCameras. El seguro (`updateDiligencia formName: vehiculo`) escribe en `vehiculoOvd` (bundle: `diligenciaMap "vehiculo"` usa `vehiculoOvd` cuando el tipo no tiene vehículo propio).
- Secciones: calidad-denunciante-vehiculo, datos-hecho-dannos-vehiculo (respuestas con `textDump [{source: diligenciaForm, formName: vehiculo, varId: resumenVehiculo}]`), dannos-vehiculo (`dannosSidenpol {type: vehiculoDannos}`, mismo listado que inmueble: comprobado en real con ubicación y sin valoración), datos-interes, personacion-policia, camaras-vigilancia-dannos-vehiculo, testigos, autor-sospechoso, **cobertura-seguro-vehiculo (índice 8, no contestada)**, adjuntos, hide-last-section-default.
- `textDump`: la web compone el texto de un formulario con `POST /a7t/compositor/{lang}/{formName}` (cuerpo = valores del formulario, respuesta `{data: texto}`) y lo añade a `answersPicked` como `{id: varId, text, textPrimaryLang}` al pedir `generate-text`. El CLI lo replica en `enviar` (no probado en real).

## 15. Robo en interior de vehículo, tarjetas y móviles (2026-12-09, datos de prueba, sin borrador)
- Triaje: Denunciar algo → Me han quitado algo → Vehículo, patinete, VMP o bicicleta → Objetos que estaban en el interior → `robo-vehiculo-interior` (plantilla 646dc872c6df9b58f9cafb23, V2, asunto "Robo en interior de vehículo"). Información previa con paginación interna (3 páginas en "¿Qué necesita?").
- Mismo lugar/fecha y mismo formulario de vehículo que robo de vehículo. `vehiculo` sin `llaves` ni `placas`; `documentos` lo pone el cuestionario ("V" si se llevaron la documentación, "" si no). Banderas en la raíz: hasKnownAuthor, hasSuspectData, hasWitnessData, hasSurveillanceCameras.
- Secciones: calidad del denunciante, datos del hecho (estacionado, cerrado, elementos forzados = texto libre), documentación del vehículo, documentos/teléfonos/tarjetas (`objetos-interes-policial`, compartida con extravío y hurto), otros objetos, elementos exteriores, daños (`dannosSidenpol`, misma lista HTML que en daños; no cambia la diligencia), actuación policial, inspección ocular, cámaras, testigos, autor, compañía aseguradora (última), adjuntos.
- Tarjeta sin numeración (`objectSidenpol.type` bankCard → "Sin numeración"): formulario entidad (texto, lista `entidades-bancarias` de ayuda), tipo (`tipos-tarjetas-bancarias`), marca (`marcas-tarjetas-bancarias`), cancelada (Sí/No). En `objetos.otros`: `{codigoObjeto: "1016", descripcion: "emitida por la entidad SANTANDER, de tipo débito, de la marca MASTERCARD", cantidad: "1", modelo: <entidad>, tipo, marca, baja: "Sí", idTempData, _modalMetadata}`. Respuesta y `exchangeData` (provider `bankCardWithoutNumeration`): "TARJETA DE PAGO, de la marca M, emitida por la entidad E, de tipo T, de la que no puede aportar la numeración. En relación con esta tarjeta, la persona denunciante manifiesta que ha procedido a su cancelación" (o "que no ha procedido a su cancelación hasta la fecha").
- Móvil sin IMEI (`phoneWithoutNumeration`): marca (lista `fabricantes-telefonos` de ayuda), modelo, color, ubicación, valoración. En `otros`: `{codigoObjeto: "1330", descripcion: "de la marca APPLE, modelo iPhone 13, color AZUL", cantidad: "1", valoracion: 600, ubicacion: "", aportaValoracion: "SI", marca, modelo, color: "AZ0"}`; `valorObjetoUnsigned` sigue vacío. Respuesta: "de la marca APPLE, modelo iPhone 13"; `exchangeData.data`: "TELEFONO MÓVIL, de la marca APPLE, modelo iPhone 13, color AZUL, con una valoración de 600 euros", más `phone {marca, modelo, color, valor, valoracion, valorationCheck: false}` y `valorationEuros`.
- Después: propietario (sí/no → persona física o jurídica), bloqueo (sí = "La compañía ya ha procedido al bloqueo del terminal"), SIM activa (`datosLineaTelefonica`), localización, otro teléfono (repite el bloque).
- Sin comprobar: tarjeta con numeración, móvil con IMEI (`objNums`, lista `objetos-numerados`, 04TTM0) y documentos de identidad (`docExps`: tipoDocumento, numeroDocumento, nombre, apellidos, fechaNacimiento, duplicado). Hacen falta números reales que no tecleamos.

## 16. Hurto en exterior de vehículo (2026-12-09, datos de prueba, sin borrador)
- Triaje: … → Vehículo, patinete, VMP o bicicleta → Piezas o elementos exteriores del vehículo → `robo-vehiculo-exterior` (plantilla 646df996c6df9b58f9cd247c, V2, asunto "Hurto en exterior de vehículo"). Mismo lugar/fecha y vehículo que el interior; `vehiculo` sin documentos, llaves ni placas.
- Datos del hecho: estacionado, cerrado y "Indique los elementos exteriores del vehículo que han sido sustraídos" (`objectSidenpol.type` ovdExteriorVehiculoTable). Formulario: pieza (antena, retrovisor, tapacubos, llantas, baca, alerón, catalizador, escape, emblema de marca) → nº de unidades, marca, modelo, color, ubicación, valoración.
- En `objetos.otros` (código 1999 para todas): `{codigoObjeto: "1999", descripcion: 'RETROVISOR, de la marca Seat, con un valor económico estimado de 80 euros y que se encontraba en el siguiente lugar: "lado izquierdo"', cantidad: "1", valoracion: 80, ubicacion, aportaValoracion: "SI", marca: "Seat", modelo, color, idTempData, _modalMetadata}`. Sin valoración: "CATALIZADOR, cuyo valor económico no puede determinar en este momento". La marca se guarda capitalizada (SEAT → Seat). `valorObjetoUnsigned` vacío.
- La respuesta es la lista HTML `<ul><li>…</li><li>…</li></ul>` con esas descripciones; sin `exchangeData`.
- Sección de daños: además pregunta si los daños vienen de la sustracción (b0/b1 con `value` para el relato). El resto de secciones (actuación policial, inspección ocular, cámaras, testigos, autor, seguro, adjuntos) igual que en interior; no hay sección de documentación del vehículo ni de objetos del interior.
- Sin comprobar: varias unidades (la web usa "en su conjunto" y "se encontraban"), modelo y color en la frase.

## 17. Robo de bicicleta o VMP (2026-12-09, datos de prueba, sin borrador)
- Triaje: … → Vehículo, patinete, VMP o bicicleta → El vehículo completo → ¿Había alguna persona? No → Bicicleta o VMP → `vehiculo-robo-movilidad-personal` (plantilla 646dc8aec6df9b58f9cafb2d, V0, asunto "Robo/Hurto de uso de vehículo").
- Paso `/complaint/fill/personal-mobility-vehicle` (sin resumen): tipo (Bicicleta, Patinete eléctrico, Scooter eléctrico, Monociclo eléctrico, Segway, Hoverboard; lista `vehiculos-movilidad-personal`, 09V100 bicicleta), marca (atajos + texto libre), modelo (obligatorio salvo bicicleta), color (opcional), nº de serie/bastidor o nº de serie de la batería (al menos uno), características (potencia W, voltaje). La bicicleta pide además tipo, modalidad y si es eléctrica (validador `vmpBiciIncompleta`).
- `comparecenciaEspecificaVehiculo.vehiculo` con un patinete: `{color: "NE0", combustible: "2", tipoVmpDetalle: "patinete", marca: "00007A", modelo: "XIAOMI Mi Scooter Pro 2", numBastidor: "TEST0000", pais: "109", tipo: "09V110", numSerieBateria: "", tipoBicicleta: "", modalidadBicicleta: "", esElectrico: "", tallaCuadro: "", tamanoNeumatico: "", transmision: "", tipoFrenos: "", tipoManillar: "", tipoPedales: "", tipoSillin: "", sistemaElectrico: "", ubicacionMotor: "", potenciaMotor: "250", capacidadBateria: "", capacidadBateriaUnidad: ""}`. El modelo lleva delante el nombre de la marca. El voltaje no se guarda en la diligencia.
- Raíz: solo `hasSurveillanceCameras` (y previsiblemente `hasWitnessData` al contestar testigos). Sin sección de autores, inspección ni seguro.
- Secciones: calidad del denunciante; datos del vehículo (signos distintivos con `textDump` resumenVehiculo, nivel de batería (lista `deposito-combustible`), seguridad adicional (texto), valor (`currencyValue` → "300 euros (EUR)")); datos del hecho (estacionado, candado c0 sí / c1 no, procedimiento con aviso "Entendido", vestigios, grúa consultada); personación policial; cámaras; testigos (última).
- Sin comprobar: bicicleta, scooter, monociclo, segway y hoverboard (`tipoVmpDetalle` de cada uno).

## 18. Recuperación de vehículo (2026-12-09, datos de prueba, sin borrador)
- Triaje: Denunciar algo → He recuperado algún objeto que había denunciado → Un vehículo → `recuperacion-vehiculo` (plantilla 646dc82fc6df9b58f9cafb19, V1, asunto "Recuperación de vehículo").
- Cuándo y dónde: solo lugar. Mismo formulario de vehículo que el robo; `vehiculo` empieza con `placas: "0"` (el resto igual: documentos "0", llaves "0").
- Fecha: "¿En qué fecha y hora…?" con `type: date-time-start-end-complaint` → texto "el día DD/MM/YYYY a las HH:MM horas" y la web pone esa fecha en `fechaHoraInicio` **y** `fechaHoraFin` (+ horaInicio/horaFin).
- Secciones: calidad; denuncia previa ("¿Conoce los datos del atestado?" sí → `genericModal: datosAtestadoAnterior`: cuerpo policial, dependencia (código de `comisaria-por-provincia`), nº de atestado de 8 cifras, fecha; sin comprobar); datos de la recuperación (cómo: Policía / la propia persona / un tercero; fecha; cuerpo policial `list: cuerpos-policiales` → "Policía Nacional"; dónde recogerlo (texto); km (número); combustible `list: deposito-combustible-fraccion` → "un cuarto de depósito"); documentación (No → `documentos: ""`, Sí → "2"? ; placas Sí → `placas: "2"`); efectos recuperados; daños; inspección ocular; cámaras; seguro; adjuntos (última).
- **Efectos recuperados** tiene `isObjectsRequired`: si no hay ningún objeto en `exchangeData`, la web muestra "No hay ningún efecto o documento añadido a la denuncia" y no deja seguir, aunque se conteste "sólo denuncié el vehículo". Hay que contestar "sí, he recuperado algo más" (`objectSidenpol` ovdTableRecovered) y añadir al menos un objeto.
- Tabla "Objetos recuperados": mismas categorías que el extravío (interior, efectos personales, electrónica, exterior). Herramientas sin nº de serie: nº de unidades, marca, modelo, color, ¿aporta valoración? y ¿ha sufrido daños? (en la web estos dos desplegables solo ofrecían "-"). En `objetos.otros`: `{cantidad: "1", codigoObjeto: "1509", color: "", descripcion: "HERRAMIENTAS de la marca Bosch", idTempData, marca: "Bosch", modelo: "", tipoDanno: "", ubicacion: "", valoracion: "", _modalMetadata {objectType: "ovdTableRecovered"}}`. Respuesta "HERRAMIENTAS de la marca Bosch" con `exchangeData {provider: "herramientasWithoutNumerationRecovered", data, dataPrimaryLang, hasDannoRecuperado: false, idTempData, _modalMetadata}`.
- `updateDiligencia` con valor vacío sobre un campo que no existe (aseguradora) no lo añade. Raíz: solo `hasSurveillanceCameras` (inspección ocular sin bandera).
- Sin comprobar: varios objetos recuperados, modelo/color/valor/daños del objeto, categorías distintas de herramientas (el proveedor se deduce del nombre), datos del atestado anterior.
