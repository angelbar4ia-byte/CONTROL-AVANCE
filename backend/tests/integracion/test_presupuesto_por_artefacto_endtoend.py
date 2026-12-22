"""Presupuesto como catálogo guía, fase P3: la manera 4 «por artefacto» y el catálogo de artefactos, contra Postgres real.

El catálogo son los artefactos: cada plantilla de muro lleva su CLAVE (única por organización, la captura quien la crea), su unidad y su familia. Al elegir un
artefacto para trazar en un plano, el artefacto IDENTIFICA el nivel de la hoja y los conceptos que cuantifica en él; trazar con él cambia las cantidades del
presupuesto por los aportes del dominio (D-659) y `cant_base` nunca se toca.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, autorizar_artefacto

PLANTILLAS = "/api/v1/muro-plantillas"
SEMILLA = "/api/v1/semilla-de-confinado"
PARTES = [{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "3", "rol": "cuerpo"}]
CONCEPTOS = {"EST-02010": "m2", "EST-10010": "pza", "EST-02110": "ml", "EST-02310": "ml"}


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def presupuesto(escenario: Escenario) -> dict[str, Any]:
    """Un nivel (PB, número 1) con su hoja de plano y, en él, la partida de cada concepto del confinado. `a[clave]` es la actividad."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    ids: dict[str, Any] = {"nivel": str(uuid.uuid4()), "etapa": str(uuid.uuid4()), "a": {}}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            unidad = {}
            for clave in ("m2", "pza", "ml"):
                unidad[clave] = str(uuid.uuid4())
                await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, :c, :c)"), {"i": unidad[clave], "o": org, "c": clave})
            concepto = {}
            for clave, u in CONCEPTOS.items():
                concepto[clave] = str(uuid.uuid4())
                await c.execute(
                    text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :d, :u)"),
                    {"i": concepto[clave], "o": org, "k": clave, "d": f"Descripción de {clave}", "u": unidad[u]},
                )
            await c.execute(
                text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, 'NIV-1', 'Planta baja', 1, 1)"),
                {"i": ids["nivel"], "o": org},
            )
            await c.execute(
                text("insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, 'ECO-1', 'Estructura', 1)"),
                {"i": ids["etapa"], "o": org},
            )
            nivel_nodo, etapa_nodo = str(uuid.uuid4()), str(uuid.uuid4())
            for ident, tipo, nombre, pa, ni, et in (
                (nivel_nodo, "nivel", "Nivel 1", None, ids["nivel"], None),
                (etapa_nodo, "etapa", "Estructura", nivel_nodo, None, ids["etapa"]),
            ):
                await c.execute(
                    text(
                        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, nivel_id, etapa_id, orden) "
                        "values (:i, :o, :p, cast(:pa as uuid), cast(:t as tipo_prototipo_nodo), :n, :n, cast(:ni as uuid), cast(:et as uuid), 0)"
                    ),
                    {"i": ident, "o": org, "p": proto, "pa": pa, "t": tipo, "n": nombre, "ni": ni, "et": et},
                )
            for clave in CONCEPTOS:
                nodo, actividad = str(uuid.uuid4()), str(uuid.uuid4())
                await c.execute(
                    text(
                        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) "
                        "values (:i, :o, :p, :pa, 'concepto', :k, :k, :c, 0)"
                    ),
                    {"i": nodo, "o": org, "p": proto, "pa": etapa_nodo, "k": f"{clave}@1", "c": concepto[clave]},
                )
                await c.execute(
                    text(
                        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
                        "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)"
                    ),
                    {"i": actividad, "o": org, "ob": obra, "c": concepto[clave], "n": ids["nivel"], "e": ids["etapa"], "nodo": nodo},
                )
                ids["a"][clave] = actividad
    finally:
        await motor.dispose()
    return ids


