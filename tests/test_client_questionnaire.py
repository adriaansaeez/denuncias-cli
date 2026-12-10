import httpx
import pytest

from denuncias import catalog, questionnaire, session as sess
from denuncias.client import Client
from denuncias.errors import AuthRequired, Blocked, Unavailable
from denuncias.public import html_to_lines


def client(handler, with_session=True):
    s = sess.Session("tok", None, 9e12, "u", "s") if with_session else None
    return Client(s, transport=httpx.MockTransport(handler))


def test_error_mapping():
    with pytest.raises(AuthRequired):
        client(lambda r: httpx.Response(401, json={"error": True})).get("/x", auth=True)
    with pytest.raises(Blocked):
        client(lambda r: httpx.Response(429, json={})).get("/x")
    with pytest.raises(AuthRequired):
        client(lambda r: httpx.Response(403, json={"code": "CLAVE_REQUIRED"})).get("/x")


def test_auth_header_sent():
    seen = {}

    def h(r):
        seen["auth"] = r.headers.get("authorization")
        return httpx.Response(200, json={"allTitles": [{"id": "abc", "id_logic": "hurto", "available": True}]})

    assert questionnaire.templates(client(h)) [0]["id"] == "abc"
    assert seen["auth"] == "Bearer tok"


def test_no_session_requires_login():
    with pytest.raises(AuthRequired):
        client(lambda r: httpx.Response(200, json={}), with_session=False).get("/x", auth=True)


def test_unavailable_template():
    c = client(lambda r: httpx.Response(200, json={"allTitles": [
        {"id": "x", "id_logic": "permiso-menores", "available": False}]}))
    with pytest.raises(Unavailable):
        questionnaire.template_id_for(c, catalog.get("permiso-menores"))


def test_extract_questions():
    tpl = {"sections": [{"title": "Sección", "questions": [
        {"id": "q1", "question": "¿Dónde lo perdió?", "type": "radio",
         "answers": [{"id": "a1", "text": "En la calle"}, {"id": "a2", "text": "En un transporte"}]},
        {"id": "q2", "label": "Describa", "type": "textarea", "required": True},
    ]}]}
    qs = questionnaire.extract_questions(tpl)
    assert [q["id"] for q in qs] == ["q1", "q2"]
    assert qs[0]["opciones"][1]["texto"] == "En un transporte"
    assert qs[1]["obligatoria"] is True


def test_html_to_lines():
    lines = html_to_lines("<p>Debe aportar:</p><ul><li><b>FECHA</b> y lugar</li><li>Objetos<ul><li>Marca</li></ul></li></ul>")
    assert lines[0] == "Debe aportar:"
    assert "- FECHA y lugar" in lines
    assert any(l.strip() == "- Marca" and l.startswith("  ") for l in lines)


def test_auth_importar(tmp_path, monkeypatch):
    from denuncias import auth
    from denuncias.errors import UsageError
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    r = auth.importar('{"error": false, "data": {"access": "a", "refresh": "r", "sessionExpiresIn": 7200}}')
    assert r["autenticado"] is True
    with pytest.raises(UsageError):
        auth.importar("hola")
    with pytest.raises(UsageError):
        auth.importar('{"data": {}}')


def test_auth_importar_cabeceras(tmp_path, monkeypatch):
    import base64, json, time
    from denuncias import auth, session as sess
    monkeypatch.setenv("DENUNCIAS_CONFIG_DIR", str(tmp_path))
    pl = base64.urlsafe_b64encode(json.dumps({"exp": int(time.time()) + 3600}).encode()).decode().rstrip("=")
    jwt = f"h.{pl}.s"
    txt = (f"Resumen\nsession-data: {{\"user\":\"u-1\",\"email\":\"x@example.com\"}}\n"
           f"Respuesta\nAuthorization: Bearer {jwt}\nSet-Cookie: auth=rrr; Max-Age=5400; Path=/\n")
    r = auth.importar(txt)
    assert r["autenticado"] and 3500 < r["expira_en_segundos"] <= 3600
    s = sess.load()
    assert s.access == jwt and s.refresh == "rrr" and s.user_id == "u-1"


def test_secciones_a7t():
    from denuncias import questionnaire
    tpl = {"es": {"questionsTemplate": [{"id_logico": "datos-hecho", "requirementsToBeShown": [], "questions": [
        {"id": "a", "questions": "<b>¿Dónde?</b>", "answers": [
            {"id": "a0", "text": "en la calle", "radio": True, "questions": [
                {"id": "a0a", "questions": "Cuente", "answers": [{"id": "a0a0", "redaction": {}}]}]},
            {"id": "a1", "type": "date-time-start-complaint"},
            {"id": "a2", "objectSidenpol": {"type": "ovdTable"}}]}]},
        {"id_logico": "hide-last-section-default", "questions": []}]}}
    s = questionnaire.secciones(tpl)
    assert s[0]["preguntas"][0]["pregunta"] == "¿Dónde?"
    r = s[0]["preguntas"][0]["respuestas"]
    assert [x["como"] for x in r] == ["opcion", "fecha_hora", "formulario:ovdTable"]
    assert r[0]["siguientes"][0]["respuestas"][0]["como"] == "texto_libre"
    assert s[1]["oculta"] is True
    assert "condicional" not in s[0]["preguntas"][0]


def test_opciones_cod_val(monkeypatch):
    from denuncias import questionnaire
    class C:
        def get(self, *a, **k):
            return {"data": [{"id": 9, "cod": "391", "val": "MADRID"}, {"key": "m", "value": "Hombre"}]}
    o = questionnaire.options(C(), "municipios-por-provincia", "28")["opciones"]
    assert o == [{"clave": "391", "valor": "MADRID"}, {"clave": "m", "valor": "Hombre"}]
