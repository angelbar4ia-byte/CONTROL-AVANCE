"""La cotización de una hoja, de la emisión a la obra, contra Postgres real (0227)."""

from __future__ import annotations

import io
import uuid
from decimal import Decimal
from typing import Any

import httpx
import openpyxl

from obractrl.adapters.export.cotizacion_de_hoja import cotizacion_a_html
from tests.integracion.conftest import Escenario
from tests.integracion.test_catalogo_global_endtoend import _sql
from tests.integracion.test_hojas_de_presupuesto_endtoend import (
    H,
    _agregar,
    _crear,
    _de,
    _ver,
    base,
    control,
    costos,
    proyectos,
)

__all__ = ["base", "control", "costos", "proyectos"]

Q = "/api/v1/cotizaciones-de-hoja"


async def _cotizar(c: httpx.AsyncClient, hoja: str, **cuerpo: Any) -> dict[str, Any]:
    r = await c.post(f"{H}/{hoja}/cotizaciones", json=cuerpo)
    assert r.status_code == 201, r.text
    [cotizacion] = [x for x in (await c.get(f"{H}/{hoja}/cotizaciones")).json() if x["id"] == r.json()["id"]]
    resultado: dict[str, Any] = cotizacion
    return resultado


async def _hoja_lista(c: httpx.AsyncClient, base: dict[str, str]) -> str:
    """De lo cuantificado: 15 de muro a $100 en «Muros» y firme sin precio, que se deja en cero."""
    hoja = await _crear(c, cliente="Familia Robles", presupuesto_id=base["presupuesto"])
    firme = _de(await _ver(c, hoja), "FIRME")["id"]
    assert (await c.post(f"{H}/{hoja}/cotizaciones", json={})).status_code == 422
    assert (await c.patch(f"{H}/{hoja}/renglones/{firme}", json={"cantidad": "0"})).status_code == 204
    return hoja


