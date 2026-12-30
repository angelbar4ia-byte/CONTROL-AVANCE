"""Los indirectos y el financiamiento de una hoja de presupuesto, contra Postgres real (0234)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from tests.integracion.conftest import Escenario
from tests.integracion.test_analisis_de_precios_endtoend import _archivo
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

__all__ = ["base", "control", "costos", "proyectos"]

O = "/api/v1/oficina-central"  # noqa: E741
PAGO = {"estimaciones_cada": "mes", "dias_de_cobro": 30, "tasa_anual_pct": "18"}


async def _indirectos(c: httpx.AsyncClient, hoja: str) -> dict[str, Any]:
    r = await c.get(f"{H}/{hoja}/indirectos")
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


async def _de_400_mil(c: httpx.AsyncClient, muro: str) -> str:
    """4,000 de MURO a $100: $400,000 en 120 días, cuatro meses parejos."""
    hoja = await _crear(c)
    renglon = await _agregar(c, hoja, tipo="concepto", concepto_id=muro, cantidad="4000")
    assert (await c.patch(f"{H}/{hoja}/programa", json={"semanas": 18})).status_code == 204
    assert (await c.put(f"{H}/{hoja}/renglones/{renglon}/programa", json={"semana": 1, "semanas": 17})).status_code == 204
    return hoja


async def test_de_los_gastos_y_la_forma_de_pago_al_precio_de_venta(base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient) -> None:
    hoja = await _crear(proyectos)
    url = f"{H}/{hoja}"
    vacio = await _indirectos(proyectos, hoja)
    assert vacio["indirectos"]["falta"] == ["Algún gasto de la obra o de la oficina central.", "Costo directo: ningún concepto tiene precio y cantidad."]
    assert vacio["falta_para_financiar"] == [
        "Costo directo: ningún concepto tiene precio y cantidad.", "Cuántas semanas dura la obra.", "Cada cuándo se estima.",
        "Cuántos días tarda el cliente en pagar.", "La tasa anual.",
    ]
    assert (vacio["financiamiento"], vacio["propuesta"], vacio["no_cabe"], vacio["ya_se_usa"]) == (None, None, None, False)

    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="4000")
    residente = {"descripcion": "Residente de obra", "importe": "5000", "cada": "mes"}
    gastos = f"{url}/gastos-de-campo"
    gasto = (await proyectos.post(gastos, json=residente)).json()["id"]
    assert (await proyectos.post(gastos, json={"descripcion": "Fianzas", "importe": "8000", "cada": "obra"})).status_code == 201
    i = await _indirectos(proyectos, hoja)
    assert i["indirectos"]["falta"] == ["Cuántas semanas dura la obra."] and [g["total"] for g in i["campo"]] == [None, "8000.00"]

    assert (await proyectos.patch(f"{url}/programa", json={"semanas": 12})).status_code == 204
    # 12 semanas son 2.8 meses: $14,000 y $8,000 entre $400,000.
    i = await _indirectos(proyectos, hoja)
    assert [(g["descripcion"], g["veces_en_la_obra"], g["total"]) for g in i["campo"]] == [("Residente de obra", "2.80", "14000.00"), ("Fianzas", "1", "8000.00")]
    assert (i["indirectos"]["pct"], i["indirectos"]["importe"], i["indirectos"]["falta"]) == ("5.5000", "22000.00", [])

    # La oficina central la capturan Costos y Control de obra, y vale para todas las hojas.
    renta = {"descripcion": "Renta", "importe": "150000", "cada": "mes"}
    assert (await proyectos.post(f"{O}/gastos", json=renta)).status_code == 403
    assert (await proyectos.put(f"{O}/costo-anual", json={"costo_directo_anual": "1"})).status_code == 403
    oficina = (await costos.post(f"{O}/gastos", json=renta)).json()["id"]
    i = await _indirectos(proyectos, hoja)
    assert (i["indirectos"]["pct"], i["indirectos"]["falta"], i["propuesta"]) == (None, ["Cuánto costo directo construye la empresa al año."], None)
    assert (await costos.put(f"{O}/costo-anual", json={"costo_directo_anual": "40000000"})).status_code == 204
    otra = await _indirectos(proyectos, await _de_400_mil(proyectos, base["muro"]))
    assert (otra["central"][0]["al_anio"], otra["indirectos"]["central_pct"], otra["indirectos"]["pct"]) == ("1800000.00", "4.5000", "4.5000")
    i = await _indirectos(proyectos, hoja)
    assert (i["indirectos"]["central"], i["indirectos"]["pct"]) == ("18000.00", "10.0000")

    # Cambiar y quitar.
    assert (await proyectos.patch(f"{gastos}/{gasto}", json={"importe": "6000", "veces": "2"})).status_code == 204
    assert (await _indirectos(proyectos, hoja))["campo"][0]["total"] == "12000.00"
    # Un nulo quita las veces y no toca lo demás: 2.8 meses de $6,000.
    assert (await proyectos.patch(f"{gastos}/{gasto}", json={"veces": None, "descripcion": None})).status_code == 204
    assert [(await _indirectos(proyectos, hoja))["campo"][0][c] for c in ("descripcion", "importe", "total")] == ["Residente de obra", "6000.00", "16800.00"]
    assert (await proyectos.delete(f"{gastos}/{gasto}")).status_code == 204
    assert (await costos.patch(f"{O}/gastos/{oficina}", json={"importe": "1800000", "cada": "anio"})).status_code == 204
    i = await _indirectos(proyectos, hoja)
    assert ([g["descripcion"] for g in i["campo"]], i["indirectos"]["pct"]) == (["Fianzas"], "6.5000")
    assert (await costos.delete(f"{O}/gastos/{oficina}")).status_code == 204
    assert (await _indirectos(proyectos, hoja))["indirectos"]["pct"] == "2.0000"


async def test_el_financiamiento_sale_del_programa_y_se_usa_en_el_precio(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _de_400_mil(proyectos, base["muro"])
    url = f"{H}/{hoja}"
    assert (await proyectos.post(f"{url}/gastos-de-campo", json={"descripcion": "Residente", "importe": "40000", "cada": "obra"})).status_code == 201
    assert (await proyectos.patch(f"{url}/condiciones-de-pago", json=PAGO)).status_code == 204
    i = await _indirectos(proyectos, hoja)
    # Con 40 % de anticipo la empresa casi no pone. Se cambia solo lo que se manda.
    assert (await proyectos.patch(f"{url}/condiciones-de-pago", json={"anticipo_pct": "40"})).status_code == 204
    con_anticipo = await _indirectos(proyectos, hoja)
    assert con_anticipo["condiciones"] == {"anticipo_pct": "40.00", "estimaciones_cada": "mes", "dias_de_cobro": 30, "tasa_anual_pct": "18.0000"}
    assert Decimal(con_anticipo["financiamiento"]["pct"]) < Decimal(i["financiamiento"]["pct"])
    assert (await proyectos.patch(f"{url}/condiciones-de-pago", json={"anticipo_pct": None})).status_code == 204
    assert await _indirectos(proyectos, hoja) == i
    f = i["financiamiento"]
    # 119 días: 30, 30, 30 y 29. Salen $110,924.37 en cada uno de los tres primeros meses.
    assert [p["etiqueta"] for p in f["flujo"]] == ["Mes 1", "Mes 2", "Mes 3", "Mes 4", "Mes 5", "Mes 6"]
    primero = f["flujo"][0]
    assert (primero["costo"], primero["indirectos"], primero["cobrado"], primero["saldo"]) == ("100840.34", "10084.03", "0.00", "-110924.37")
    assert (primero["interes"], f["pone"], f["pone_en"]) == ("1663.87", "110924.37", "Mes 1")
    hoja_antes = await _ver(proyectos, hoja)
    assert sum(Decimal(p["cobrado"]) for p in f["flujo"]) == Decimal(hoja_antes["total_venta"])
    assert Decimal(f["pct"]) == (Decimal(f["interes"]) / 440_000 * 100).quantize(Decimal("0.0001"))

    # Por factor el precio no se mueve: la utilidad es lo que queda.
    p = i["propuesta"]
    assert (p["modo"], p["ajusta"], p["total_venta"], i["ya_se_usa"]) == ("factor", "utilidad", hoja_antes["total_venta"], False)
    assert [c["pct"] for c in p["cargos"][:2]] == ["10.0000", f["pct"]] and p["cargos"][2]["derivado"]
    usar = {"modo": p["modo"], "factor": p["factor"], "ajusta": p["ajusta"], **p["capturados"]}
    assert (await proyectos.put(f"{url}/sobrecosto", json=usar)).status_code == 204
    i = await _indirectos(proyectos, hoja)
    assert (i["ya_se_usa"], i["financiamiento"], (await _ver(proyectos, hoja))["total_venta"]) == (True, f, hoja_antes["total_venta"])

    # Impreso dice lo mismo: con qué se calculó y cómo queda.
    [filas] = (await _archivo(proyectos, f"{url}/indirectos/archivo")).values()
    assert ("Residente", 40000, "Obra", 1, 40000) in filas and ("Indirectos", 40000, 10) in filas
    assert ("Mes 1", 100840.34, 10084.03, 144060.51, 0, -110924.37, 1663.87) in filas
    assert ("Precio de venta", float(hoja_antes["total_venta"])) in filas and ("El presupuesto ya lleva estos porcentajes.",) in filas

    # Por porcentajes sí se mueve, y al usarlo vuelve a dar lo mismo.
    assert (await proyectos.put(f"{url}/sobrecosto", json={"modo": "porcentajes", "utilidad": "10"})).status_code == 204
    i = await _indirectos(proyectos, hoja)
    p = i["propuesta"]
    assert (i["ya_se_usa"], p["capturados"]["indirectos"], p["capturados"]["utilidad"], p["capturados"]["cargos"]) == (False, "10.0000", "10.0000", None)
    assert (await proyectos.put(f"{url}/sobrecosto", json={"modo": p["modo"], "factor": p["factor"], "ajusta": p["ajusta"], **p["capturados"]})).status_code == 204
    despues = await _indirectos(proyectos, hoja)
    assert (despues["ya_se_usa"], despues["propuesta"]["total_venta"], (await _ver(proyectos, hoja))["total_venta"]) == (True, p["total_venta"], p["total_venta"])

    # Con indirectos que ya no caben en el factor, se dice en vez de proponerlo.
    assert (await proyectos.put(f"{url}/sobrecosto", json={"modo": "factor", "factor": "0.95"})).status_code == 204
    i = await _indirectos(proyectos, hoja)
    assert i["propuesta"] is None and "ya pasan de lo que da el factor 0.95" in i["no_cabe"]

    # La copia trae los gastos, el programa y la forma de pago; cambiarlos no toca la primera.
    copia = await _crear(proyectos, copiar_de=hoja)
    c = await _indirectos(proyectos, copia)
    assert (c["indirectos"], c["condiciones"], c["financiamiento"]) == (i["indirectos"], i["condiciones"], i["financiamiento"])
    assert (await proyectos.delete(f"{H}/{copia}/gastos-de-campo/{c['campo'][0]['id']}")).status_code == 204
    assert len((await _indirectos(proyectos, hoja))["campo"]) == 1


async def test_quien_captura_y_que_no_se_puede(escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient) -> None:
    hoja, otra = await _crear(proyectos), await _crear(proyectos)
    gasto = {"descripcion": "Velador", "importe": "2500", "cada": "semana"}
    ajeno = (await proyectos.post(f"{H}/{otra}/gastos-de-campo", json=gasto)).json()["id"]
    for r in (await proyectos.patch(f"{H}/{hoja}/gastos-de-campo/{ajeno}", json={"importe": "1"}), await proyectos.delete(f"{H}/{hoja}/gastos-de-campo/{ajeno}")):
        assert r.status_code == 404
    # Uno de campo no se edita como de la oficina central.
    assert (await control.patch(f"{O}/gastos/{ajeno}", json={"importe": "1"})).status_code == 404
    for mal in ({"importe": "0"}, {"cada": "anio"}, {"descripcion": " "}, {"veces": "0"}):
        assert (await proyectos.post(f"{H}/{hoja}/gastos-de-campo", json={**gasto, **mal})).status_code == 422
    for mal in ({"dias_de_cobro": -1}, {"anticipo_pct": "101"}, {"estimaciones_cada": "año"}):
        assert (await proyectos.patch(f"{H}/{hoja}/condiciones-de-pago", json={**PAGO, **mal})).status_code == 422
    async with await _con_rol(escenario, "super_intendente") as si:
        assert (await si.get(f"{H}/{otra}/indirectos")).json()["campo"][0]["descripcion"] == "Velador"
        assert (await si.post(f"{H}/{otra}/gastos-de-campo", json=gasto)).status_code == 403
        assert (await si.patch(f"{H}/{otra}/condiciones-de-pago", json=PAGO)).status_code == 403
        assert (await si.post(f"{O}/gastos", json={"descripcion": "Renta", "importe": "1", "cada": "mes"})).status_code == 403
    async with await _con_rol(escenario, "residente") as residente:
        assert (await residente.get(f"{H}/{otra}/indirectos")).status_code == 403
    assert (await proyectos.patch(f"{H}/{otra}", json={"archivada": True})).status_code == 204
    r = await proyectos.delete(f"{H}/{otra}/gastos-de-campo/{ajeno}")
    assert r.status_code == 422 and "archivada" in r.text
