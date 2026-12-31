"""El desagüe del mini split va en tubo de PVC HD de 1/2″ (migración 0242), por HTTP de punta a punta contra Postgres real: la salida suelta y el mueble, con origen y con línea principal; el
recorrido automático que toma el tubo de su salida y el diámetro puesto a mano que se respeta; y la migración sobre los recorridos que ya estaban guardados en 4″."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_lineas_principales_endtoend import DRE, obra_con_lineas
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
)
from tests.integracion.test_muebles_de_instalacion_endtoend import Obra, _obra, _salida
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    presupuesto,  # noqa: F401
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

RAIZ = Path(__file__).resolve().parents[3] / "database" / "migrations"
NOMBRE = "20260814000242_desague_del_mini_split.sql"
CLAVES = (
    "ISN-01130", "ISN-01131", "ISN-01132", "ISN-01133", "ISN-02130", "MSA-01180", "IEC-03010", "IEC-10140", "ISN-01030", "ISN-02030", "ISN-01040", "ISN-01041", "ISN-01042", "ISN-01043",
)
RUTA = "instalaciones-hidrosanitarias"


async def _casa(c: httpx.AsyncClient, e: Escenario, presupuesto: dict[str, Any], *, origen: str = "POINT(20 0)") -> Obra:
    obra = await _obra(c, e, presupuesto, *CLAVES)
    await obra.cargar()
    assert (await obra.validar("MUE-MSP")).status_code == 200
    await obra.origen("sanitaria", origen)
    return obra


async def _san(obra: Obra, punto: str, aparato: str = "mini_split") -> dict[str, Any]:
    return await _salida(obra, RUTA, "SAL-SAN", punto, aparato=aparato)


async def _recorridos(obra: Obra) -> dict[str, dict[str, Any]]:
    """``id`` → el recorrido sanitario guardado junto con lo que calcula."""
    guardados = {x["id"]: x for x in await ok(await obra.c.get(f"{API}/zonas-de-losa/{obra.zona}/{RUTA}")) if x["elemento_clave"] == "REC-SAN"}
    calculo = await ok(await obra.c.get(f"{API}/zonas-de-losa/{obra.zona}/{RUTA}/calculo"))
    return {i["id"]: {**guardados[i["id"]], **i["calculo"]} for i in calculo["instalaciones"] if i["id"] in guardados}


async def _el_de(obra: Obra, recorrido: str) -> dict[str, Any]:
    return (await _recorridos(obra))[recorrido]


def _resumen(r: dict[str, Any]) -> tuple[str, str, float, float]:
    [c] = r["conceptos"]
    return r["diametro"], c["concepto"]["clave"], round(r["resta_m"], 3), round(c["cantidad"], 3)


async def _mover(obra: Obra, trazo: str, dx: str, dy: str = "0") -> None:
    await ok(await obra.c.post(f"{API}/trazos/transformar", json={"trazo_ids": [trazo], "dx": dx, "dy": dy}))


async def _a_mano_en_la_ficha(obra: Obra, recorrido: dict[str, Any], diametro: str, *conectadas: str) -> None:
    cuerpo = {"elemento_clave": "REC-SAN", "trazo_id": recorrido["trazo_id"], "diametro": diametro, "salidas_conectadas": list(conectadas) or recorrido["salidas_conectadas"]}
    r = await obra.c.put(f"{API}/instalaciones-hidrosanitarias-de-zona/{recorrido['id']}", json=cuerpo)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(("punto", "medido", "exceso"), [("POINT(15 1.54)", 6.54, 0.54), ("POINT(10 5.85)", 15.85, 9.85), ("POINT(17 1)", 4.0, 0.0)])
async def test_la_salida_del_mini_split_trae_su_recorrido_de_media_y_solo_paga_lo_que_pasa_de_seis_metros(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], punto: str, medido: float, exceso: float
) -> None:
    obra = await _casa(control, escenario, presupuesto)
    salida = await _san(obra, punto)
    [r] = (await _recorridos(obra)).values()
    assert r["trazado"] == "auto" and r["salidas_conectadas"] == [salida["id"]] and r["medido_m"] == pytest.approx(medido)
    assert _resumen(r) == ("1/2", "EJ-877", 6.0, exceso) and r["material"]["nombre"] == "PVC HD"
    assert [(i["clave"], round(i["cantidad"], 4)) for i in r["insumos"]] == [("HID-00061", round(exceso / 6, 4))]


async def test_el_mueble_con_origen_lleva_el_mismo_tubo_que_la_salida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    obra = await _casa(control, escenario, presupuesto)
    [msp] = await obra.colocar("MUE-MSP", "POINT(10 5.85)")
    [r] = (await _recorridos(obra)).values()
    assert _resumen(r) == ("1/2", "EJ-877", 6.0, 9.85)
    # Un automático que quedó en 4″ toma el tubo del mueble al volver a trazarse.
    await _a_mano_en_la_ficha(obra, r, "4")
    assert _resumen(await _el_de(obra, r["id"]))[:3] == ("4", "EJ-875", 0.0)
    await _mover(obra, msp["trazo_id"], "1")
    assert _resumen(await _el_de(obra, r["id"])) == ("1/2", "EJ-877", 6.0, 8.85)


async def test_con_linea_principal_de_drenaje_el_mini_split_llega_a_ella_en_pvc_hd(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *DRE, *CLAVES, validar=("LIN-DRE", "MUE-MSP"))
    await obra.colocar("LIN-DRE", "LINESTRING(0 0, 30 0)")
    await obra.colocar("MUE-MSP", "POINT(5 7)")
    await _san(obra, "POINT(12 9.5)")
    assert sorted(_resumen(r) for r in (await _recorridos(obra)).values()) == [("1/2", "EJ-877", 6.0, 1.0), ("1/2", "EJ-877", 6.0, 3.5)]


async def test_al_cambiar_de_aparato_el_automatico_toma_el_tubo_de_su_salida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    obra = await _casa(control, escenario, presupuesto)
    salida = await _san(obra, "POINT(10 5.85)", "lavamanos")
    [r] = (await _recorridos(obra)).values()
    assert _resumen(r) == ("2", "EJ-873", 2.0, 13.85)

    async def aparato(nombre: str) -> tuple[str, str, float, float]:
        cuerpo = {"elemento_clave": "SAL-SAN", "trazo_id": salida["trazo_id"], "aparato": nombre}
        await ok(await obra.c.put(f"{API}/instalaciones-hidrosanitarias-de-zona/{salida['id']}", json=cuerpo))
        return _resumen(await _el_de(obra, r["id"]))

    assert await aparato("mini_split") == ("1/2", "EJ-877", 6.0, 9.85)
    assert await aparato("lavamanos") == ("2", "EJ-873", 2.0, 13.85)
    assert await aparato("mini_split") == ("1/2", "EJ-877", 6.0, 9.85)
    assert await aparato("wc") == ("4", "EJ-875", 3.0, 12.85)


async def test_el_diametro_puesto_a_mano_del_mismo_material_se_respeta_y_el_recorrido_a_mano_no_se_toca(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _casa(control, escenario, presupuesto)
    salida = await _san(obra, "POINT(10 5.85)")
    [r] = (await _recorridos(obra)).values()
    await _a_mano_en_la_ficha(obra, r, "3/4")
    await _mover(obra, salida["trazo_id"], "1")
    r = await _el_de(obra, r["id"])
    assert r["trazado"] == "auto" and _resumen(r) == ("3/4", "EJ-878", 6.0, 8.85) and r["insumos"] == []
    assert "El catálogo no trae tubo de PVC HD de 3/4″: falta darlo de alta." in r["advertencias"]
    # A mano (vértices) y en 4″: lo eligió quien lo trazó. No resta el PVC HD y el aviso lo dice.
    await ok(await obra.c.put(f"{API}/recorridos-de-instalacion/{r['id']}/vertices", json={"vertices": [[11, 5.85], [11, 0], [20, 0]]}))
    await _a_mano_en_la_ficha(obra, await _el_de(obra, r["id"]), "4")
    await _mover(obra, salida["trazo_id"], "1")
    r = await _el_de(obra, r["id"])
    assert r["trazado"] == "manual" and _resumen(r) == ("4", "EJ-875", 0.0, 14.85) and any("otro material" in a for a in r["advertencias"])
    # «Volver a trazar» lo vuelve automático y entonces toma el de su salida.
    await ok(await obra.c.post(f"{API}/recorridos-de-instalacion/{r['id']}/volver-a-trazar", json={}))
    r = await _el_de(obra, r["id"])
    assert r["trazado"] == "auto" and _resumen(r)[:3] == ("1/2", "EJ-877", 6.0)


async def test_un_automatico_que_tambien_alimenta_otra_salida_de_su_material_no_cambia(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _casa(control, escenario, presupuesto)
    mini = await _san(obra, "POINT(10 5.85)")
    otra = await _salida(obra, RUTA, "SAL-SAN", "POINT(12 9)", aparato="lavamanos", autotrazar=False)
    [r] = (await _recorridos(obra)).values()
    await _a_mano_en_la_ficha(obra, r, "4", mini["id"], otra["id"])
    await _mover(obra, mini["trazo_id"], "1")
    assert _resumen(await _el_de(obra, r["id"])) == ("4", "EJ-875", 2.0, 12.85)


def _psql(*args: str) -> str:
    dsn = (DATABASE_URL_ADMIN or "").replace("postgresql+asyncpg://", "postgresql://")
    r = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-t", "-A", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


async def test_la_migracion_pasa_a_media_solo_los_automaticos_de_4_que_alimentan_nada_mas_mini_splits(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _casa(control, escenario, presupuesto)

    async def nuevo(antes: set[str]) -> str:
        [r] = set(await _recorridos(obra)) - antes
        return r

    ids: dict[str, str] = {}
    for caso, punto, aparato in (
        ("suelta", "POINT(1 20)", "mini_split"), ("a_mano", "POINT(2 20)", "mini_split"), ("mixta", "POINT(3 20)", "mini_split"), ("wc", "POINT(4 20)", "wc"),
    ):
        antes = set(await _recorridos(obra))
        await _san(obra, punto, aparato)
        ids[caso] = await nuevo(antes)
    for caso, punto in (("mueble", "POINT(5 20)"), ("mueble_mixto", "POINT(6 20)")):
        antes = set(await _recorridos(obra))
        await obra.colocar("MUE-MSP", punto)
        ids[caso] = await nuevo(antes)
    for caso, punto in (("mixta", "POINT(7 20)"), ("mueble_mixto", "POINT(8 20)")):
        otra = await _salida(obra, RUTA, "SAL-SAN", punto, aparato="lavamanos", autotrazar=False)
        r = await _el_de(obra, ids[caso])
        await _a_mano_en_la_ficha(obra, r, r["diametro"], *r["salidas_conectadas"], otra["id"])
    # Como se guardaban antes: en 4″.
    await _sql("update instalacion_hidrosanitaria_zona set diametro = '4' where id = any(cast(:i as uuid[]))", i=list(ids.values()))
    await _sql("update instalacion_hidrosanitaria_zona set trazado = 'manual' where id = :i", i=ids["a_mano"])

    async def diametros() -> dict[str, str]:
        guardados = await _recorridos(obra)
        return {caso: guardados[i]["diametro"] for caso, i in ids.items()}

    for _ in range(2):  # se puede correr dos veces
        _psql("-f", str(RAIZ / NOMBRE))
        assert await diametros() == {"suelta": "1/2", "mueble": "1/2", "a_mano": "4", "mixta": "4", "wc": "4", "mueble_mixto": "4"}
    assert _resumen(await _el_de(obra, ids["suelta"]))[:3] == ("1/2", "EJ-877", 6.0)
    # La baja regresa a 4″ los de PVC HD y vuelve a la restricción de antes. Se prueba dentro de una transacción que se deshace.
    baja = (RAIZ / "down" / NOMBRE).read_text()
    quedan = _psql("-c", f"begin; {baja} select count(*) from instalacion_hidrosanitaria_zona where elemento_clave = 'REC-SAN' and diametro in ('1/2', '3/4'); rollback;")
    assert quedan == "0"
