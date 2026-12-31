"""Las láminas constructivas (0241) contra Postgres real: cada total de la lámina es el que ya enseña el Cuantificador (rastro de artefactos, vanos y
castillos de la hoja), lo que falta se dice, sin escala no hay láminas, otra organización no la ve y solo quien traza cambia los ejes y el norte."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest

from obractrl.infrastructure.db.sesion import ContextoSesion
from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    _cliente,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _rastro,
    _sincronizar,
    _sql,
)
from tests.integracion.test_vano_completo_endtoend import vano

__all__ = ["control", "presupuesto"]


async def calibrar(c: httpx.AsyncClient, plano: str) -> None:
    await ok(await c.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"}))


async def laminas(c: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    return await ok(await c.get(f"{API}/planos/{plano}/laminas"))


async def casa_completa(c: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> CasaDePartidas:
    """Dos plantas con su artefacto confinado, una puerta y dos ventanas, los cuartos de la planta baja confirmados (menos uno) y un muro sin artefacto."""
    casa = CasaDePartidas(c, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.levantar()
    for k in ("pb", "pa"):
        await calibrar(c, casa.hoja[k])
    await vano(casa, casa.muros[("pb", 5)], "puerta", "5")
    await vano(casa, casa.muros[("pb", 0)], "ventana", "2", ancho="1.5")
    await vano(casa, casa.muros[("pb", 0)], "ventana", "6", ancho="1.5")
    vista = await ok(await c.get(f"{API}/planos/{casa.hoja['pb']}/recintos", params={"version_plano": 1}))
    for i, r in enumerate(sorted(vista["recintos"], key=lambda r: r["centroide"])[:-1]):
        await ok(await c.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"firma": r["firma"], "nombre": f"Cuarto {i + 1}"}), 201)
    await ok(await c.post(
        f"{API}/planos/{casa.hoja['pb']}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(11 -3, 11 -1)", "grosor_m": "0.15", "alineacion": "centro", "enlaces": []},
    ), 201)
    await _sql("update trazo set muro_material = 'tabique rojo' where plano_id = :p and muro_plantilla_id is null and grosor_m is not null", p=casa.hoja["pb"])
    await _sincronizar(c, escenario)
    return casa


def _d(valor: Any) -> Decimal:
    return Decimal(str(valor))


async def test_cada_total_de_la_lamina_es_el_del_cuantificador(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_completa(control, escenario, presupuesto)
    pb, pa = await laminas(control, casa.hoja["pb"]), await laminas(control, casa.hoja["pa"])
    rastro = await _rastro(control, escenario)

    # m² de muro: los de la tabla son los de los muros de esa hoja en el rastro, ni un decimal distinto.
    for hoja, lamina in ((casa.hoja["pb"], pb), (casa.hoja["pa"], pa)):
        del_rastro = {m["trazo_id"]: _d(m["m2"]) for a in rastro["artefactos"] for m in a["muros"] if m["plano_id"] == hoja}
        assert sum((_d(f["m2"]) for f in lamina["muros"]), Decimal(0)) == sum(del_rastro.values(), Decimal(0))
        assert {t for f in lamina["muros"] for t in f["trazo_ids"]} == set(del_rastro)
        for fila in lamina["muros"]:
            assert _d(fila["m2"]) == sum((del_rastro[t] for t in fila["trazo_ids"]), Decimal(0))
    assert [f["clave"] for f in pb["muros"]] == [f"M-{i + 1}" for i in range(len(pb["muros"]))]
    # El material es el del artefacto (con él se achura el muro), no el tipo de plantilla.
    assert {f["material"] for f in pb["muros"]} <= {"tabique_rojo", "tabique rojo", "block"} and pb["muros"][0]["material"]

    # Cadenas: los metros de las dos hojas son los que el rastro suma al concepto de la cadena.
    cadenas = sum((_d(p["metros"]) for lamina in (pb, pa) for p in lamina["piezas"] if p["clase"] == "cadena"), Decimal(0))
    conceptos = await _sql(
        "select distinct c.id from elemento_concepto ec join concepto c on c.id = ec.concepto_id join elemento_parametrico e on e.id = ec.elemento_id "
        "where e.org_id = :o and e.clave = 'CE-1' and c.id in (select concepto_id from actividad where obra_id = :ob)",
        o=str(escenario.org_id), ob=str(escenario.obra_id),
    )
    ids = {str(f["id"]) for f in conceptos}
    en_rastro = sum((_d(x["cantidad"]) for a in rastro["artefactos"] for x in a["conceptos"] if x["concepto_id"] in ids and x["unidad"] in ("ml", "m")), Decimal(0))
    assert en_rastro > 0
    assert abs(cadenas - en_rastro) < Decimal("0.00001")

    # Castillos: las piezas son las que la hoja muestra como colocadas.
    for hoja, lamina in ((casa.hoja["pb"], pb), (casa.hoja["pa"], pa)):
        de_la_hoja = await ok(await control.get(f"{API}/planos/{hoja}/castillos", params={"version_plano": 1}))
        puestos = [c for c in de_la_hoja["castillos"] if not c["suprimido"]]
        filas = [p for p in lamina["piezas"] if p["clase"] == "castillo"]
        assert puestos and sum(_d(p["piezas"]) for p in filas) == len(puestos)
        assert len(lamina["castillos"]) == len(puestos)
        assert {p["elemento"]["seccion"] for p in filas} == {"15 × 15 cm"}
        assert [p["donde"] for p in filas if not p["estimado"]] == [["Todos los marcados"]]
        assert lamina["castillo_sin_clave"] == filas[0]["clave"]

    # Vanos: clave, medidas y piezas, los de la hoja.
    vanos = await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/vanos"))
    assert sum(f["piezas"] for f in pb["vanos"]) == sum(v["piezas"] for v in vanos) == 3
    assert [(f["clave"], f["que_es"], _d(f["ancho_m"]), f["piezas"]) for f in pb["vanos"]] == [
        ("P-1", "Puerta", Decimal("0.9"), 1), ("V-1", "Ventana", Decimal("1.5"), 2),
    ]
    for f in pb["vanos"]:
        suyos = [v for v in vanos if v["clave"] == f["clave"]]
        assert _d(f["area_m2"]) == sum((_d(v["ancho_m"]) * _d(v["alto_m"]) * v["piezas"] for v in suyos), Decimal(0))
        assert f["como_abre"] == suyos[0]["como_abre"]
        # Entre qué cuartos queda: los de la hoja, el que falta por confirmar o el exterior; nunca otro nombre.
        nombres = {c["nombre"] for c in pb["cuartos"]} | {"un cuarto sin confirmar"}
        assert all(any(d.startswith(n) for n in nombres) for d in f["donde"])
    # La puerta cae justo donde topa el muro que divide los dos cuartos: no se sabe a cuál da. La ventana sí tiene cuarto y da al exterior.
    assert pb["vanos"][0]["donde"] == [] and all(d.endswith(", al exterior") for d in pb["vanos"][1]["donde"]) and pb["vanos"][1]["donde"]
    assert pa["vanos"] == []

    # Cuartos: los confirmados, con sus medidas a paño; el que falta se dice.
    assert len(pb["cuartos"]) == 2 and all(c["ancho_m"] and c["largo_m"] for c in pb["cuartos"])
    for c in pb["cuartos"]:
        assert abs(c["ancho_m"] * c["largo_m"] - c["area_m2"]) < 0.02
    assert "1 cuarto sin confirmar: va sin nombre." in pb["avisos"]
    assert "artefacto de 1 muro" in pb["sin_capturar"] and "norte" in pb["sin_capturar"]
    assert len(pb["trazos_de_muro"]) == len({t for f in pb["muros"] for t in f["trazo_ids"]}) + 1

    # Ejes propuestos y el corte del muro que más mide.
    assert pb["ejes_propuestos"] is True
    assert [(e["rotulo"], e["posicion"], e["distancia_m"]) for e in pb["ejes"] if e["vertical"]] == [("A", 0.0, None), ("B", 9.0, 9.0), ("C", 11.0, 2.0), ("D", 13.0, 2.0)]
    assert [e["rotulo"] for e in pb["ejes"] if not e["vertical"]] == ["1", "2", "3"]
    assert pb["corte"]["muro"] in {f["clave"] for f in pb["muros"]} and [c["clave"] for c in pb["corte"]["cadenas"]] == ["CE-1"]
    assert pb["cajetin"]["nivel"] == "PLANTA BAJA · N.P.T. ±0.00" and pb["cajetin"]["hoja_numero"] >= 1

    # Ninguna lámina lleva precios.
    assert "precio" not in str(pb) and "importe" not in str(pb)


@pytest.mark.sin_escala
async def test_sin_escala_no_hay_laminas(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    r = await laminas(control, plano)
    assert r["m_por_unidad"] is None
    assert r["motivo_sin_laminas"] == "Calibra la hoja primero"
    assert r["muros"] == [] and r["ejes"] == []


async def test_los_ejes_y_el_norte_los_cambia_quien_traza_y_nadie_de_otra_organizacion_los_ve(
    control: httpx.AsyncClient, escenario: Escenario, contexto_residente: ContextoSesion, contexto_ajeno: ContextoSesion
) -> None:
    plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    await calibrar(control, plano)
    await ok(await control.post(
        f"{API}/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 4 0)", "grosor_m": "0.15", "alineacion": "centro", "enlaces": []},
    ), 201)
    await _sql("update trazo set muro_material = 'tabique' where plano_id = :p", p=plano)
    lee = uuid.uuid4()
    await _sql(
        "insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, 'Proyectos', :e, 'proyectos')", i=str(lee), o=str(escenario.org_id), e=f"p-{lee.hex[:8]}@t.mx"
    )

    nuevos = [{"sentido": "x", "rotulo": "A", "posicion": 0}, {"sentido": "x", "rotulo": "B", "posicion": 2.5}, {"sentido": "y", "rotulo": "1", "posicion": 0}]
    async with _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=lee, rol="proyectos")) as otro:
        assert (await otro.put(f"{API}/planos/{plano}/ejes", json={"ejes": nuevos})).status_code == 403
        assert (await otro.put(f"{API}/planos/{plano}/norte", json={"norte_grados": 90})).status_code == 403
    async with _cliente(contexto_residente) as res:
        assert (await res.put(f"{API}/planos/{plano}/ejes", json={"ejes": nuevos})).status_code == 204
        assert (await res.put(f"{API}/planos/{plano}/norte", json={"norte_grados": -90})).status_code == 204
    r = await laminas(control, plano)
    assert r["ejes_propuestos"] is False and float(r["norte_grados"]) == 270
    assert [(e["rotulo"], e["distancia_m"]) for e in r["ejes"]] == [("A", None), ("B", 2.5), ("1", None)]
    assert "norte" not in r["sin_capturar"]

    repetidos = await control.put(f"{API}/planos/{plano}/ejes", json={"ejes": [nuevos[0], {**nuevos[1], "rotulo": "a"}]})
    assert repetidos.status_code == 422 and "Hay dos ejes" in repetidos.text
    assert len((await laminas(control, plano))["ejes"]) == 3  # lo rechazado no borró nada

    async with _cliente(contexto_ajeno) as ajeno:
        assert (await ajeno.get(f"{API}/planos/{plano}/laminas")).status_code == 404
        assert (await ajeno.put(f"{API}/planos/{plano}/ejes", json={"ejes": []})).status_code == 404
        assert (await ajeno.put(f"{API}/planos/{plano}/norte", json={"norte_grados": 1})).status_code == 404

    # Sin ninguno, vuelven a proponerse; y el norte vuelve a quedar sin capturar.
    assert (await control.put(f"{API}/planos/{plano}/ejes", json={"ejes": []})).status_code == 204
    assert (await control.put(f"{API}/planos/{plano}/norte", json={"norte_grados": None})).status_code == 204
    r = await laminas(control, plano)
    assert r["ejes_propuestos"] is True and r["norte_grados"] is None


async def test_lo_colocado_y_lo_estimado_tambien_salen(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Un muro fuera de la red: sus castillos los estima el artefacto (van aparte, sin ubicar) y un castillo trazado como elemento cuenta por pieza."""
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    hoja = casa.hoja["pb"]
    await calibrar(control, hoja)
    plantilla = await casa.artefacto("Estimado", [], [], elementos=[{"ref": "K-1", "regla": "separacion", "sep_m": "3", "modo": "estimado"}, {"ref": "CE-1"}])
    await ok(await control.post(
        f"{API}/planos/{hoja}/trazos",
        json={
            "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 6 0)", "grosor_m": "0.15", "alineacion": "centro",
            "muro_plantilla_id": plantilla, "enlaces": [],
        },
    ), 201)
    k = (await _sql("select id from elemento_parametrico where org_id = :o and clave = 'K-1' and vigente", o=str(escenario.org_id)))[0]["id"]
    punto = (await ok(await control.post(
        f"{API}/planos/{hoja}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(8 0)", "enlaces": []},
    ), 201))["trazo_id"]
    await _sql("update trazo set elemento_parametrico_id = :e where id = :t", e=str(k), t=punto)

    r = await laminas(control, hoja)
    castillos = [p for p in r["piezas"] if p["clase"] == "castillo"]
    estimado = next(p for p in castillos if p["estimado"])
    colocado = next(p for p in castillos if not p["estimado"])
    assert estimado["donde"] == ["M-1"] and _d(estimado["piezas"]) > 0
    assert _d(colocado["piezas"]) == 1
    cadena = next(p for p in r["piezas"] if p["clase"] == "cadena")
    assert _d(cadena["metros"]) == Decimal("6.000000")
    assert any(c["x"] == 8 for c in r["castillos"])


