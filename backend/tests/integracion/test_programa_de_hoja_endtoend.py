"""El programa de una hoja de presupuesto y los suministros que pide, contra Postgres real (0234)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx

from tests.integracion.conftest import Escenario
from tests.integracion.test_analisis_de_precios_endtoend import _archivo, version
from tests.integracion.test_catalogo_global_endtoend import _con_rol
from tests.integracion.test_cotizaciones_de_hoja_endtoend import Q, _cotizar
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


async def _aceptada(c: httpx.AsyncClient, hoja: str) -> str:
    cotizacion = await _cotizar(c, hoja, cliente="Familia Robles")
    assert (await c.post(f"{Q}/{cotizacion['id']}/respuesta", json={"respuesta": "aceptada"})).status_code == 204
    return str(cotizacion["id"])


async def test_la_obra_nace_con_las_semanas_del_presupuesto(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    hoja = await _crear(proyectos)
    partida = await _agregar(proyectos, hoja, tipo="partida", descripcion="Obra negra")
    colocar = f"{H}/{hoja}/renglones/{{}}/programa"

    async def muro(cantidad: str, padre: str | None = partida) -> str:
        return await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad=cantidad, parent_id=padre)

    suyo, _, quitado, _ = await muro("1"), await muro("2"), await muro("3"), await muro("4", None)
    await muro("0", None)
    cotizacion = await _aceptada(proyectos, hoja)
    url = f"{Q}/{cotizacion}"
    alta = {"cluster_id": str(escenario.cluster_id), "clave": "PROGRAMADA 1", "con_programa": True}

    # Sin programa en el presupuesto se dice, y no queda nada a medias.
    vacio = {"semanas": None, "arranque": None, "propias": 0, "de_su_partida": 0, "en_toda_la_obra": 0}
    assert (await control.get(f"{url}/programa")).json() == vacio
    r = await control.post(f"{url}/obra", json=alta)
    assert r.status_code == 422 and "no tiene programa" in r.text

    # Se programa después de cotizar: cuentan las semanas de hoy. El que ya no está en la hoja toma las de su partida.
    assert (await proyectos.patch(f"{H}/{hoja}/programa", json={"semanas": 8, "arranque": "2027-01-04"})).status_code == 204
    assert (await proyectos.put(colocar.format(partida), json={"semana": 2, "semanas": 3})).status_code == 204
    assert (await proyectos.put(colocar.format(suyo), json={"semana": 5, "semanas": 1})).status_code == 204
    assert (await proyectos.put(colocar.format(quitado), json={"semana": 7, "semanas": 2})).status_code == 204
    assert (await proyectos.delete(f"{H}/{hoja}/renglones/{quitado}")).status_code == 204
    # Lo que iba en cero no se cotizó y no cuenta.
    con_que = {"semanas": 8, "arranque": "2027-01-04", "propias": 1, "de_su_partida": 2, "en_toda_la_obra": 1}
    assert (await proyectos.get(f"{url}/programa")).json() == con_que

    for mal in ([], [0], [8]):
        assert (await control.post(f"{url}/obra", json={**alta, "dias_habiles": mal})).status_code == 422
    r = await control.post(f"{url}/obra", json={**alta, "fecha_inicio": "2027-01-06"})
    assert r.status_code == 201, r.text
    creada = r.json()
    assert (creada["programa"], creada["actividades_generadas"], creada["motivo_sin_generar"]) == (con_que, 4, None)

    ruta = (await control.get(f"/api/v1/obras/{creada['obra_id']}/ruta-critica")).json()
    assert (ruta["fecha_inicio"], ruta["calendario"]["dias_habiles"]) == ("2027-01-06", [1, 2, 3, 4, 5, 6])
    actividades = (await control.get(f"/api/v1/obras/{creada['obra_id']}/actividades")).json()
    cantidad = {a["id"]: Decimal(a["cant_base"]) for a in actividades}
    fechas = {cantidad[a["actividad_id"]]: (date.fromisoformat(a["inicio_temprano"]), date.fromisoformat(a["fin_temprano"])) for a in ruta["actividades"]}

    def semanas(desde: int, cuantas: int) -> tuple[date, date]:
        """Arranca en miércoles: cada semana de la obra va de miércoles a miércoles. El término no se incluye."""
        inicio = date(2027, 1, 6) + timedelta(weeks=desde - 1)
        return inicio, inicio + timedelta(weeks=cuantas)

    assert fechas == {1: semanas(5, 1), 2: semanas(2, 3), 3: semanas(2, 3), 4: semanas(1, 8)}

    # Mientras siga en diseño se puede eliminar con todo y su programa, y crear otra: sin pedirlo, nace sin semanas.
    assert (await control.post(f"/api/v1/obras/{creada['obra_id']}/eliminar", json={"clave": "PROGRAMADA 1"})).status_code == 204
    r = await control.post(f"{url}/obra", json={"cluster_id": alta["cluster_id"], "clave": "PROGRAMADA 1"})
    assert (r.status_code, r.json()["programa"], r.json()["actividades_generadas"]) == (201, None, 4)
    ruta = (await control.get(f"/api/v1/obras/{r.json()['obra_id']}/ruta-critica")).json()
    assert {Decimal(a["duracion_dias"]) for a in ruta["actividades"]} == {1}
