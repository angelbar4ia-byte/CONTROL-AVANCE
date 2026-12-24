"""La hoja de presupuesto y la solicitud de precio contra Postgres real (0224).

La cadena completa: Proyectos parte de lo cuantificado → falta un precio y lo pide → Costos lo prepara y Control de obra lo autoriza en
el catálogo → la solicitud queda atendida sola → la hoja avisa y Proyectos toma el precio.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_catalogo_global_endtoend import _con_rol, _sql

H = "/api/v1/hojas-de-presupuesto"
P = "/api/v1/solicitudes-de-precio"


@pytest.fixture
async def proyectos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "proyectos") as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "costos") as c:
        yield c


@pytest.fixture
async def control(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "control_obra") as c:
        yield c


@pytest.fixture
async def base(escenario: Escenario) -> dict[str, str]:
    """MURO a $100 y FIRME sin precio, cuantificados en el prototipo: 10 y 5 de muro en la misma partida, 3 de firme en la raíz."""
    org = str(escenario.org_id)
    ids = {k: str(uuid.uuid4()) for k in ("muro", "firme", "presupuesto", "unidad", "etapa", "nodo", "n1", "n2")}
    await _sql("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'M2-HOJA', 'Metro cuadrado')", i=ids["unidad"], o=org)
    for clave in ("muro", "firme"):
        await _sql(
            "insert into concepto (id, org_id, tipo, clave, descripcion, unidad_id) values (:c, :o, 'concepto', :k, :k, :u)",
            c=ids[clave], o=org, k=clave.upper(), u=ids["unidad"],
        )
    await _sql("insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo) values (:o, :c, 1, 100, 20)", o=org, c=ids["muro"])
    await _sql("insert into etapa_constructiva (id, org_id, clave, descripcion) values (:i, :o, 'E-HOJA', 'Muros')", i=ids["etapa"], o=org)
    pr = str(escenario.prototipo_id)
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, etapa_id) values (:i, :o, :p, 'etapa', 'Muros', :e)",
        i=ids["nodo"], o=org, p=pr, e=ids["etapa"],
    )
    for n in ("n1", "n2"):
        await _sql(
            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, concepto_id) values (:i, :o, :p, :padre, 'concepto', :n, :c)",
            i=ids[n], o=org, p=pr, padre=ids["nodo"], c=ids["muro"], n=n,
        )
    await _sql("insert into presupuesto (id, org_id, prototipo_id, version) values (:i, :o, :p, 1)", i=ids["presupuesto"], o=org, p=pr)
    for concepto, nodo, cantidad, orden in (("muro", "n1", 10, 0), ("muro", "n2", 5, 1), ("firme", None, 3, 2)):
        await _sql(
            "insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, prototipo_nodo_id, cantidad, precio_unitario, importe, orden) "
            "values (:o, :b, :c, cast(:n as uuid), :q, 77, 0, :k)",
            o=org, b=ids["presupuesto"], c=ids[concepto], n=ids[nodo] if nodo else None, q=cantidad, k=orden,
        )
    return ids


async def _crear(c: httpx.AsyncClient, **cuerpo: Any) -> str:
    r = await c.post(H, json={"nombre": "Casa Robles", **cuerpo})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _ver(c: httpx.AsyncClient, hoja: str) -> dict[str, Any]:
    r = await c.get(f"{H}/{hoja}")
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


async def _agregar(c: httpx.AsyncClient, hoja: str, **cuerpo: Any) -> str:
    r = await c.post(f"{H}/{hoja}/renglones", json=cuerpo)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _de(hoja: dict[str, Any], descripcion: str) -> dict[str, Any]:
    return next(r for r in hoja["renglones"] if r["descripcion"] == descripcion)


async def test_de_lo_cuantificado_al_precio_pedido_autorizado_y_tomado(
    base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    [origen] = [o for o in (await proyectos.get(f"{H}/origenes")).json() if o["presupuesto_id"] == base["presupuesto"]]
    assert origen["partidas"] == 3
    hoja_id = await _crear(proyectos, cliente="Familia Robles", presupuesto_id=base["presupuesto"])
    hoja = await _ver(proyectos, hoja_id)
    # El precio es el del catálogo ($100), no el que traía el presupuesto ($77); el mismo concepto en la misma partida se suma.
    assert [(r["numero"], r["descripcion"], r["importe"] and Decimal(r["importe"])) for r in hoja["renglones"]] == [
        ("1", "Muros", 1500), ("1.1", "MURO", 1500), ("2", "FIRME", None),
    ]
    assert (Decimal(hoja["total"]), hoja["sin_precio"], hoja["folio"]) == (1500, 1, "PRE-0001")

    firme = _de(hoja, "FIRME")["id"]
    pedir = f"{H}/{hoja_id}/renglones/{firme}/solicitud-de-precio"
    primera = await proyectos.post(pedir, json={"nota": "Es para el viernes"})
    assert primera.status_code == 201, primera.text
    assert (await proyectos.post(pedir, json={})).json() == primera.json()
    muro = _de(hoja, "MURO")["id"]
    assert (await proyectos.post(f"{H}/{hoja_id}/renglones/{muro}/solicitud-de-precio", json={})).status_code == 409
    [solicitud] = (await costos.get(P, params={"estado": "pendiente"})).json()
    assert (solicitud["concepto_clave"], solicitud["hoja_folio"], solicitud["nota"]) == ("FIRME", "PRE-0001", "Es para el viernes")

    version = await costos.post(
        f"/api/v1/catalogo-global/{base['firme']}/versiones", json={"motivo": "Lo pidió Proyectos", "enviar": True, "precio_unitario": "50", "precio_destajo": "0"}
    )
    assert version.status_code == 201, version.text
    assert _de(await _ver(proyectos, hoja_id), "FIRME")["solicitud_id"] == solicitud["id"]
    assert (await control.post(f"/api/v1/catalogo-global/versiones/{version.json()['id']}/autorizar")).status_code == 204

    [solicitud] = (await costos.get(P)).json()
    assert solicitud["estado"] == "atendida" and solicitud["resuelta_por"] == "control_obra Test"
    hoja = await _ver(proyectos, hoja_id)
    assert (hoja["por_actualizar"], Decimal(hoja["total"]), Decimal(hoja["al_actualizar"])) == (1, 1500, 1650)
    assert (await proyectos.post(f"{H}/{hoja_id}/precios", json={})).json() == {"cambiados": 1}
    hoja = await _ver(proyectos, hoja_id)
    assert (Decimal(hoja["total"]), hoja["sin_precio"], hoja["por_actualizar"]) == (1650, 0, 0)


async def test_si_el_catalogo_sube_la_hoja_avisa_y_no_cambia_sola(base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient) -> None:
    hoja_id = await _crear(proyectos)
    await _agregar(proyectos, hoja_id, tipo="concepto", concepto_id=base["muro"], cantidad="2")
    r = await control.post(
        f"/api/v1/catalogo-global/{base['muro']}/versiones", json={"motivo": "Sube", "enviar": True, "precio_unitario": "120", "precio_destajo": "20"}
    )
    assert r.status_code == 201, r.text
    hoja = await _ver(proyectos, hoja_id)
    assert (Decimal(hoja["total"]), Decimal(hoja["al_actualizar"]), _de(hoja, "MURO")["version"]) == (200, 240, 1)
    copia = await _ver(proyectos, await _crear(proyectos, copiar_de=hoja_id))
    assert (Decimal(copia["total"]), copia["origen"], copia["folio"]) == (200, f"Copia de {hoja['folio']}", "PRE-0002")


async def test_una_version_elegida_se_sigue_aunque_no_sea_la_principal(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    otra = str(uuid.uuid4())
    await _sql(
        "insert into version_concepto (id, org_id, concepto_id, version, pu, precio_destajo, huella) "
        "select :i, org_id, id, 9, 130, 0, 'alto-3' from concepto where id = :c",
        i=otra, c=base["muro"],
    )
    hoja_id = await _crear(proyectos)
    muro = await _agregar(proyectos, hoja_id, tipo="concepto", concepto_id=base["muro"], cantidad="1")
    assert (await proyectos.patch(f"{H}/{hoja_id}/renglones/{muro}", json={"version_id": otra})).status_code == 204
    hoja = await _ver(proyectos, hoja_id)
    assert (Decimal(hoja["total"]), _de(hoja, "MURO")["version"], hoja["por_actualizar"]) == (130, 9, 0)
    await _sql("update version_concepto set estado = 'retirada' where id = :i", i=otra)
    assert Decimal((await _ver(proyectos, hoja_id))["al_actualizar"]) == 100
    assert (await proyectos.patch(f"{H}/{hoja_id}/renglones/{muro}", json={"version_id": otra})).status_code == 422


async def test_lo_que_no_esta_en_el_catalogo_se_pide_se_liga_y_toma_su_precio(
    base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    hoja_id = await _crear(proyectos)
    assert (await proyectos.post(f"{H}/{hoja_id}/renglones", json={"tipo": "concepto", "descripcion": "Pérgola"})).status_code == 422
    pergola = await _agregar(proyectos, hoja_id, tipo="concepto", descripcion="Pérgola", unidad="m2-hoja", cantidad="4")
    pieza = await _agregar(proyectos, hoja_id, tipo="concepto", descripcion="Farol", unidad="pza", cantidad="4")
    ids = [
        (await proyectos.post(f"{H}/{hoja_id}/renglones/{r}/solicitud-de-precio", json={})).json()["id"] for r in (pergola, pieza)
    ]
    ligar = {"concepto_id": base["muro"]}
    assert (await proyectos.post(f"{P}/{ids[0]}/ligar", json=ligar)).status_code == 403
    assert (await costos.post(f"{P}/{ids[1]}/ligar", json=ligar)).status_code == 422
    assert (await costos.post(f"{P}/{ids[0]}/ligar", json=ligar)).status_code == 204
    assert (await costos.post(f"{P}/{ids[0]}/ligar", json=ligar)).status_code == 409
    assert (await costos.post(f"{P}/{ids[1]}/rechazar", json={"respuesta": "Ya no se fabrica"})).status_code == 204
    estados = {s["id"]: (s["estado"], s["respuesta"]) for s in (await proyectos.get(P)).json()}
    assert estados == {ids[0]: ("atendida", None), ids[1]: ("rechazada", "Ya no se fabrica")}
    assert (await proyectos.post(f"{H}/{hoja_id}/precios", json={"renglones": [pergola]})).json() == {"cambiados": 1}
    assert Decimal(_de(await _ver(proyectos, hoja_id), "MURO")["importe"]) == 400


async def test_organizar_la_hoja(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja_id = await _crear(proyectos)
    a = await _agregar(proyectos, hoja_id, tipo="partida", descripcion="A")
    b = await _agregar(proyectos, hoja_id, tipo="partida", descripcion="B")
    muro = await _agregar(proyectos, hoja_id, tipo="concepto", concepto_id=base["muro"], parent_id=a, cantidad="1.5")
    url = f"{H}/{hoja_id}/renglones"
    assert (await proyectos.post(f"{url}/{b}/mover", json={"direccion": "arriba"})).status_code == 204
    assert (await proyectos.patch(f"{url}/{a}", json={"parent_id": b})).status_code == 204
    assert [(r["numero"], r["descripcion"]) for r in (await _ver(proyectos, hoja_id))["renglones"]] == [("1", "B"), ("1.1", "A"), ("1.1.1", "MURO")]
    assert (await proyectos.patch(f"{url}/{b}", json={"parent_id": a})).status_code == 422
    assert (await proyectos.patch(f"{url}/{muro}", json={"cantidad": "2", "parent_id": None})).status_code == 204
    hoja = await _ver(proyectos, hoja_id)
    assert (_de(hoja, "MURO")["numero"], Decimal(hoja["total"])) == ("2", 200)
    assert (await proyectos.patch(f"{url}/{muro}", json={"descripcion": "Otro"})).status_code == 422
    assert (await proyectos.delete(f"{url}/{b}")).status_code == 204
    assert [r["descripcion"] for r in (await _ver(proyectos, hoja_id))["renglones"]] == ["MURO"]
    assert (await proyectos.patch(f"{H}/{hoja_id}", json={"archivada": True, "cliente": "Otro"})).status_code == 204
    assert (await proyectos.delete(f"{url}/{muro}")).status_code == 422
    assert (await proyectos.patch(f"{H}/{hoja_id}", json={"archivada": False})).status_code == 204
    [resumen] = (await proyectos.get(H)).json()
    assert (resumen["cliente"], resumen["archivada_en"], Decimal(resumen["total"])) == ("Otro", None, 200)


async def test_quien_entra(base: dict[str, str], escenario: Escenario, proyectos: httpx.AsyncClient) -> None:
    hoja_id = await _crear(proyectos)
    async with await _con_rol(escenario, "super_intendente") as si:
        assert (await si.get(f"{H}/{hoja_id}")).status_code == 200
        assert (await si.post(H, json={"nombre": "X"})).status_code == 403
    async with await _con_rol(escenario, "residente") as residente:
        assert (await residente.get(H)).status_code == 403


async def test_el_precio_de_venta_por_factor_por_porcentajes_y_en_la_copia(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja_id = await _crear(proyectos)
    await _agregar(proyectos, hoja_id, tipo="concepto", concepto_id=base["muro"], cantidad="7")
    hoja = await _ver(proyectos, hoja_id)
    # Sin tocar nada, costo ÷ 0.7: 100 → 142.86 por unidad.
    assert (Decimal(hoja["total"]), Decimal(hoja["total_venta"]), hoja["venta"]["sobrecosto_pct"]) == (700, Decimal("1000.02"), "42.8571")
    assert hoja["venta"]["cargos"] == [] and Decimal(hoja["venta"]["redondeo"]) == Decimal("0.02")

    url = f"{H}/{hoja_id}/sobrecosto"
    assert (await proyectos.put(url, json={"modo": "factor", "factor": "0.7", "indirectos": "60"})).status_code == 422
    assert (await proyectos.put(url, json={"modo": "porcentajes"})).status_code == 422
    assert (await proyectos.put(url, json={"modo": "factor", "factor": "0.7", "indirectos": "20"})).status_code == 204
    venta = (await _ver(proyectos, hoja_id))["venta"]
    assert [(c["concepto"], c["pct"], c["derivado"]) for c in venta["cargos"]] == [
        ("indirectos", "20.0000", False), ("financiamiento", None, False), ("utilidad", "19.0476", True), ("cargos", None, False),
    ]
    assert (await proyectos.put(url, json={"modo": "porcentajes", "indirectos": "10", "utilidad": "10"})).status_code == 204
    copia = await _ver(proyectos, await _crear(proyectos, copiar_de=hoja_id))
    assert (Decimal(copia["total_venta"]), copia["venta"]["modo"]) == (847, "porcentajes")
    [fila] = [h for h in (await proyectos.get(H)).json() if h["id"] == hoja_id]
    assert Decimal(fila["total_venta"]) == 847


async def test_la_explosion_usa_la_matriz_de_la_version_presupuestada(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    block = str(uuid.uuid4())
    await _sql(
        "insert into insumo (id, org_id, clave, descripcion, unidad_id, tipo, costo_base) values (:i, :o, 'BLOCK-HOJA', 'Block', :u, 'material', 5)",
        i=block, o=str(escenario.org_id), u=base["unidad"],
    )

    async def matriz(cantidad: str) -> None:
        r = await control.post(
            f"/api/v1/catalogo-global/{base['firme']}/versiones",
            json={
                "motivo": "matriz", "enviar": True,
                "renglones": [{"tipo_hijo": "insumo", "clave": "BLOCK-HOJA", "categoria": "material", "cantidad": cantidad, "costo_unitario": "5"}],
            },
        )
        assert r.status_code == 201, r.text

    await matriz("12")
    hoja_id = await _crear(proyectos)
    for concepto in ("firme", "muro"):
        await _agregar(proyectos, hoja_id, tipo="concepto", concepto_id=base[concepto], cantidad="3")
    # El catálogo cambia después: la hoja sigue con la versión con que se presupuestó.
    await matriz("20")
    e = (await proyectos.get(f"{H}/{hoja_id}/explosion")).json()
    [insumo] = e["insumos"]
    assert (insumo["clave"], insumo["descripcion"], Decimal(insumo["cantidad"]), Decimal(insumo["importe"])) == ("BLOCK-HOJA", "Block", 36, 180)
    assert [(s["clave"], Decimal(s["importe"]), s["motivo"]) for s in e["sin_desglose"]] == [("MURO", 300, "Precio sin matriz")]
    assert (Decimal(e["total"]), Decimal(e["costo_directo"]), Decimal(e["diferencia"])) == (480, 480, 0)


async def test_empieza_con_el_factor_con_que_cotiza_la_organizacion(escenario: Escenario, proyectos: httpx.AsyncClient) -> None:
    await _sql(
        "insert into configuracion (org_id, ambito, clave, valor) values (:o, 'global', 'cotizacion_factor', '0.65'::jsonb)", o=str(escenario.org_id)
    )
    assert Decimal((await _ver(proyectos, await _crear(proyectos)))["venta"]["factor"]) == Decimal("0.65")
