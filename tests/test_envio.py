import base64
import json
import os
import stat

import httpx
import pytest
from typer.testing import CliRunner

from denuncias import diligencia, expediente, perfil, relato, session as sess, submit
from denuncias.cli import app
from denuncias.client import Client
from denuncias.errors import NotCalibrated, ValidationFailed
from tests.test_expediente import filled

runner = CliRunner()

LISTAS = {
    ("provincias", None): [{"clave": "28", "valor": "MADRID"}, {"clave": "03", "valor": "ALICANTE"}],
    ("municipios-por-provincia", "28"): [{"clave": "796", "valor": "MADRID"}, {"clave": "001", "valor": "ACEBEDA (LA)"}],
    ("vias", None): [{"clave": "CA", "valor": "CALLE"}, {"clave": "AV", "valor": "AVENIDA"}],
    ("naturaleza-lugar", None): [{"clave": "201", "valor": "VÍA PÚBLICA URBANA"}],
    ("otros-objetos", None): [{"clave": "1022", "valor": "CARTERA"}, {"clave": "1030", "valor": "BOLSO"}],
    ("colores", None): [{"clave": "NE", "valor": "NEGRO"}],
}

TPL = {"es": {"header": {"id": "tpl1", "id_logic": "extravio"}, "questionsTemplate": [
    {"id": "s1", "id_logico": "calidad-denunciante-extravio", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "Actúa como", "answers": [
            {"id": "a0", "text": "titular o propietario/a", "hint": "en calidad de propietario/a", "radio": True, "questions": []}]}]},
    {"id": "s2", "id_logico": "datos-hecho-extravio", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "¿Conoce las circunstancias?", "answers": [
            {"id": "a0", "text": "No puede precisarlo", "radio": True, "questions": []},
            {"id": "a1", "text": "Sí", "radio": True, "questions": [
                {"id": "a1a", "questions": "Describa", "answers": [
                    {"id": "a1a0", "beforeText": "literalmente: ", "redaction": {"maxLength": "s"}, "questions": []}]}]}]}]},
    {"id": "s3", "id_logico": "objetos-interes-policial", "requirementsToBeShown": [{"id": "seccion-objetos", "value": "true"}],
     "questions": []},
]}}

RESPUESTAS = [
    {"seccion": "calidad-denunciante-extravio", "pregunta": "a", "respuesta": "a0"},
    {"seccion": "datos-hecho-extravio", "pregunta": "a", "respuesta": "a1"},
    {"seccion": "datos-hecho-extravio", "pregunta": "a1a", "respuesta": "a1a0", "texto": "Se me cayó al bajar del bus"},
]


def lookup(lista, params):
    return LISTAS.get((lista, params), [])


def exp_listo():
    e = filled()
    e["denunciante"]["domicilio"].update(provincia="Madrid", municipio="Madrid", tipo_via="calle", nombre_via="Mayor", numero="1")
    e["hecho"]["lugar"].update(tipo_via="CA", nombre_via="Sol")
    e["hecho"]["naturaleza_lugar"] = "vía pública urbana"
    e["relato"]["respuestas_cuestionario"] = RESPUESTAS
    for k in e["declaraciones"]:
        e["declaraciones"][k] = True
    return e


# --- perfil -------------------------------------------------------------------------------------

def test_perfil_save_apply_and_permissions():
    d = filled()["denunciante"]
    r = perfil.save({"denunciante": d, "otra_cosa": 1})
    assert r["guardado"]
    mode = stat.S_IMODE(os.stat(perfil.perfil_path()).st_mode)
    assert mode == 0o600
    e = filled()
    e["denunciante"]["nombre"] = ""
    e["denunciante"]["email"] = "otra@example.com"
    e, copiados = perfil.apply(e)
    assert e["denunciante"]["nombre"] == "Ana"            # vacío → del perfil
    assert e["denunciante"]["email"] == "otra@example.com"  # relleno → se respeta
    assert "nombre" in copiados


def test_perfil_rejects_invalid():
    d = filled()["denunciante"] | {"documento": "12345678A"}
    with pytest.raises(ValidationFailed):
        perfil.save(d)
    assert perfil.load() is None


def test_plantilla_uses_perfil():
    perfil.save(filled()["denunciante"])
    r = runner.invoke(app, ["plantilla", "hurto"])
    assert json.loads(r.stdout)["denunciante"]["nombre"] == "Ana"
    r = runner.invoke(app, ["plantilla", "hurto", "--sin-perfil"])
    assert json.loads(r.stdout)["denunciante"]["nombre"] == ""
    r = runner.invoke(app, ["perfil", "borrar"])
    assert json.loads(r.stdout) == {"borrado": True}


# --- diligencia ---------------------------------------------------------------------------------

def test_diligencia_extravio_shape():
    d = diligencia.build(exp_listo(), lookup)
    assert d["tipoDiligencia"] == "C8" and d["idLogic"] == "extravio"
    esp = d["comparecenciaEspecificaExtravioOSubstraccion"]
    den = esp["denunciante"]
    assert den["nacionalidad"] == "109" and den["provinciaDomicilio"] == "28" and den["municipioDomicilio"] == "796"
    assert den["tipoViaDomicilio"] == "CA" and den["domicilio"] == "CALLE MAYOR, 1"
    assert den["fechaNacimiento"] == "01/01/1990" and den["documento"] == {"tipoDocumento": "D", "numeroDocumento": "12345678Z"}
    h = esp["hecho"]
    assert h["fechaHoraInicio"] == "2026-12-07T10:00:00.000+02:00" and h["naturalezaLugar"] == "201"
    assert h["direccion"]["municipio"] == "796"
    o = esp["objetos"]["otros"][0]
    assert o["codigoObjeto"] == "1022" and o["aportaValoracion"] == "SI" and esp["objetos"]["valorObjetoUnsigned"] == "40"


def test_diligencia_unknown_code_lists_candidates():
    e = exp_listo()
    e["hecho"]["lugar"]["municipio"] = "Gotham"
    with pytest.raises(ValidationFailed) as ei:
        diligencia.build(e, lookup)
    errs = ei.value.details["errores"]
    assert errs[0]["campo"] == "hecho.lugar.municipio" and "opciones municipios-por-provincia" in errs[0]["sugerencia"]


