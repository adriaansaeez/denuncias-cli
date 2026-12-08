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
