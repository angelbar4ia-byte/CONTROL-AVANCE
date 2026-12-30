"""Devolverle al cliente el Excel que mandó, con los precios de la cotización, contra Postgres real (0235)."""

from __future__ import annotations

import io
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import unquote

import httpx
import openpyxl

from obractrl.adapters.api.archivos import CONTENT_TYPE_XLSM
from tests.integracion.conftest import Escenario
from tests.integracion.test_catalogo_del_cliente_endtoend import (
    FIRME,
    MURO,
    XLSX,
    _excel,
    _importar,
)
from tests.integracion.test_catalogo_global_endtoend import _con_rol, _sql
from tests.integracion.test_cotizaciones_de_hoja_endtoend import Q, _cotizar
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

D = Decimal
FILAS: tuple[tuple[Any, ...], ...] = (
    ("CONCURSO 12",),
    (),
    ("Clave", "Descripción", "Unidad", "Cantidad", "P.U.", "Importe", "Observaciones"),
    ("A", "ALBAÑILERÍA"),
    ("A.1", MURO, "M²", 10, None, "=ROUND(D5*E5,2)"),
    ("A.2", "muro.", "M2", None, None, "=ROUND(D6*E6,2)"),
    ("A.3", FIRME, "MTS2", 3, None, "=ROUND(D7*E7,2)"),
    (None, "SUBTOTAL", None, None, None, "=SUM(F5:F7)"),
    (None, "TOTAL CON I.V.A.", None, None, None, "=F8*1.16"),
)


async def _hoja_de_su_excel(c: httpx.AsyncClient, base: dict[str, str], **datos: str) -> str:
    """El muro a $142.86 de venta: 10 como lo pide y 2.5 donde dejó la cantidad en blanco. El firme no se cotiza."""
    r = await _importar(c, _excel(*FILAS), {5: base["muro"], 6: base["muro"], 7: base["firme"]}, cliente="Ayuntamiento", **datos)
    assert r.status_code == 201, r.text
    hoja: str = r.json()["id"]
    suyos = {x["clave_cliente"]: x["id"] for x in (await _ver(c, hoja))["renglones"]}
    for clave, cantidad in (("A.2", "2.5"), ("A.3", "0")):
        assert (await c.patch(f"{H}/{hoja}/renglones/{suyos[clave]}", json={"cantidad": cantidad})).status_code == 204
    return hoja


async def _revisar(c: httpx.AsyncClient, cotizacion: str, archivo: tuple[str, bytes] | None = None, **datos: Any) -> dict[str, Any]:
    r = await c.post(f"{Q}/{cotizacion}/excel-del-cliente", data=datos, files=archivo and {"archivo": (*archivo, XLSX)})
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


async def _bajar(c: httpx.AsyncClient, cotizacion: str, archivo: tuple[str, bytes] | None = None, **datos: Any) -> tuple[str, dict[str, Any]]:
    """Con qué nombre llega y lo que se ve en la hoja de su catálogo."""
    r = await c.post(f"{Q}/{cotizacion}/excel-del-cliente/archivo", data=datos, files=archivo and {"archivo": (*archivo, XLSX)})
    assert r.status_code == 200, r.text
    libro = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)
    assert libro.sheetnames == ["Portada", "Catálogo"]
    return unquote(r.headers["content-disposition"].partition("UTF-8''")[2]), {c.coordinate: c.value for f in libro["Catálogo"].iter_rows() for c in f if c.value is not None}


