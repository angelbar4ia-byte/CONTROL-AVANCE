"""A1f: en una casa de dos plantas con los capítulos reales, cada puerta, ventana, mueble, salida y acabado cae en su partida (por HTTP, contra Postgres real)."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from obractrl.application.casos_uso.tomas_de_elemento import SincronizarTomas
from obractrl.domain.cuantificacion.donde_se_paran_las_salidas import (
    CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE,
)
from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

CLAVES = ("CAN-01", "CAR-02020", "MSA-01010", "IEC-01010", "IEC-01210", "ACA-02010", "ACA-02050")


async def _casa(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> CasaDePartidas:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    return casa


async def _todo(casa: CasaDePartidas) -> dict[str, Any]:
    espacios = await casa.bano()
    vanos = await casa.puertas_y_ventanas()
    await casa.pieza("pb", "MSA-01010", (2, -6))
    await casa.pieza("pa", "MSA-01010", (2, -6), (4, -6))
    await casa.pieza("pb", "IEC-01010", (1, -1), (3, -1), (5, -1), (7, -7), (11, -2), (11, -8))
    await casa.pieza("pa", "IEC-01010", (2, -2), (6, -2), (11, -2))
    return {"espacios": espacios, **vanos}


async def test_cada_cosa_en_su_partida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await _todo(casa)
    assert await casa.por_partida(*CLAVES) == pytest.approx(
        {
            "CANCELERÍA PB|CAN-01": 1, "CANCELERÍA PA|CAN-01": 2,
            # La única partida de las puertas cuenta aunque su rama diga PB.
            "CARPINTERÍA PUERTAS|CAR-02020": 5,
            "HIDRO-SANITARIOS|MSA-01010": 3,
            # La tubería va donde se para su muro: la de PB en cimentación y la de PA en el entrepiso, por la altura de la losa de abajo.
            "INSTALACIONES ELÉCTRICAS CIM|IEC-01010": 6, "ELÉCTRICA LOSA ENTREPISO 3.00|IEC-01010": 2, "ELÉCTRICA LOSA ENTREPISO 4.20|IEC-01010": 1,
            # 8.85 × 4.85 a paño.
            "ACABADOS PB|ACA-02010": 42.92, "ACABADOS PA|ACA-02010": 42.92,
            # 27.40 × 2.10 menos sus puertas (1.89 cada una) y ventanas (1.08).
            "ACABADOS PB|ACA-02050": 52.68, "ACABADOS PA|ACA-02050": 49.71,
        },
        abs=0.011,
    )
    assert await casa.sin_sumar(*CLAVES) == []


async def test_con_duda_se_pregunta_y_lo_elegido_vale_para_toda_la_planta(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.pieza("pb", "IEC-01210", (1, -1), (3, -1))
    # Ramas «LOSA INCLINADA» y «ENTREPISO 4.20», piezas bajo la losa 3.00: ninguna se elige sola.
    assert await casa.por_partida("IEC-01210") == {}
    filas = await casa.sin_sumar("IEC-01210")
    assert [(f["motivo"], f["nombre"], float(f["cantidad"])) for f in filas] == [("elige_su_partida", "2 piezas", 2.0)]
    assert "ELÉCTRICAS LOSA INCLINADA" in filas[0]["texto"] and "ELÉCTRICA LOSA ENTREPISO 4.20" in filas[0]["texto"]

    # La que sí dice su altura cae sola.
    await casa.pieza("pb", "IEC-01210", (11, -2))
    assert await casa.por_partida("IEC-01210") == {"ELÉCTRICA LOSA ENTREPISO 4.20|IEC-01210": 1}

    ruta = f"{API}/obras/{escenario.obra_id}/partidas-de-capa"
    por_elegir = (await ok(await control.get(ruta)))["por_elegir"]
    assert [(x["clave"], x["planta"], x["fachada"], x["que"], float(x["cantidad"]), x["unidad"]) for x in por_elegir] == [
        ("IEC-01210", "PLANTA BAJA", False, "2 piezas", 2.0, "pza")
    ]
    assert sorted(o["ruta"][-1] for o in por_elegir[0]["opciones"]) == ["ELÉCTRICA LOSA ENTREPISO 4.20", "ELÉCTRICAS LOSA INCLINADA"]

    cuerpo = {"concepto_id": casa.ids["IEC-01210"], "planta_id": casa.planta["pb"], "fachada": False, "nodo_id": casa.nodo["ELÉCTRICAS LOSA INCLINADA|IEC-01210"]}
    despues = await ok(await control.put(ruta, json=cuerpo))
    assert despues["por_elegir"] == []
    # Lo elegido manda en toda la planta, también en la que estaba bajo la 4.20.
    assert await casa.por_partida("IEC-01210") == {"ELÉCTRICAS LOSA INCLINADA|IEC-01210": 3}
    assert await casa.sin_sumar("IEC-01210") == []


async def test_lo_trazado_desde_una_partida_va_a_esa_partida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    desde = "ELÉCTRICA LOSA ENTREPISO 4.20|IEC-01010"
    await casa.pieza("pb", "IEC-01010", (1, -3), concepto_id=await casa.concepto("IEC-01010", "pza"), actividad_id=casa.actividad[desde])
    assert await casa.por_partida("IEC-01010") == {desde: 1}


async def _salidas(control: httpx.AsyncClient, casa: CasaDePartidas, ruta: str, salida: dict[str, str], sitios: tuple[tuple[int, str, str], ...]) -> dict[str, str]:
    """Coloca una salida en cada ``(nivel, hoja, punto)``. Devuelve ``{concepto: unidad}`` de lo que producen."""
    conceptos: dict[str, str] = {}
    for nivel, hoja, punto in sitios:
        trazo = (await ok(await control.post(f"{API}/planos/{casa.hoja[hoja]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": punto, "enlaces": []}), 201))["trazo_id"]
        await ok(await control.post(f"{API}/zonas-de-losa/{casa.nivel[nivel]}/{ruta}", json={**salida, "trazo_id": trazo}), 201)
        calculo = await ok(await control.get(f"{API}/zonas-de-losa/{casa.nivel[nivel]}/{ruta}/calculo"))
        conceptos |= {c["concepto"]["clave"]: c["unidad"] for g in calculo["por_espacio"] for c in g["conceptos"]}
    return conceptos


@pytest.mark.parametrize(
    ("ruta", "salida"),
    [
        ("instalaciones-electricas", {"elemento_clave": "SAL-ELE", "aparato": "contacto", "variante": "IEC-01011"}),
        ("instalaciones-hidrosanitarias", {"elemento_clave": "SAL-HID", "aparato": "lavamanos"}),
        ("instalaciones-hidrosanitarias", {"elemento_clave": "SAL-SAN", "aparato": "lavamanos"}),
        ("instalaciones-de-gas", {"elemento_clave": "SAL-GAS", "aparato": "estufa"}),
    ],
)
async def test_las_salidas_de_instalacion_llevan_su_tuberia_donde_se_para_el_muro_y_lo_demas_en_su_nivel(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], ruta: str, salida: dict[str, str]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    conceptos = await _salidas(control, casa, ruta, salida, ((1, "pb", "POINT(2 -2)"), (2, "pb", "POINT(11 -2)"), (3, "pa", "POINT(2 -3)"), (4, "pa", "POINT(11 -3)")))
    tuberias = {k: u for k, u in conceptos.items() if k in CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE}
    assert len(tuberias) == 1
    # Las ramas de Zafiro Plus: la tubería en cimentación y en los entrepisos (medida en «sal»); ranura, cableado, placa y mueble en cada planta.
    losas = (
        ("CIMENTACION", ("INSTALACIONES CIM",)), ("PLANTA BAJA", ("INSTALACIONES PB", "LOSA ENTREPISO 3.00")),
        ("PLANTA BAJA", ("INSTALACIONES PB", "LOSA ENTREPISO 4.20")),
    )
    muros = (("PLANTA BAJA", ("INSTALACIONES PB", "MUROS PB")), ("PLANTA ALTA", ("INSTALACIONES PA", "MUROS PA")))
    otros = {k: u for k, u in conceptos.items() if k not in tuberias}
    await casa.arbol(tuple((capitulo, rama, clave, "sal") for capitulo, rama in losas for clave in tuberias))
    await casa.arbol(tuple((capitulo, rama, clave, unidad) for capitulo, rama in muros for clave, unidad in otros.items()))
    medido = await casa.por_partida(*conceptos)
    (tuberia,) = tuberias
    assert {k: v for k, v in medido.items() if k.endswith(tuberia)} == pytest.approx(
        {f"INSTALACIONES CIM|{tuberia}": 2, f"LOSA ENTREPISO 3.00|{tuberia}": 1, f"LOSA ENTREPISO 4.20|{tuberia}": 1}
    )
    assert {k for k in medido if not k.endswith(tuberia)} == {f"{rama}|{clave}" for rama in ("MUROS PB", "MUROS PA") for clave in otros}
    assert await casa.sin_sumar(*conceptos) == []


async def test_una_salida_de_centro_va_en_la_losa_de_arriba(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    conceptos = await _salidas(control, casa, "instalaciones-electricas", {"elemento_clave": "SAL-ELE", "aparato": "centro"}, ((1, "pb", "POINT(2 -2)"), (3, "pa", "POINT(2 -3)")))
    ramas = (("PLANTA BAJA", ("INSTALACIONES PB", "LOSA ENTREPISO 3.00")), ("PLANTA ALTA", ("INSTALACIONES PA", "LOSA PA")), ("CIMENTACION", ("INSTALACIONES CIM",)))
    await casa.arbol(tuple((capitulo, rama, "IEC-01210", "pza") for capitulo, rama in ramas if capitulo != "PLANTA BAJA"))
    await casa.arbol((("PLANTA BAJA", ("INSTALACIONES PB", "LOSA ENTREPISO 3.00"), "IEC-01210", "pza"),))
    assert "IEC-01210" in conceptos
    medido = await casa.por_partida("IEC-01210")
    assert medido == {"LOSA ENTREPISO 3.00|IEC-01210": 1, "LOSA PA|IEC-01210": 1}


async def test_un_concepto_puesto_del_catalogo_sirve_y_uno_que_falta_lo_dice(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.pieza("pb", "XYZ-1", (1, -1))
    assert [(f["motivo"], f["texto"]) for f in await casa.sin_sumar("XYZ-1")] == [
        ("falta_partida", "XYZ-1 no está en el presupuesto de la obra: ponlo con «Elegir del catálogo»; mientras tanto no cuenta.")
    ]
    r = await control.post(f"{API}/obras/{escenario.obra_id}/cuantificador/conceptos/{casa.ids['XYZ-1']}/actividad")
    assert r.status_code in (200, 201), r.text
    medido = await _sql(
        "select coalesce(sum(cantidad_medida), 0) as q from actividad_matriz where obra_id = :o and concepto_id = :c", o=str(escenario.obra_id), c=casa.ids["XYZ-1"]
    )
    assert float(medido[0]["q"]) == 1
    assert await casa.sin_sumar("XYZ-1") == []


async def test_el_acero_de_un_castillo_suelto_va_en_la_losa_donde_arranca(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.arbol(
        (
            ("CIMENTACION", ("ESTRUCTURA CIM", "LOSA CIMENTACIÓN"), "EST-10010", "pza"),
            ("PLANTA BAJA", ("LOSAS PB", "LOSA ENTREPISO - 3.00"), "EST-10010", "pza"),
            ("PLANTA BAJA", ("LOSAS PB", "LOSA ENTREPISO - 4.20"), "EST-10010", "pza"),
            ("PLANTA BAJA", ("ESTRUCTURA PB",), "EST-02119", "pza"),
            ("PLANTA ALTA", ("ESTRUCTURA PA",), "EST-02119", "pza"),
        )
    )
    k1 = (await ok(await control.post(f"{API}/elementos-parametricos", json={"clave": "K-SUELTO", "nombre": "K-SUELTO", "tipo": "castillo", "parametros": {"alto": 3.07}}), 201))["id"]
    for clave, toma in (("EST-10010", {"acero": True, "estribos": True, "alambre": True}), ("EST-02119", {"concreto": True})):
        r = await control.put(f"{API}/elementos-parametricos/{k1}/conceptos/{casa.ids[clave]}", json={"unidad": "pza", "toma": toma})
        assert r.status_code == 204, r.text
    for hoja, punto in (("pb", "POINT(2 -2)"), ("pa", "POINT(2 -3)")):
        t = await ok(await control.post(f"{API}/planos/{casa.hoja[hoja]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": punto, "enlaces": []}), 201)
        r = await control.put(f"{API}/trazos/{t['trazo_id']}/elemento-parametrico", json={"elemento_id": k1})
        assert r.status_code == 204, r.text
    assert await casa.por_partida("EST-10010", "EST-02119") == {
        "LOSA CIMENTACIÓN|EST-10010": 1, "LOSA ENTREPISO - 3.00|EST-10010": 1, "ESTRUCTURA PB|EST-02119": 1, "ESTRUCTURA PA|EST-02119": 1,
    }


async def test_una_salida_sin_variante_toma_la_del_presupuesto_y_la_que_no_tiene_partida_se_avisa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    """El contacto trae ducto de 4 m (IEC-01011) y de 5 m (IEC-01010). La de 4 m solo está en cimentación, que sirve a la planta baja."""
    casa = await _casa(control, escenario, presupuesto)
    await casa.arbol((("CIMENTACION", ("INSTALACIONES CIM",), "IEC-01011", "sal"),))  # las de 5 m ya están en la casa, por losa
    contacto = {"elemento_clave": "SAL-ELE", "aparato": "contacto"}
    await _salidas(control, casa, "instalaciones-electricas", contacto, ((1, "pb", "POINT(2 -2)"), (3, "pa", "POINT(2 -3)")))
    assert await casa.por_partida("IEC-01011", "IEC-01010") == {"INSTALACIONES CIM|IEC-01011": 1, "ELÉCTRICA LOSA ENTREPISO 3.00|IEC-01010": 1}
    # La que la persona elige se respeta, y se le dice que otra sí tiene partida.
    await _salidas(control, casa, "instalaciones-electricas", {**contacto, "variante": "IEC-01011"}, ((3, "pa", "POINT(3 -3)"),))
    calculo = await ok(await control.get(f"{API}/zonas-de-losa/{casa.nivel[3]}/instalaciones-electricas/calculo"))
    assert [a for a in calculo["advertencias"] if "cambia la variante" in a] == [
        "IEC-01011, ducto de 4 m, no tiene partida aquí; en ELÉCTRICA LOSA ENTREPISO 3.00 está IEC-01010, ducto de 5 m: cambia la variante."
    ]
    assert await casa.por_partida("IEC-01011", "IEC-01010") == {"INSTALACIONES CIM|IEC-01011": 1, "ELÉCTRICA LOSA ENTREPISO 3.00|IEC-01010": 1}


async def test_el_panel_dice_en_que_partida_cuenta_una_pieza_o_entre_cuales_hay_que_elegir(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.arbol((("PLANTA BAJA", ("INSTALACIONES PB", "LOSA INCLINADA"), "IEC-01260", "pza"), ("PLANTA BAJA", ("INSTALACIONES PB", "LOSA DE ARRIBA"), "IEC-01260", "pza")))
    (duda,) = await casa.pieza("pb", "IEC-01260", (1, -1))
    r = await ok(await control.get(f"{API}/obras/{escenario.obra_id}/donde-cuenta/{duda}"))
    (renglon,) = r["renglones"]
    assert renglon["cuenta"] is False and renglon["planta_id"] and len(renglon["opciones"]) == 2
    nodo = renglon["opciones"][0]["nodo_id"]
    await ok(await control.put(f"{API}/obras/{escenario.obra_id}/partidas-de-capa", json={"concepto_id": renglon["concepto_id"], "planta_id": renglon["planta_id"], "fachada": False, "nodo_id": nodo}))
    (renglon,) = (await ok(await control.get(f"{API}/obras/{escenario.obra_id}/donde-cuenta/{duda}")))["renglones"]
    assert renglon["cuenta"] is True and renglon["partida"].endswith("IEC-01260") and renglon["opciones"] == []


@pytest.mark.parametrize(
    ("ruta", "salida"),
    [
        ("instalaciones-electricas", {"elemento_clave": "SAL-ELE", "aparato": "contacto"}),
        ("instalaciones-hidrosanitarias", {"elemento_clave": "SAL-SAN", "aparato": "wc"}),
    ],
)
async def test_el_calculo_hace_las_mismas_consultas_con_una_salida_que_con_diez(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], ruta: str, salida: dict[str, str]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    consultas = [0]

    def anota(*_: Any) -> None:
        consultas[0] += 1

    async def medir(desde: int, hasta: int) -> int:
        await _salidas(control, casa, ruta, salida, tuple((1, "pb", f"POINT({1 + i * 0.1:.1f} -1)") for i in range(desde, hasta)))
        event.listen(Engine, "before_cursor_execute", anota)
        try:
            consultas[0] = 0
            await ok(await control.get(f"{API}/zonas-de-losa/{casa.nivel[1]}/{ruta}/calculo"))
            return consultas[0]
        finally:
            event.remove(Engine, "before_cursor_execute", anota)

    assert await medir(0, 1) == await medir(1, 10)


async def test_la_variante_se_busca_en_el_espacio_de_la_salida(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    """La variante de 4 m solo tiene partida en la rama del cuarto: para una salida de ese cuarto es la que sale, y fuera de él saldría la de 5 m."""
    casa = await _casa(control, escenario, presupuesto)
    espacio = await ok(await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Cuarto de atrás", "tipo": "recamara"}), 201)
    await casa.arbol((("PLANTA BAJA", ("CUARTO DE ATRÁS",), "IEC-01011", "sal"),))
    rama = (await _sql("select id from prototipo_nodo where prototipo_id = :p and nombre = 'CUARTO DE ATRÁS'", p=str(escenario.prototipo_id)))[0]["id"]
    await ok(await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [str(rama)]}))
    trazo = (await ok(await control.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(2 -2)", "enlaces": []}), 201))["trazo_id"]
    creada = await ok(
        await control.post(
            f"{API}/zonas-de-losa/{casa.nivel[1]}/instalaciones-electricas",
            json={"elemento_clave": "SAL-ELE", "aparato": "contacto", "trazo_id": trazo, "espacio_id": espacio["id"]},
        ),
        201,
    )
    assert creada["variante"] == "IEC-01011"


async def test_la_variante_con_partida_en_su_losa_gana_a_la_unica_de_otra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    """La regadera: la primera variante solo está en el entrepiso 4.20 y otra en cimentación. En planta baja la tubería va en cimentación."""
    casa = await _casa(control, escenario, presupuesto)
    await casa.arbol((
        ("PLANTA BAJA", ("INSTALACIONES SANITARIAS PB", "SAN LOSA ENTREPISO 4.20"), "ISN-01053", "sal"),
        ("CIMENTACION", ("INSTALACIONES SANITARIAS CIM",), "ISN-01050", "sal"),
    ))
    for nivel, hoja, variante in ((1, "pb", "ISN-01050"), (3, "pa", "ISN-01053")):
        trazo = (await ok(await control.post(f"{API}/planos/{casa.hoja[hoja]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(2 -2)", "enlaces": []}), 201))["trazo_id"]
        cuerpo = {"elemento_clave": "SAL-SAN", "aparato": "regadera", "trazo_id": trazo}
        creada = await ok(await control.post(f"{API}/zonas-de-losa/{casa.nivel[nivel]}/instalaciones-hidrosanitarias", json=cuerpo), 201)
        assert creada["variante"] == variante


async def test_donde_cuenta_una_cosa_dice_lo_mismo_que_la_cuenta_completa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    todo = await _todo(casa)
    (suelta,) = await casa.pieza("pb", "IEC-01210", (1, -3))
    cosas = [suelta, todo["puertas"][0], todo["puertas"][-1], todo["ventanas"][0], todo["espacios"]["pb"], todo["espacios"]["pa"]]

    async def preguntar() -> list[Any]:
        return [await ok(await control.get(f"{API}/obras/{escenario.obra_id}/donde-cuenta/{x}")) for x in cosas]

    solo_lo_suyo = await preguntar()
    assert all(r["renglones"] for r in solo_lo_suyo)

    async def la_obra_completa(self: SincronizarTomas, obra_id: uuid.UUID, cosa_id: uuid.UUID) -> list[Any]:
        return await self.aportes_de_la_obra(obra_id)

    monkeypatch.setattr(SincronizarTomas, "aportes_de_una_cosa", la_obra_completa)
    assert await preguntar() == solo_lo_suyo


async def test_donde_cuenta_hace_las_mismas_consultas_con_una_cosa_que_con_veinte(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    espacio = (await casa.bano(plantas=("pb",)))["pb"]
    (pieza,) = await casa.pieza("pb", "IEC-01010", (1, -1))
    puerta = await casa.vano("pb", 2, "puerta", "CAR-02020", "0.5", ancho="0.3")
    consultas = [0]

    def anota(*_: Any) -> None:
        consultas[0] += 1

    async def medir() -> list[int]:
        salida = []
        for cosa in (pieza, puerta, espacio):
            event.listen(Engine, "before_cursor_execute", anota)
            try:
                consultas[0] = 0
                assert (await ok(await control.get(f"{API}/obras/{escenario.obra_id}/donde-cuenta/{cosa}")))["renglones"]
                salida.append(consultas[0])
            finally:
                event.remove(Engine, "before_cursor_execute", anota)
        return salida

    antes = await medir()
    await casa.pieza("pb", "IEC-01010", *((1 + i * 0.1, -3) for i in range(19)))
    for i in range(19):
        await casa.vano("pb", 2, "puerta", "CAR-02020", f"{1 + i * 0.4:.1f}", ancho="0.3")
        await ok(await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": f"Cuarto {i}", "tipo": "bano"}), 201)
    assert await medir() == antes
    print("\nconsultas (pieza, puerta, espacio):", antes)