def test_diligencia_other_families_not_calibrated():
    with pytest.raises(NotCalibrated):
        diligencia.build(filled("vehiculo-apropiacion-indebida"), lookup)


# --- relato -------------------------------------------------------------------------------------

def test_relato_resolve_ok():
    r = relato.resolve(TPL, RESPUESTAS)
    assert r["errores"] == []
    s2 = r["secciones"][1]
    assert s2["answers"][1]["text"] == "literalmente: Se me cayó al bajar del bus"
    assert s2["answers"][1]["indexArray"] == [0, 1, 0, 0] and s2["answers"][1]["levelTree"] == 2
    assert any("condicionales" in a["mensaje"] for a in r["avisos"])


def test_relato_resolve_errors():
    r = relato.resolve(TPL, [{"seccion": "datos-hecho-extravio", "pregunta": "a", "respuesta": "a1"},
                             {"seccion": "nope", "pregunta": "a", "respuesta": "a0"}])
    msgs = " ".join(e["mensaje"] for e in r["errores"])
    assert "nope" in msgs and "a1a" in msgs and "calidad-denunciante-extravio" in msgs


def test_legales_order_and_dedup():
    t = [{"_id": "x", "rank": 2, "text": "B"}, {"_id": "y", "rank": 0, "text": "A"}, {"_id": "x", "rank": 2, "text": "B"}]
    assert relato.legales(t) == "A</br> B"


# --- flujo completo contra un servidor simulado -------------------------------------------------

def fake_server(calls):
    pdf = base64.b64encode(b"%PDF-1.4 prueba").decode()

    def h(req: httpx.Request):
        path = req.url.path.removeprefix("/api/v0")
        calls.append((req.method, path, json.loads(req.content) if req.content else None, dict(req.headers)))
        if path == "/a7t/options":
            k = (req.url.params["listName"], req.url.params.get("params"))
            return httpx.Response(200, json={"ok": True, "data": [{"key": o["clave"], "value": o["valor"]} for o in LISTAS.get(k, [])]})
        if path == "/a7t/templates/es":
            return httpx.Response(200, json={"allTitles": [{"id": "tpl1", "id_logic": "extravio", "available": True}]})
        if path == "/a7t/templates/es/tpl1":
            return httpx.Response(200, json=TPL)
        if path == "/a7t/templates/generate-text":
            return httpx.Response(200, json={"ok": True, "generateTextsByLang": {"es": {
                "headText": [{"_id": "h", "rank": 0, "text": "CABECERA"}],
                "finalText": [{"_id": "f", "rank": 0, "text": "PIE"}], "dynamicText": "texto sección"}}})
        if path == "/a7t/complaint-draft":
            return httpx.Response(202, json={"error": False, "data": {"status": "queued", "jobs": {
                "verifications": {"jobId": "1", "pollUrl": "/job-status/1"},
                "pdf": {"jobId": "2", "pollUrl": "/job-status/2"}}}})
        if path == "/a7t/job-status/1":
            return httpx.Response(200, json={"status": "completed", "result": {"isAllowed": True}})
        if path == "/a7t/job-status/2":
            return httpx.Response(200, json={"status": "completed", "result": {"pdfToken": "tok", "numAtestado": "A1",
                                                                               "numDiligencia": "D1", "plantilla": "P1"}})
        if path == "/a7t/download-pdf/tok":
            return httpx.Response(200, json={"pdfData64": pdf, "reference": "R1"})
        if path == "/a7t/cancel-complaint":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={})
    return h


def test_borrador_y_cancelar(tmp_path):
    calls = []
    c = Client(sess.Session("tok", None, 9e12), transport=httpx.MockTransport(fake_server(calls)))
    out = submit.borrador(c, exp_listo(), confirmo=True, experimental=True, salida=tmp_path / "b.pdf")
    assert out["estado"] == "borrador" and out["no_validado_en_real"] is True
    assert (tmp_path / "b.pdf").read_bytes().startswith(b"%PDF")
    draft = next(x for x in calls if x[1] == "/a7t/complaint-draft")
    assert draft[3]["x-async-draft"] == "true"
    body = draft[2]
    assert body["primaryLang"]["header"] == "CABECERA" and body["primaryLang"]["footer"] == "PIE"
    assert '<section class="wig-section" id="s2">texto sección</section>' in body["diligencia"]["textoLibre"]
    gen = [x for x in calls if x[1] == "/a7t/templates/generate-text"]
    assert len(gen) == 2 and gen[1][2]["idActiveSection"] == "s2"
    assert not any(x[1] == "/a7t/complaint-receipt" for x in calls)
    t = submit.load_tramite()
    assert t["diligencia"]["numAtestado"] == "A1"

    r = submit.cancelar(c)
    assert r["cancelado"]
    cancel = next(x for x in calls if x[1] == "/a7t/cancel-complaint")
    assert cancel[2] == {"diligencia": {"plantilla": "P1", "numAtestado": "A1", "numDiligencia": "D1"}}
    assert submit.load_tramite(required=False) is None


def test_enviar_needs_experimental(tmp_path):
    p = tmp_path / "e.json"
    p.write_text(json.dumps(exp_listo()))
    r = runner.invoke(app, ["enviar", str(p), "--confirmo"])
    assert r.exit_code == 9
    r = runner.invoke(app, ["cancelar"])
    assert r.exit_code == 4  # no hay borrador en curso


# --- robo con fuerza (Substraccion), comprobado en real 2026-12-09 ---------------------------------

LISTAS[("joyas", None)] = [{"clave": "02JA00", "valor": "ANILLO"}, {"clave": "02JP00", "valor": "PULSERA"}]
LISTAS[("materiales", None)] = [{"clave": "NN0", "valor": "ORO"}, {"clave": "NAG", "valor": "PLATA"}]
LISTAS[("naturaleza-lugar", None)].append({"clave": "502", "valor": "PISO"})


def exp_robo():
    e = exp_listo()
    e["tipo"] = "robo-con-fuerza-domicilio"
    e["hecho"]["naturaleza_lugar"] = "502"
    e["hecho"]["indicadores"] = {"inspeccion_ocular": True, "testigos": True}
    e["objetos"] = [{"tipo": "joya", "categoria": "anillo", "material": "oro", "valor_eur": 100}]
    e["autores"] = [{"descripcion": "", "conocido": False, "nombre": ""}]
    return e