async def test_la_cotizacion_es_una_foto_y_la_nueva_reemplaza_a_la_anterior(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _hoja_lista(proyectos, base)
    primera = await _cotizar(proyectos, hoja, iva_pct="16", vigencia_dias=15, condiciones="Anticipo del 30 %")
    # 15 × 142.86, y 16 % de IVA.
    assert (primera["folio"], Decimal(primera["subtotal"]), Decimal(primera["iva"]), Decimal(primera["total"])) == (
        "COT-0001", Decimal("2142.90"), Decimal("342.86"), Decimal("2485.76"),
    )
    assert (primera["estado"], primera["vencida"], Decimal(primera["costo_directo"])) == ("enviada", False, 1500)

    [en_lista] = [h for h in (await proyectos.get(H)).json() if h["id"] == hoja]
    assert en_lista["ultima_cotizacion"] == {"folio": "COT-0001", "estado": "enviada", "vencida": False}

    muro = _de(await _ver(proyectos, hoja), "MURO")["id"]
    assert (await proyectos.patch(f"{H}/{hoja}/renglones/{muro}", json={"cantidad": "1"})).status_code == 204
    segunda = await _cotizar(proyectos, hoja)
    assert (Decimal(segunda["total"]), segunda["iva"]) == (Decimal("142.86"), None)
    lista = (await proyectos.get(f"{H}/{hoja}/cotizaciones")).json()
    assert [(c["folio"], c["estado"], Decimal(c["total"])) for c in lista] == [
        ("COT-0002", "enviada", Decimal("142.86")), ("COT-0001", "reemplazada", Decimal("2485.76")),
    ]
    assert (await proyectos.post(f"{Q}/{primera['id']}/respuesta", json={"respuesta": "aceptada"})).status_code == 409


async def test_el_archivo_lleva_precios_de_venta_y_nunca_el_costo(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _hoja_lista(proyectos, base)
    c = await _cotizar(proyectos, hoja, iva_pct="16")
    r = await proyectos.get(f"{Q}/{c['id']}/archivo", params={"formato": "xlsx"})
    assert r.status_code == 200 and 'filename="COT-0001.xlsx"' in r.headers["content-disposition"]
    celdas = [v for fila in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows(values_only=True) for v in fila if v is not None]
    assert {"Familia Robles", "Muros", "MURO", 142.86, 2142.9, 342.86, 2485.76} <= set(celdas)
    assert not {100, 1500, 0.7, "FIRME"} & set(celdas)
    resumido = await proyectos.get(f"{Q}/{c['id']}/archivo", params={"formato": "xlsx", "detalle": "partidas"})
    celdas = [v for fila in openpyxl.load_workbook(io.BytesIO(resumido.content)).active.iter_rows(values_only=True) for v in fila if v is not None]
    assert "Muros" in celdas and "MURO" not in celdas and 142.86 not in celdas
    # Sin las bibliotecas nativas el servidor lo dice; con ellas, es un PDF.
    pdf = await proyectos.get(f"{Q}/{c['id']}/archivo")
    assert (pdf.status_code == 200 and pdf.content.startswith(b"%PDF")) or (pdf.status_code == 503 and "WeasyPrint" in pdf.text), pdf.text[:200]


def test_el_html_del_pdf_escapa_lo_capturado() -> None:
    from datetime import UTC, date, datetime

    renglon = {"tipo": "concepto", "nivel": 0, "numero": "1", "descripcion": "Muro <b>", "clave": "M&1", "unidad": "m2", "cantidad": Decimal("0.003500")}
    c = {
        "folio": "COT-0009", "organizacion": "Obras & Más", "cliente": "Ana", "nombre": "Casa", "condiciones": "50 %\nal inicio", "vence_en": date(2026, 6, 1),
        # Las 3 de la mañana UTC del día 2 todavía son el día 1 en México.
        "creada_en": datetime(2026, 5, 2, 3, tzinfo=UTC), "iva_pct": None, "total": Decimal("1234.5"),
        "renglones": [{**renglon, "precio_unitario": Decimal("10"), "importe": Decimal("0.04"), "costo_unitario": Decimal("7.77")}],
    }
    html = cotizacion_a_html(c)
    for esperado in ("Obras &amp; Más", "Muro &lt;b&gt;", "M&amp;1", ">0.0035<", "01/05/2026", "01/06/2026", "Total más IVA", "$1,234.50"):
        assert esperado in html
    assert "7.77" not in html


async def test_de_la_aceptada_nace_la_obra_con_su_arbol_y_su_presupuesto(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    hoja = await _hoja_lista(proyectos, base)
    muros = _de(await _ver(proyectos, hoja), "Muros")["id"]
    # El mismo concepto dos veces en la misma partida son dos renglones, y dos actividades.
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="2", parent_id=muros)
    extras = await _agregar(proyectos, hoja, tipo="partida", descripcion="Extras del cliente")
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="1", parent_id=extras)
    c = await _cotizar(proyectos, hoja)
    alta = {"cluster_id": str(escenario.cluster_id), "clave": "ROBLES 77"}
    assert (await control.post(f"{Q}/{c['id']}/obra", json=alta)).status_code == 409
    assert (await proyectos.post(f"{Q}/{c['id']}/respuesta", json={"respuesta": "aceptada", "nota": "Por correo"})).status_code == 204
    assert (await proyectos.post(f"{H}/{hoja}/cotizaciones", json={})).status_code == 409
    assert (await proyectos.post(f"{Q}/{c['id']}/obra", json=alta)).status_code == 403

    # La pantalla manda la misma llave en todo el intento: corregir la clave de la obra no debe chocar con ella.
    llave = {"Idempotency-Key": str(uuid.uuid4())}
    [existente] = await _sql("select clave from obra where id = :i", i=str(escenario.obra_id))
    repetida = await control.post(f"{Q}/{c['id']}/obra", json={**alta, "clave": existente["clave"]}, headers=llave)
    assert repetida.status_code == 422 and "Ya existe la obra" in repetida.text
    # Un prototipo con esa clave no estorba: el de la obra lleva consecutivo.
    await _sql("update prototipo set clave = 'ROBLES 77' where id = :i", i=str(escenario.prototipo_id))

    r = await control.post(f"{Q}/{c['id']}/obra", json=alta, headers=llave)
    assert r.status_code == 201, r.text
    creada = r.json()
    assert (creada["actividades_generadas"], creada["motivo_sin_generar"], creada["partidas_sin_lugar"]) == (3, None, ["Extras del cliente"])
    arbol = (await control.get(f"/api/v1/obras/{creada['obra_id']}/arbol")).json()
    assert arbol["forma_de_arranque"] == "cotizacion"
    segunda = await control.post(f"{Q}/{c['id']}/obra", json={**alta, "clave": "ROBLES 78"})
    assert segunda.status_code == 409 and "ROBLES 77" in segunda.text
    [fila] = (await proyectos.get(f"{H}/{hoja}/cotizaciones")).json()
    assert (fila["obra_id"], fila["respuesta"], fila["respondida_por"]) == (creada["obra_id"], "Por correo", "proyectos Test")


async def test_no_se_acepta_una_vencida_y_otra_organizacion_no_la_ve(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _hoja_lista(proyectos, base)
    c = await _cotizar(proyectos, hoja, vigencia_dias=1)
    await _sql("alter table cotizacion_de_hoja disable trigger tr_cotizacion_de_hoja_fija")
    await _sql("update cotizacion_de_hoja set vence_en = current_date - 5 where id = :i", i=c["id"])
    await _sql("alter table cotizacion_de_hoja enable trigger tr_cotizacion_de_hoja_fija")
    assert (await proyectos.get(f"{H}/{hoja}/cotizaciones")).json()[0]["vencida"] is True
    r = await proyectos.post(f"{Q}/{c['id']}/respuesta", json={"respuesta": "aceptada"})
    assert r.status_code == 422 and "venció" in r.text
    assert (await proyectos.post(f"{Q}/{c['id']}/respuesta", json={"respuesta": "rechazada"})).status_code == 204
    assert (await proyectos.get(f"{Q}/{uuid.uuid4()}/archivo")).status_code == 404


async def test_que_cambio_entre_dos_cotizaciones_del_mismo_cliente(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    hoja = await _hoja_lista(proyectos, base)
    farol = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="1")
    primera = await _cotizar(proyectos, hoja, iva_pct="16")

    # Más muro, sin el de la raíz, con otro precio en el catálogo y con otro sobrecosto.
    muro = _de(await _ver(proyectos, hoja), "MURO")["id"]
    assert (await proyectos.patch(f"{H}/{hoja}/renglones/{muro}", json={"cantidad": "20"})).status_code == 204
    assert (await proyectos.delete(f"{H}/{hoja}/renglones/{farol}")).status_code == 204
    r = await control.post(
        f"/api/v1/catalogo-global/{base['muro']}/versiones", json={"motivo": "Sube", "enviar": True, "precio_unitario": "110", "precio_destajo": "20"}
    )
    assert r.status_code == 201, r.text
    assert (await proyectos.post(f"{H}/{hoja}/precios", json={})).json() == {"cambiados": 1}
    assert (await proyectos.put(f"{H}/{hoja}/sobrecosto", json={"modo": "factor", "factor": "0.8"})).status_code == 204
    segunda = await _cotizar(proyectos, hoja)

    # Otra hoja para el mismo cliente, escrito de otra forma; y una de otro cliente.
    copia = await _crear(proyectos, copiar_de=hoja, cliente="familia  ROBLÉS")
    tercera = await _cotizar(proyectos, copia)
    ajena = await _crear(proyectos, copiar_de=hoja, cliente="Ana")
    await _cotizar(proyectos, ajena)

    r = await proyectos.get(f"{Q}/{primera['id']}/comparables")
    assert [(c["folio"], c["misma_hoja"]) for c in r.json()] == [("COT-0003", False), ("COT-0002", True)]

    async def comparar(una: str, otra: str) -> dict[str, Any]:
        r = await proyectos.get(f"{Q}/{una}/comparacion", params={"con": otra})
        assert r.status_code == 200, r.text
        cuerpo: dict[str, Any] = r.json()
        return cuerpo

    c = await comparar(primera["id"], segunda["id"])
    assert (await comparar(segunda["id"], primera["id"])) == c
    assert (c["antes"]["folio"], c["ahora"]["folio"], Decimal(c["antes"]["sobrecosto_pct"]), c["ahora"]["iva"]) == ("COT-0001", "COT-0002", Decimal("42.86"), None)
    # 15 → 20 de muro a $142.86; de $100 a $110 de costo son $157.15; y de factor 0.7 a 0.8, $137.50. Se quitó uno de $142.86.
    motivos = {k: Decimal(c[k]) for k in ("agregado", "quitado", "por_cantidad", "por_costo", "por_sobrecosto")}
    assert motivos == {
        "agregado": 0, "quitado": Decimal("-142.86"), "por_cantidad": Decimal("714.30"), "por_costo": Decimal("285.80"), "por_sobrecosto": Decimal("-393.00"),
    }
    assert sum(motivos.values()) == Decimal(c["diferencia"]) == Decimal(segunda["subtotal"]) - Decimal(primera["subtotal"])
    assert [(x["tipo"], x["partida"], x["clave"], x["descripcion_anterior"]) for x in c["cambios"]] == [
        ("cambiado", "Muros", "MURO", None), ("quitado", None, "MURO", None),
    ]
    assert Decimal(c["cambios"][0]["ahora"]["precio"]) == Decimal("137.5") and c["cambios"][1]["ahora"] is None

    # La copia tiene renglones nuevos, pero son los mismos conceptos en las mismas partidas.
    entre_hojas = await comparar(segunda["id"], tercera["id"])
    assert (entre_hojas["cambios"], entre_hojas["iguales"], Decimal(entre_hojas["diferencia"])) == ([], 1, 0)
    assert (await proyectos.get(f"{Q}/{primera['id']}/comparacion", params={"con": str(uuid.uuid4())})).status_code == 404
