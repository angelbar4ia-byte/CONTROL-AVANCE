"""Las láminas de acabados (ACA) e instalaciones (ELE, HID, SAN) contra Postgres real: cada m² es el que ya miden las capas y los acabados de espacio,
cada metro es el del cálculo de la zona y cada pieza la que está puesta; lo que no hay se dice. Trazar la casa al revés no cambia nada."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from obractrl.adapters.api.casos_uso import _medidor_de_capas
from tests.integracion.casa_de_capas import API, Casa, ok
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_capas_de_muro_endtoend import _casa
from tests.integracion.test_lineas_principales_endtoend import AFR, obra_con_lineas
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    control,
    costos,
    residente,
)
from tests.integracion.test_muebles_de_instalacion_endtoend import Obra, _salida
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    presupuesto,  # noqa: F401
)

CENTIESIMA = Decimal("0.02")


def _d(valor: Any) -> Decimal:
    return Decimal(str(valor))


async def _laminas(c: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    return await ok(await c.get(f"{API}/planos/{plano}/laminas"))


async def _calibrar(c: httpx.AsyncClient, plano: str) -> None:
    await ok(await c.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"}))


async def _con_cuartos(c: httpx.AsyncClient, casa: Casa) -> None:
    """La planta baja con sus dos cuartos (un baño con azulejo y una recámara) y piso y techo en sus tipos."""
    await _calibrar(c, casa.hoja["pb"])
    tipos = {t["clave"]: t for t in await ok(await c.get(f"{API}/tipos-de-espacio"))}
    for clave, cambios in (
        ("bano", {"piso_concepto_id": casa.ids["ACA-02050"], "plafon_concepto_id": casa.ids["ACA-05010"], "azulejo_concepto_id": casa.ids["ACA-02050"], "azulejo_altura_m": "2.1"}),
        ("recamara", {"piso_concepto_id": casa.ids["ACA-05010"], "plafon_concepto_id": casa.ids["ACA-05010"]}),
    ):
        t = tipos[clave]
        cuerpo = {k: t[k] for k in ("nombre", "muro_cara_interior", "muro_cara_exterior", "azulejo_altura_m", "piso", "plafon", "altura_libre_m")} | cambios
        await ok(await c.put(f"{API}/tipos-de-espacio/{t['id']}", json=cuerpo))
    vista = await ok(await c.get(f"{API}/planos/{casa.hoja['pb']}/recintos", params={"version_plano": 1}))
    izquierdos = sorted((r for r in vista["recintos"] if r["centroide"][0] < 9), key=lambda r: r["centroide"][1])
    for r, nombre, tipo in zip(izquierdos, ("Recámara", "Baño"), ("recamara", "bano"), strict=True):
        await ok(await c.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"firma": r["firma"], "nombre": nombre, "tipo": tipo}), 201)


@pytest.mark.parametrize("al_reves", [False, True])
async def test_cada_m2_de_acabados_es_el_que_ya_mide_el_sistema(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], al_reves: bool
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar(al_reves=al_reves)
    await _con_cuartos(control, casa)
    aca = (await _laminas(control, casa.hoja["pb"]))["acabados"]
    assert aca["motivo"] is None

    # Capas: cada columna es la suma de los renglones de las fichas de los muros de la hoja.
    de_las_fichas: dict[str, Decimal] = {}
    for i in range(8):
        ficha = await ok(await control.get(f"{API}/trazos/{casa.muros[('pb', i)]}/muro/capas"))
        for lado in ficha["lados"]:
            for r in lado["renglones"]:
                de_las_fichas[r["nombre"]] = de_las_fichas.get(r["nombre"], Decimal(0)) + _d(r["m2"])
    total = dict(zip(aca["columnas"], aca["total"]["capas"], strict=True))
    assert set(total) >= set(de_las_fichas)
    for nombre, m2 in de_las_fichas.items():
        assert abs(_d(total[nombre]) - m2) <= CENTIESIMA * 8, nombre
    for i, columna in enumerate(aca["columnas"]):
        assert _d(aca["total"]["capas"][i]) == sum((_d(f["capas"][i]) for f in aca["filas"] if f["capas"][i] is not None), Decimal(0)), columna

    # Piso y techo: los de los acabados de espacio, cuarto por cuarto.
    lineas = await ok(await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio"))
    filas = {f["espacio"]: f for f in aca["filas"]}
    for nombre in ("Baño", "Recámara"):
        for acabado, campo in (("piso", "piso"), ("plafon", "techo")):
            suyas = [_d(x["cantidad"]) for x in lineas if x["espacio_nombre"] == nombre and x["acabado"] == acabado]
            assert suyas and _d(filas[nombre][campo]) == sum(suyas, Decimal(0))
    azulejo = sum((_d(x["cantidad"]) for x in lineas if x["espacio_nombre"] == "Baño" and x["acabado"] == "azulejo"), Decimal(0))
    assert _d(filas["Baño"]["capas"][aca["columnas"].index("Azulejo")]) == azulejo > 0
    assert filas["Fachada"]["piso"] is None

    # Pilas: en el baño las capas que no siguen debajo del azulejo quedan arriba de él; la recámara las lleva enteras.
    muros = {m["numero"]: m["capas"] for m in aca["muros"]}
    cuartos = {c["nombre"]: c for c in aca["cuartos"]}
    assert any("arriba de 2.10 m" in x for x in muros[cuartos["Baño"]["muro"]])
    assert any(x.endswith("hasta 2.10 m") for x in muros[cuartos["Baño"]["muro"]])
    assert not any("2.10" in x for x in muros[cuartos["Recámara"]["muro"]])
    # El mismo número es el mismo acabado: el techo es el mismo concepto en la recámara y en el baño.
    assert cuartos["Baño"]["techo"] == cuartos["Recámara"]["techo"] == 1
    assert any(c["fachada"] for c in aca["caras"]) and "Sin capturar: zoclo." in aca["notas"]
    # Las caras miran hacia afuera del muro, se haya trazado como se haya trazado: la fachada sur mira al sur.
    assert all(c["ny"] > 0 for c in aca["caras"] if c["fachada"] and abs(c["y1"]) < 0.2 and abs(c["y2"]) < 0.2)
    assert all(c["ny"] < 0 for c in aca["caras"] if c["fachada"] and abs(c["y1"] + 10) < 0.2 and abs(c["y2"] + 10) < 0.2)
    assert "precio" not in str(aca) and "importe" not in str(aca)


async def test_los_metros_y_las_piezas_de_instalaciones_son_los_del_calculo(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra: Obra = await obra_con_lineas(control, escenario, presupuesto, *AFR, "IHD-01040", "ISN-01040", "MSA-01010")
    await obra.origen("hidraulica", "POINT(9.5 1)")
    await obra.colocar("LIN-AFR", "LINESTRING(0 0, 20 0)")
    for punto in ("POINT(5 3)", "POINT(8 3)"):
        await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", punto, aparato="wc", con_mueble=True)
    await _salida(obra, "instalaciones-hidrosanitarias", "SAL-SAN", "POINT(5.2 3)", aparato="wc")

    d = await _laminas(control, obra.plano)
    inst = d["instalaciones"]
    assert inst["hay_gas"] is False and inst["electrica"]["motivo"] == "No hay salidas eléctricas ni ductos en esta hoja"
    hid = inst["hidraulica"]
    assert hid["motivo"] is None
    assert [m["piezas"] for m in hid["muebles"]] == [2] and hid["muebles"][0]["caliente"] is None and hid["muebles"][0]["fria"]

    calculo = (await obra.recorridos())["REC-HID"]
    ramales = [t for t in hid["tubos"] if not t["principal"]]
    assert abs(sum((_d(t["metros"]) for t in ramales), Decimal(0)) - sum((_d(r["medido"]) for r in calculo), Decimal(0))) <= CENTIESIMA
    [linea] = [t for t in hid["tubos"] if t["principal"]]
    assert linea["texto"].startswith("AF · ") and abs(_d(linea["metros"]) - 20) <= CENTIESIMA
    assert {t["clase"] for t in hid["tramos"]} == {"af"} and [o["letra"] for o in hid["origenes"]] == ["A"]
    assert "Haz la prueba de presión antes de tapar." in hid["notas"]
    san = inst["sanitaria"]
    assert san["motivo"] is None and san["muebles"][0]["desague"] and san["muebles"][0]["piezas"] == 1
    assert any(n.startswith("Sin desagüe trazado") for n in san["notas"])
    assert "precio" not in str(d) and "importe" not in str(d)


@pytest.mark.sin_escala
async def test_sin_escala_o_sin_nada_trazado_se_dice(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano = str((await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"])
    d = await _laminas(control, plano)
    assert d["motivo_sin_laminas"] == "Calibra la hoja primero"
    assert d["acabados"] is None and d["instalaciones"] is None
    await _calibrar(control, plano)
    d = await _laminas(control, plano)
    assert d["acabados"]["motivo"] == "No hay cuartos ni muros con acabados en esta hoja"
    assert [d["instalaciones"][s]["motivo"] for s in ("electrica", "hidraulica", "sanitaria")] == [
        "No hay salidas eléctricas ni ductos en esta hoja", "No hay muebles de agua ni tubería de agua en esta hoja", "No hay desagües ni drenaje en esta hoja",
    ]


@pytest.mark.parametrize("al_reves", [False, True])
async def test_un_muro_que_pasa_por_tres_cuartos_le_da_a_cada_uno_lo_suyo(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], al_reves: bool
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await _calibrar(control, casa.hoja["pb"])
    # El muro de x = 4 pasa de largo, sin partir, frente a tres cuartos por la derecha y a uno solo por la izquierda.
    muros = (
        ((4, -10), (4, 0)), ((0, -10), (9, -10)), ((9, -10), (9, 0)), ((9, 0), (0, 0)), ((0, 0), (0, -10)),
        ((4, -7), (9, -7)), ((4, -3), (9, -3)),
    )
    for a, b in muros:
        await casa.muro("pb", b if al_reves else a, a if al_reves else b, nivel=1)
    vista = await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/recintos", params={"version_plano": 1}))
    en_orden = sorted(vista["recintos"], key=lambda r: (r["centroide"][0] > 4, r["centroide"][1]))
    for r, nombre in zip(en_orden, ("Larga", "Uno", "Dos", "Tres"), strict=True):
        await ok(await control.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"firma": r["firma"], "nombre": nombre, "tipo": "recamara"}), 201)

    aca = (await _laminas(control, casa.hoja["pb"]))["acabados"]
    columna = aca["columnas"].index("Repello")
    m2 = {f["espacio"]: _d(f["capas"][columna]) for f in aca["filas"]}
    # Perímetro a paño de cada cuarto por 3 m de altura.
    esperado = {"Larga": (3.85 + 9.85) * 2 * 3, "Uno": (4.85 + 2.85) * 2 * 3, "Dos": (4.85 + 3.85) * 2 * 3, "Tres": (4.85 + 2.85) * 2 * 3}
    assert {k: float(m2[k]) for k in esperado} == pytest.approx(esperado, abs=0.03)
    de_los_muros = Decimal(0)
    for muro in (await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/red-de-muros", params={"version_plano": 1})))["tramos"]:
        ficha = await ok(await control.get(f"{API}/trazos/{muro['trazo_id']}/muro/capas"))
        de_los_muros += sum((_d(r["m2"]) for lado in ficha["lados"] for r in lado["renglones"] if r["nombre"] == "Repello"), Decimal(0))
    assert abs(_d(aca["total"]["capas"][columna]) - de_los_muros) <= CENTIESIMA * 8

    # Repartir por cuarto es solo para la lámina: sin pedirlo no se calcula, y los renglones son los mismos.
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with AsyncSession(motor) as sesion:
            obra_id = UUID(str(escenario.obra_id))
            sin = await _medidor_de_capas(sesion).muros(obra_id)
            con = await _medidor_de_capas(sesion).muros(obra_id, por_cuarto=True)
    finally:
        await motor.dispose()
    assert sin and all(m.cubierto == {} for m in sin)
    assert any(m.cubierto for m in con)
    assert {m.trazo_id: m.renglones for m in sin} == {m.trazo_id: m.renglones for m in con}