def test_diligencia_robo_shape():
    d = diligencia.build(exp_robo(), lookup)
    assert d["tipoDiligencia"] == "C2" and d["asunto"] == "Robo con fuerza en domicilio"
    esp = d["comparecenciaEspecificaSubstraccion"]
    assert esp["autores"] == [] and esp["hecho"]["naturalezaLugar"] == "502"
    j = esp["objetos"]["joyas"][0]
    assert j["tipoJoya"] == "02JA00" and j["material"] == "NN0" and j["valor"] == 100 and j["aportaValoracion"] == "SI"
    assert esp["objetos"]["otros"] == [] and esp["objetos"]["valorObjetoUnsigned"] == "100"
    assert d["hasInspOcular"] is True and d["hasSurveillanceCameras"] is False
    assert d["hasWitnessData"] is True and d["hasKnownAuthor"] is False and d["hasSuspectData"] is False


def test_extravio_has_no_robo_flags():
    assert "hasInspOcular" not in diligencia.build(exp_listo(), lookup)


TPL_ROBO = {"es": {"header": {"id": "640b", "id_logic": "robo-con-fuerza-domicilio"}, "questionsTemplate": [
    {"id": "s1", "id_logico": "datos-hecho-robo-domicilio", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "¿Cuándo abandonaron el inmueble?", "answers": [
            {"id": "a0", "text": "", "type": "date-time-start-complaint", "radio": False, "questions": []}]},
        {"id": "b", "questions": "¿Cuándo lo descubrió?", "answers": [
            {"id": "b0", "text": "", "type": "date-time-time-first-end-complaint", "radio": False, "questions": []}]}]},
    {"id": "s2", "id_logico": "datos-interes-inmueble", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "¿Quién tiene llaves? (mínimo 1)", "answers": [
            {"id": "a0", "text": "la propia persona denunciante", "radio": True, "questions": []},
            {"id": "a1", "text": "familiares", "radio": True, "questions": [
                {"id": "a1a", "questions": "¿Cuántos?", "answers": [{"id": "a1a0", "text": "", "radio": False, "questions": []}]}]}]}]},
]}}


def test_relato_fechas_desde_hecho_y_multi():
    hecho = {"fecha_inicio": "2026-12-07", "hora_inicio": "09:00", "fecha_fin": "2026-12-07", "hora_fin": "20:00"}
    r = relato.resolve(TPL_ROBO, [
        {"seccion": "datos-hecho-robo-domicilio", "pregunta": "a", "respuesta": "a0"},
        {"seccion": "datos-hecho-robo-domicilio", "pregunta": "b", "respuesta": "b0", "texto": "2026-12-07 21:30"},
        {"seccion": "datos-interes-inmueble", "pregunta": "a", "respuesta": ["a0", "a1"]},
        {"seccion": "datos-interes-inmueble", "pregunta": "a1a", "respuesta": "a1a0", "texto": "2"},
    ], hecho=hecho)
    assert r["errores"] == []
    a, b = r["secciones"][0]["answers"]
    assert a["text"] == "el día 07/12/2026 a las 09:00 horas" and a["dateParts"] == {"date": "07/12/2026", "time": "09:00"}
    assert b["text"] == "a las 21:30 horas del día 07/12/2026"
    m, n = r["secciones"][1]["answers"]
    assert m["answerId"] == "a0" and [x["answerId"] for x in m["multiOptions"]] == ["a0", "a1"]
    assert n["text"] == "2"


def test_relato_multi_needs_child_and_input_text():
    r = relato.resolve(TPL_ROBO, [
        {"seccion": "datos-hecho-robo-domicilio", "pregunta": "a", "respuesta": "a0"},
        {"seccion": "datos-hecho-robo-domicilio", "pregunta": "b", "respuesta": "b0"},
        {"seccion": "datos-interes-inmueble", "pregunta": "a", "respuesta": ["a0", "a1"]},
    ])
    msgs = " ".join(e["mensaje"] for e in r["errores"])
    assert "YYYY-MM-DD HH:MM" in msgs and "a1a" in msgs


# --- robo de vehículo (comparecenciaEspecificaVehiculo), comprobado en real 2026-12-09 ---------------

LISTAS[("vehiculos", None)] = [{"clave": "09V400", "valor": "TURISMO"}, {"clave": "09VT00", "valor": "TURISMO TODOTERRENO"}]
LISTAS[("marcas-vehiculo", None)] = [{"clave": "00002A", "valor": "SEAT"}]
LISTAS[("colores", None)].append({"clave": "BL0", "valor": "BLANCO"})


def exp_vehiculo():
    e = exp_listo()
    e["tipo"] = "robo-de-vehiculo"
    e["objetos"] = [dict(expediente.OBJETO)]
    e["vehiculo"] = dict(expediente.VEHICULO, tipo="turismo", marca="seat", modelo="Ibiza", color="blanco",
                         combustible="gasolina", matricula="9999-zzz")
    return e


def test_diligencia_vehiculo_shape():
    d = diligencia.build(exp_vehiculo(), lookup)
    assert d["tipoDiligencia"] == "V0" and d["asunto"] == "Robo/Hurto de uso de vehículo"
    esp = d["comparecenciaEspecificaVehiculo"]
    assert list(esp) == ["denunciante", "hecho", "vehiculo", "objetos", "autores"]
    assert esp["vehiculo"] == {"color": "BL0", "combustible": "0", "combustibleDetalle": "gasolina", "documentos": "0",
                               "llaves": "0", "placas": "1", "marca": "00002A", "matricula": "9999ZZZ",
                               "modelo": "Ibiza", "numBastidor": "", "pais": "109", "tipo": "09V400"}
    assert esp["objetos"]["otros"] == []
    assert d["hasSurveillanceCameras"] is False and "hasInspOcular" not in d


def test_vehiculo_valid_without_objects():
    from denuncias.expediente import validate
    e = exp_vehiculo()
    errs = [x["campo"] for x in validate(e)["errores"]]
    assert not any(c.startswith("objetos") for c in errs)


