"""El primer artefacto muro (muro de tabique confinado) de punta a punta contra Postgres real: un muro DIBUJADO con su plantilla suma sus conceptos
correctos al presupuesto (F1 la semilla de K-1 y las cadenas, F2 la mampostería por material y nivel en medida Eje con los castillos restando, F3 rehacer
las tomas y no contarlas dos veces entre niveles).

El muro del ejemplo: 10 m × 3.00 m, puerta 0.90 × 2.10 y ventana 1.20 × 1.20, K-1 cada 3.00 m (⌈10 / 3⌉ + 1 = 5 piezas), y una sola cadena, la intermedia
(CE-1, a 2.30 m) a todo el largo: el muro de tabique no lleva desplante (CD-1, de la barda) ni cerramiento (D-659 §15). Los números, a mano contra el catálogo:

- mampostería EST-02010: 10 × 3.00 − 0.90 × 2.10 − 1.20 × 1.20 = 30 − 1.89 − 1.44 = 26.67 m² (muro bruto de vanos) menos los castillos
  estimados que restan (5 × 0.15 × 3.00 = 2.25 m²) = **24.42 m²** (muro NETO);
- K-1: 5 piezas → acero EST-10010 (escalón «hasta 4.00 m») × 5 y colado EST-02110 por metro: 5 × 3.00 = **15 ml**;
- cadena intermedia: **10 ml** de EST-02310; sin BAP-01100 (el desplante es de la barda).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, autorizar_artefacto
from tests.integracion.red_de_prueba import a_la_red

PLANTILLAS = "/api/v1/muro-plantillas"
SEMILLA = "/api/v1/semilla-de-confinado"
PARTES = [{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "3", "rol": "cuerpo"}]
CONCEPTOS = {
    "EST-02010": "m2", "EST-02011": "m2", "EST-10013": "pza", "EST-10012": "pza", "EST-10010": "pza", "EST-10011": "pza", "EST-02110": "ml",
    "EST-02310": "ml", "EST-02320": "ml", "BAP-01100": "ml",
}


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def presupuesto(escenario: Escenario) -> dict[str, Any]:
    """Catálogo de la organización con los conceptos del confinado, tres niveles (PB, PA y el 3.º) con su etapa y, en cada uno, su partida en el árbol y su
    actividad (colgada del nodo del árbol, como en una obra armada de un prototipo): `a[(nivel, clave)]` es la actividad de ese concepto en ese nivel."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    ids: dict[str, Any] = {"nivel": {k: str(uuid.uuid4()) for k in (1, 2, 3)}, "etapa": str(uuid.uuid4()), "a": {}}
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
                    text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)"),
                    {"i": concepto[clave], "o": org, "k": clave, "u": unidad[u]},
                )
            for n, ident in ids["nivel"].items():
                await c.execute(
                    text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, :k, :d, :n, :n)"),
                    {"i": ident, "o": org, "k": f"NIV-{n}", "d": f"Nivel {n}", "n": n},
                )
            await c.execute(
                text("insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, 'ECO-1', 'Estructura', 1)"),
                {"i": ids["etapa"], "o": org},
            )
            # Cada nivel trae sus conceptos: el 1.º y el 2.º, el tabique de 14 cm y el castillo; el 3.º, el tabique del 3.er nivel.
            por_nivel = {
                1: ["EST-02010", "EST-10010", "EST-02110", "EST-02310", "BAP-01100"],
                2: ["EST-02010", "EST-10010", "EST-02110", "EST-02310", "BAP-01100"],
                3: ["EST-02011", "EST-10010", "EST-02110"],
            }
            for n, claves in por_nivel.items():
                nivel_nodo, etapa_nodo = str(uuid.uuid4()), str(uuid.uuid4())
                for ident, tipo, nombre, kw in (
                    (nivel_nodo, "nivel", f"Nivel {n}", {"ni": ids["nivel"][n], "pa": None}),
                    (etapa_nodo, "etapa", "Estructura", {"et": ids["etapa"], "pa": nivel_nodo}),
                ):
                    await c.execute(
                        text(
                            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, nivel_id, etapa_id, orden) "
                            "values (:i, :o, :p, cast(:pa as uuid), cast(:t as tipo_prototipo_nodo), :n, :n, cast(:ni as uuid), cast(:et as uuid), 0)"
                        ),
                        {"i": ident, "o": org, "p": proto, "pa": kw.get("pa"), "t": tipo, "n": f"{nombre}-{n}", "ni": kw.get("ni"), "et": kw.get("et")},
                    )
                for clave in claves:
                    nodo, actividad = str(uuid.uuid4()), str(uuid.uuid4())
                    await c.execute(
                        text(
                            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) "
                            "values (:i, :o, :p, :pa, 'concepto', :k, :k, :c, 0)"
                        ),
                        {"i": nodo, "o": org, "p": proto, "pa": etapa_nodo, "k": f"{clave}@{n}", "c": concepto[clave]},
                    )
                    await c.execute(
                        text(
                            "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
                            "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)"
                        ),
                        {"i": actividad, "o": org, "ob": obra, "c": concepto[clave], "n": ids["nivel"][n], "e": ids["etapa"], "nodo": nodo},
                    )
                    ids["a"][(n, clave)] = actividad
    finally:
        await motor.dispose()
    return ids