async def _plano(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any] | None = None) -> str:
    """Una hoja de plano; con `presupuesto`, asignada al nivel PB de la obra (la hoja identifica el nivel)."""
    plano = str((await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"])
    if presupuesto is not None:
        motor = create_async_engine(DATABASE_URL_ADMIN)
        try:
            async with motor.begin() as c:
                de_obra = (
                    await c.execute(
                        text(
                            "insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, cota_piso_m) values (:o, :b, :n, 'planta', 0) returning id"
                        ),
                        {"o": str(escenario.org_id), "b": str(escenario.obra_id), "n": presupuesto["nivel"]},
                    )
                ).scalar_one()
                await c.execute(text("update plano set nivel_de_obra_id = :n where id = :p"), {"n": str(de_obra), "p": plano})
        finally:
            await motor.dispose()
    return plano


async def _plantilla(control: httpx.AsyncClient, **cambios: Any) -> httpx.Response:
    cuerpo = {
        "nombre": "Muro confinado tipo I", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": PARTES,
        "elementos": [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
    } | cambios
    return await control.post(PLANTILLAS, json=cuerpo)


async def _medido(control: httpx.AsyncClient, escenario: Escenario, actividad: str) -> float | None:
    estado = (await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    nodo = next((n for n in estado if n["nodo_id"] == actividad), None)
    return float(nodo["cantidad_medida"]) if nodo and nodo["cantidad_medida"] is not None else None


async def _cant_base(actividad: str) -> float:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.connect() as c:
            return float((await c.execute(text("select cant_base from actividad where id = :a"), {"a": actividad})).scalar_one())
    finally:
        await motor.dispose()


# --- El catálogo de artefactos: clave, unidad y familia ----------------------------------------------------------------------------------


async def test_el_artefacto_nace_con_clave_unidad_y_familia_y_la_clave_es_unica(control: httpx.AsyncClient) -> None:
    await control.post(SEMILLA)
    r = await _plantilla(control, clave="MURO-CONF-01", unidad="m²", familia="Muros")
    assert r.status_code == 201, r.text
    assert (r.json()["clave"], r.json()["unidad"], r.json()["familia"]) == ("MURO-CONF-01", "m²", "Muros")
    listado = (await control.get(PLANTILLAS)).json()
    assert [(p["clave"], p["unidad"], p["familia"]) for p in listado] == [("MURO-CONF-01", "m²", "Muros")]

    # La clave es única por organización, sin distinguir mayúsculas: no se inventa ni se repite.
    repetida = await _plantilla(control, nombre="Otro muro", clave="muro-conf-01")
    assert repetida.status_code == 422 and "clave" in repetida.text, repetida.text
    # Los espacios no valen en una clave.
    assert (await _plantilla(control, nombre="Con espacio", clave="MURO 02")).status_code == 422


async def test_una_plantilla_sin_clave_toma_la_unidad_y_la_familia_de_un_muro_y_no_se_inventa_la_clave(control: httpx.AsyncClient) -> None:
    await control.post(SEMILLA)
    r = await _plantilla(control)
    assert r.status_code == 201, r.text
    assert (r.json()["clave"], r.json()["unidad"], r.json()["familia"]) == (None, "m²", "Muros")


async def test_cambiar_la_clave_es_de_catalogo_no_crea_version_ni_quita_la_validacion(control: httpx.AsyncClient) -> None:
    await control.post(SEMILLA)
    creada = (await _plantilla(control, clave="PROV-01", elementos=[])).json()
    validada = await control.post(f"{PLANTILLAS}/{creada['id']}/validar", json={"aceptar_alertas": True})
    assert validada.status_code == 200, validada.text
    cuerpo = {k: creada[k] for k in ("nombre", "tipo", "material", "ubicacion", "altura_m", "partes", "elementos", "acabado")}

    # Control de obra da la clave definitiva: sigue siendo la versión 1, validada.
    definitiva = await control.put(f"{PLANTILLAS}/{creada['id']}", json={**cuerpo, "clave": "MUR-00010"})
    assert definitiva.status_code == 200, definitiva.text
    assert (definitiva.json()["version"], definitiva.json()["version_nueva"], definitiva.json()["validacion"], definitiva.json()["clave"]) == (1, False, "validada", "MUR-00010")

    # Un cliente que no menciona la clave no la borra.
    sin_mencionar = await control.put(f"{PLANTILLAS}/{creada['id']}", json=cuerpo)
    assert sin_mencionar.status_code == 200 and sin_mencionar.json()["clave"] == "MUR-00010", sin_mencionar.text

    # Cambiar la receta de una plantilla validada sí crea la versión siguiente, que conserva la clave, y solo una versión vigente la lleva.
    receta = await control.put(f"{PLANTILLAS}/{creada['id']}", json={**cuerpo, "altura_m": "2.8"})
    assert receta.status_code == 200, receta.text
    assert (receta.json()["version"], receta.json()["version_nueva"], receta.json()["validacion"], receta.json()["clave"]) == (2, True, "por_validar", "MUR-00010")
    assert [p["clave"] for p in (await control.get(PLANTILLAS)).json()] == ["MUR-00010"]


# --- Manera 4: el artefacto identifica el nivel y los conceptos -------------------------------------------------------------------------


async def test_el_alcance_dice_el_nivel_de_la_hoja_y_los_conceptos_que_cuantifica(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    await control.post(SEMILLA)
    plantilla = (await _plantilla(control, clave="MURO-CONF-01")).json()["id"]
    plano = await _plano(control, escenario, presupuesto)

    r = await control.get(f"{PLANTILLAS}/{plantilla}/alcance", params={"plano_id": plano})
    assert r.status_code == 200, r.text
    a = r.json()
    assert (a["clave"], a["unidad"], a["familia"], a["nivel"]["clave"], a["nivel"]["numero"]) == ("MURO-CONF-01", "m²", "Muros", "NIV-1", 1)
    por_clave = {c["clave"]: c for c in a["conceptos"]}
    # La mampostería la decide el material y el nivel; los castillos y la cadena, los elementos de la plantilla.
    assert por_clave["EST-02010"]["origen"] == "mamposteria" and por_clave["EST-02010"]["estado"] == "cuenta"
    assert por_clave["EST-02010"]["descripcion"] == "Descripción de EST-02010" and por_clave["EST-02010"]["unidad"] == "m2"
    assert por_clave["EST-10010"]["origen"] == "elemento" and por_clave["EST-10010"]["estado"] == "cuenta"
    assert por_clave["EST-02310"]["elemento"] is not None
    assert not any(c["estado"] == "falta_partida" for c in a["conceptos"] if c["clave"] in CONCEPTOS)


async def test_el_alcance_de_una_hoja_sin_nivel_lo_avisa_y_un_concepto_sin_partida_no_cuenta(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    await control.post(SEMILLA)
    plantilla = (await _plantilla(control)).json()["id"]
    sin_nivel = await _plano(control, escenario)
    a = (await control.get(f"{PLANTILLAS}/{plantilla}/alcance", params={"plano_id": sin_nivel})).json()
    assert a["nivel"] is None and any("nivel" in x for x in a["avisos"]), a

    # Una plantilla de otro material: su concepto no está en el presupuesto de la obra y el alcance lo dice en vez de callar.
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text("delete from actividad where id = :a"), {"a": presupuesto["a"]["EST-02010"]})
    finally:
        await motor.dispose()
    con_nivel = await _plano(control, escenario, presupuesto)
    a = (await control.get(f"{PLANTILLAS}/{plantilla}/alcance", params={"plano_id": con_nivel})).json()
    assert {c["clave"]: c["estado"] for c in a["conceptos"]}["EST-02010"] == "falta_partida"


async def test_el_alcance_de_lo_que_no_existe_es_404(control: httpx.AsyncClient, escenario: Escenario) -> None:
    await control.post(SEMILLA)
    plantilla = (await _plantilla(control)).json()["id"]
    plano = await _plano(control, escenario)
    assert (await control.get(f"{PLANTILLAS}/{uuid.uuid4()}/alcance", params={"plano_id": plano})).status_code == 404
    assert (await control.get(f"{PLANTILLAS}/{plantilla}/alcance", params={"plano_id": str(uuid.uuid4())})).status_code == 404


async def test_trazar_con_el_artefacto_cambia_las_cantidades_del_presupuesto_sin_tocar_cant_base(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    """Se elige el artefacto y se traza en la hoja, SIN elegir nivel ni actividad: el nivel sale de la hoja, los conceptos del artefacto, y el presupuesto refleja
    la cantidad. Lo que el alcance dijo que cuantificaría es lo que el trazo suma."""
    await control.post(SEMILLA)
    plantilla = (await _plantilla(control, clave="MURO-CONF-01")).json()["id"]
    await autorizar_artefacto(plantilla)
    plano = await _plano(control, escenario, presupuesto)
    a = presupuesto["a"]
    antes = {k: await _cant_base(v) for k, v in a.items()}
    for v in a.values():
        assert await _medido(control, escenario, v) in (None, 0)

    alcance = (await control.get(f"{PLANTILLAS}/{plantilla}/alcance", params={"plano_id": plano})).json()
    r = await control.post(
        f"/api/v1/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 10 0)", "grosor_m": "0.15", "alineacion": "centro", "muro_plantilla_id": plantilla, "enlaces": []},
    )
    assert r.status_code == 201, r.text
    trazo = r.json()["trazo_id"]
    # El mismo paso que da el Cuantificador al terminar de trazar con un artefacto: la plantilla se elige en el trazo y enlaza su mampostería.
    elegido = await control.put(f"/api/v1/trazos/{trazo}/muro/plantilla", json={"plantilla_id": plantilla})
    assert elegido.status_code == 200, elegido.text

    # 10 m × 3.00 m por el eje menos 5 castillos estimados de 0.15 × 3.00: 27.75 m² (una cara). Los castillos y la cadena suman a sus partidas.
    assert await _medido(control, escenario, a["EST-02010"]) == pytest.approx(27.75)
    assert await _medido(control, escenario, a["EST-10010"]) == pytest.approx(5)
    assert await _medido(control, escenario, a["EST-02310"]) == pytest.approx(10)
    # Los conceptos que sumaron son los que el alcance anunció (nada más, nada menos entre las partidas de la obra).
    sumaron = set()
    for k, v in a.items():
        if (await _medido(control, escenario, v) or 0) > 0:
            sumaron.add(k)
    assert sumaron <= {c["clave"] for c in alcance["conceptos"]}
    # La cantidad base del proyecto nunca se falsifica (D-659): el trazo solo suma lo medido.
    despues = {k: await _cant_base(v) for k, v in a.items()}
    assert despues == antes