TPL_VEH = {"es": {"header": {"id": "6409", "id_logic": "robo-de-vehiculo"}, "questionsTemplate": [
    {"id": "s1", "id_logico": "datos-hecho-robo-vehiculo", "requirementsToBeShown": [], "questions": [
        {"id": "h", "questions": "¿Documentación dentro?", "answers": [
            {"id": "h0", "text": "No", "radio": True, "questions": [], "updateDiligencia": [{"formName": "vehiculo", "property": "documentos", "value": ""}]},
            {"id": "h1", "text": "Sí", "radio": True, "questions": [], "updateDiligencia": [{"formName": "vehiculo", "property": "documentos", "value": "V"}]}]},
        {"id": "e", "questions": "Valor", "answers": [{"id": "e0", "currencyValue": {"defaultCurrency": True}, "radio": False, "questions": []}]},
        {"id": "k", "questions": "Kilómetros", "answers": [{"id": "k0", "type": "car-kilometers", "radio": False, "questions": []}]},
        {"id": "f", "questions": "¿Fecha?", "answers": [{"id": "f0", "text": "", "type": "date", "radio": False, "questions": []}]},
        {"id": "g", "questions": "¿Qué se sustituyó?", "multiSelect": {"varId": "x", "min": 1}, "answers": [
            {"id": "g0", "text": "cerraduras", "value": "las cerraduras", "radio": False, "questions": []},
            {"id": "g1", "text": "mandos", "value": "los mandos o tarjetas", "radio": False, "questions": []}]},
        {"id": "l", "questions": "¿Quién tiene llaves?", "answers": [{"id": "l0", "text": "no", "radio": False, "genericModal": "vehiculoLlaves", "questions": []}]}]},
]}}


def test_relato_vehiculo_tipos_y_actualizaciones():
    r = relato.resolve(TPL_VEH, [
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "h", "respuesta": "h1"},
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "e", "respuesta": "e0", "texto": "5000"},
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "k", "respuesta": "k0", "texto": "100000"},
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "f", "respuesta": "f0", "texto": "2026-06-01"},
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "g", "respuesta": ["g0", "g1"]},
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "l", "respuesta": "l0", "texto": "la propia persona denunciante"},
    ])
    assert r["errores"] == []
    t = [a["text"] for a in r["secciones"][0]["answers"]]
    assert t[1:] == ["5.000 euros (EUR)", 100000, "01/06/2026", "las cerraduras, los mandos o tarjetas",
                     "la propia persona denunciante"]
    assert r["actualizaciones"] == [{"formulario": "vehiculo", "campo": "documentos", "valor": "V"}]
    d = diligencia.aplicar(diligencia.build(exp_vehiculo(), lookup), r["actualizaciones"])
    assert d["comparecenciaEspecificaVehiculo"]["vehiculo"]["documentos"] == "V"


def test_relato_modal_and_currency_need_text():
    r = relato.resolve(TPL_VEH, [
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "e", "respuesta": "e0"},
        {"seccion": "datos-hecho-robo-vehiculo", "pregunta": "l", "respuesta": "l0"},
    ])
    msgs = " ".join(e["mensaje"] for e in r["errores"])
    assert "Importe" in msgs and "marcar" in msgs


# --- daños en inmueble (visto en real 2026-12-09) -------------------------------------------------

WEB_DANNOS = ('<article id="listado-dannos" class="listado-dannos"><ul class="hover-modal"><li>Objeto afectado: '
              '<strong>Puerta de prueba</strong>. Tipo de daño: <strong>pintada</strong>, con una valoración '
              'económica aproximada de: <strong>150 euros</strong>.</li></ul><div id="listado-dannos-valor-total">'
              '-- La estimación de los daños valorados económicamente asciende en su conjunto a un <u>TOTAL DE 150 '
              'EUROS</u>, sin perjuicio de la valoración técnica o pericial que, en su caso, pudiera realizarse.</div>'
              '</article>')

TPL_DANNOS = {"es": {"header": {"id": "647b", "id_logic": "dannos-inmueble"}, "questionsTemplate": [
    {"id": "s1", "id_logico": "relacion-dannos-inmueble", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "Relación de daños", "answers": [
            {"id": "a0", "text": "", "dannosSidenpol": {"type": "inmuebleDannos"}, "radio": False, "questions": [],
             "updateDiligencia": []}]}]},
]}}


def exp_dannos():
    e = exp_listo()
    e["tipo"] = "dannos-inmueble"
    e.pop("objetos", None)
    e["dannos"] = [dict(expediente.DANNO, objeto="puerta de prueba", tipo_danno="pintada", valoracion_eur=150)]
    return e


def test_dannos_html_igual_que_la_web():
    assert relato.dannos_html([{"objeto": "puerta de prueba", "tipo_danno": "pintada", "valoracion_eur": 150}]) == WEB_DANNOS
    h = relato.dannos_html([{"objeto": "ventana", "tipo_danno": "rota", "ubicacion": "salón", "valoracion_eur": 1250.5},
                            {"objeto": "buzón", "tipo_danno": "arrancado"}])
    assert "Ubicación: <strong>Salón</strong>" in h and "<strong>1.250,50 euros</strong>" in h
    assert "no pudiendo determinar su valoración económica en este momento.</li>" in h
    assert "TOTAL DE 1.250,50 EUROS" in h
    assert "no puede aportar una valoración" in relato.dannos_html([{"objeto": "x", "tipo_danno": "y"}])


def test_relato_dannos_usa_expediente():
    r = relato.resolve(TPL_DANNOS, [{"seccion": "relacion-dannos-inmueble", "pregunta": "a", "respuesta": "a0"}],
                       dannos=exp_dannos()["dannos"])
    assert r["errores"] == []
    a = r["secciones"][0]["answers"][0]
    assert a["text"] == WEB_DANNOS and a["exchangeData"]["provider"] == "dannos-listado"
    rec = a["exchangeData"]["dannosListado"]["records"][0]
    assert rec["aportaValoracion"] == "Sí" and rec["valoracion"] == 150 and rec["tipoDanno"] == "pintada"
    r = relato.resolve(TPL_DANNOS, [{"seccion": "relacion-dannos-inmueble", "pregunta": "a", "respuesta": "a0"}])
    assert any(e["campo"] == "dannos" for e in r["errores"])


def test_diligencia_dannos_shape():
    d = diligencia.build(exp_dannos(), lookup)
    assert d["tipoDiligencia"] == "D0" and d["asunto"] == "Daños en inmuebles" and d["idLogic"] == "dannos-inmueble"
    esp = d["comparecenciaEspecificaDannos"]
    assert list(esp) == ["denunciante", "hecho", "dannos", "autor"] and esp["dannos"] == {} and esp["autor"] == []
    assert {k: d[k] for k in ("hasKnownAuthor", "hasSuspectData", "hasWitnessData", "hasSurveillanceCameras")} == \
        {"hasKnownAuthor": False, "hasSuspectData": False, "hasWitnessData": False, "hasSurveillanceCameras": False}


