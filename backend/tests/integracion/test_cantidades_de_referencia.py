"""Prueba de cantidades de referencia (fase 0.1 del reordenamiento del Cuantificador): la red de seguridad de todo el reordenamiento.

Arma por código (por HTTP contra Postgres real, con los fixtures y ayudas de las pruebas de cada tema) un juego de OBRAS DE PRUEBA que cubre los caminos de
cuantificación que existen hoy, y compara EXACTO lo que el Cuantificador escribe por concepto y actividad con `tests/referencia/cantidades_de_referencia.json`.
Una fase que cambie un número sin anunciarlo hace fallar esta prueba; una fase que lo cambia a propósito regenera el archivo y pega el diff en su PR:

    REGENERAR_CANTIDADES=1 pytest tests/integracion/test_cantidades_de_referencia.py

No son datos reales: cada escenario nace de un `escenario` nuevo (organización, obra y actividad de prueba) y se borra al terminar. El archivo fija lo que HAY,
aunque esté mal: los valores que hoy son un hueco conocido llevan la nota «valor actual conocido, ver fase 0.4» en el nombre del escenario o en su paso.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import sys
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401  (fixtures y ayudas compartidas)
    _trazo,
    control,
)
from tests.referencia import cantidades as ref

API = "/api/v1"

ESCENARIOS = (
    "01_trazo_simple_enlace_directo",
    "02_medicion_reutilizada_varias_asignaciones",
    "03_vanos_que_restan",
)


@pytest.fixture(scope="module", autouse=True)
def _regenerar_al_terminar(request: pytest.FixtureRequest) -> Iterator[None]:
    """Con `REGENERAR_CANTIDADES=1` las pruebas no comparan: anotan lo que observaron y aquí se reescribe el archivo y se imprime el diff."""
    yield
    if ref.REGENERAR and ref.OBSERVADO:
        diff = ref.escribir_regenerado(ESCENARIOS)
        captura = request.config.pluginmanager.getplugin("capturemanager")
        with captura.global_and_fixture_disabled():  # sin esto pytest se traga lo que se imprime al cerrar el módulo
            print(f"\n=== cantidades de referencia regeneradas: {ref.ARCHIVO} ===\n" + (diff or "(sin diferencias)\n"), file=sys.stderr)


def test_el_archivo_de_referencia_trae_justo_los_escenarios_declarados() -> None:
    if ref.REGENERAR:
        pytest.skip("regenerando")
    assert sorted(ref._leer()) == sorted(ESCENARIOS)


# ── Ayudas de armado ─────────────────────────────────────────────────────────────────────────────────


async def _actividades(escenario: Escenario, conceptos: dict[str, str]) -> dict[str, str]:
    """Una actividad por concepto (clave → unidad) en la obra del escenario, sin nivel ni partida: devuelve clave → id de la actividad."""
    org, obra = str(escenario.org_id), str(escenario.obra_id)
    ids: dict[str, str] = {}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            for clave, unidad in conceptos.items():
                await c.execute(text("insert into unidad (org_id, clave, nombre) values (:o, :u, :u) on conflict (org_id, clave) do nothing"), {"o": org, "u": unidad})
                u = (await c.execute(text("select id from unidad where org_id = :o and clave = :u"), {"o": org, "u": unidad})).scalar_one()
                concepto = (
                    await c.execute(
                        text("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) returning id"), {"o": org, "k": clave, "u": str(u)}
                    )
                ).scalar_one()
                ids[clave] = str(uuid.uuid4())
                await c.execute(
                    text(
                        "insert into actividad (id, org_id, obra_id, concepto_id, cant_base, cant_programada, precio_unitario) "
                        "values (:i, :o, :ob, :c, 100, 100, 10)"
                    ),
                    {"i": ids[clave], "o": org, "ob": obra, "c": str(concepto)},
                )
    finally:
        await motor.dispose()
    return ids


async def _plano(c: httpx.AsyncClient, escenario: Escenario, nombre: str = "PB") -> str:
    r = await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": f"e2e/{nombre}.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _trazar(c: httpx.AsyncClient, plano: str, wkt: str, *enlaces: dict[str, Any], **extra: Any) -> str:
    r = await c.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": list(enlaces), **extra})
    assert r.status_code == 201, r.text
    return str(r.json()["trazo_id"])


def _enlace(actividad: str, medida: str, conversion: dict[str, Any] | None = None, factor: str = "1") -> dict[str, Any]:
    return {"medida": medida, "factor": factor, "actividad_id": actividad, **({"conversion": conversion} if conversion else {})}


# ── 1. Trazo simple con enlace directo ───────────────────────────────────────────────────────────────


async def test_trazo_simple_con_enlace_directo(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Área, lineal con altura y caras (dos muros sobre el mismo concepto), lineal pura, conteo y volumen: cada trazo enlazado directo a su actividad."""
    a = await _actividades(escenario, {"TRZ-AREA": "m2", "TRZ-MURO": "m2", "TRZ-LIN": "ml", "TRZ-CONT": "pza", "TRZ-VOL": "m3"})
    plano = await _plano(control, escenario)
    await _trazar(control, plano, "POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))", _enlace(a["TRZ-AREA"], "area"))  # 12 m²
    # Un muro de 10 m con dos caras y 2.60 m (52 m²) y otro de 10 m con una cara y 3.00 m (30 m²) sobre el mismo concepto.
    await _trazar(control, plano, "LINESTRING(0 10, 10 10)", _enlace(a["TRZ-MURO"], "longitud", {"modo": "area", "mide": "cara2", "alt": 2.6}), grosor_m="0.15", alineacion="centro")
    await _trazar(control, plano, "LINESTRING(0 12, 10 12)", _enlace(a["TRZ-MURO"], "longitud", {"modo": "area", "mide": "cara1", "alt": 3}), grosor_m="0.15", alineacion="centro")
    await _trazar(control, plano, "LINESTRING(0 20, 7 20)", _enlace(a["TRZ-LIN"], "longitud"))  # 7 ml
    for x in (1, 3, 5):
        await _trazar(control, plano, f"POINT({x} 30)", _enlace(a["TRZ-CONT"], "conteo"))  # 3 piezas
    await _trazar(control, plano, "POLYGON((0 40, 6 40, 6 42, 0 42, 0 40))", _enlace(a["TRZ-VOL"], "area", {"modo": "vol", "esp": 0.12}))  # 12 m² × 0.12 m
    ref.verificar("01_trazo_simple_enlace_directo", await ref.observar(control, escenario))


