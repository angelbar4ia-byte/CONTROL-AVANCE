"""El catálogo que manda un cliente en Excel, de la revisión a la cotización con sus palabras, contra Postgres real (0232)."""

from __future__ import annotations

import io
import json
import uuid
from decimal import Decimal
from typing import Any

import httpx
import openpyxl

from tests.integracion.conftest import Escenario
from tests.integracion.test_catalogo_global_endtoend import _con_rol, _sql
from tests.integracion.test_cotizaciones_de_hoja_endtoend import Q, _cotizar
from tests.integracion.test_hojas_de_presupuesto_endtoend import (
    H,
    P,
    _agregar,
    _crear,
    _ver,
    base,
    control,
    costos,
    proyectos,
)

__all__ = ["base", "control", "costos", "proyectos"]

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MURO = "Muro de block hueco de 15x20x40 cm, incluye: materiales y mano de obra"
FIRME = "Firme de concreto de 8 cm de espesor"
FUENTE = "Fuente de cantera labrada"
FILAS: tuple[tuple[Any, ...], ...] = (
    ("CATÁLOGO DE CONCEPTOS",),
    (),
    ("Clave", "Descripción", "Unidad", "Cantidad", "P.U.", "Importe"),
    ("A", "ALBAÑILERÍA"),
    ("A.1", MURO, "M²", 10, 999, 9990),
    ("A.2", "muro.", "M2", 2.5),
    ("A.3", FIRME, "MTS2", 3),
    (None, "SUBTOTAL ALBAÑILERÍA", None, None, None, 9990),
    ("B", "EXTERIORES"),
    ("B.1", FUENTE, "PZA", 1),
    ("B.2", "Banca", None, 4),
)


def _excel(*filas: tuple[Any, ...], hoja: str = "Catálogo") -> bytes:
    libro = openpyxl.Workbook()
    libro.active.title = "Portada"
    pagina = libro.create_sheet(hoja)
    for i, fila in enumerate(filas, start=1):
        for j, valor in enumerate(fila, start=1):
            pagina.cell(row=i, column=j, value=valor)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


async def _revisar(c: httpx.AsyncClient, contenido: bytes, **datos: str) -> httpx.Response:
    return await c.post(f"{H}/importacion/vista-previa", files={"archivo": ("concurso.xlsx", contenido, XLSX)}, data=datos)


async def _importar(c: httpx.AsyncClient, contenido: bytes, elegidos: dict[int, str | None], **datos: str) -> httpx.Response:
    cuerpo = {"hoja": "Catálogo", "nombre": "Concurso 12", "elegidos": json.dumps(elegidos), **datos}
    return await c.post(f"{H}/importacion", files={"archivo": ("concurso.xlsx", contenido, XLSX)}, data=cuerpo)


def _fila(revision: dict[str, Any], fila: int) -> dict[str, Any]:
    return next(r for r in revision["renglones"] if r["fila"] == fila)