def test_dannos_validation():
    e = exp_dannos()
    assert not [x for x in expediente.validate(e)["errores"] if x["campo"].startswith("dannos")]
    e["dannos"] = [dict(expediente.DANNO)]
    assert any(x["campo"] == "dannos" for x in expediente.validate(e)["errores"])
    e["dannos"] = [dict(expediente.DANNO, objeto="puerta")]
    assert any(x["campo"] == "dannos[0].tipo_danno" for x in expediente.validate(e)["errores"])


def test_dannos_vehiculo_shape():
    e = exp_dannos()
    e["tipo"] = "dannos-vehiculo"
    e["vehiculo"] = dict(expediente.VEHICULO, tipo="turismo", marca="seat", modelo="Ibiza", color="blanco",
                         combustible="gasolina", matricula="9999-zzz")
    d = diligencia.build(e, lookup)
    assert d["asunto"] == "Daños intencionados en vehículo" and list(d["comparecenciaEspecificaDannos"]) == \
        ["denunciante", "hecho", "dannos", "autor"]
    assert d["vehiculoOvd"] == {"color": "BL0", "combustible": "0", "combustibleDetalle": "gasolina",
                                "marca": "00002A", "matricula": "9999ZZZ", "modelo": "Ibiza", "numBastidor": "",
                                "pais": "109", "tipo": "09V400"}
    diligencia.aplicar(d, [{"formulario": "vehiculo", "campo": "aseguradora", "valor": "X"}])
    assert d["vehiculoOvd"]["aseguradora"] == "X"
    assert diligencia.formulario(d, "vehiculo") is d["vehiculoOvd"]


def test_dannos_html_sin_valoracion_con_ubicacion_como_la_web():
    web = ('<article id="listado-dannos" class="listado-dannos"><ul class="hover-modal"><li>Objeto afectado: <strong>'
           'Retrovisor de prueba</strong>. Tipo de daño: <strong>roto</strong>, Ubicación: <strong>Lado izquierdo</strong>, '
           'no pudiendo determinar su valoración económica en este momento.</li></ul><div id="listado-dannos-valor-total">'
           '-- En estos momentos no puede aportar una valoración económica total de los daños, por lo que se le informa '
           'de que deberá recabar dicho dato a la mayor brevedad posible, para el caso de que resulte necesario y le '
           'fuera requerido por la Policía o por la Autoridad Judicial que conozca de los hechos.</div></article>')
    assert relato.dannos_html([{"objeto": "retrovisor de prueba", "tipo_danno": "roto", "ubicacion": "lado izquierdo"}]) == web


# --- estafa bancaria (visto en real 2026-12-09) ---------------------------------------------------

TPL_ESTAFA = {"es": {"header": {"id": "63d6", "id_logic": "estafa-bancaria"}, "questionsTemplate": [
    {"id": "s1", "id_logico": "datos-bancarios-estafa", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "Entidad", "answers": [
            {"id": "a0", "text": "", "type": "text-uppercase", "list": "entidades-bancarias", "radio": False,
             "questions": [], "updateBankCard": {"property": "bank"}}]},
        {"id": "b", "questions": "¿Dónde?", "answers": [
            {"id": "b1", "text": "tarjeta", "radio": True, "updateBankCard": {"property": "chargeType", "value": "tarjeta"},
             "questions": [
                 {"id": "b1b", "questions": "Número", "answers": [
                     {"id": "b1b0", "text": "", "type": "0000-0000-0000-0000", "radio": False, "questions": [],
                      "updateBankCard": {"property": "numeration"}}]},
                 {"id": "b1d", "questions": "Describa los cargos", "answers": [
                     {"id": "b1d0", "text": "", "bank": True, "radio": False, "questions": []}]}]}]}]},
    {"id": "s5", "id_logico": "resumen-cargos", "isOptional": True, "isHidden": True, "requirementsToBeShown": [],
     "questions": [{"id": "a", "questions": "Nueva pregunta principal", "answers": [{"id": "a0", "text": "x", "radio": True, "questions": []}]}]},
]}}

RESP_ESTAFA = [
    {"seccion": "datos-bancarios-estafa", "pregunta": "a", "respuesta": "a0", "texto": "BBVA"},
    {"seccion": "datos-bancarios-estafa", "pregunta": "b", "respuesta": "b1"},
    {"seccion": "datos-bancarios-estafa", "pregunta": "b1b", "respuesta": "b1b0", "texto": "4111-1111-1111-1111"},
    {"seccion": "datos-bancarios-estafa", "pregunta": "b1d", "respuesta": "b1d0"},
]


def exp_estafa():
    e = exp_listo()
    e["tipo"] = "estafa-bancaria"
    e.pop("objetos", None)
    e["hecho"] = dict(expediente.HECHO, lugar=dict(expediente.DIRECCION))
    e["cargos"] = [dict(expediente.CARGO, fecha="2026-12-06", importe_eur=49.9, concepto="Compra de prueba",
                        comercio="Tienda de Prueba")]
    e["relato"]["respuestas_cuestionario"] = RESP_ESTAFA
    return e


def test_cargos_html_como_la_web():
    cargos = diligencia.cargos_web(exp_estafa()["cargos"])
    assert cargos[0] | {"id": "x"} == {"fecha": "06/12/2026", "importe": 49.9, "moneda": "12",
                                       "conceptoOperacion": "Compra de prueba", "comercio": "Tienda de Prueba",
                                       "pais": "ESPAÑA", "localidad": "",
                                       "charged": "assistext.modal.cargo_bancario.charged.true", "id": "x"}
    h = relato.cargos_html(cargos)
    assert h.startswith('<article id="cargos-bancarios" class="cargos-bancarios"><ul class="hover-modal"><li>En fecha:  '
                        '<strong>06/12/2026</strong>, un importe de <strong>49,90</strong><strong> euros (EUR)</strong>')
    assert "asciende a <u>49,90 euros (EUR)</u></div></article>" in h
    assert relato._importe(1234.5) == "1.234,50" and relato._importe(50) == "50"