# ── 2. Medición reutilizada (0088) con varias asignaciones ──────────────────────────────────────────


async def test_medicion_reutilizada_con_varias_asignaciones(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Una losa con dos recámaras, asignada por área y por perímetro a un concepto y la recámara 2 a otro; muros por longitud y castillos por conteo."""
    a = await _actividades(escenario, {"MED-AREA": "m2", "MED-AREA-B": "m2", "MED-LIN": "ml", "MED-CONT": "pza"})
    plano = await _plano(control, escenario)

    async def medicion(nombre: str, tipo: str = "area", padre: str | None = None) -> str:
        r = await control.post(f"{API}/planos/{plano}/mediciones", json={"nombre": nombre, "tipo": tipo, "parent_id": padre})
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    async def poner(trazo: str, med: str) -> None:
        assert (await control.put(f"{API}/trazos/{trazo}/medicion", json={"medicion_id": med})).status_code == 200

    async def asignar(med: str, actividad: str, medida: str) -> None:
        r = await control.post(f"{API}/mediciones/{med}/asignaciones", json={"actividad_id": actividad, "medida": medida, "factor": "1"})
        assert r.status_code == 201, r.text

    losa, r1, r2 = await medicion("Losa"), None, None
    r1, r2 = await medicion("Recámara 1", padre=losa), await medicion("Recámara 2", padre=losa)
    await poner(await _trazar(control, plano, "POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))"), r1)  # 100 m², perímetro 40
    await poner(await _trazar(control, plano, "POLYGON((20 0, 24 0, 24 4, 20 4, 20 0))"), r2)  # 16 m²
    muros = await medicion("Muros", "lineal")
    for wkt in ("LINESTRING(0 20, 10 20)", "LINESTRING(0 25, 5 25)"):
        await poner(await _trazar(control, plano, wkt), muros)  # 10 + 5 ml
    castillos = await medicion("Castillos K1", "conteo")
    for x in (1, 2, 3):
        await poner(await _trazar(control, plano, f"POINT({x} 30)"), castillos)
    await asignar(losa, a["MED-AREA"], "area")  # 116 m²
    await asignar(r1, a["MED-AREA"], "perimetro")  # + 40 ml del perímetro de la recámara 1 en el mismo concepto
    await asignar(r2, a["MED-AREA-B"], "area")  # la recámara 2 también va a otro concepto
    await asignar(muros, a["MED-LIN"], "longitud")
    await asignar(castillos, a["MED-CONT"], "conteo")
    ref.verificar("02_medicion_reutilizada_varias_asignaciones", await ref.observar(control, escenario))


# ── 3. Vanos que restan ───────────────────────────────────────────────────────────────────────────────


async def test_vanos_que_restan(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Un muro de 10 m, dos caras y 2.60 m: sin vanos, con una puerta 0.90 × 2.10 y con la ventana 1.20 × 1.20 (cada vano resta por las dos caras)."""
    a = await _actividades(escenario, {"VAN-MURO": "m2"})
    plano = await _plano(control, escenario)
    muro = await _trazar(control, plano, "LINESTRING(0 0, 10 0)", _enlace(a["VAN-MURO"], "longitud", {"modo": "area", "mide": "cara2", "alt": 2.6}), grosor_m="0.15", alineacion="centro")
    pasos = {"sin_vanos": await ref.observar(control, escenario)}
    r = await control.post(f"{API}/trazos/{muro}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "posicion_m": "2"})
    assert r.status_code == 201, r.text
    pasos["con_puerta"] = await ref.observar(control, escenario)
    r = await control.post(f"{API}/trazos/{muro}/vanos", json={"clave": "V-01", "tipo": "ventana", "ancho_m": "1.2", "alto_m": "1.2", "antepecho_m": "0.9", "posicion_m": "7"})
    assert r.status_code == 201, r.text
    pasos["con_puerta_y_ventana"] = await ref.observar(control, escenario)
    ref.verificar("03_vanos_que_restan", pasos)
