"""Las líneas principales de agua y drenaje (I2) por HTTP: se traza el recorrido y cuenta la línea que cubre su largo, una por planta.

Cada prueba es una regla: cuál cuenta, los tramos, la subida, la elección a mano, los recorridos que llegan a la línea y quitarla.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.conftest import Escenario
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
    costos,
    residente,
)
from tests.integracion.test_muebles_de_instalacion_endtoend import Obra
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    presupuesto,  # noqa: F401
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

# Lo que cubre cada línea, en metros.
AFR = ("IHD-02002", "IHD-02003", "IHD-02001")  # 27, 48 y 60 m
DRE = ("ISN-02003", "ISN-02001", "ISN-02002")  # 15, 24 y 30 m
LINEAS = ("LIN-AFR", "LIN-ACA", "LIN-DRE", "LIN-CIS", "LIN-TOM")


async def obra_con_lineas(
    c: httpx.AsyncClient, e: Escenario, presupuesto: dict[str, Any], *con_partida: str, catalogo: tuple[str, ...] = (), validar: tuple[str, ...] = ("LIN-AFR",)
) -> Obra:
    """``con_partida``: claves con su partida en la obra; ``catalogo``: claves que solo están en el catálogo."""
    obra = await Obra(c, e, presupuesto).armar(*(con_partida or AFR))
    for clave in catalogo:
        await obra.casa.concepto(clave, "pza")
    await obra.cargar()
    assert (await obra.validar(*validar)).status_code == 200
    return obra


async def del_plano(obra: Obra, plano: str | None = None) -> dict[str, dict[str, Any]]:
    """``trazo`` → lo colocado en la hoja."""
    return {x["trazo_id"]: x for x in await ok(await obra.c.get(f"{API}/planos/{plano or obra.plano}/artefactos"))}


async def linea(obra: Obra, trazo: str) -> dict[str, Any]:
    """Lo que la línea de ese tramo mide y cuenta."""
    [una] = (await del_plano(obra))[trazo]["lineas"]
    return una


def recta(largo: float, y: float = 0) -> str:
    return f"LINESTRING(0 {y}, {largo} {y})"


# -- Cargar y validar ---------------------------------------------------------------------------------------------------------------------------


async def test_cargar_muebles_tambien_da_de_alta_las_cinco_lineas_por_validar_y_repetirlo_no_toca_nada(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await Obra(control, escenario, presupuesto).armar(*AFR)
    for clave in ("ISN-02003", "IHD-02220"):
        await obra.casa.concepto(clave, "sal")
    r = await obra.cargar()
    creados = {x["nombre"] for x in r["creados"] if x["grupo"] == "Líneas principales"}
    assert creados == {"Línea principal de agua fría", "Línea principal de drenaje", "Toma domiciliaria"}
    # Las que no tienen ningún concepto en el catálogo se dicen.
    assert {"Línea principal de agua caliente", "Línea de cisterna a hidroneumático"} <= {x["mueble"] for x in r["omitidos"]}
    fria = obra.muebles["LIN-AFR"]
    assert (fria["forma"], fria["familia"], fria["validacion"], fria["clave"], fria["simbolo"]) == ("linea", "Líneas principales", "por_validar", None, "AF")
    [e] = fria["elementos"]
    assert (e["regla"], e["lugar"], e["servicio"], float(e["cantidad"]), e["recibe_recorridos"]) == ("por_largo", "donde_arranca", "hidraulica", 1, True)
    assert [(c["clave"], float(c["cubre_m"])) for c in e["conceptos"]] == [("IHD-02002", 27), ("IHD-02003", 48), ("IHD-02001", 60)]
    assert obra.muebles["LIN-DRE"]["elementos"][0]["recibe_recorridos"] is True
    assert obra.muebles["LIN-TOM"]["elementos"][0]["recibe_recorridos"] is False

    # Son datos que Control de obra puede corregir: repetir la carga no los regresa.
    e["conceptos"][0]["cubre_m"] = 30
    await ok(await control.put(f"{API}/artefactos/{fria['id']}", json={"nombre": fria["nombre"], "forma": "linea", "elementos": [e]}))
    otra = await ok(await costos.post(f"{API}/artefactos/muebles"), 201)
    assert otra["creados"] == []
    corregida = await ok(await control.get(f"{API}/artefactos/{fria['id']}"))
    assert float(corregida["elementos"][0]["conceptos"][0]["cubre_m"]) == 30
    assert (await obra.validar("LIN-AFR")).status_code == 200


async def test_los_metros_que_cubre_cada_concepto_son_de_la_regla_por_largo_y_van_en_piezas(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await Obra(control, escenario, presupuesto).armar(*AFR)
    pza, ml = await obra.casa.concepto("IHD-02003", "pza"), await obra.casa.concepto("EJ-TUBO", "ml")

    def cuerpo(nombre: str, **elemento: Any) -> dict[str, Any]:
        return {"nombre": nombre, "forma": elemento.pop("forma", "linea"), "elementos": [{"regla": "por_largo", "cantidad": 1, **elemento}]}

    for malo in (
        cuerpo("Sin metros", conceptos=[{"concepto_id": pza}]),
        cuerpo("Cero", conceptos=[{"concepto_id": pza, "cubre_m": 0}]),
        cuerpo("Metros de más", regla="por_metro", conceptos=[{"concepto_id": ml, "cubre_m": 10}]),
        cuerpo("Recibe sin largo", regla="por_metro", recibe_recorridos=True, conceptos=[{"concepto_id": ml}]),
        cuerpo("En un punto", forma="punto", conceptos=[{"concepto_id": pza, "cubre_m": 10}]),
        cuerpo("Media", cantidad=1.5, conceptos=[{"concepto_id": pza, "cubre_m": 10}]),
    ):
        r = await control.post(f"{API}/artefactos", json=malo)
        assert r.status_code == 422, (malo["nombre"], r.text)
    por_metro = await ok(await control.post(f"{API}/artefactos", json=cuerpo("En metros", conceptos=[{"concepto_id": ml, "cubre_m": 10}])), 201)
    r = await ok(await control.get(f"{API}/artefactos/{por_metro['id']}/revision"))
    assert any("EJ-TUBO" in b and "pieza o salida" in b for b in r["bloqueos"]), r


# -- Cuál cuenta --------------------------------------------------------------------------------------------------------------------------------


async def test_los_tramos_de_una_planta_suman_su_largo_y_cuenta_una_sola_linea_la_mas_corta_que_cubre(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    [uno] = await obra.colocar("LIN-AFR", recta(12))
    assert await obra.medido() == {"IHD-02002": 1}
    x = await linea(obra, uno["trazo_id"])
    assert (x["tramos"], x["largo_m"], x["clave"], x["cubre_m"], x["quedan_m"], x["faltan_m"], x["elegida"]) == (1, 12, "IHD-02002", 27, 15, 0, False)

    [dos] = await obra.colocar("LIN-AFR", recta(20, 3))
    assert await obra.medido() == {"IHD-02003": 1}  # 32 m: una, no una por tramo
    for t in (uno, dos):
        x = await linea(obra, t["trazo_id"])
        assert (x["tramos"], x["largo_m"], x["clave"], x["quedan_m"]) == (2, 32, "IHD-02003", 16)

    [tres] = await obra.colocar("LIN-AFR", recta(38, 6))  # 70 m: ninguna alcanza
    assert await obra.medido() == {"IHD-02001": 1}
    x = await linea(obra, tres["trazo_id"])
    assert (x["largo_m"], x["clave"], x["cubre_m"], x["faltan_m"], x["quedan_m"]) == (70, "IHD-02001", 60, 10, 0)
    assert (await control.delete(f"{API}/trazos/{tres['trazo_id']}")).status_code in (200, 204)
    assert await obra.medido() == {"IHD-02003": 1}


async def test_sin_partida_en_la_obra_gana_la_que_si_la_tiene_y_se_dice_cual_alcanzaba(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, "IHD-02003", catalogo=("IHD-02002", "IHD-02001"))
    await obra.colocar("LIN-AFR", recta(12))
    assert await obra.medido() == {"IHD-02003": 1}  # la de 27 m no tiene partida: cuenta la única que sí
    [dos] = await obra.colocar("LIN-AFR", recta(43, 3))  # 55 m
    x = await linea(obra, dos["trazo_id"])
    assert (x["clave"], x["faltan_m"], x["cuenta"]) == ("IHD-02003", 7, True)
    assert (x["otra"]["clave"], x["otra"]["cubre_m"]) == ("IHD-02001", 60) and "no tiene partida" in x["otra"]["texto"]
    assert await obra.medido() == {"IHD-02003": 1}  # los metros que faltan solo se dicen


async def test_si_ninguna_tiene_partida_sale_en_sin_sumar_la_mas_corta_que_cubre(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, "MSA-01010", catalogo=AFR)
    [uno] = await obra.colocar("LIN-AFR", recta(41))
    assert await obra.medido() == {}
    x = await linea(obra, uno["trazo_id"])
    assert (x["clave"], x["cuenta"]) == ("IHD-02003", False) and "no está en el presupuesto" in x["texto"]
    assert [(f["concepto"]["clave"], float(f["cantidad"])) for f in await obra.casa.sin_sumar(*AFR)] == [("IHD-02003", 1)]


async def test_la_subida_se_suma_al_largo_de_su_tramo_tambien_por_metro(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    [uno] = await obra.colocar("LIN-AFR", recta(26), subida_m=0.5)
    assert await obra.medido() == {"IHD-02002": 1}
    r = await ok(await control.put(f"{API}/artefactos-colocados/{uno['id']}", json={"subida_m": 3}))
    assert r["subida_m"] == 3
    assert await obra.medido() == {"IHD-02003": 1}
    assert (await linea(obra, uno["trazo_id"]))["largo_m"] == 29
    for mala in (-1, 31):
        assert (await control.put(f"{API}/artefactos-colocados/{uno['id']}", json={"subida_m": mala})).status_code == 422

    ml = await obra.casa.concepto("EJ-TUBO", "ml")
    await obra.casa.arbol((("PLANTA BAJA", ("INSTALACIONES",), "EJ-TUBO", "ml"),))
    cuerpo = {"nombre": "Bajada", "forma": "linea", "clave": "BAJ", "elementos": [{"regla": "por_metro", "cantidad": 1, "conceptos": [{"concepto_id": ml}]}]}
    baj = await ok(await control.post(f"{API}/artefactos", json=cuerpo), 201)
    await ok(await control.post(f"{API}/artefactos/{baj['id']}/validacion", json={"aceptar_avisos": True}))
    obra.muebles["BAJ"] = baj
    await obra.colocar("BAJ", recta(5, 20), subida_m=2.5)
    assert (await obra.medido())["EJ-TUBO"] == 7.5


async def test_un_tramo_apagado_no_suma_y_cada_planta_es_su_propia_linea(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    [uno] = await obra.colocar("LIN-AFR", recta(12))
    [dos] = await obra.colocar("LIN-AFR", recta(20, 3))
    uid = obra.muebles["LIN-AFR"]["elementos"][0]["uid"]
    await ok(await control.put(f"{API}/artefactos-colocados/{dos['id']}", json={"opciones": {uid: {"va": False}}}))
    assert await obra.medido() == {"IHD-02002": 1}
    assert (await linea(obra, uno["trazo_id"]))["largo_m"] == 12

    # Otra hoja de la misma planta es la misma línea; una de otra planta es otra.
    from tests.integracion.conftest import nivel_de_la_hoja
    from tests.integracion.test_zapata_corrida_endtoend import _calibrar

    planta = (await _sql("select nivel_de_obra_id from plano where id = :p", p=obra.plano))[0]["nivel_de_obra_id"]
    hojas = []
    for nombre, misma in (("Instalaciones", True), ("Azotea", False)):
        hoja = (await ok(await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": "e2e/h.pdf"}), 201))["id"]
        if misma:
            await ok(await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": str(planta)}))
        else:
            await nivel_de_la_hoja(hoja)
        await _calibrar(control, hoja)
        hojas.append(hoja)
    original = obra.plano
    obra.plano = hojas[0]
    [otra_hoja] = await obra.colocar("LIN-AFR", recta(20))
    assert (await linea(obra, otra_hoja["trazo_id"]))["largo_m"] == 32
    assert await obra.medido() == {"IHD-02003": 1}
    obra.plano = hojas[1]
    [otra_planta] = await obra.colocar("LIN-AFR", recta(10))
    assert (await linea(obra, otra_planta["trazo_id"]))["largo_m"] == 10
    obra.plano = original
    assert await obra.medido() == {"IHD-02003": 1, "IHD-02002": 1}


async def test_la_eleccion_a_mano_es_de_toda_la_linea_y_un_tramo_nuevo_la_hereda(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    [uno] = await obra.colocar("LIN-AFR", recta(12))
    [dos] = await obra.colocar("LIN-AFR", recta(10, 3))
    e = obra.muebles["LIN-AFR"]["elementos"][0]
    sesenta = next(c["concepto_id"] for c in e["conceptos"] if c["clave"] == "IHD-02001")
    r = await ok(await control.put(f"{API}/artefactos-colocados/{dos['id']}", json={"opciones": {e["uid"]: {"concepto_id": sesenta}}}))
    assert r["opciones"] == {e["uid"]: {"va": None, "concepto_id": sesenta}}
    assert await obra.medido() == {"IHD-02001": 1}
    assert (await del_plano(obra))[uno["trazo_id"]]["opciones"][e["uid"]]["concepto_id"] == sesenta
    assert (await linea(obra, uno["trazo_id"]))["elegida"] is True
    [tres] = await obra.colocar("LIN-AFR", recta(3, 6))
    assert tres["opciones"][e["uid"]]["concepto_id"] == sesenta
    # Aunque no cubra, la fijada manda y se dice lo que falta.
    cortos = next(c["concepto_id"] for c in e["conceptos"] if c["clave"] == "IHD-02002")
    await ok(await control.put(f"{API}/artefactos-colocados/{uno['id']}", json={"opciones": {e["uid"]: {"concepto_id": cortos}}}))
    [cuatro] = await obra.colocar("LIN-AFR", recta(10, 9))
    assert await obra.medido() == {"IHD-02002": 1}
    assert (await linea(obra, cuatro["trazo_id"]))["faltan_m"] == 8
    # Volver a «la que cubra el largo» también es de toda la línea.
    await ok(await control.put(f"{API}/artefactos-colocados/{tres['id']}", json={"opciones": {}}))
    assert await obra.medido() == {"IHD-02003": 1}
    assert all(x["opciones"] == {} for x in (await del_plano(obra)).values())


async def test_donde_cuenta_responde_lo_mismo_desde_cualquier_tramo(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    trazos = [(await obra.colocar("LIN-AFR", recta(20, y)))[0]["trazo_id"] for y in (0, 3)]
    respuestas = [await ok(await control.get(f"{API}/obras/{escenario.obra_id}/donde-cuenta/{t}")) for t in trazos]
    assert respuestas[0] == respuestas[1]
    assert [(f["clave"], f["cuenta"]) for f in respuestas[0]["renglones"]] == [("IHD-02003", True)]


async def test_el_costo_de_una_linea_es_por_linea_y_no_por_metro(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    ml = await obra.casa.concepto("EJ-TUBO", "ml")
    await obra.casa.arbol((("PLANTA BAJA", ("INSTALACIONES",), "EJ-TUBO", "ml"),))
    fria = obra.muebles["LIN-AFR"]["id"]
    suyos = {x["artefacto_id"]: x for x in await ok(await costos.get(f"{API}/artefactos/costos?obra_id={escenario.obra_id}"))}
    x = suyos[fria]
    assert x["por"] == "por línea de hasta 27 m" and float(x["costo"]) == 100 and x["elementos"][0]["por_linea"] is True
    mixta = {
        "nombre": "Línea con cinta", "forma": "linea",
        "elementos": [
            {"regla": "por_largo", "cantidad": 1, "conceptos": [{"concepto_id": obra.casa.ids["IHD-02003"], "cubre_m": 48}]},
            {"nombre": "Cinta", "regla": "por_metro", "cantidad": 1, "conceptos": [{"concepto_id": ml}]},
        ],
    }
    m = await ok(await control.post(f"{API}/artefactos", json=mixta), 201)
    x = {x["artefacto_id"]: x for x in await ok(await costos.get(f"{API}/artefactos/costos?obra_id={escenario.obra_id}"))}[m["id"]]
    assert x["por"].startswith("por metro") and float(x["costo"]) == 100  # solo la cinta
    assert any("por línea" in a and "IHD-02003" in a for a in x["avisos"]), x["avisos"]


async def test_mientras_se_traza_se_dice_cuanto_va_la_linea_de_la_hoja_y_hasta_donde_cubre_cada_una(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    ruta = f"{API}/artefactos/{obra.muebles['LIN-AFR']['id']}/alcance?plano_id={obra.plano}"
    [antes] = (await ok(await control.get(ruta)))["conceptos"]
    assert (antes["linea"]["largo_m"], antes["linea"]["tramos"]) == (0, 0)
    assert [(o["clave"], o["cubre_m"]) for o in antes["linea"]["opciones"]] == [("IHD-02002", 27), ("IHD-02003", 48), ("IHD-02001", 60)]
    [uno] = await obra.colocar("LIN-AFR", recta(30))
    [despues] = (await ok(await control.get(ruta)))["conceptos"]
    assert (despues["linea"]["largo_m"], despues["linea"]["tramos"], despues["clave"]) == (30, 1, "IHD-02003")
    e = obra.muebles["LIN-AFR"]["elementos"][0]
    corta = next(c["concepto_id"] for c in e["conceptos"] if c["clave"] == "IHD-02002")
    await ok(await control.put(f"{API}/artefactos-colocados/{uno['id']}", json={"opciones": {e["uid"]: {"concepto_id": corta}}}))
    [fijada] = (await ok(await control.get(ruta)))["conceptos"]
    assert [(o["clave"], o["cubre_m"]) for o in fijada["linea"]["opciones"]] == [("IHD-02002", 27)]


async def test_una_linea_sobre_un_recorrido_ya_dibujado_lo_deja_de_contar_como_recorrido(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto)
    trazo = await _trazo(control, obra.plano, recta(30))
    zona = f"{API}/zonas-de-losa/{obra.zona}/instalaciones-hidrosanitarias"
    await ok(await control.post(zona, json={"elemento_clave": "REC-HID", "trazo_id": trazo, "diametro_mm": 13, "material": "cpvc"}), 201)
    cuerpo = {"artefacto_id": obra.muebles["LIN-AFR"]["id"]}
    r = await control.put(f"{API}/trazos/{trazo}/artefacto", json=cuerpo)
    assert r.status_code == 409 and "recorrido" in r.json()["detail"], r.text
    r = await residente.put(f"{API}/trazos/{trazo}/artefacto", json={**cuerpo, "reemplazar": True})
    assert r.status_code == 403 and "Control de obra" in r.json()["detail"], r.text
    assert len(await ok(await control.get(zona))) == 1
    await ok(await control.put(f"{API}/trazos/{trazo}/artefacto", json={**cuerpo, "reemplazar": True}))
    assert await ok(await control.get(zona)) == []
    assert await obra.medido() == {"IHD-02003": 1}