def test_estafa_cuestionario_tarjeta_y_resumen():
    cargos = diligencia.cargos_web(exp_estafa()["cargos"])
    r = relato.resolve(TPL_ESTAFA, RESP_ESTAFA, cargos=cargos)
    assert r["errores"] == []
    assert r["tarjeta_bancaria"] == {"bank": "BBVA", "chargeType": "tarjeta", "numeration": "4111111111111111"}
    textos = [a["text"] for a in r["secciones"][0]["answers"]]
    assert textos[2] == "4111111111111111" and textos[3] == relato.FRASE_CARGOS
    assert r["secciones"][1]["id_logico"] == "resumen-cargos"
    assert r["secciones"][1]["answers"][0]["text"].startswith('<article id="cargos-bancarios"')
    assert any(e["campo"] == "cargos" for e in relato.resolve(TPL_ESTAFA, RESP_ESTAFA)["errores"])


def test_diligencia_estafa_shape():
    e = exp_estafa()
    e["denunciante"]["domicilio"].update(provincia="Madrid", municipio="Madrid", tipo_via="calle", nombre_via="Mayor")
    d = diligencia.build(e, lookup)
    assert d["tipoDiligencia"] == "T0" and d["asunto"] == "Cargos bancarios no autorizados"
    esp = d["comparecenciaEspecificaFraudeInformatico"]
    assert list(esp) == ["denunciante", "hecho", "objetos", "autores", "internet"]
    h = esp["hecho"]
    assert h["naturalezaLugar"] == "599" and h["direccion"]["provincia"] == "28" and h["direccion"]["nombreVia"] == "MAYOR"
    assert h["fechaHoraInicio"].startswith("2026-12-06T00:01") and h["horaFin"] == "00:01"
    assert not any(k.startswith("has") for k in d)
    cargos = diligencia.cargos_web(e["cargos"])
    diligencia.aplicar_cargos(d, cargos, {"bank": "BBVA", "chargeType": "tarjeta", "numeration": "4111111111111111"})
    c = esp["internet"]["cargosNoAutorizados"][0]
    assert c == {"id": cargos[0]["id"], "tipoOrigen": "tarjeta", "entidadBancaria": "BBVA",
                 "numeroOrigenPago": "4111111111111111", "cuentaAsociada": "", "fechaCargo": "06/12/2026",
                 "comercioCargo": "Tienda de Prueba", "conceptoCargo": "Compra de prueba", "importeCargos": 49.9}


def test_estafa_validacion():
    e = exp_estafa()
    errs = [x["campo"] for x in expediente.validate(e)["errores"]]
    assert not any(c.startswith(("hecho.lugar", "hecho.fecha", "cargos")) for c in errs), errs
    e["cargos"] = [dict(expediente.CARGO, importe_eur=10)]
    errs = [x["campo"] for x in expediente.validate(e)["errores"]]
    assert "cargos[0].fecha" in errs and "cargos[0].concepto" in errs


# --- robo en interior de vehículo, tarjeta y móvil (visto en real 2026-12-09) ----------------------

LISTAS[("tipos-tarjetas-bancarias", None)] = [{"clave": "débito", "valor": "débito"}, {"clave": "crédito", "valor": "crédito"}]
LISTAS[("marcas-tarjetas-bancarias", None)] = [{"clave": "MASTERCARD", "valor": "MASTERCARD"}, {"clave": "VISA", "valor": "VISA"}]
LISTAS[("colores", None)].append({"clave": "AZ0", "valor": "AZUL"})

TARJETA = dict(expediente.OBJETO, tipo="tarjeta", entidad="SANTANDER", tipo_tarjeta="Débito", marca="mastercard",
               cancelada=True)
MOVIL = dict(expediente.OBJETO, tipo="movil", marca="APPLE", modelo="iPhone 13", color="azul", valor_eur=600)

TPL_OBJ = {"es": {"header": {"id": "646dc872", "id_logic": "robo-vehiculo-interior"}, "questionsTemplate": [
    {"id": "639c8d5a24b89d1c6ce9f533", "id_logico": "objetos-interes-policial", "requirementsToBeShown": [], "questions": [
        {"id": "b", "questions": "¿Le falta alguna tarjeta de pago?", "answers": [
            {"id": "b1", "text": "sí", "radio": True, "questions": [
                {"id": "b1a", "questions": "Facilite los datos", "answers": [
                    {"id": "b1a0", "text": "", "objectSidenpol": {"type": "bankCard", "data": {"multiple": True}},
                     "radio": False, "questions": []}]}]}]},
        {"id": "c", "questions": "¿Le falta algún teléfono móvil?", "answers": [
            {"id": "c1", "text": "sí", "radio": True, "questions": [
                {"id": "c1a", "questions": "¿Puede aportar el IMEI?", "answers": [
                    {"id": "c1a0", "text": "no", "radio": True, "questions": [
                        {"id": "c1a0a", "questions": "aporte los datos del teléfono", "answers": [
                            {"id": "c1a0a0", "text": "", "objectSidenpol": {"type": "phoneWithoutNumeration",
                                                                            "data": {"multiple": False}},
                             "radio": False, "questions": []}]}]},
                    {"id": "c1a1", "text": "sí", "radio": True, "questions": [
                        {"id": "c1a1a", "questions": "aporte los datos del teléfono", "answers": [
                            {"id": "c1a1a0", "text": "", "objectSidenpol": {"type": "phoneWithNumeration"},
                             "radio": False, "questions": []}]}]}]}]}]}]}]}}

RESP_OBJ = [
    {"seccion": "objetos-interes-policial", "pregunta": "b", "respuesta": "b1"},
    {"seccion": "objetos-interes-policial", "pregunta": "b1a", "respuesta": "b1a0"},
    {"seccion": "objetos-interes-policial", "pregunta": "c", "respuesta": "c1"},
    {"seccion": "objetos-interes-policial", "pregunta": "c1a", "respuesta": "c1a0"},
    {"seccion": "objetos-interes-policial", "pregunta": "c1a0a", "respuesta": "c1a0a0"},
]


def exp_interior():
    e = exp_vehiculo()
    e["tipo"] = "robo-vehiculo-interior"
    e["objetos"] = [dict(TARJETA), dict(MOVIL)]
    return e