async def _plano(control: httpx.AsyncClient, escenario: Escenario) -> str:
    return str((await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"])


async def _muro_con_plantilla(
    control: httpx.AsyncClient, plano: str, plantilla: str, *, nivel: str | None, wkt: str = "LINESTRING(0 0, 10 0)", enlaces: list[dict[str, Any]] | None = None, en_la_red: bool = False
) -> str:
    """Un muro trazado con su plantilla y SIN elegir la actividad: el artefacto enlaza la mampostería."""
    cuerpo: dict[str, Any] = {
        "version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "grosor_m": "0.15", "alineacion": "centro", "muro_plantilla_id": plantilla,
        "enlaces": enlaces or [],
    }
    if nivel is not None:
        cuerpo["muro_nivel_id"] = nivel
    r = await control.post(f"/api/v1/planos/{plano}/trazos", json=cuerpo)
    assert r.status_code == 201, r.text
    if en_la_red:
        # Un vano solo se coloca sobre un tramo de la red (fase 2.3): el muro pasa a la red con el mismo trazo y sus castillos los dan las reglas de la hoja (K-1 cada 3.00 m).
        await a_la_red(control, plano)
        reglas = await control.put(
            f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1},
            json={"extremos": True, "esquinas": False, "tes": False, "cruces": False, "jambas": False, "separacion_max_m": "3", "elemento_ref": "K-1"},
        )
        assert reglas.status_code == 200, reglas.text
    return str(r.json()["trazo_id"])


async def _plantilla_confinada(control: httpx.AsyncClient, **cambios: Any) -> str:
    cuerpo = {
        "nombre": "Confinado de tabique", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": PARTES,
        "elementos": [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
    } | cambios
    r = await control.post(PLANTILLAS, json=cuerpo)
    assert r.status_code == 201, r.text
    await autorizar_artefacto(r.json()["id"])
    return str(r.json()["id"])


async def _medido(control: httpx.AsyncClient, escenario: Escenario, actividad: str) -> float | None:
    estado = (await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    nodo = next((n for n in estado if n["nodo_id"] == actividad), None)
    return float(nodo["cantidad_medida"]) if nodo and nodo["cantidad_medida"] is not None else None


async def _vanos_del_ejemplo(control: httpx.AsyncClient, muro: str) -> None:
    for cuerpo in (
        {"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "posicion_m": "1.25"},
        {"clave": "V-01", "tipo": "ventana", "ancho_m": "1.2", "alto_m": "1.2", "antepecho_m": "0.9", "posicion_m": "6.5"},
    ):
        r = await control.post(f"/api/v1/trazos/{muro}/vanos", json=cuerpo)
        assert r.status_code == 201, r.text


async def test_el_muro_del_ejemplo_suma_sus_conceptos_correctos(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    a, n1 = presupuesto["a"], presupuesto["nivel"][1]
    carga = (await control.post(SEMILLA)).json()
    assert carga["conceptos"]["agregados"] >= 5  # los conceptos del catálogo se enlazan (K-1 y las cadenas); el resto queda propuesto
    plano, plantilla = await _plano(control, escenario), await _plantilla_confinada(control)

    # El muro se traza con su plantilla, sin elegir actividad: el artefacto enlaza EST-02010 del nivel 1 por el EJE y fija el nivel del muro.
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=n1, en_la_red=True)
    assert await _medido(control, escenario, a[(1, "EST-02010")]) is not None
    sin_vanos = await _medido(control, escenario, a[(1, "EST-02010")])
    # Sin vanos: 10 × 3.00 = 30 m² por el eje (una cara) menos los 5 castillos estimados (5 × 0.15 × 3.00 = 2.25): 27.75, no 60 (2 caras).
    assert sin_vanos == pytest.approx(30 - 2.25)

    await _vanos_del_ejemplo(control, muro)
    assert await _medido(control, escenario, a[(1, "EST-02010")]) == pytest.approx(30 - 1.89 - 1.44 - 2.25)  # 24.42 m² de muro neto
    assert await _medido(control, escenario, a[(1, "EST-10010")]) == pytest.approx(5)
    assert await _medido(control, escenario, a[(1, "EST-02110")]) == pytest.approx(15)
    assert await _medido(control, escenario, a[(1, "EST-02310")]) == pytest.approx(10)
    assert not await _medido(control, escenario, a[(1, "BAP-01100")])  # el muro de tabique no lleva cadena de desplante
    # Lo del nivel 2 (mismo concepto, otra partida) no recibe nada: antes la toma general lo repetía en cada actividad con ese concepto.
    for clave in ("EST-10010", "EST-02110", "EST-02310", "BAP-01100"):
        assert not await _medido(control, escenario, a[(2, clave)]), clave

    informe = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/colocacion")).json()
    assert (informe["nivel"], informe["nivel_inferido"], Decimal(informe["descuento_castillos_m2"])) == (1, False, Decimal("0"))  # en un tramo los castillos restan por su tabla, no por la plantilla
    por_ref = {e["ref"]: e for e in informe["elementos"]}
    assert Decimal(por_ref["K-1"]["piezas_contadas"]) == 5
    assert {(c["clave"], c["cuenta"]) for c in por_ref["K-1"]["conceptos"]} == {("EST-10010", True), ("EST-02110", True)}
    assert [(c["clave"], c["cuenta"], Decimal(c["cantidad"])) for c in por_ref["CE-1"]["conceptos"]] == [("EST-02310", True, Decimal(10))]
    assert "CD-1" not in por_ref


async def test_el_tabique_no_admite_cadena_de_desplante(control: httpx.AsyncClient) -> None:
    await control.post(SEMILLA)
    r = await control.post(
        PLANTILLAS,
        json={"nombre": "Con desplante", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": PARTES, "elementos": [{"ref": "CD-1"}]},
    )
    assert r.status_code == 422 and "desplante" in r.text


async def _actividad_de_la_ce2(escenario: Escenario, presupuesto: dict[str, Any]) -> str:
    """La CE2 (EST-02320) con su partida y su actividad en el nivel 1 (la fixture común no la trae, para no mover la prueba de referencia)."""
    org, obra = str(escenario.org_id), str(escenario.obra_id)
    nodo, actividad = str(uuid.uuid4()), str(uuid.uuid4())
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            concepto = (await c.execute(text("select id from concepto where org_id = :o and clave = 'EST-02320'"), {"o": org})).scalar_one()
            padre = (await c.execute(text("select id from prototipo_nodo where prototipo_id = :p and nombre = 'Estructura-1'"), {"p": str(escenario.prototipo_id)})).scalar_one()
            await c.execute(
                text(
                    "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) "
                    "values (:i, :o, :p, :pa, 'concepto', 'EST-02320@1', 'EST-02320@1', :c, 0)"
                ),
                {"i": nodo, "o": org, "p": str(escenario.prototipo_id), "pa": padre, "c": concepto},
            )
            await c.execute(
                text(
                    "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
                    "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)"
                ),
                {"i": actividad, "o": org, "ob": obra, "c": concepto, "n": presupuesto["nivel"][1], "e": presupuesto["etapa"], "nodo": nodo},
            )
    finally:
        await motor.dispose()
    return actividad


async def test_un_vano_de_mas_de_2_m_pasa_la_cadena_a_ce2_hasta_los_castillos_y_entre_las_dos_suman_el_largo(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    a, n1 = presupuesto["a"], presupuesto["nivel"][1]
    a = a | {(1, "EST-02320"): await _actividad_de_la_ce2(escenario, presupuesto)}
    await control.post(SEMILLA)
    plano = await _plano(control, escenario)
    plantilla = await _plantilla_confinada(control, elementos=[{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}, {"ref": "CE-2"}])
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=n1, en_la_red=True)
    assert await _medido(control, escenario, a[(1, "EST-02310")]) == pytest.approx(10)  # sin vanos de más de 2.00 m, la CE1 lo cubre todo
    assert not await _medido(control, escenario, a[(1, "EST-02320")])

    # Una puerta de 2.00 m todavía la cubre la CE1 como dintel.
    r = await control.post(f"/api/v1/trazos/{muro}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "2.0", "alto_m": "2.1", "posicion_m": "3.75"})
    assert r.status_code == 201, r.text
    assert await _medido(control, escenario, a[(1, "EST-02310")]) == pytest.approx(10)
    assert not await _medido(control, escenario, a[(1, "EST-02320")])

    # Una ventana de 2.30 m (de 5.10 a 7.40) lleva CE2 hasta los castillos que la apoyan; la CE1 deja ese tramo.
    r = await control.post(f"/api/v1/trazos/{muro}/vanos", json={"clave": "V-01", "tipo": "ventana", "ancho_m": "2.3", "alto_m": "1.2", "antepecho_m": "0.9", "posicion_m": "6.25"})
    assert r.status_code == 201, r.text
    ce1, ce2 = await _medido(control, escenario, a[(1, "EST-02310")]), await _medido(control, escenario, a[(1, "EST-02320")])
    assert ce1 is not None and ce2 is not None
    # Los castillos K-1 de la hoja (separación 3.00 m) quedan en 0, 2.5, 5, 7.5 y 10; la ventana se apoya en el de 5 y el de 7.5. La CE2 los abraza completos, de cara
    # exterior a cara exterior (4.925 a 7.575 = 2.65 m); la CE1 toma el resto del muro (7.35 m).
    assert ce2 == pytest.approx(2.65) and ce1 == pytest.approx(7.35)
    # (El informe de colocación de la plantilla estima los castillos con su regla; en un tramo la medida real sale de la tabla de castillos de la red.)


async def test_la_mampostería_la_decide_el_artefacto_por_material_y_nivel_y_no_pisa_lo_que_el_muro_ya_trae(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    a, niveles = presupuesto["a"], presupuesto["nivel"]
    await control.post(SEMILLA)
    plano, plantilla = await _plano(control, escenario), await _plantilla_confinada(control, elementos=[])
    # Nivel 3: el tabique rojo se paga con EST-02011 (la regla del 3.er nivel del elemento).
    m3 = await _muro_con_plantilla(control, plano, plantilla, nivel=niveles[3])
    assert await _medido(control, escenario, a[(3, "EST-02011")]) == pytest.approx(30)
    # Nivel 2: EST-02010 de ese nivel, no el del 1.º.
    m2 = await _muro_con_plantilla(control, plano, plantilla, nivel=niveles[2])
    assert await _medido(control, escenario, a[(2, "EST-02010")]) == pytest.approx(30)
    assert not await _medido(control, escenario, a[(1, "EST-02010")])

    # Quien traza elige otra actividad: se respeta (no se enlaza otra) y se avisa si difiere de lo que decidiría el artefacto.
    propio = {"medida": "longitud", "factor": "1", "actividad_id": a[(2, "EST-02010")], "conversion": {"modo": "area", "mide": "eje"}}
    m_propio = await _muro_con_plantilla(control, plano, plantilla, nivel=niveles[3], enlaces=[propio])
    r = await control.put(f"/api/v1/trazos/{m_propio}/muro/plantilla", json={"plantilla_id": plantilla})
    assert r.status_code == 200, r.text
    mamposteria = r.json()["mamposteria"]
    assert mamposteria["estado"] == "ya_tenia" and mamposteria["concepto"] == "EST-02010"
    assert any("EST-02011" in x for x in mamposteria["avisos"]), mamposteria
    assert await _medido(control, escenario, a[(3, "EST-02011")]) == pytest.approx(30)  # el del m3 solamente
    assert await _medido(control, escenario, a[(2, "EST-02010")]) == pytest.approx(60)  # los muros m2 y m_propio

    # Un muro sin nivel con el concepto en varios niveles: no adivina, avisa que falta el nivel.
    sin_nivel = await _muro_con_plantilla(control, plano, plantilla, nivel=None, wkt="LINESTRING(0 5, 4 5)")
    clasif = (await control.put(f"/api/v1/trazos/{sin_nivel}/muro/plantilla", json={"plantilla_id": plantilla})).json()
    assert clasif["mamposteria"]["estado"] == "falta_nivel" and any("nivel" in x for x in clasif["mamposteria"]["avisos"])
    del m3, m2


async def test_dos_muros_en_dos_niveles_no_se_cuentan_dos_veces_y_cambiar_el_nivel_mueve_la_toma(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    a, niveles = presupuesto["a"], presupuesto["nivel"]
    await control.post(SEMILLA)
    plano, plantilla = await _plano(control, escenario), await _plantilla_confinada(control)
    abajo = await _muro_con_plantilla(control, plano, plantilla, nivel=niveles[1])
    arriba = await _muro_con_plantilla(control, plano, plantilla, nivel=niveles[2], wkt="LINESTRING(0 5, 10 5)")
    for nivel, esperado in ((1, 15), (2, 15)):
        assert await _medido(control, escenario, a[(nivel, "EST-02110")]) == pytest.approx(esperado), nivel
        assert await _medido(control, escenario, a[(nivel, "EST-02310")]) == pytest.approx(10), nivel
    # El mismo concepto en el 3.er nivel (sin muros) no recibe nada: antes recibía la suma de los dos muros.
    assert not await _medido(control, escenario, a[(3, "EST-02110")])

    # Cambiar el nivel de un muro rehace las tomas: lo del muro de abajo pasa al 3.er nivel.
    r = await control.put(f"/api/v1/trazos/{abajo}/muro/contexto", json={"nivel_id": niveles[3]})
    assert r.status_code == 200, r.text
    assert (r.json()["nivel"], r.json()["nivel_inferido"]) == (3, False)
    assert await _medido(control, escenario, a[(3, "EST-02110")]) == pytest.approx(15)
    assert await _medido(control, escenario, a[(1, "EST-02110")]) is None or await _medido(control, escenario, a[(1, "EST-02110")]) == pytest.approx(0)
    assert await _medido(control, escenario, a[(2, "EST-02110")]) == pytest.approx(15)
    del arriba


async def test_cambiar_la_altura_la_conversion_o_mover_el_muro_rehace_las_tomas(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    a, n1 = presupuesto["a"], presupuesto["nivel"][1]
    await control.post(SEMILLA)
    plano, plantilla = await _plano(control, escenario), await _plantilla_confinada(control)
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=n1)
    assert await _medido(control, escenario, a[(1, "EST-02110")]) == pytest.approx(15)
    # Altura del muro (D-627): los castillos suben lo que sube el muro (5 × 2.40 = 12 ml). La mampostería mide con la conversión de SU enlace.
    r = await control.put(f"/api/v1/trazos/{muro}/muro", json={"altura_m": "2.4", "caras": 1})
    assert r.status_code == 200, r.text
    assert await _medido(control, escenario, a[(1, "EST-02110")]) == pytest.approx(12)
    # Aplicar una conversión (reemplaza el enlace de la mampostería, por ejemplo con otra altura): las tomas se rehacen y el descuento sigue.
    f = next(x for x in (await control.get(f"/api/v1/planos/{plano}/trazos")).json()["features"] if x["id"] == muro)
    enlace = next(e["enlace_id"] for e in f["properties"]["enlaces"] if e["vigente"])
    r = await control.post(f"/api/v1/enlaces/{enlace}/conversion", json={"conversion": {"modo": "area", "mide": "eje", "alt": 2.4}, "a_todos": False})
    assert r.status_code == 200, r.text
    assert await _medido(control, escenario, a[(1, "EST-02110")]) == pytest.approx(12)
    assert await _medido(control, escenario, a[(1, "EST-02010")]) == pytest.approx(10 * 2.4 - 5 * 0.15 * 2.4)
    # Mover el muro no cambia el largo, pero rehace las tomas sin romper nada.
    t = await control.post("/api/v1/trazos/transformar", json={"trazo_ids": [muro], "dx": "1", "dy": "0", "grados": "0"})
    assert t.status_code == 200, t.text
    assert await _medido(control, escenario, a[(1, "EST-02110")]) == pytest.approx(12)


async def test_el_nivel_inferido_se_avisa_y_el_explicito_no(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    a = presupuesto["a"]
    await control.post(SEMILLA)
    plano, plantilla = await _plano(control, escenario), await _plantilla_confinada(control)
    # Un muro con su actividad elegida a mano y sin nivel propio: el nivel se infiere del primer enlace y el informe lo dice.
    propio = {"medida": "longitud", "factor": "1", "actividad_id": a[(1, "EST-02010")], "conversion": {"modo": "area", "mide": "eje"}}
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=None, enlaces=[propio])
    assert (await control.put(f"/api/v1/trazos/{muro}/muro/plantilla", json={"plantilla_id": plantilla})).status_code == 200
    informe = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/colocacion")).json()
    assert informe["nivel"] == 1 and informe["nivel_inferido"] is True
    assert any("se infiere" in x for x in informe["avisos"])
    # Fijado el nivel, deja de ser inferido.
    assert (await control.put(f"/api/v1/trazos/{muro}/muro/contexto", json={"nivel_id": presupuesto["nivel"][1]})).status_code == 200
    informe = (await control.get(f"/api/v1/trazos/{muro}/muro/plantilla/colocacion")).json()
    assert informe["nivel_inferido"] is False and not any("se infiere" in x for x in informe["avisos"])