@pytest.mark.parametrize(("al_reves", "lado"), [(False, "izquierda"), (True, "derecha")])
async def test_de_frente_va_la_pieza_de_fachada_y_dice_de_que_lado_queda_la_calle(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], al_reves: bool, lado: str
) -> None:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.levantar(al_reves=al_reves)
    hoja = casa.hoja["pb"]
    await calibrar(control, hoja)
    # Dos ventanas de la misma clave, una entre dos cuartos y otra de fachada (con la casa trazada en redondo, todas dan la calle del mismo lado).
    # Las piezas salen en el orden de sus muros: se toman de modo que la de fachada no sea, por suerte, la primera.
    muro_interior = min(casa.muros[("pb", i)] for i in (6, 7))
    muro_de_fachada = max(casa.muros[("pb", i)] for i in range(6))
    interior = await vano(casa, muro_interior, "ventana", "3", ancho="1.5")
    de_fachada = await vano(casa, muro_de_fachada, "ventana", "2", ancho="1.5")

    [fila] = (await laminas(control, hoja))["vanos"]
    assert fila["vano_ids"] == [v for _, v in sorted([(muro_interior, interior), (muro_de_fachada, de_fachada)])] and fila["piezas"] == 2
    assert (fila["vano_de_frente"], fila["exterior"]) == (de_fachada, lado)