async def test_su_mismo_excel_vuelve_con_los_precios_de_la_cotizacion(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    c = await _cotizar(proyectos, await _hoja_de_su_excel(proyectos, base), iva_pct="16")
    assert c["con_excel_del_cliente"] is True
    r = await _revisar(proyectos, c["id"])
    assert (r["archivo"], r["hojas"], r["hoja"]) == ("concurso.xlsx", ["Portada", "Catálogo"], "Catálogo")
    assert ([x["letra"] for x in r["columnas"]], r["columnas"][0]["encabezado"]) == (["E", "F", "G"], "P.U.")
    assert (r["precio"], r["importe"], r["letra"]) == ("E", "F", "ninguna")
    assert (r["conceptos"], r["con_precio"], r["ya_traian"], r["sin_cantidad"], r["distintas"], r["no_estan"], r["por_completar"]) == (3, 2, 0, 1, [], [], [])
    assert (r["total"], r["subtotal_cotizado"], c["subtotal"]) == ("1785.75",) * 3
    assert [(x["fila"], x["clave"], x["motivo"]) for x in r["sin_precio"]] == [(7, "A.3", "No está en la cotización")]

    nombre, celdas = await _bajar(proyectos, c["id"])
    assert nombre == "concurso - COT-0001.xlsx"
    assert {k: celdas.get(k) for k in ("D5", "E5", "F5", "D6", "E6", "F6", "D7", "E7", "F7", "F8", "F9")} == {
        "D5": 10, "E5": 142.86, "F5": 1428.6, "D6": 2.5, "E6": 142.86, "F6": 357.15, "D7": 3, "E7": None, "F7": 0, "F8": 1785.75, "F9": 2071.47,
    }


async def test_se_elige_donde_va_cada_cosa_y_con_que_cantidades(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _hoja_de_su_excel(proyectos, base)
    muro = next(x["id"] for x in (await _ver(proyectos, hoja))["renglones"] if x["clave_cliente"] == "A.1")
    assert (await proyectos.patch(f"{H}/{hoja}/renglones/{muro}", json={"cantidad": "12"})).status_code == 204
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="1")
    c = await _cotizar(proyectos, hoja)
    r = await _revisar(proyectos, c["id"])
    # El importe va por la cantidad que él puso; si no, no le cuadraría.
    assert [(x["fila"], D(x["suya"]), D(x["cotizada"])) for x in r["distintas"]] == [(5, 10, 12)]
    assert (r["total"], r["subtotal_cotizado"]) == ("1785.75", "2214.33")
    assert [(x["partida"], x["clave"], x["descripcion"], D(x["cantidad"]), x["importe"]) for x in r["no_estan"]] == [(None, "MURO", "MURO", 1, "142.86")]
    assert (await _revisar(proyectos, c["id"], nuestras_cantidades="true"))["total"] == "2071.47"

    _, celdas = await _bajar(proyectos, c["id"], letra="nueva", importe="ninguna", nuestras_cantidades="true")
    assert (celdas["D5"], celdas["F5"], celdas["H3"], celdas["H5"]) == (12, 1714.32, "Precio con letra", "CIENTO CUARENTA Y DOS PESOS 86/100 M.N.")
    _, celdas = await _bajar(proyectos, c["id"], precio="G")
    assert (celdas["G5"], "E5" in celdas) == (142.86, False)
    for datos, motivo in (({"precio": "ninguna"}, "Falta decir"), ({"precio": "B"}, "no puede ir un precio"), ({"precio": "e1"}, "pattern"), ({"hoja": "Otra"}, "Otra")):
        for ruta in ("excel-del-cliente", "excel-del-cliente/archivo"):
            mal = await proyectos.post(f"{Q}/{c['id']}/{ruta}", data=datos)
            assert mal.status_code == 422 and motivo in mal.text, mal.text


async def test_la_copia_de_la_hoja_comparte_el_archivo(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    copia = await _crear(proyectos, copiar_de=await _hoja_de_su_excel(proyectos, base), cliente="Ayuntamiento")
    c = await _cotizar(proyectos, copia)
    assert c["con_excel_del_cliente"] is True
    nombre, celdas = await _bajar(proyectos, c["id"])
    assert (nombre, celdas["F8"]) == ("concurso - COT-0001.xlsx", 1785.75)
    [n] = await _sql("select count(*) as archivos, count(distinct a.id) as usados from archivo_del_cliente a join hoja_presupuesto h on h.archivo_cliente_id = a.id")
    assert (n["archivos"], n["usados"]) == (2, 1)


async def test_un_excel_que_no_se_importo_se_llena_por_lo_que_dice(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    hoja = await _crear(proyectos, cliente="Ana", presupuesto_id=base["presupuesto"])
    firme = _de(await _ver(proyectos, hoja), "FIRME")["id"]
    assert (await proyectos.patch(f"{H}/{hoja}/renglones/{firme}", json={"cantidad": "0"})).status_code == 204
    c = await _cotizar(proyectos, hoja)
    assert c["con_excel_del_cliente"] is False
    r = await proyectos.post(f"{Q}/{c['id']}/excel-del-cliente")
    assert r.status_code == 422 and "no empezó con un Excel" in r.text

    suyo = ("Catálogo de Ana.XLSM", _excel(("Concepto", "Unidad", "Cantidad"), ("Muro", "m2-hoja", 15), ("Pintura", "m2", 3)))
    revision = await _revisar(proyectos, c["id"], suyo)
    assert (revision["con_precio"], revision["precio"], revision["importe"], revision["total"]) == (1, "nueva", "nueva", "2142.90")
    r = await proyectos.post(f"{Q}/{c['id']}/excel-del-cliente/archivo", files={"archivo": (*suyo, XLSX)})
    assert (r.headers["content-type"], unquote(r.headers["content-disposition"]).partition("UTF-8''")[2]) == (CONTENT_TYPE_XLSM, "Catálogo de Ana - COT-0001.xlsm")

    ajeno = ("otro.xlsx", _excel(("Concepto", "Unidad", "Cantidad"), ("Puente", "pza", 1)))
    assert (await _revisar(proyectos, c["id"], ajeno))["con_precio"] == 0
    r = await proyectos.post(f"{Q}/{c['id']}/excel-del-cliente/archivo", files={"archivo": (*ajeno, XLSX)})
    assert r.status_code == 422 and "Ningún concepto" in r.text
    r = await proyectos.post(f"{Q}/{c['id']}/excel-del-cliente", files={"archivo": ("x.xlsx", b"PK nada", XLSX)})
    assert r.status_code == 422


async def test_solo_lo_baja_quien_ve_los_presupuestos(escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    c = await _cotizar(proyectos, await _hoja_de_su_excel(proyectos, base))
    for rol, estado in (("super_intendente", 200), ("residente", 403)):
        async with await _con_rol(escenario, rol) as alguien:
            for ruta in ("excel-del-cliente", "excel-del-cliente/archivo"):
                assert (await alguien.post(f"{Q}/{c['id']}/{ruta}")).status_code == estado
    assert (await proyectos.post(f"{Q}/{uuid.uuid4()}/excel-del-cliente/archivo")).status_code == 404
