"""El análisis de los precios unitarios de una hoja y de una versión del catálogo, contra Postgres real."""

from __future__ import annotations

import io
import uuid
from decimal import Decimal
from typing import Any

import httpx
import openpyxl
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_catalogo_del_cliente_endtoend import _excel, _importar
from tests.integracion.test_catalogo_global_endtoend import _con_rol, _sql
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

G = "/api/v1/catalogo-global"
MATRIZ = [
    {"tipo_hijo": "concepto", "clave": "MORTERO", "categoria": "auxiliar", "cantidad": "0.02"},
    {"tipo_hijo": "insumo", "clave": "PEON", "categoria": "mano_obra", "cantidad": "0.1"},
    {"tipo_hijo": "insumo", "clave": "BLOCK", "categoria": "material", "cantidad": "12.5"},
]


@pytest.fixture
async def version(escenario: Escenario, base: dict[str, str], control: httpx.AsyncClient) -> str:
    """El precio autorizado de FIRME: 12.5 de block a $18.40, 0.1 de peón a $545 y 0.02 de mortero a $1,725 dan $319."""
    org, mortero = str(escenario.org_id), str(uuid.uuid4())
    insumos = {k: str(uuid.uuid4()) for k in ("BLOCK", "CEMENTO", "PEON")}
    for clave, tipo, costo in (("BLOCK", "material", "18.4"), ("CEMENTO", "material", "4150"), ("PEON", "mano_obra", "545")):
        await _sql(
            "insert into insumo (id, org_id, clave, descripcion, unidad_id, tipo, costo_base) values (:i, :o, :k, :d, :u, :t, :c)",
            i=insumos[clave], o=org, k=clave, d=f"{clave.title()} & más", u=base["unidad"], t=tipo, c=Decimal(costo),
        )
    await _sql(
        "insert into concepto (id, org_id, tipo, clave, descripcion, unidad_id) values (:i, :o, 'auxiliar', 'MORTERO', 'Mortero 1:4', :u)",
        i=mortero, o=org, u=base["unidad"],
    )
    for insumo, categoria, cantidad in (("CEMENTO", "material", "0.35"), ("PEON", "mano_obra", "0.5")):
        await _sql(
            "insert into explosion (org_id, concepto_id, tipo_hijo, insumo_id, categoria, cantidad) values (:o, :c, 'insumo', :i, :k, :q)",
            o=org, c=mortero, i=insumos[insumo], k=categoria, q=Decimal(cantidad),
        )
    r = await control.post(f"{G}/{base['firme']}/versiones", json={"motivo": "matriz", "enviar": True, "renglones": MATRIZ})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _archivo(c: httpx.AsyncClient, ruta: str, **params: str) -> dict[str, list[tuple[Any, ...]]]:
    """Las hojas del Excel, con sus filas sin los espacios de relleno."""
    r = await c.get(ruta, params={"formato": "xlsx", **params})
    assert r.status_code == 200, r.text
    libro = openpyxl.load_workbook(io.BytesIO(r.content))
    return {h.title: [tuple(v for v in f if v not in (None, "")) for f in h.iter_rows(values_only=True) if any(f)] for h in libro}


async def test_una_tarjeta_por_precio_con_sus_auxiliares_y_lo_que_no_se_puede_analizar(
    base: dict[str, str], version: str, proyectos: httpx.AsyncClient
) -> None:
    hoja = await _crear(proyectos, cliente="Ana")
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["firme"], cantidad="3")
    partida = await _agregar(proyectos, hoja, tipo="partida", descripcion="Anexo")
    for concepto in ("firme", "muro"):
        await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base[concepto], cantidad="1", parent_id=partida)
    await _agregar(proyectos, hoja, tipo="concepto", descripcion="=Fuente", unidad="pza", cantidad="1", parent_id=partida)
    ruta = f"{H}/{hoja}/analisis"

    libro = await _archivo(proyectos, ruta)
    assert list(libro) == ["Precios unitarios", "Auxiliares", "Sin análisis"]
    filas = libro["Precios unitarios"]
    assert filas[1:5] == [("Análisis de precios unitarios",), ("Cliente", "Ana"), ("Proyecto", "Casa Robles"), ("Presupuesto", "PRE-0001")]
    assert filas[6:] == [
        ("Nº 1, 2.1 · FIRME · M2-HOJA",),
        ("FIRME",),
        ("Clave", "Descripción", "Unidad", "Cantidad", "Costo", "Importe"),
        ("Materiales",),
        ("BLOCK", "Block & más", "M2-HOJA", 12.5, 18.4, 230),
        ("Materiales (72.1 %)", 230),
        ("Mano de obra",),
        ("PEON", "Peon & más", "M2-HOJA", 0.1, 545, 54.5),
        ("Mano de obra (17.08 %)", 54.5),
        ("Auxiliares",),
        ("MORTERO", "Mortero 1:4", "M2-HOJA", 0.02, 1725, 34.5),
        ("Auxiliares (10.82 %)", 34.5),
        ("Costo directo", 319),
        ("Sobrecosto 42.8571 %", 136.71),
        ("Precio de venta", 455.71),
    ]
    mortero = [f for f in libro["Auxiliares"] if f[0] in ("CEMENTO", "PEON", "Costo directo")]
    assert mortero == [("CEMENTO", "Cemento & más", "M2-HOJA", 0.35, 4150, 1452.5), ("PEON", "Peon & más", "M2-HOJA", 0.5, 545, 272.5), ("Costo directo", 1725)]
    assert libro["Sin análisis"][1:] == [("2.2", "MURO", "MURO", "Precio sin matriz"), ("2.3", "=Fuente", "Sin precio")]

    a_costo = await _archivo(proyectos, ruta, hasta="costo")
    assert a_costo["Precios unitarios"][-1] == ("Costo directo", 319)

    renglones = (await _ver(proyectos, hoja))["renglones"]
    por_numero = {x["numero"]: x["id"] for x in renglones}
    solo = await _archivo(proyectos, ruta, renglon_id=por_numero["2.1"])
    assert solo["Precios unitarios"][6] == ("Nº 2.1 · FIRME · M2-HOJA",) and "Sin análisis" not in solo
    sin_matriz = await proyectos.get(ruta, params={"renglon_id": por_numero["2.2"]})
    assert (sin_matriz.status_code, sin_matriz.json()["detail"]) == (422, "Precio sin matriz: no hay análisis que imprimir.")
    assert (await proyectos.get(ruta, params={"renglon_id": por_numero["2"]})).status_code == 404

    # Sin las bibliotecas nativas el servidor lo dice; con ellas, es un PDF.
    pdf = await proyectos.get(ruta)
    assert (pdf.status_code == 200 and pdf.content.startswith(b"%PDF")) or (pdf.status_code == 503 and "WeasyPrint" in pdf.text), pdf.text[:200]