def test_interior_diligencia_como_la_web():
    d = diligencia.build(exp_interior(), lookup)
    assert d["tipoDiligencia"] == "V2" and d["asunto"] == "Robo en interior de vehículo"
    esp = d["comparecenciaEspecificaVehiculo"]
    assert "llaves" not in esp["vehiculo"] and "placas" not in esp["vehiculo"]
    modales = diligencia.objetos_modales(d)
    t, m = esp["objetos"]["otros"]
    assert {k: t[k] for k in ("codigoObjeto", "descripcion", "cantidad", "modelo", "tipo", "marca", "baja")} == {
        "codigoObjeto": "1016", "descripcion": "emitida por la entidad SANTANDER, de tipo débito, de la marca MASTERCARD",
        "cantidad": "1", "modelo": "SANTANDER", "tipo": "débito", "marca": "MASTERCARD", "baja": "Sí"}
    assert {k: m[k] for k in ("codigoObjeto", "descripcion", "valoracion", "aportaValoracion", "color")} == {
        "codigoObjeto": "1330", "descripcion": "de la marca APPLE, modelo iPhone 13, color AZUL", "valoracion": 600,
        "aportaValoracion": "SI", "color": "AZ0"}
    assert "_cli" not in t and "_cli" not in m and esp["objetos"]["valorObjetoUnsigned"] == ""
    r = relato.resolve(TPL_OBJ, RESP_OBJ, modales=modales)
    assert r["errores"] == []
    ans = {a["answerId"]: a for a in r["secciones"][0]["answers"]}
    assert ans["b1a0"]["text"] == ("TARJETA DE PAGO, de la marca MASTERCARD, emitida por la entidad SANTANDER, de tipo "
                                   "débito, de la que no puede aportar la numeración. En relación con esta tarjeta, la "
                                   "persona denunciante manifiesta que ha procedido a su cancelación")
    assert ans["b1a0"]["exchangeData"]["provider"] == "bankCardWithoutNumeration"
    assert ans["b1a0"]["exchangeData"]["idTempData"] == t["idTempData"]
    assert ans["c1a0a0"]["text"] == "de la marca APPLE, modelo iPhone 13"
    ex = ans["c1a0a0"]["exchangeData"]
    assert ex["data"] == "TELEFONO MÓVIL, de la marca APPLE, modelo iPhone 13, color AZUL, con una valoración de 600 euros"
    assert ex["phone"] == {"marca": "APPLE", "modelo": "iPhone 13", "color": "AZ0", "valor": 600, "valoracion": 600,
                           "valorationCheck": False} and ex["valorationEuros"] == 600


def test_interior_tarjeta_y_movil_validacion():
    e = exp_interior()
    assert expediente.validate(e)["errores"] == [] or not any(
        x["campo"].startswith("objetos") for x in expediente.validate(e)["errores"])
    e["objetos"] = [dict(TARJETA, cancelada=None, entidad=""), dict(MOVIL, imei="123")]
    errs = [x["campo"] for x in expediente.validate(e)["errores"]]
    assert {"objetos[0].cancelada", "objetos[0].entidad", "objetos[1].imei"} <= set(errs)


def test_movil_con_imei_y_falta_de_objetos():
    r = relato.resolve(TPL_OBJ, RESP_OBJ, modales=[])
    assert sum(e["campo"] == "objetos" for e in r["errores"]) == 2
    resp = RESP_OBJ[:3] + [{"seccion": "objetos-interes-policial", "pregunta": "c1a", "respuesta": "c1a1"},
                           {"seccion": "objetos-interes-policial", "pregunta": "c1a1a", "respuesta": "c1a1a0"}]
    r = relato.resolve(TPL_OBJ, resp, modales=[{"tipo": "tarjeta", "cancelada": False}])
    assert any("IMEI" in e["mensaje"] for e in r["errores"])
    assert "no ha procedido a su cancelación hasta la fecha" in relato.tarjeta_texto({"cancelada": False})


def test_exterior_piezas_como_la_web():
    e = exp_vehiculo()
    e["tipo"] = "robo-vehiculo-exterior"
    e["objetos"] = [dict(expediente.OBJETO, tipo="pieza", categoria="retrovisor", marca="SEAT", ubicacion="lado izquierdo",
                         valor_eur=80),
                    dict(expediente.OBJETO, tipo="pieza", categoria="catalizador")]
    assert not any(x["campo"].startswith("objetos") for x in expediente.validate(e)["errores"])
    d = diligencia.build(e, lookup)
    assert d["tipoDiligencia"] == "V2" and d["asunto"] == "Hurto en exterior de vehículo"
    esp = d["comparecenciaEspecificaVehiculo"]
    assert set(esp["vehiculo"]) == {"color", "combustible", "combustibleDetalle", "marca", "matricula", "modelo",
                                    "numBastidor", "pais", "tipo"}
    modales = diligencia.objetos_modales(d)
    r1, c1 = esp["objetos"]["otros"]
    assert {k: r1[k] for k in ("codigoObjeto", "descripcion", "cantidad", "valoracion", "ubicacion", "aportaValoracion",
                               "marca")} == {
        "codigoObjeto": "1999", "cantidad": "1", "valoracion": 80, "ubicacion": "lado izquierdo", "aportaValoracion": "SI",
        "marca": "Seat",
        "descripcion": 'RETROVISOR, de la marca Seat, con un valor económico estimado de 80 euros y que se encontraba en el '
                       'siguiente lugar: "lado izquierdo"'}
    assert c1["descripcion"] == "CATALIZADOR, cuyo valor económico no puede determinar en este momento"
    assert c1["aportaValoracion"] == "NO" and "valoracion" not in c1
    tpl = {"es": {"header": {}, "questionsTemplate": [{"id": "s", "id_logico": "datos-hecho-robo-exterior-vehiculo",
        "requirementsToBeShown": [], "questions": [{"id": "c", "questions": "Elementos", "answers": [
            {"id": "c0", "objectSidenpol": {"type": "ovdExteriorVehiculoTable"}, "radio": False, "questions": []}]}]}]}}
    r = relato.resolve(tpl, [{"seccion": "datos-hecho-robo-exterior-vehiculo", "pregunta": "c", "respuesta": "c0"}],
                       modales=modales)
    assert r["errores"] == [] and r["secciones"][0]["answers"][0]["text"] == (
        '<ul><li>RETROVISOR, de la marca Seat, con un valor económico estimado de 80 euros y que se encontraba en el '
        'siguiente lugar: "lado izquierdo"</li><li>CATALIZADOR, cuyo valor económico no puede determinar en este '
        'momento</li></ul>')
    e["objetos"] = [dict(expediente.OBJETO, tipo="pieza", categoria="volante")]
    with pytest.raises(ValidationFailed):
        diligencia.build(e, lookup)


