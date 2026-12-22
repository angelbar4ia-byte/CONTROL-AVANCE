"""El Artefacto por HTTP contra Postgres real (migración 0133): plantillas de muro, validación contra la matriz, versiones (Q9),
ubicación por cara, el castillo que depende de la plantilla y la migración de los tipos viejos de muro."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, autorizar_artefacto

ELEMENTOS = "/api/v1/elementos-parametricos"
PLANTILLAS = "/api/v1/muro-plantillas"
CASTILLO = {"clave": "K-01", "tipo": "castillo", "ancho_m": "0.15", "alto_m": "1", "posicion_m": "3"}
PARTES = [
    {"nombre": "Media altura", "desde_m": "0", "hasta_m": "1.2", "rol": "cuerpo"},
    {"nombre": "Enrase", "desde_m": "1.2", "hasta_m": "2.6", "rol": "enrase"},
]


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def _usuario(escenario: Escenario, rol: str) -> uuid.UUID:
    usuario = uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    async with motor.begin() as c:
        await c.execute(
            text("insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, :n, :e, :r)"),
            {"i": str(usuario), "o": str(escenario.org_id), "n": rol, "e": f"{rol}-{usuario.hex[:8]}@t.mx", "r": rol},
        )
    await motor.dispose()
    return usuario


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    usuario = await _usuario(escenario, "costos")
    async with _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol="costos")) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture(autouse=True)
async def _actividad_con_concepto(escenario: Escenario) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    concepto = uuid.uuid4()
    try:
        async with motor.begin() as conn:
            await conn.execute(
                text("insert into concepto (id, org_id, clave, descripcion) values (:id, :org, 'VAN-1', 'Aplanado')"),
                {"id": str(concepto), "org": str(escenario.org_id)},
            )
            await conn.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": str(concepto), "id": str(escenario.actividad_id)},
            )
    finally:
        await motor.dispose()


@pytest.fixture
async def elementos(control: httpx.AsyncClient) -> None:
    """Un castillo, una cadena de cerramiento y una de desplante del catálogo (los crea Control de obra: ya autorizados)."""
    for clave, tipo, parametros, sub in (
        ("K-1", "castillo", None, None),
        ("CE-1", "lineal", {"ancho": 0.15, "alto": 0.2}, "cerramiento"),
        ("CD-1", "lineal", {"ancho": 0.15, "alto": 0.2, "lados": 2}, "desplante"),
        ("T-1", "lineal", {"ancho": 0.15, "alto": 0.3}, "losa"),
    ):
        cuerpo: dict = {"clave": clave, "nombre": f"Elemento {clave}", "tipo": tipo}
        if parametros:
            cuerpo["parametros"] = parametros
        if sub == "losa":
            cuerpo.update(categoria="trabes", subcategoria="losa")
        elif sub:
            cuerpo.update(categoria="cadenas", subcategoria=sub)
        r = await control.post(ELEMENTOS, json=cuerpo)
        assert r.status_code == 201, r.text


def _plantilla(**cambios: object) -> dict:
    base = {
        "nombre": "Muro de fachada", "tipo": "con_cadena", "material": "tabique_rojo", "ubicacion": "fachada_a",
        "partes": PARTES, "elementos": [{"ref": "K-1"}, {"ref": "CE-1"}],
    }
    return {**base, **cambios}


async def _muro(cliente: httpx.AsyncClient, escenario: Escenario) -> tuple[str, str]:
    plano = (await cliente.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    r = await cliente.post(
        f"/api/v1/planos/{plano}/trazos",
        json={
            "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 10 0)",
            "enlaces": [{"medida": "longitud", "factor": "5.2", "actividad_id": str(escenario.actividad_id)}],
        },
    )
    assert r.status_code == 201, r.text
    return plano, r.json()["trazo_id"]


async def test_el_catalogo_del_artefacto_trae_tres_tipos_materiales_y_ubicaciones(control: httpx.AsyncClient) -> None:
    c = (await control.get("/api/v1/muro-artefacto/catalogo")).json()
    assert [t["clave"] for t in c["tipos"]] == ["confinado", "con_cadena", "tabique"]
    assert [t["castillo_modo"] for t in c["tipos"]] == ["estimado", "ubicado", None]
    assert {m["clave"]: m["elemento"] for m in c["materiales"]}["tabique_rojo"] == "EST-02010"
    u = {x["clave"]: x for x in c["ubicaciones"]}
    assert (u["fachada_a"]["cara_a"], u["fachada_a"]["cara_b"]) == ("exterior", "interior")
    assert u["interior"]["enrase_exterior"] is True and u["personalizada"]["cara_a"] is None
    assert set(u) == {"interior", "fachada_a", "fachada_b", "pretil", "barda", "personalizada"}


async def test_la_ubicacion_por_cara_se_calcula_sin_guardar(control: httpx.AsyncClient) -> None:
    r = await control.post("/api/v1/muro-artefacto/ubicacion", json={"ubicacion": "interior", "partes": PARTES, "altura_de_losa_m": "1.2"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ubicacion"] == "interior"
    assert [(p["cara_a"], p["cara_b"]) for p in d["partes"]] == [("interior", "interior"), ("exterior", "exterior")]
    assert d["sugerencias"] == [{"indice": 1, "nombre": "Enrase", "cara_a": "exterior", "cara_b": "exterior"}]
    mala = await control.post("/api/v1/muro-artefacto/ubicacion", json={"ubicacion": "interior", "partes": [{"desde_m": "2", "hasta_m": "1"}]})
    assert mala.status_code == 422


async def test_una_plantilla_nace_por_validar_y_costos_edita_pero_no_valida(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, elementos: None
) -> None:
    r = await costos.post(PLANTILLAS, json=_plantilla())
    assert r.status_code == 201, r.text
    p = r.json()
    assert (p["validacion"], p["version"], p["vigente"], p["ubicacion"]) == ("por_validar", 1, True, "fachada_a")
    assert [(e["ref"], e["clase"], e["modo"]) for e in p["elementos"]] == [("K-1", "castillo", "ubicado"), ("CE-1", "cadena", None)]
    assert p["elementos"][1]["posicion"] == "cerramiento"
    assert [(x["cara_a"], x["cara_b"]) for x in p["partes"]] == [("exterior", "interior")] * 2
    # El mismo nombre no se repite; lo que no vale se rechaza.
    assert (await costos.post(PLANTILLAS, json=_plantilla())).status_code == 422
    assert (await costos.post(PLANTILLAS, json=_plantilla(nombre="x", elementos=[{"ref": "T-1"}]))).status_code == 422  # una trabe no va en un muro
    assert (await costos.post(PLANTILLAS, json=_plantilla(nombre="y", tipo="tabique"))).status_code == 422  # sin castillos ni cadenas
    assert (await costos.post(PLANTILLAS, json=_plantilla(nombre="z", tipo="pretil"))).status_code == 422
    assert (await costos.post(PLANTILLAS, json=_plantilla(nombre="w", elementos=[{"ref": "CD-1", "posicion": "remate"}]))).status_code == 422
    # Residente ve, pero no escribe ni valida; Costos no valida.
    assert [x["nombre"] for x in (await residente.get(PLANTILLAS)).json()] == ["Muro de fachada"]
    assert (await residente.post(PLANTILLAS, json=_plantilla(nombre="r"))).status_code == 403
    assert (await costos.post(f"{PLANTILLAS}/{p['id']}/validar", json={"aceptar_alertas": True})).status_code == 403
    assert (await control.get(f"{PLANTILLAS}/{p['id']}")).json()["validacion"] == "por_validar"


async def test_control_de_obra_valida_contra_la_matriz_y_acepta_las_alertas(control: httpx.AsyncClient, elementos: None) -> None:
    p = (await control.post(PLANTILLAS, json=_plantilla())).json()
    rev = (await control.get(f"{PLANTILLAS}/{p['id']}/revision")).json()
    # Los elementos de ejemplo no tienen conceptos: «sin concepto» por cada parte (C3: BLOQUEA) y la mampostería implícita (tabique rojo → EST-02010).
    codigos = {(a["ref"], a["codigo"]) for a in rev["alertas"]}
    assert ("K-1", "sin_concepto") in codigos and ("CE-1", "sin_concepto") in codigos
    assert any(a["ref"] == "EST-02010" for a in rev["alertas"])
    assert all(a["nivel"] == "bloquea" for a in rev["alertas"] if a["codigo"] == "sin_concepto")
    assert rev["bloquea"] is True and rev["validable"] is False
    # Aceptar las alertas no desbloquea una parte sin concepto del catálogo.
    r = await control.post(f"{PLANTILLAS}/{p['id']}/validar", json={"aceptar_alertas": True})
    assert r.status_code == 422 and "No se puede validar" in r.text and "ningún concepto" in r.text
    assert (await control.get(f"{PLANTILLAS}/{p['id']}")).json()["validacion"] == "por_validar"

    # Un muro de tabique sin elementos propios solo trae avisos (la mampostería EST-02010 sin matriz en la base): se aceptan con casilla.
    t = (await control.post(PLANTILLAS, json=_plantilla(nombre="Tabique", tipo="tabique", elementos=[]))).json()
    rev = (await control.get(f"{PLANTILLAS}/{t['id']}/revision")).json()
    assert rev["alertas"] and rev["bloquea"] is False and rev["validable"] is True
    r = await control.post(f"{PLANTILLAS}/{t['id']}/validar", json={})
    assert r.status_code == 422 and "alertas" in r.text
    r = await control.post(f"{PLANTILLAS}/{t['id']}/validar", json={"aceptar_alertas": True})
    assert r.status_code == 200, r.text
    v = r.json()["plantilla"]
    assert v["validacion"] == "validada" and v["validada_por_nombre"] is not None and v["validada_en"] is not None


@pytest.mark.parametrize(
    ("material", "codigo", "nivel"),
    [("block_hueco", "material_sin_concepto", "bloquea")],
)
async def test_un_material_sin_concepto_en_el_catalogo_bloquea(
    control: httpx.AsyncClient, material: str, codigo: str, nivel: str
) -> None:
    """C2/C3/F2: el material es un parámetro de la plantilla (independiente de la ubicación). El block hueco no tiene concepto
    en el catálogo (por capturar): bloquea; no se inventa un concepto ni un elemento para él. La cantera rosa ya tiene elemento y concepto propuesto (EJ-840)."""
    p = await control.post(PLANTILLAS, json=_plantilla(nombre=f"Barda {material}", tipo="tabique", material=material, ubicacion="barda", elementos=[]))
    assert p.status_code == 201, p.text
    assert (p.json()["material"], p.json()["ubicacion"]) == (material, "barda")
    rev = (await control.get(f"{PLANTILLAS}/{p.json()['id']}/revision")).json()
    mat = [a for a in rev["alertas"] if a["codigo"] == codigo]
    assert [a["nivel"] for a in mat] == [nivel]
    assert rev["bloquea"] is (nivel == "bloquea")
    r = await control.post(f"{PLANTILLAS}/{p.json()['id']}/validar", json={"aceptar_alertas": True})
    assert (r.status_code == 422) is (nivel == "bloquea")


async def test_el_sillar_amarillo_ya_es_un_elemento_y_la_plantilla_lo_toma_como_muro_implicito(control: httpx.AsyncClient) -> None:
    """El elemento BAP-01010 existe en la biblioteca: el aviso `material_sin_elemento` desaparece y la plantilla revisa el muro del sillar contra
    su concepto del catálogo igual que el tabique rojo revisa EST-02010 (aquí la base de pruebas no trae la matriz: solo avisa, no bloquea)."""
    p = await control.post(PLANTILLAS, json=_plantilla(nombre="Barda de sillar", tipo="tabique", material="sillar_amarillo", ubicacion="barda", elementos=[]))
    assert p.status_code == 201, p.text
    rev = (await control.get(f"{PLANTILLAS}/{p.json()['id']}/revision")).json()
    assert not [a for a in rev["alertas"] if a["codigo"] == "material_sin_elemento"]
    assert not [a for a in rev["alertas"] if a["codigo"] in ("material_sin_concepto", "elemento_inexistente")]
    muro = [a for a in rev["alertas"] if a["ref"] == "BAP-01010"]
    assert muro and all(a["nivel"] == "alerta" for a in muro)
    assert rev["bloquea"] is False and rev["validable"] is True
    r = await control.post(f"{PLANTILLAS}/{p.json()['id']}/validar", json={"aceptar_alertas": True})
    assert r.status_code == 200, r.text
    # También se puede colocar a mano como elemento de muro de la plantilla.
    a_mano = await control.post(
        PLANTILLAS, json=_plantilla(nombre="Sillar a mano", tipo="tabique", material="sillar_amarillo", elementos=[{"ref": "bap-01010"}])
    )
    assert a_mano.status_code == 201, a_mano.text
    assert [(e["ref"], e["clase"]) for e in a_mano.json()["elementos"]] == [("BAP-01010", "muro")]


async def test_la_cantera_rosa_es_un_elemento_con_concepto_propuesto_y_la_plantilla_lo_toma_como_muro_implicito(control: httpx.AsyncClient) -> None:
    """EJ-840 (concepto nuevo propuesto, sin precio): ya no bloquea como material sin concepto; el muro implícito avisa (propuesto) y se valida con la casilla."""
    p = await control.post(PLANTILLAS, json=_plantilla(nombre="Barda de cantera", tipo="tabique", material="cantera_rosa", ubicacion="barda", elementos=[]))
    assert p.status_code == 201, p.text
    rev = (await control.get(f"{PLANTILLAS}/{p.json()['id']}/revision")).json()
    assert not [a for a in rev["alertas"] if a["codigo"] in ("material_sin_concepto", "material_sin_elemento", "elemento_inexistente")]
    muro = [a for a in rev["alertas"] if a["ref"] == "EJ-840"]
    assert muro and all(a["nivel"] == "alerta" for a in muro) and rev["bloquea"] is False
    assert (await control.post(f"{PLANTILLAS}/{p.json()['id']}/validar", json={"aceptar_alertas": True})).status_code == 200
    a_mano = await control.post(PLANTILLAS, json=_plantilla(nombre="Cantera a mano", tipo="tabique", material="cantera_rosa", elementos=[{"ref": "ej-840"}]))
    assert a_mano.status_code == 201, a_mano.text
    assert [(e["ref"], e["clase"]) for e in a_mano.json()["elementos"]] == [("EJ-840", "muro")]


async def test_el_artefacto_guarda_la_junta_del_muro_de_sillar_y_cambiarla_crea_version_si_estaba_validada(control: httpx.AsyncClient) -> None:
    """La junta propia vive en el muro de la plantilla (sin migración): se guarda, se calcula con ella y, validada, cambiarla da versión nueva."""
    p = await control.post(
        PLANTILLAS,
        json=_plantilla(nombre="Barda con junta", tipo="tabique", material="cantera_rosa", elementos=[{"ref": "ej-840", "junta_cm": "1.5"}]),
    )
    assert p.status_code == 201, p.text
    assert [(e["ref"], e["junta_cm"]) for e in p.json()["elementos"]] == [("EJ-840", "1.5")]
    # Una plantilla sin junta propia no gana la clave (lo ya guardado se lee igual).
    sin = await control.post(PLANTILLAS, json=_plantilla(nombre="Barda sin junta", tipo="tabique", material="cantera_rosa", elementos=[{"ref": "ej-840"}]))
    assert sin.json()["elementos"][0]["junta_cm"] is None
    # La junta fuera de rango y en un muro que no es de sillar no se acepta.
    assert (await control.post(PLANTILLAS, json=_plantilla(nombre="x", tipo="tabique", material="cantera_rosa", elementos=[{"ref": "EJ-840", "junta_cm": "11"}]))).status_code == 422
    # Validada, cambiar la junta crea la versión siguiente.
    pid = p.json()["id"]
    assert (await control.post(f"{PLANTILLAS}/{pid}/validar", json={"aceptar_alertas": True})).status_code == 200
    cuerpo = _plantilla(nombre="Barda con junta", tipo="tabique", material="cantera_rosa", elementos=[{"ref": "EJ-840", "junta_cm": "1"}])
    r = await control.put(f"{PLANTILLAS}/{pid}", json=cuerpo)
    assert r.status_code == 200, r.text
    assert r.json()["version_nueva"] is True and r.json()["elementos"][0]["junta_cm"] == "1"
    # El cálculo del artefacto usa esa junta y el driver del desperdicio.
    c = (await control.post("/api/v1/muro-artefacto/mamposteria/calcular", json={"material": "cantera_rosa", "junta_cm": 1})).json()
    assert c["artefacto"]["junta_fuente"] == "artefacto" and c["drivers_usados"][0]["clave"] == "desperdicio_mamposteria"


async def test_el_material_de_la_barda_es_independiente_de_la_ubicacion_y_del_tipo(control: httpx.AsyncClient) -> None:
    """F2: pretil, barda e interior se combinan con cualquier material y cualquier tipo de muro; el catálogo del artefacto lo dice."""
    cat = (await control.get("/api/v1/muro-artefacto/catalogo")).json()
    materiales = {m["clave"]: m for m in cat["materiales"]}
    assert set(materiales) == {"tabique_rojo", "block_hueco", "sillar_amarillo", "cantera_rosa"}
    assert (materiales["sillar_amarillo"]["espesor_cm"], materiales["sillar_amarillo"]["concepto"]) == (19, "BAP-01010")
    assert materiales["sillar_amarillo"]["elemento"] == "BAP-01010" and materiales["tabique_rojo"]["elemento"] == "EST-02010"
    assert (materiales["block_hueco"]["espesor_cm"], materiales["block_hueco"]["concepto"]) == (None, None)  # por capturar: no se inventa
    assert (materiales["cantera_rosa"]["elemento"], materiales["cantera_rosa"]["concepto"], materiales["cantera_rosa"]["espesor_cm"]) == ("EJ-840", "EJ-840", 20)
    for i, (material, ubicacion, tipo) in enumerate(
        (m, u, t) for m in materiales for u in ("pretil", "barda", "interior") for t in ("tabique", "confinado")
    ):
        r = await control.post(PLANTILLAS, json=_plantilla(nombre=f"c{i}", tipo=tipo, material=material, ubicacion=ubicacion, elementos=[]))
        assert r.status_code == 201, r.text
        assert (r.json()["material"], r.json()["ubicacion"], r.json()["tipo"]) == (material, ubicacion, tipo)
    assert (await control.post(PLANTILLAS, json=_plantilla(nombre="x", material="adobe", elementos=[]))).status_code == 422


async def test_cambiar_una_plantilla_validada_crea_version_y_los_trazos_medidos_conservan_la_anterior(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario, elementos: None
) -> None:
    """Q9: versión nueva al cambiar una validada; el trazo ya medido sigue apuntando a la versión que eligió."""
    base = {"tipo": "tabique", "elementos": []}  # sin partes sin concepto: una plantilla con elementos sin concepto no se valida (C3)
    v1 = (await control.post(PLANTILLAS, json=_plantilla(**base))).json()
    # Mientras está por validar se edita en el lugar: sigue siendo la versión 1.
    r = await control.put(f"{PLANTILLAS}/{v1['id']}", json=_plantilla(altura_m="2.8", **base))
    assert r.status_code == 200 and r.json()["version_nueva"] is False and r.json()["id"] == v1["id"]
    assert (await control.post(f"{PLANTILLAS}/{v1['id']}/validar", json={"aceptar_alertas": True})).status_code == 200

    # Validada pero sin clave definitiva todavía no se traza (D-661): Control de obra la valida y le pone clave.
    _, muro = await _muro(control, escenario)
    sin_clave = await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": v1["id"]})
    assert sin_clave.status_code == 422 and "Falta que Control de obra le ponga clave" in sin_clave.text, sin_clave.text
    assert (await control.put(f"{PLANTILLAS}/{v1['id']}", json=_plantilla(altura_m="2.8", clave="MUR-V1", **base))).status_code == 200
    elegido = await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": v1["id"]})
    assert elegido.status_code == 200, elegido.text
    assert elegido.json()["plantilla_id"] == v1["id"] and elegido.json()["tipo"] == "tabique"
    assert (elegido.json()["material"], elegido.json()["ubicacion"]) == ("tabique_rojo", "fachada_a")

    # Un cambio sin diferencias no crea nada; uno real crea la versión 2 por validar y deja la 1 para los trazos medidos.
    igual = (await costos.put(f"{PLANTILLAS}/{v1['id']}", json=_plantilla(altura_m="2.8", **base))).json()
    assert igual["version_nueva"] is False and igual["version"] == 1
    r = await costos.put(f"{PLANTILLAS}/{v1['id']}", json=_plantilla(altura_m="3", **base))
    assert r.status_code == 200, r.text
    v2 = r.json()
    assert v2["version_nueva"] is True and v2["version"] == 2 and v2["validacion"] == "por_validar" and v2["raiz_id"] == v1["raiz_id"]
    assert [x["version"] for x in (await control.get(PLANTILLAS)).json()] == [2]  # solo la vigente
    versiones = (await control.get(f"{PLANTILLAS}/{v2['id']}/versiones")).json()
    assert [(x["version"], x["vigente"], x["validacion"], x["trazos"]) for x in versiones] == [(2, True, "por_validar", 0), (1, False, "validada", 1)]
    assert (await control.get(f"/api/v1/trazos/{muro}/muro/clasificacion")).json()["plantilla_id"] == v1["id"]
    # La versión anterior ya no se edita, y una plantilla con trazos no se borra.
    assert (await control.put(f"{PLANTILLAS}/{v1['id']}", json=_plantilla(**base))).status_code == 422
    assert (await control.delete(f"{PLANTILLAS}/{v2['id']}")).status_code == 409
    # D-661: mientras la v2 está en revisión se sigue trazando con la v1 (la última autorizada); la ficha lo dice y no hay a qué actualizar.
    assert versiones[0]["autorizacion"]["en_revision"] is True and versiones[0]["autorizacion"]["se_traza_con_id"] == v1["id"]
    assert versiones[0]["autorizacion"]["aviso"] == "Se traza con la v1; la v2 está en revisión."
    en_revision = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/vigente")).json()
    assert en_revision["hay_version_nueva"] is False and en_revision["vigente"]["id"] == v1["id"]
    sin_autorizar = await control.post(f"/api/v1/trazos/{muro}/muro/plantilla/cambio", json={"plantilla_id": v2["id"]})
    assert sin_autorizar.status_code == 422 and "está en revisión" in sin_autorizar.text and "Falta que Control de obra lo valide" in sin_autorizar.text, sin_autorizar.text
    # Control de obra la valida (la clave se hereda): ahora sí hay versión nueva y el muro conserva la suya hasta que se actualice.
    assert (await control.post(f"{PLANTILLAS}/{v2['id']}/validar", json={"aceptar_alertas": True})).status_code == 200
    # C4: el trazo medido ve que su plantilla tiene una versión más nueva; se ofrece actualizarla (con aviso de qué cambia) o eliminar el trazo.
    vigente = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/vigente")).json()
    assert vigente["hay_version_nueva"] is True
    assert (vigente["actual"]["id"], vigente["actual"]["version"]) == (v1["id"], 1)
    assert (vigente["vigente"]["id"], vigente["vigente"]["version"]) == (v2["id"], 2)
    previo = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/cambio", params={"hacia": vigente["vigente"]["id"]})).json()
    assert previo["de"]["version"] == 1 and previo["hacia"]["version"] == 2 and "conserva" in previo
    actualizado = await control.post(f"/api/v1/trazos/{muro}/muro/plantilla/cambio", json={"plantilla_id": vigente["vigente"]["id"]})
    assert actualizado.status_code == 200, actualizado.text
    despues = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/vigente")).json()
    assert despues["hay_version_nueva"] is False and despues["actual"]["id"] == v2["id"]
    # Un muro sin plantilla no tiene versión que actualizar.
    assert (await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": None})).json()["plantilla_id"] is None
    sin = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/vigente")).json()
    assert (sin["actual"], sin["vigente"], sin["hay_version_nueva"]) == (None, None, False)
    assert (await control.get(f"/api/v1/trazos/{uuid.uuid4()}/muro/plantilla/vigente")).status_code == 404
    # La v1 ya no se traza: la última autorizada es la 2.
    vieja = await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": v1["id"]})
    assert vieja.status_code == 422 and "usa la v2" in vieja.text, vieja.text
    # Escoger de nuevo la 2.
    assert (await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": v2["id"]})).json()["plantilla_id"] == v2["id"]
    # La otra salida de esa ventana: eliminar el trazo (la API de siempre).
    assert (await control.delete(f"/api/v1/trazos/{muro}")).status_code in (200, 204)
    assert (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/vigente")).status_code == 404


async def test_el_castillo_depende_de_la_plantilla_y_no_del_tipo_con_cadena(
    control: httpx.AsyncClient, escenario: Escenario, elementos: None
) -> None:
    _, muro = await _muro(control, escenario)
    # Sin plantilla se conserva la regla de siempre: solo en un muro «con cadena».
    assert (await control.post(f"/api/v1/trazos/{muro}/vanos", json=CASTILLO)).status_code == 422
    # Una plantilla confinada estima los castillos: no se colocan en el plano.
    confinada = (await control.post(PLANTILLAS, json=_plantilla(nombre="Confinada", tipo="confinado"))).json()
    assert confinada["elementos"][0]["modo"] == "estimado"
    await autorizar_artefacto(confinada["id"])
    await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": confinada["id"]})
    r = await control.post(f"/api/v1/trazos/{muro}/vanos", json=CASTILLO)
    assert r.status_code == 422 and "Confinada" in r.text
    # Una con cadena SIN castillo tampoco; con castillo, sí.
    sin_k = (await control.post(PLANTILLAS, json=_plantilla(nombre="Sin castillo", elementos=[{"ref": "CE-1"}]))).json()
    await autorizar_artefacto(sin_k["id"])
    await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": sin_k["id"]})
    assert (await control.post(f"/api/v1/trazos/{muro}/vanos", json=CASTILLO)).status_code == 422
    con_k = (await control.post(PLANTILLAS, json=_plantilla(nombre="Con castillo"))).json()
    await autorizar_artefacto(con_k["id"])
    await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": con_k["id"]})
    r = await control.post(f"/api/v1/trazos/{muro}/vanos", json=CASTILLO)
    assert r.status_code == 201, r.text
    # Con una plantilla con castillos el tipo «con cadena» ya no es lo que decide: cambiar la clasificación a otra cosa desliga la
    # plantilla y vuelve la regla de siempre.
    cambio = (await control.put(f"/api/v1/trazos/{muro}/muro/clasificacion", json={"tipo": "tabique"})).json()
    assert cambio["plantilla_id"] is None
    assert (await control.post(f"/api/v1/trazos/{muro}/vanos", json={**CASTILLO, "clave": "K-02", "posicion_m": "6"})).status_code == 422


async def test_las_partes_con_caras_se_guardan_y_cambiarlas_vuelve_personalizada_la_ubicacion(
    control: httpx.AsyncClient, escenario: Escenario
) -> None:
    _, muro = await _muro(control, escenario)
    await control.put(f"/api/v1/trazos/{muro}/muro/clasificacion", json={"tipo": "con_cadena", "ubicacion": "fachada_a"})
    partes = [
        {"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "2.3", "rol": "cuerpo", "cara_a": "exterior", "cara_b": "interior"},
        {"nombre": "Enrase", "desde_m": "2.3", "hasta_m": "2.6", "rol": "enrase", "cara_a": "exterior", "cara_b": "interior"},
    ]
    r = await control.put(f"/api/v1/trazos/{muro}/muro", json={"caras": 2, "partes": partes})
    assert r.status_code == 200, r.text
    assert (await control.get(f"/api/v1/trazos/{muro}/muro/clasificacion")).json()["ubicacion"] == "fachada_a"
    leido = (await control.get(f"/api/v1/trazos/{muro}/muro")).json()["partes"]
    assert [(p["cara_a"], p["cara_b"], p["rol"]) for p in leido] == [("exterior", "interior", "cuerpo"), ("exterior", "interior", "enrase")]
    # El enrase pasa a exterior en las dos caras: la ubicación pasa a «personalizada».
    partes[1]["cara_b"] = "exterior"
    assert (await control.put(f"/api/v1/trazos/{muro}/muro", json={"caras": 2, "partes": partes})).status_code == 200
    assert (await control.get(f"/api/v1/trazos/{muro}/muro/clasificacion")).json()["ubicacion"] == "personalizada"
    assert (await control.put(f"/api/v1/trazos/{muro}/muro", json={"caras": 2, "partes": [{**partes[0], "cara_a": "afuera"}]})).status_code == 422


async def test_la_migracion_pasa_pretil_barda_y_sillar_a_ubicacion_y_material(escenario: Escenario) -> None:
    """0133: pretil → ubicación pretil + confinado; barda → ubicación barda + confinado; sillar → material sillar_amarillo +
    confinado, marcado «por confirmar». Se prueba con el SQL de la migración sobre filas con los tipos viejos."""
    from pathlib import Path

    sql = next(Path(__file__).resolve().parents[3].joinpath("database/migrations").glob("*000133_*.sql")).read_text()
    cuerpo = sql.split("update trazo set muro_ubicacion = 'pretil'")[1].split("alter table trazo\n  add constraint ck_trazo_muro_tipo")[0]
    cuerpo = "update trazo set muro_ubicacion = 'pretil'" + cuerpo
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            plano = uuid.uuid4()
            await c.execute(
                text("insert into plano (id, org_id, obra_id, nombre, archivo_url) values (:p, :o, :ob, 'M', 'r2://m')"),
                {"p": str(plano), "o": str(escenario.org_id), "ob": str(escenario.obra_id)},
            )
            ids = {}
            for tipo in ("pretil", "barda", "sillar", "confinado"):
                ids[tipo] = uuid.uuid4()
                # El constraint nuevo ya no deja guardar los tipos viejos: se suelta para sembrar el estado de antes de la 0133.
                await c.execute(text("alter table trazo drop constraint if exists ck_trazo_muro_tipo"))
                await c.execute(
                    text(
                        "insert into trazo (id, org_id, plano_id, version_plano, fuente, geometria, muro_tipo) values "
                        "(:i, :o, :p, 1, 'pdf', ST_GeomFromText('LINESTRING(0 0, 1 0)', 0), :t)"
                    ),
                    {"i": str(ids[tipo]), "o": str(escenario.org_id), "p": str(plano), "t": tipo},
                )
            for linea in [x for x in cuerpo.split(";\n") if x.strip().startswith("update trazo")]:
                await c.execute(text(linea))
            filas = {
                tipo: (await c.execute(
                    text("select muro_tipo, muro_ubicacion, muro_material, muro_tipo_por_confirmar from trazo where id = :i"), {"i": str(i)}
                )).one()
                for tipo, i in ids.items()
            }
            assert tuple(filas["pretil"]) == ("confinado", "pretil", None, False)
            assert tuple(filas["barda"]) == ("confinado", "barda", None, False)
            assert tuple(filas["sillar"]) == ("confinado", None, "sillar_amarillo", True)
            assert tuple(filas["confinado"]) == ("confinado", None, None, False)
            await c.rollback()
    finally:
        await motor.dispose()
