"""El programa de una hoja de presupuesto y los suministros que pide, contra Postgres real (0234)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from tests.integracion.conftest import Escenario
from tests.integracion.test_analisis_de_precios_endtoend import _archivo, version
from tests.integracion.test_catalogo_global_endtoend import _con_rol
from tests.integracion.test_hojas_de_presupuesto_endtoend import (
    H,
    _agregar,
    _crear,
    _ver,
    base,
    control,
    costos,
    proyectos,
)

__all__ = ["base", "control", "costos", "proyectos", "version"]


async def _programa(c: httpx.AsyncClient, hoja: str, cada: str = "semana") -> dict[str, Any]:
    r = await c.get(f"{H}/{hoja}/programa", params={"cada": cada})
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


def _ventanas(programa: dict[str, Any]) -> list[tuple[int, int, str]]:
    return [(r["semana"], r["semanas"], r["de_quien"]) for r in programa["renglones"]]


def _numeros(valores: list[str]) -> list[Decimal]:
    return [Decimal(v) for v in valores]


async def test_se_programa_por_partida_y_el_suministro_sale_en_sus_periodos(base: dict[str, str], version: str, proyectos: httpx.AsyncClient) -> None:
    hoja = await _crear(proyectos)
    url = f"{H}/{hoja}"
    partida = await _agregar(proyectos, hoja, tipo="partida", descripcion="Obra negra")
    firme = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["firme"], parent_id=partida, cantidad="10")
    muro = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="3")
    fuera = await _agregar(proyectos, hoja, tipo="concepto", descripcion="Fuente", unidad="pza", cantidad="1")

    # Todavía sin programa: se dice, y no hay suministros que repartir ni renglón que colocar.
    vacio = await _programa(proyectos, hoja)
    assert (vacio["semanas"], vacio["periodos"], vacio["renglones"]) == (None, [], [])
    for r in (await proyectos.get(f"{url}/suministros"), await proyectos.put(f"{url}/renglones/{muro}/programa", json={"semana": 1, "semanas": 1})):
        assert r.status_code == 422 and "cuántas semanas dura" in r.text

    assert (await proyectos.patch(f"{url}/programa", json={"semanas": 4, "arranque": "2027-01-04"})).status_code == 204
    p = await _programa(proyectos, hoja)
    assert _ventanas(p) == [(1, 4, "obra")] * 4 and p["sin_programar"] == 3
    assert p["periodos"][1] == {"etiqueta": "Semana 2", "desde": "2027-01-11", "hasta": "2027-01-17"}
    # $3,190 del firme y $300 del muro, parejos en cuatro semanas; la fuente no tiene precio y no cuenta.
    assert _numeros(p["costo"]) == [Decimal("872.50")] * 4

    colocar = f"{url}/renglones/{{}}/programa"
    assert (await proyectos.put(colocar.format(partida), json={"semana": 1, "semanas": 2})).status_code == 204
    # Con una sola de las dos, la otra se queda y se recorta a lo que cabe.
    assert (await proyectos.put(colocar.format(muro), json={"semana": 3, "semanas": None})).status_code == 204
    p = await _programa(proyectos, hoja)
    assert _ventanas(p) == [(1, 2, "propia"), (1, 2, "partida"), (3, 2, "propia"), (1, 4, "obra")]
    assert [r["propia"] for r in p["renglones"]] == [{"semana": 1, "semanas": 2}, None, {"semana": 3, "semanas": 2}, None]
    assert (_numeros(p["costo"]), p["sin_programar"]) == ([1595, 1595, 150, 150], 1)

    s = (await proyectos.get(f"{url}/suministros", params={"cada": "semana"})).json()
    de = {x["clave"]: x for x in s["suministros"]}
    assert _numeros(de["BLOCK"]["cantidades"]) == [Decimal("62.5"), Decimal("62.5"), 0, 0] and _numeros(de["BLOCK"]["importes"]) == [1150, 1150, 0, 0]
    assert (de["PEON"]["categoria"], Decimal(de["PEON"]["cantidad"]), de["PEON"]["unidad"]) == ("mano_obra", Decimal("1.1"), "M2-HOJA")
    assert (_numeros(s["de_insumos"]), _numeros(s["de_sin_desglose"])) == ([1595, 1595, 0, 0], [0, 0, 150, 150])
    assert [(x["clave"], x["motivo"]) for x in s["sin_desglose"]] == [("MURO", "Precio sin matriz"), ("", "Sin precio")]
    # Los totales son los de la explosión.
    e = (await proyectos.get(f"{url}/explosion")).json()
    assert [s[c] for c in ("total", "costo_directo", "diferencia")] == [e[c] for c in ("total", "costo_directo", "diferencia")]
    # 28 días caben en un mes de 30.
    assert _numeros((await _programa(proyectos, hoja, "mes"))["costo"]) == [3490]

    # No se acorta por debajo de lo programado ni se programa fuera de la obra.
    r = await proyectos.patch(f"{url}/programa", json={"semanas": 3})
    assert r.status_code == 422 and "«2 MURO» termina en la semana 4" in r.text
    r = await proyectos.put(colocar.format(firme), json={"semana": 4, "semanas": 2})
    assert r.status_code == 422 and "Terminaría en la semana 5 y la obra dura 4" in r.text
    assert (await proyectos.patch(f"{url}/programa", json={"semanas": 0})).status_code == 422

    # Sin las suyas vuelve a tomar toda la obra, y entonces sí se acorta.
    assert (await proyectos.put(colocar.format(muro), json={"semana": None, "semanas": None})).status_code == 204
    assert (await proyectos.patch(f"{url}/programa", json={"semanas": 3})).status_code == 204
    p = await _programa(proyectos, hoja)
    # Solo cambió la duración: la fecha se queda hasta que se quita.
    assert (_ventanas(p)[2], p["arranque"]) == ((1, 3, "obra"), "2027-01-04")
    assert (await proyectos.patch(f"{url}/programa", json={"arranque": None})).status_code == 204
    p = await _programa(proyectos, hoja)
    assert (p["semanas"], p["arranque"], p["periodos"][0]["desde"]) == (3, None, None)
    assert {c: (await _ver(proyectos, hoja))[c] for c in ("semanas", "arranque")} == {"semanas": 3, "arranque": None}
    assert fuera in [r["id"] for r in p["renglones"]]


async def test_el_programa_se_imprime(base: dict[str, str], version: str, proyectos: httpx.AsyncClient) -> None:
    hoja = await _crear(proyectos)
    url = f"{H}/{hoja}/programa"
    partida = await _agregar(proyectos, hoja, tipo="partida", descripcion="Obra negra")
    firme = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["firme"], parent_id=partida, cantidad="10")
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="3")
    await _agregar(proyectos, hoja, tipo="concepto", descripcion="Fuente", unidad="pza", cantidad="1")
    r = await proyectos.get(f"{url}/archivo", params={"formato": "xlsx"})
    assert r.status_code == 422 and "cuántas semanas dura" in r.text

    assert (await proyectos.patch(url, json={"semanas": 3, "arranque": "2027-01-04"})).status_code == 204
    assert (await proyectos.put(f"{H}/{hoja}/renglones/{firme}/programa", json={"semana": 2, "semanas": 1})).status_code == 204
    libro = await _archivo(proyectos, f"{url}/archivo", cada="semana")
    assert list(libro) == ["Programa", "Suministros", "Importes", "Conceptos sin desglosar"]
    assert ("Duración", "3 semanas") in libro["Programa"] and ("Arranque", "04/01/2027") in libro["Programa"]
    # Número, clave, concepto, unidad, cantidad, importe, en cuál empieza, cuántas dura y lo que cuesta en cada semana.
    assert libro["Programa"][-6:] == [
        ("1", "Obra negra", 3190, 2, 1, 3190),
        ("1.1", "FIRME", "FIRME", "M2-HOJA", 10, 3190, 2, 1, 3190),
        ("2", "MURO", "MURO", "M2-HOJA", 3, 300, 1, 3, 100, 100, 100),
        ("3", "Fuente", "pza", 1, "Sin precio", 1, 3),
        ("Costo directo", 3490, 100, 3290, 100),
        ("Acumulado", 100, 3390, 3490),
    ]
    assert ("Materiales", "BLOCK", "Block & más", "M2-HOJA", 125, 125) in libro["Suministros"]
    assert libro["Importes"][-3:] == [("Conceptos sin desglosar", 300, 100, 100, 100), ("Total", 3490, 100, 3290, 100), ("Acumulado", 100, 3390, 3490)]
    assert libro["Conceptos sin desglosar"][1:] == [("MURO", "MURO", "Precio sin matriz", 3, 300), ("Fuente", "Sin precio", 1)]


async def test_la_copia_conserva_el_programa(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _crear(proyectos)
    muro = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="3")
    assert (await proyectos.patch(f"{H}/{hoja}/programa", json={"semanas": 8, "arranque": "2027-02-01"})).status_code == 204
    assert (await proyectos.put(f"{H}/{hoja}/renglones/{muro}/programa", json={"semana": 2, "semanas": 3})).status_code == 204
    copia = await _programa(proyectos, await _crear(proyectos, copiar_de=hoja))
    assert (copia["semanas"], copia["arranque"], _ventanas(copia)) == (8, "2027-02-01", [(2, 3, "propia")])


async def test_quien_programa(escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja, otra = await _crear(proyectos), await _crear(proyectos)
    ajeno = await _agregar(proyectos, otra, tipo="concepto", concepto_id=base["muro"], cantidad="1")
    assert (await proyectos.patch(f"{H}/{hoja}/programa", json={"semanas": 8})).status_code == 204
    assert (await proyectos.put(f"{H}/{hoja}/renglones/{ajeno}/programa", json={"semana": 1, "semanas": 1})).status_code == 404
    async with await _con_rol(escenario, "super_intendente") as si:
        assert (await si.get(f"{H}/{hoja}/programa")).status_code == 200
        assert (await si.patch(f"{H}/{hoja}/programa", json={"semanas": 9})).status_code == 403
    async with await _con_rol(escenario, "residente") as residente:
        for ruta in ("programa", "suministros"):
            assert (await residente.get(f"{H}/{hoja}/{ruta}")).status_code == 403
    # Archivada se consulta y no se mueve.
    assert (await proyectos.patch(f"{H}/{hoja}", json={"archivada": True})).status_code == 204
    r = await proyectos.patch(f"{H}/{hoja}/programa", json={"semanas": 9})
    assert r.status_code == 422 and "archivada" in r.text
    assert (await _programa(proyectos, hoja))["semanas"] == 8 and (await _ver(proyectos, hoja))["archivada_en"] is not None