async def test_del_excel_del_cliente_a_la_cotizacion_con_sus_palabras(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    excel = _excel(*FILAS)
    r = await _revisar(proyectos, excel)
    assert r.status_code == 200, r.text
    revision = r.json()
    assert (revision["hojas"], revision["hoja"], revision["encabezados"], revision["trae_precios"]) == (["Portada", "Catálogo"], "Catálogo", 3, True)
    assert [(x["fila"], x["nivel"], x["clave"], x["razon"]) for x in revision["renglones"]] == [
        (4, 0, "A", None), (5, 1, "A.1", None), (6, 1, "A.2", "mismo_texto"), (7, 1, "A.3", None), (9, 0, "B", None), (10, 1, "B.1", None),
    ]
    assert (_fila(revision, 6)["concepto_id"], _fila(revision, 5)["sugerencias"]) == (base["muro"], [base["muro"]])
    assert (_fila(revision, 7)["unidades"], _fila(revision, 7)["sugerencias"], _fila(revision, 10)["unidades"]) == (["M2-HOJA"], [base["firme"]], [])
    assert [(f["fila"], f["motivo"], f["es_error"]) for f in revision["fuera"]] == [(8, "Es una suma", False), (11, "Falta la unidad", True)]
    assert (await proyectos.get(H)).json() == []

    r = await _importar(proyectos, excel, {5: base["muro"], 6: base["muro"], 7: base["firme"], 10: None}, cliente="Ayuntamiento")
    assert r.status_code == 201, r.text
    hoja = await _ver(proyectos, r.json()["id"])
    assert (hoja["nombre"], hoja["cliente"], hoja["origen"], Decimal(hoja["total"]), hoja["sin_precio"], hoja["por_pedir"]) == (
        "Concurso 12", "Ayuntamiento", "concurso.xlsx (catálogo del cliente)", 1250, 2, 2,
    )
    assert [(x["numero"], x["clave"], x["descripcion"], x["unidad"], x["clave_cliente"], x["descripcion_cliente"], x["unidad_cliente"]) for x in hoja["renglones"]] == [
        ("1", None, "ALBAÑILERÍA", None, "A", "ALBAÑILERÍA", None),
        ("1.1", "MURO", "MURO", "M2-HOJA", "A.1", MURO, "M²"),
        ("1.2", "MURO", "MURO", "M2-HOJA", "A.2", "muro.", "M2"),
        ("1.3", "FIRME", "FIRME", "M2-HOJA", "A.3", FIRME, "MTS2"),
        ("2", None, "EXTERIORES", None, "B", "EXTERIORES", None),
        ("2.1", None, FUENTE, "PZA", "B.1", FUENTE, "PZA"),
    ]

    # Lo que ya se decidió se recuerda, aunque llegue de otro cliente y escrito en mayúsculas.
    otra = (await _revisar(proyectos, _excel(FILAS[2], (1, FIRME.upper(), "m2", 5)))).json()
    assert (otra["renglones"][0]["concepto_id"], otra["renglones"][0]["razon"]) == (base["firme"], "ligado_antes")

    # La copia conserva lo que escribió, y a él se le cotiza con eso.
    copia = await _ver(proyectos, await _crear(proyectos, copiar_de=hoja["id"], cliente="Ayuntamiento"))
    assert [x["descripcion_cliente"] for x in copia["renglones"]] == [x["descripcion_cliente"] for x in hoja["renglones"]]
    for x in copia["renglones"]:
        if x["tipo"] == "concepto" and x["precio_unitario"] is None:
            assert (await proyectos.patch(f"{H}/{copia['id']}/renglones/{x['id']}", json={"cantidad": "0"})).status_code == 204
    c = await _cotizar(proyectos, copia["id"])
    archivo = await proyectos.get(f"{Q}/{c['id']}/archivo", params={"formato": "xlsx"})
    filas = [f for f in openpyxl.load_workbook(io.BytesIO(archivo.content)).active.iter_rows(values_only=True) if f[0] in ("1", "1.1", "1.2")]
    assert [f[:5] for f in filas] == [("1", "ALBAÑILERÍA", "A", None, None), ("1.1", MURO, "A.1", "M²", 10), ("1.2", "muro.", "A.2", "M2", 2.5)]


async def test_de_la_cotizacion_con_sus_palabras_nace_la_obra_con_las_nuestras(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    excel = _excel(FILAS[2], ("A", "ALBAÑILERÍA"), ("A.1", MURO, "M²", 10))
    hoja = (await _importar(proyectos, excel, {3: base["muro"]}, cliente="Ayuntamiento")).json()["id"]
    c = await _cotizar(proyectos, hoja)
    assert (await proyectos.post(f"{Q}/{c['id']}/respuesta", json={"respuesta": "aceptada"})).status_code == 204
    r = await control.post(f"{Q}/{c['id']}/obra", json={"cluster_id": str(escenario.cluster_id), "clave": "CONCURSO 12"})
    assert r.status_code == 201, r.text
    nodos = await _sql(
        "select n.nombre, n.clave from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id where o.id = :o order by n.orden", o=r.json()["obra_id"]
    )
    assert [tuple(n.values()) for n in nodos] == [("ALBAÑILERÍA", None), ("MURO", "MURO")]


async def test_no_se_crea_algo_distinto_de_lo_que_se_reviso(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient
) -> None:
    excel = _excel(*FILAS)
    todos: dict[int, str | None] = {5: base["muro"], 6: None, 7: None, 10: None}
    casos: list[tuple[dict[int, str | None], str]] = [
        ({5: base["muro"]}, "ya no es el que revisaste"), ({**todos, 11: None}, "ya no es el que revisaste"),
        ({**todos, 10: base["muro"]}, "Fila 10: el cliente la pide en PZA y MURO está en M2-HOJA"), ({**todos, 7: str(uuid.uuid4())}, "Fila 7: el concepto"),
    ]
    for elegidos, motivo in casos:
        r = await _importar(proyectos, excel, elegidos)
        assert r.status_code == 422 and motivo in r.text, r.text
    assert (await proyectos.post(f"{H}/importacion", files={"archivo": ("x.xlsx", excel, XLSX)}, data={"hoja": "Catálogo", "nombre": "X", "elegidos": "{"})).status_code == 422
    assert (await proyectos.get(H)).json() == []

    for contenido, hoja, motivo in (
        (_excel(("Clave", "Precio"), (1, 2)), "", "No se encontraron los encabezados"), (excel, "Otra", "no tiene la hoja"),
        (bytes.fromhex("d0cf11e0a1b11ae1"), "", "guárdalo como .xlsx"), (b"clave,concepto", "", "no es un Excel"), (b"", "", "vac"),
    ):
        r = await _revisar(proyectos, contenido, hoja=hoja)
        assert r.status_code == 422 and motivo in r.text, r.text
    async with await _con_rol(escenario, "super_intendente") as c:
        assert (await _revisar(c, excel)).status_code == 403
        assert (await _importar(c, excel, todos)).status_code == 403


async def test_un_renglon_se_liga_cambia_y_se_separa_despues(
    base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    excel = _excel(FILAS[2], ("A", "ALBAÑILERÍA"), ("A.1", MURO, "M²", 10))
    hoja = (await _importar(proyectos, excel, {3: None})).json()["id"]
    partida, renglon = (x["id"] for x in (await _ver(proyectos, hoja))["renglones"])

    async def cambiar(cuerpo: dict[str, Any], *, de: str = renglon, espera: int = 204) -> dict[str, Any]:
        r = await proyectos.patch(f"{H}/{hoja}/renglones/{de}", json=cuerpo)
        assert r.status_code == espera, r.text
        return next(x for x in (await _ver(proyectos, hoja))["renglones"] if x["id"] == de) if espera == 204 else r.json()

    # Fuera de catálogo su texto es uno solo: el que lee el cliente.
    x = await cambiar({"descripcion": f"{MURO}, 2 caras", "unidad": "m2-hoja"})
    assert (x["descripcion"], x["descripcion_cliente"], x["unidad"], x["unidad_cliente"]) == (f"{MURO}, 2 caras", f"{MURO}, 2 caras", "m2-hoja", "m2-hoja")

    # Ya estaba pedido: al ligarlo toma el precio y la solicitud queda atendida, aunque la liga Proyectos.
    assert (await proyectos.post(f"{H}/{hoja}/renglones/{renglon}/solicitud-de-precio", json={})).status_code == 201
    x = await cambiar({"concepto_id": base["muro"]})
    assert (x["clave"], x["descripcion"], x["descripcion_cliente"], Decimal(x["precio_unitario"]), x["solicitud_id"]) == (
        "MURO", "MURO", f"{MURO}, 2 caras", 100, None,
    )
    [solicitud] = (await costos.get(P)).json()
    assert (solicitud["estado"], solicitud["concepto_clave"], solicitud["resuelta_por"]) == ("atendida", "MURO", "proyectos Test")

    # Con otro concepto no se queda el precio del anterior.
    x = await cambiar({"concepto_id": base["firme"], "descripcion": MURO})
    assert (x["clave"], x["precio_unitario"], x["version_id"], x["descripcion"], x["descripcion_cliente"]) == ("FIRME", None, None, "FIRME", MURO)
    assert (await cambiar({"concepto_id": base["firme"], "cantidad": "7"}))["clave"] == "FIRME"

    x = await cambiar({"concepto_id": None})
    assert (x["concepto_id"], x["clave"], x["descripcion"], Decimal(x["cantidad"]), x["clave_cliente"]) == (None, None, MURO, 7, "A.1")

    await cambiar({"concepto_id": base["muro"]}, de=partida, espera=422)
    await cambiar({"concepto_id": str(uuid.uuid4())}, espera=404)
    assert (await cambiar({"descripcion": "OBRA NEGRA"}, de=partida))["descripcion_cliente"] == "OBRA NEGRA"
    await cambiar({"concepto_id": base["muro"]})
    await cambiar({"unidad": "PZA"}, espera=422)
    propio = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"])
    await cambiar({"concepto_id": None}, de=propio, espera=422)
    await cambiar({"descripcion": "Otro muro"}, de=propio, espera=422)
    pieza = await _agregar(proyectos, hoja, tipo="concepto", descripcion="Banca", unidad="PZA")
    assert "misma unidad" in (await cambiar({"concepto_id": base["muro"]}, de=pieza, espera=422))["detail"]


async def test_un_precio_pedido_se_queda_con_el_concepto_que_se_pidio(base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient) -> None:
    hoja = (await _importar(proyectos, _excel(FILAS[2], ("A.1", FIRME, "M2", 3)), {2: base["firme"]})).json()["id"]
    [renglon] = (await _ver(proyectos, hoja))["renglones"]

    async def pedir() -> dict[str, Any]:
        r = await proyectos.post(f"{H}/{hoja}/renglones/{renglon['id']}/solicitud-de-precio", json={})
        assert r.status_code == 201, r.text
        return (await _ver(proyectos, hoja))["renglones"][0]

    async def pasar_a(concepto: str | None) -> dict[str, Any]:
        r = await proyectos.patch(f"{H}/{hoja}/renglones/{renglon['id']}", json={"concepto_id": concepto})
        assert r.status_code == 204, r.text
        return (await _ver(proyectos, hoja))["renglones"][0]

    del_firme = (await pedir())["solicitud_id"]
    assert (await pasar_a(None))["solicitud_id"] is None
    suelta = (await pedir())["solicitud_id"]
    assert {s["id"]: s["concepto_clave"] for s in (await costos.get(P)).json() if s["estado"] == "pendiente"} == {del_firme: "FIRME", suelta: None}

    assert (await costos.post(f"{P}/{suelta}/rechazar", json={"respuesta": "No la hacemos"})).status_code == 204
    assert (await _ver(proyectos, hoja))["renglones"][0]["rechazo"] == "No la hacemos"
    x = await pasar_a(base["firme"])
    assert (x["rechazo"], x["solicitud_id"]) == (None, del_firme)


async def test_la_unidad_con_otro_nombre_y_un_texto_de_varias_hojas(
    base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    larga = "Suministro y colocación de salida eléctrica, incluye: " + "tubería, cableado, conexiones y pruebas; " * 200
    excel = _excel(FILAS[2], (1, larga, "SALIDA HOJA", 4))
    hoja = (await _importar(proyectos, excel, {2: None}, cliente="Ayuntamiento")).json()["id"]
    [renglon] = (await _ver(proyectos, hoja))["renglones"]
    assert (renglon["descripcion"], renglon["unidad"]) == (larga.strip(), "SALIDA HOJA")
    ruta = f"{H}/{hoja}/renglones/{renglon['id']}"
    assert (await proyectos.post(f"{ruta}/solicitud-de-precio", json={})).status_code == 201
    [solicitud] = [s for s in (await costos.get(P)).json() if s["estado"] == "pendiente"]
    assert solicitud["descripcion"] == larga.strip()

    # Todavía no es nuestra; cuando se da de alta con ese otro nombre, ya se puede ligar.
    assert (await proyectos.patch(ruta, json={"concepto_id": base["muro"]})).status_code == 422
    await _sql("update unidad set sinonimos = array['SALIDA HOJA'] where clave = 'M2-HOJA'")
    assert (await costos.post(f"{P}/{solicitud['id']}/ligar", json={"concepto_id": base["muro"]})).status_code == 204
    assert (await proyectos.post(f"{H}/{hoja}/precios", json={})).json() == {"cambiados": 1}
    c = await _cotizar(proyectos, hoja)
    for formato, inicio in (("xlsx", b"PK"), ("pdf", b"%PDF")):
        r = await proyectos.get(f"{Q}/{c['id']}/archivo", params={"formato": formato})
        assert (r.status_code == 200 and r.content.startswith(inicio)) or (formato == "pdf" and r.status_code == 503), r.text[:200]


async def test_la_base_no_acepta_datos_del_cliente_a_medias(base: dict[str, str], proyectos: httpx.AsyncClient) -> None:
    import pytest
    from sqlalchemy.exc import IntegrityError

    hoja = await _crear(proyectos)
    renglon = await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["muro"])
    for valores in ("clave_cliente = 'A.1'", "descripcion_cliente = ' '"):
        with pytest.raises(IntegrityError, match="ck_hoja_renglon_cliente"):
            await _sql(f"update hoja_renglon set {valores} where id = :i", i=renglon)
