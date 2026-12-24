"""Lo que miden las capas de acabado (A1e) contra Postgres real, sobre la casa de `casa_de_capas`: los números de cada concepto en su partida."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, Casa, ok, partida
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

TRES = ["Repello", "Fina", "Pintura Titan"]
BASE = {
    ("ALB-01010", "ALBAÑILERÍAS PB"): 246.60, ("ACA-01010", "ALBAÑILERÍAS PB"): 246.60,
    ("ALB-01012", "ALBAÑILERÍAS PB"): 32.88, ("ACA-01020", "ALBAÑILERÍAS PB"): 32.88,
    ("ACA-03025", "PINTURA PB"): 279.48,
    ("ALB-01010", "ALBAÑILERÍAS PA"): 246.60, ("ACA-01010", "ALBAÑILERÍAS PA"): 246.60, ("ACA-03025", "PINTURA PA"): 246.60,
    ("ALB-01210", "ALBAÑILERÍAS PB"): 139.80, ("ALB-01212", "ALBAÑILERÍA AZ"): 190.642,
    ("ACA-20011", "OBRA GRIS FACHADA"): 139.80, ("ACA-20020", "OBRA GRIS FACHADA"): 190.642,
    ("ACA-03047", "PINTURA FACHADA"): 330.442,
}


async def _casa(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], **losas: str) -> Casa:
    casa = Casa(control, escenario, presupuesto)
    await casa.preparar(**losas)
    casa.plantilla = await casa.artefacto("Acabados completos", TRES, TRES)
    return casa


async def test_la_casa(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    medido = await casa.cantidades()
    print(medido)
    ficha = await ok(await control.get(f"{API}/trazos/{casa.muros[('pb', 0)]}/muro/capas"))
    print(ficha["avisos"], [(x["lado"], x["cara"], x["da_a"]) for x in ficha["lados"]])
    assert medido == pytest.approx(BASE, abs=0.011)


async def _cambia(casa: Casa, **esperado: dict[tuple[str, str], float]) -> None:
    """La casa queda como la base salvo lo que se dice (``esperado['mas']``: concepto y rama → cantidad nueva)."""
    assert await casa.cantidades() == pytest.approx({**BASE, **esperado["mas"]}, abs=0.011)


PB, PA, AZ = "ALBAÑILERÍAS PB", "ALBAÑILERÍAS PA", "ALBAÑILERÍA AZ"


def _par(rama: str, a: str, b: str, valor: float) -> dict[tuple[str, str], float]:
    return {(a, rama): valor, (b, rama): valor}


async def test_una_puerta_y_dos_ventanas_quitan_sus_m2_donde_caen(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()

    async def vano(muro: tuple[str, int], tipo: str, ancho: str, alto: str, antepecho: str) -> str:
        cuerpo = {"clave": "X-01", "tipo": tipo, "ancho_m": ancho, "alto_m": alto, "antepecho_m": antepecho, "posicion_m": "2"}
        return str((await ok(await control.post(f"{API}/trazos/{casa.muros[muro]}/vanos", json=cuerpo), 201))["vano_id"])

    puerta = await vano(("pb", 6), "puerta", "0.9", "2.1", "0")
    await _cambia(casa, mas={**_par(PB, "ALB-01010", "ACA-01010", 242.82), ("ACA-03025", "PINTURA PB"): 279.48 - 3.78})
    await ok(await control.delete(f"{API}/vanos/{puerta}"))

    ventana = await vano(("pb", 2), "ventana", "1.5", "1.2", "2.4")
    await _cambia(
        casa,
        mas={
            **_par(PB, "ALB-01010", "ACA-01010", 245.70), **_par(PB, "ALB-01012", "ACA-01020", 31.98), ("ACA-03025", "PINTURA PB"): 279.48 - 1.8,
            ("ALB-01210", PB): 138.90, ("ACA-20011", "OBRA GRIS FACHADA"): 138.90, ("ALB-01212", AZ): 189.742, ("ACA-20020", "OBRA GRIS FACHADA"): 189.742,
            ("ACA-03047", "PINTURA FACHADA"): 330.442 - 1.8,
        },
    )
    await ok(await control.delete(f"{API}/vanos/{ventana}"))

    await vano(("pa", 0), "ventana", "1.5", "1.2", "0.9")
    await _cambia(
        casa,
        mas={
            **_par(PA, "ALB-01010", "ACA-01010", 246.60 - 1.8), ("ACA-03025", "PINTURA PA"): 246.60 - 1.8, ("ALB-01212", AZ): 188.842,
            ("ACA-20020", "OBRA GRIS FACHADA"): 188.842, ("ACA-03047", "PINTURA FACHADA"): 330.442 - 1.8,
        },
    )


async def test_con_losas_de_20_la_fachada_sube_con_el_canto(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto, espesor_pb="0.20", espesor_pa="0.20")
    await casa.levantar()
    medido = await casa.cantidades()
    assert medido[("ALB-01212", AZ)] == pytest.approx(192.04, abs=0.011)
    assert medido[("ALB-01010", PA)] == pytest.approx(246.60, abs=0.011)


async def test_el_cubo_de_la_escalera_es_interior_y_se_mide_desde_abajo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    vacio = await ok(await control.post(f"{API}/planos/{casa.hoja['pa']}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True}), 201)
    await casa.losa("pa", vacio["id"], "POLYGON((0 -5, 2 -5, 2 -1, 0 -1, 0 -5))")
    medido = await casa.cantidades()
    assert medido[("ALB-01010", PA)] == pytest.approx(246.60 - 17.55, abs=0.011)
    assert medido[("ALB-01012", PA)] == pytest.approx(19.0125, abs=0.011)
    assert medido[("ACA-03025", "PINTURA PA")] == pytest.approx(248.0625, abs=0.011)
    assert medido[("ALB-01212", AZ)] == pytest.approx(190.642, abs=0.011)


async def test_el_azulejo_del_cuarto_y_el_revestimiento_no_se_pagan_dos_veces(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    bano = next(t for t in await ok(await control.get(f"{API}/tipos-de-espacio")) if t["clave"] == "bano")
    cuerpo = {k: bano[k] for k in ("nombre", "muro_cara_interior", "muro_cara_exterior", "piso", "plafon", "altura_libre_m")}
    cuerpo |= {"azulejo_concepto_id": casa.ids["ACA-02050"], "azulejo_altura_m": "2.1"}
    await ok(await control.put(f"{API}/tipos-de-espacio/{bano['id']}", json=cuerpo))
    recintos = (await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/recintos")))["recintos"]
    sur = next(r for r in recintos if r["centroide"][0] < 9 and r["centroide"][1] > -5)
    await ok(await control.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"firma": sur["firma"], "nombre": "Baño", "tipo": "bano"}), 201)
    await _cambia(
        casa,
        mas={("ACA-01010", PB): 189.06, ("ACA-03025", "PINTURA PB"): 221.94},
    )
    # Partir en la T los dos muros que pasan de largo no cambia lo que miden las capas. (Sin partir, el renglón de azulejo del cuarto solo ve el cuarto
    # al que la red asignó esa cara del tramo: es de antes de las capas, y por eso el número del azulejo se comprueba con los muros partidos.)
    for muro in (("pb", 5), ("pb", 6)):
        await ok(await control.post(f"{API}/red-de-muros/tramos/{casa.muros[muro]}/partir", json={"distancia_m": "5"}))
    await _cambia(casa, mas={("ACA-01010", PB): 189.06, ("ACA-03025", "PINTURA PB"): 221.94})
    azulejo = [x for x in await ok(await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio")) if x["acabado"] == "azulejo"]
    assert float(azulejo[0]["cantidad"]) == pytest.approx(57.54, abs=0.011)


async def test_el_revestimiento_de_la_fachada_quita_fina_y_pintura_pero_no_repello(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    actividad = (await partida_de_revestimiento(casa))
    await ok(
        await control.post(
            f"{API}/planos/{casa.hoja['pb']}/trazos",
            json={
                "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(2 -10.075, 5 -10.075)",
                "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": actividad, "conversion": {"modo": "area", "alt": 2.1}}],
                "revestimiento_muro_id": casa.muros[("pb", 0)], "revestimiento_cara": "fachada",
            },
        ),
        201,
    )
    await _cambia(casa, mas={("ACA-20011", "OBRA GRIS FACHADA"): 133.50, ("ACA-03047", "PINTURA FACHADA"): 330.442 - 6.3})


async def partida_de_revestimiento(casa: Casa) -> str:
    await partida(casa.e, casa.presupuesto, 1, "REVESTIMIENTOS", ["REV-01"], casa.ids)
    fila = await _sql("select id from actividad where obra_id = :o and concepto_id = :c", o=str(casa.e.obra_id), c=casa.ids["REV-01"])
    return str(fila[0]["id"])


async def test_el_pretil_de_azotea_lleva_interior_hacia_la_azotea_y_fachada_fuera(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    pretil = await casa.artefacto("Pretil", ["Repello", "Fina exterior", "Pintura exterior"], TRES, ubicacion="pretil", altura_m="1.2")
    azotea = (await ok(await control.get(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo")))["niveles"][-1]
    casa.nivel[5] = azotea["id"]
    muro = await casa.muro("az", (0, -12), (9, -12), nivel=5, plantilla=pretil)
    medido = await casa.cantidades()
    assert medido == pytest.approx(
        {
            ("ALB-01010", AZ): 10.80, ("ACA-20012", AZ): 10.80, ("ACA-03047", "PINTURA AZ"): 10.80,
            ("ALB-01212", AZ): 10.80, ("ACA-20020", "OBRA GRIS FACHADA"): 10.80, ("ACA-03047", "PINTURA FACHADA"): 10.80,
        },
        abs=0.011,
    ), (await ok(await control.get(f"{API}/trazos/{muro}/muro/capas")))


async def test_un_artefacto_sin_capas_no_cambia_nada(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    casa.plantilla = await casa.artefacto("Sin acabados", [], [])
    await casa.levantar()
    assert await casa.cantidades() == {}


async def test_el_muro_del_tipo_de_espacio_deja_de_contar_en_las_caras_con_capas(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    bano = next(t for t in await ok(await control.get(f"{API}/tipos-de-espacio")) if t["clave"] == "bano")
    cuerpo = {k: bano[k] for k in ("nombre", "muro_cara_interior", "muro_cara_exterior", "piso", "plafon", "altura_libre_m")}
    cuerpo |= {"muro_concepto_id": casa.ids["ACA-05010"], "azulejo_concepto_id": casa.ids["ACA-02050"], "azulejo_altura_m": "2.1"}
    await ok(await control.put(f"{API}/tipos-de-espacio/{bano['id']}", json=cuerpo))
    recintos = (await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/recintos")))["recintos"]
    sur = next(r for r in recintos if r["centroide"][0] < 9 and r["centroide"][1] > -5)
    await ok(await control.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"firma": sur["firma"], "nombre": "Baño", "tipo": "bano"}), 201)
    lineas = {x["acabado"]: x for x in await ok(await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio"))}
    assert float(lineas["muro"]["cantidad"]) == 0 and "capas" in lineas["muro"]["aviso"]
    assert float(lineas["azulejo"]["cantidad"]) > 0


async def test_el_costo_del_artefacto_suma_sus_capas_por_cara(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    sin_capas = await casa.artefacto("Sin acabados", [], [])

    async def capas(ubicacion: str) -> set[tuple[str, str, str, float, float]]:
        ident = await casa.artefacto(f"Costo {ubicacion}", TRES, TRES, ubicacion=ubicacion, altura_m="3")
        guardada = next(x for x in await ok(await control.get(f"{API}/muro-plantillas")) if x["id"] == ident)
        cuerpo = {k: v for k, v in guardada.items() if k in ("nombre", "tipo", "material", "ubicacion", "altura_m", "partes", "elementos", "capas")}
        r = await ok(await control.post(f"{API}/muro-artefacto/composicion", json={"plantilla": cuerpo, "largo_m": "6", "nivel": 1, "obra_id": str(escenario.obra_id)}))
        return {(x["lado"], x["cara"], x["concepto_clave"], float(x["cantidad"]), float(x["precio"] or 0)) for x in r["capas"]}

    # Interior: las dos caras interiores; 6 × 3 m, con el yeso cortado en 2.40 donde la capa lo trae por bandas.
    interior = await capas("interior")
    assert {(x[0], x[1]) for x in interior} == {("a", "interior"), ("b", "interior")}
    assert ("a", "interior", "ALB-01010", 18.0, 10.0) in interior
    assert {(x[0], x[1]) for x in await capas("barda")} == {("a", "fachada"), ("b", "fachada")}
    pretil = await capas("pretil")
    assert {(x[0], x[1]) for x in pretil} == {("a", "interior"), ("b", "fachada")}

    costos = {x["plantilla_id"]: x for x in (await ok(await control.get(f"{API}/muro-plantillas/costos", params={"plano_id": casa.hoja["pb"]})))["plantillas"]}
    assert float(costos[casa.plantilla]["total"]) > float(costos[sin_capas]["total"])


@pytest.mark.parametrize(
    "vacio, baja, sube, pintura",
    [
        ("POLYGON((11 -5, 13 -5, 13 -1, 11 -1, 11 -5))", 234.60, 13.00, 247.60),  # sobre el nivel 4
        ("POLYGON((7 -5, 9 -5, 9 -1, 7 -1, 7 -5))", 233.76, 13.321, 247.081),  # sobre el nivel 3, pegado al muro entre 3 y 4
    ],
)
async def test_un_vacio_junto_a_un_desnivel_mide_desde_la_planta_de_abajo_y_no_toca_lo_de_arriba(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], vacio: str, baja: float, sube: float, pintura: float
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    zona = await ok(await control.post(f"{API}/planos/{casa.hoja['pa']}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True}), 201)
    await casa.losa("pa", zona["id"], vacio)
    medido = await casa.cantidades()
    assert medido[("ALB-01010", PA)] == pytest.approx(baja, abs=0.011)
    assert medido[("ALB-01012", PA)] == pytest.approx(sube, abs=0.011)
    assert medido[("ACA-03025", "PINTURA PA")] == pytest.approx(pintura, abs=0.011)
    assert medido[("ALB-01212", AZ)] == pytest.approx(190.642, abs=0.011)


async def test_un_muro_suelto_en_el_cuarto_con_capas_de_un_lado_cuenta_el_otro_una_vez(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    casa.plantilla = await casa.artefacto("Sin acabados", [], [])
    await casa.levantar()
    suelto = await casa.muro("pb", (2, -3), (6, -3), nivel=1)
    bano = next(t for t in await ok(await control.get(f"{API}/tipos-de-espacio")) if t["clave"] == "bano")
    cuerpo = {k: bano[k] for k in ("nombre", "muro_cara_interior", "muro_cara_exterior", "piso", "plafon", "altura_libre_m")}
    await ok(await control.put(f"{API}/tipos-de-espacio/{bano['id']}", json=cuerpo | {"muro_concepto_id": casa.ids["ACA-05010"]}))
    recintos = (await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/recintos")))["recintos"]
    sur = next(r for r in recintos if r["centroide"][0] < 9 and r["centroide"][1] > -5)
    await ok(await control.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"firma": sur["firma"], "nombre": "Baño", "tipo": "bano"}), 201)

    async def del_cuarto() -> float:
        lineas = await ok(await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio"))
        return float(next(x for x in lineas if x["acabado"] == "muro")["cantidad"])

    sin_capas = await del_cuarto()
    repello = {"capa_id": casa.capas["Repello"]}
    await ok(await control.put(f"{API}/trazos/{suelto}/muro/capas", json={"lado": "a", "capas": [repello]}))
    assert await del_cuarto() == pytest.approx(sin_capas - 4 * 3, abs=0.011)


async def test_un_cuarto_cerrado_sin_losa_se_mide_como_fachada_y_se_avisa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    losas = await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/trazos"))
    derecha = max((f for f in losas["features"] if f["geometry"]["type"] == "Polygon"), key=lambda f: max(x for x, _ in f["geometry"]["coordinates"][0]))
    assert (await control.delete(f"{API}/trazos/{derecha['properties']['trazo_id']}")).status_code in (200, 204)
    await casa.levantar()
    ficha = await ok(await control.get(f"{API}/trazos/{casa.muros[('pb', 2)]}/muro/capas"))  # el muro oriente del cuarto sin losa
    destinos = {d["nombre"] for x in ficha["lados"] for d in x["da_a"]}
    assert destinos == {"la calle", "un espacio cerrado sin losa"}, ficha
    assert any("cerrado sin losa" in a for a in ficha["avisos"]), ficha["avisos"]
    con_losa = await ok(await control.get(f"{API}/trazos/{casa.muros[('pb', 5)]}/muro/capas"))
    assert con_losa["avisos"] == []


async def test_la_fachada_de_planta_baja_arranca_en_la_banqueta_de_cada_lado(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    muro = await casa.muro("pb", (20, 0), (24, 0), nivel=1)  # suelto, fuera de las losas
    for y, cota in ((-1, "-0.3"), (1, "0.2")):
        cuerpo = {"version_plano": 1, "fuente": "pdf", "geometria_wkt": f"POINT(22 {y})", "enlaces": []}
        punto = (await control.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json=cuerpo)).json()["trazo_id"]
        await ok(await control.put(f"{API}/trazos/{punto}/nivel-exterior", json={"cota_m": cota}))
    ficha = await ok(await control.get(f"{API}/trazos/{muro}/muro/capas"))
    m2 = {}
    for lado in ficha["lados"]:
        for r in lado["renglones"]:
            if r["clave"] in ("ALB-01210", "ALB-01212"):
                m2[(lado["lado"], r["clave"])] = float(r["m2"])
    # La cara A (arriba en el plano, y < 0) tiene la banqueta a −0.30; la B, el terreno a +0.20.
    assert m2 == pytest.approx({("a", "ALB-01210"): 12.0, ("a", "ALB-01212"): 1.2, ("b", "ALB-01210"): 11.2, ("b", "ALB-01212"): 0.0}, abs=0.011), ficha