LISTAS[("marcas-vehiculo", None)].append({"clave": "00007A", "valor": "XIAOMI"})


def test_vmp_patinete_como_la_web():
    e = exp_listo()
    e["tipo"] = "vehiculo-robo-movilidad-personal"
    e["objetos"] = [dict(expediente.OBJETO)]
    e["vehiculo"] = dict(expediente.VEHICULO, tipo="Patinete eléctrico", marca="xiaomi", modelo="Mi Scooter Pro 2",
                         color="negro", num_bastidor="test0000", potencia_w=250)
    assert not any(x["campo"].startswith(("objetos", "vehiculo")) for x in expediente.validate(e)["errores"])
    d = diligencia.build(e, lookup)
    assert d["tipoDiligencia"] == "V0" and d["asunto"] == "Robo/Hurto de uso de vehículo"
    esp = d["comparecenciaEspecificaVehiculo"]
    assert list(esp) == ["denunciante", "hecho", "vehiculo", "objetos", "autores"]
    assert esp["vehiculo"] == {
        "color": "NE", "combustible": "2", "tipoVmpDetalle": "patinete", "marca": "00007A",
        "modelo": "XIAOMI Mi Scooter Pro 2", "numBastidor": "TEST0000", "pais": "109", "tipo": "09V110",
        "numSerieBateria": "", "tipoBicicleta": "", "modalidadBicicleta": "", "esElectrico": "", "tallaCuadro": "",
        "tamanoNeumatico": "", "transmision": "", "tipoFrenos": "", "tipoManillar": "", "tipoPedales": "",
        "tipoSillin": "", "sistemaElectrico": "", "ubicacionMotor": "", "potenciaMotor": "250",
        "capacidadBateria": "", "capacidadBateriaUnidad": ""}
    assert "hasKnownAuthor" not in d and d["hasSurveillanceCameras"] is False and d["hasWitnessData"] is False
    e["vehiculo"]["num_bastidor"] = ""
    assert any(x["campo"] == "vehiculo.num_bastidor" for x in expediente.validate(e)["errores"])
    e["vehiculo"].update(num_bastidor="X1", tipo="bicicleta")
    from denuncias.errors import NotCalibrated
    with pytest.raises(NotCalibrated):
        diligencia.build(e, lookup)


LISTAS[("otros-objetos", None)].append({"clave": "1509", "valor": "HERRAMIENTAS"})


def test_recuperacion_vehiculo_como_la_web():
    e = exp_vehiculo()
    e["tipo"] = "recuperacion-vehiculo"
    e["objetos"] = [dict(expediente.OBJETO)]
    assert any(x["campo"] == "objetos" for x in expediente.validate(e)["errores"])
    e["objetos"] = [dict(expediente.OBJETO, categoria="herramientas", marca="Bosch")]
    assert not any(x["campo"].startswith("objetos") for x in expediente.validate(e)["errores"])
    d = diligencia.build(e, lookup)
    assert d["tipoDiligencia"] == "V1" and d["asunto"] == "Recuperación de vehículo"
    assert set(d) == {"asunto", "asuntoSecondaryLang", "tipoDiligencia", "idLogic", "comparecenciaEspecificaVehiculo",
                      "hasSurveillanceCameras"}
    esp = d["comparecenciaEspecificaVehiculo"]
    assert esp["vehiculo"]["placas"] == "0" and esp["vehiculo"]["documentos"] == "0"
    assert esp["hecho"]["fechaHoraFin"] == esp["hecho"]["fechaHoraInicio"]
    modales = diligencia.objetos_modales(d)
    (r,) = esp["objetos"]["otros"]
    assert {k: v for k, v in r.items() if k != "idTempData"} == {
        "cantidad": "1", "codigoObjeto": "1509", "color": "", "descripcion": "HERRAMIENTAS de la marca Bosch",
        "marca": "Bosch", "modelo": "", "tipoDanno": "", "ubicacion": "", "valoracion": ""}
    diligencia.aplicar(d, [{"formulario": "vehiculo", "campo": "aseguradora", "valor": ""},
                           {"formulario": "vehiculo", "campo": "placas", "valor": "2"}])
    assert "aseguradora" not in esp["vehiculo"] and esp["vehiculo"]["placas"] == "2"
    tpl = {"es": {"header": {}, "questionsTemplate": [{"id": "s", "id_logico": "efectos-recuperados-vehiculo",
        "requirementsToBeShown": [], "questions": [
            {"id": "a", "questions": "¿Ha recuperado algo más?", "answers": [
                {"id": "a2", "text": "sí", "radio": True, "questions": [
                    {"id": "a2a", "questions": "Describa", "answers": [
                        {"id": "a2a0", "objectSidenpol": {"type": "ovdTableRecovered"}, "radio": False,
                         "questions": []}]}]}]},
            {"id": "f", "questions": "¿Cuándo?", "answers": [
                {"id": "f0", "type": "date-time-start-end-complaint", "radio": False, "questions": []}]}]}]}}
    r = relato.resolve(tpl, [{"seccion": "efectos-recuperados-vehiculo", "pregunta": "a", "respuesta": "a2"},
                             {"seccion": "efectos-recuperados-vehiculo", "pregunta": "a2a", "respuesta": "a2a0"},
                             {"seccion": "efectos-recuperados-vehiculo", "pregunta": "f", "respuesta": "f0",
                              "texto": "2026-12-08 10:00"}], modales=modales)
    assert r["errores"] == []
    ans = r["secciones"][0]["answers"]
    assert ans[1]["text"] == "HERRAMIENTAS de la marca Bosch"
    ex = ans[1]["exchangeData"]
    assert ex["provider"] == "herramientasWithoutNumerationRecovered" and ex["idTempData"] == r_id(d, modales)
    assert ans[2]["text"] == "el día 08/12/2026 a las 10:00 horas"
    e["objetos"][0]["valor_eur"] = 50
    with pytest.raises(ValidationFailed):
        diligencia.build(e, lookup)


def r_id(d, modales):
    return modales[0]["idTempData"]