async def test_dice_con_que_costo_entro_un_auxiliar_que_ya_cuesta_otra_cosa(
    escenario: Escenario, base: dict[str, str], version: str, proyectos: httpx.AsyncClient
) -> None:
    hoja = await _crear(proyectos)
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["firme"], cantidad="1")
    await _sql("update insumo set costo_base = 5000 where org_id = :o and clave = 'CEMENTO'", o=str(escenario.org_id))
    libro = await _archivo(proyectos, f"{H}/{hoja}/analisis")
    # El precio autorizado no se movió, y su tarjeta sigue sumando.
    assert ("MORTERO", "Mortero 1:4", "M2-HOJA", 0.02, 1725, 34.5) in libro["Precios unitarios"] and ("Costo directo", 319) in libro["Precios unitarios"]
    assert ("En estos precios entró con $1,725.00",) in libro["Auxiliares"] and ("Costo directo", 2022.5) in libro["Auxiliares"]

    await _sql("update insumo set costo_base = 0 where org_id = :o", o=str(escenario.org_id))
    libro = await _archivo(proyectos, f"{H}/{hoja}/analisis")
    assert ("CEMENTO", "Cemento & más", "M2-HOJA", 0.35, "Sin costo") in libro["Auxiliares"] and ("Costo directo", "Sin costo") in libro["Auxiliares"]


async def test_lo_que_mando_el_cliente_va_con_sus_palabras_y_nuestra_clave(base: dict[str, str], version: str, proyectos: httpx.AsyncClient) -> None:
    excel = _excel(("Clave", "Descripción", "Unidad", "Cantidad"), ("Ω/1", "Firme de concreto", "M2", 4))
    hoja = (await _importar(proyectos, excel, {2: base["firme"]})).json()["id"]
    filas = (await _archivo(proyectos, f"{H}/{hoja}/analisis"))["Precios unitarios"]
    assert filas[5:8] == [("Nº 1 · Ω/1 · M2",), ("Firme de concreto",), ("En nuestro catálogo: FIRME",)]


async def test_sin_ningun_precio_con_matriz_no_hay_que_imprimir(base: dict[str, str], proyectos: httpx.AsyncClient, escenario: Escenario) -> None:
    hoja = await _crear(proyectos)
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"], cantidad="1")
    r = await proyectos.get(f"{H}/{hoja}/analisis")
    assert (r.status_code, r.json()["detail"]) == (422, "Ninguno de sus conceptos tiene precio con matriz: no hay análisis que imprimir.")
    assert (await proyectos.get(f"{H}/{uuid.uuid4()}/analisis")).status_code == 404
    async with await _con_rol(escenario, "residente") as residente:
        assert (await residente.get(f"{H}/{hoja}/analisis")).status_code == 403


async def test_el_de_una_version_dice_cual_es_y_si_esta_autorizada(
    base: dict[str, str], version: str, costos: httpx.AsyncClient, proyectos: httpx.AsyncClient
) -> None:
    filas = (await _archivo(proyectos, f"{G}/versiones/{version}/analisis"))["Precios unitarios"]
    assert filas[2] == ("Versión", "1, activa") and filas[-1] == ("Costo directo", 319)

    r = await costos.post(f"{G}/{base['firme']}/versiones", json={"motivo": "sube", "enviar": True, "precio_unitario": "350", "precio_destajo": "0"})
    assert r.status_code == 201, r.text
    respuesta = await proyectos.get(f"{G}/versiones/{r.json()['id']}/analisis", params={"formato": "xlsx"})
    assert respuesta.status_code == 200, respuesta.text
    assert 'filename="FIRME-v2-analisis.xlsx"' in respuesta.headers["content-disposition"]
    filas = [tuple(v for v in f if v is not None) for f in openpyxl.load_workbook(io.BytesIO(respuesta.content)).active.iter_rows(values_only=True)]
    assert ("Versión", "2, por autorizar") in filas and ("Diferencia con su precio", 31) in filas and ("Costo directo", 350) in filas

    [muro] = [c for c in (await proyectos.get(G)).json() if c["concepto_id"] == base["muro"]]
    assert (await proyectos.get(f"{G}/versiones/{muro['version_id']}/analisis")).status_code == 422
    assert (await proyectos.get(f"{G}/versiones/{uuid.uuid4()}/analisis")).status_code == 404
