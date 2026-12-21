"""Ingeniería para compras de una solicitud de cambio (S4, 0208) contra Postgres real.

Lo que solo se ve cruzando router -> caso de uso -> repositorios -> RLS:

 1. al autorizar se calcula la ingeniería de **lo adicional** (el delta, no el total):
    la lista de insumos sale de la composición vigente del concepto —con sus auxiliares
    anidados— × lo que se agrega, y la requisición agrupa los materiales por proveedor
    (los sin proveedor, en su propio grupo), en borrador y con folio por obra;
 2. una línea fuera de catálogo no inventa insumos: sale con su concepto e importe;
 3. autorizar dos veces no duplica y recalcular es idempotente (mismos folios);
 4. si una línea deja de estar autorizada, sus insumos salen de la lista y una
    requisición que se queda sin materiales queda anulada con su folio; si vuelve, se
    reactiva con el mismo folio;
 5. la autorización parcial solo calcula las líneas autorizadas;
 6. ven Control, Super intendente y Costos; el residente no; Costos no recalcula;
    otra organización no ve nada;
 7. el CSV de insumos y el de requisiciones salen con cabeceras, BOM y sin fórmulas; el Excel
    trae las dos hojas con las mismas filas;
 8. el proveedor sugerido del insumo agrupa la requisición al recalcular.
"""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    )


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def super_intendente(
    contexto_super_intendente: ContextoSesion,
) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_super_intendente) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    contexto = ContextoSesion(org_id=escenario.org_id, usuario_id=uuid.uuid4(), rol="costos")
    async with _cliente(contexto) as c:
        yield c


@pytest.fixture
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


async def _admin(sql: str, **parametros: object) -> list:
    """Una sentencia con el rol admin (arma o altera el escenario; no prueba RLS)."""
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            resultado = await conn.execute(text(sql), parametros)
            return list(resultado.all()) if resultado.returns_rows else []
    finally:
        await engine.dispose()


@pytest.fixture
async def catalogo(escenario: Escenario) -> dict[str, uuid.UUID]:
    """Un catálogo con composición: dos conceptos, un auxiliar anidado y cinco insumos.

    - `MURO` (la actividad del escenario, `cant_base` 100) lleva por unidad: cemento 0.5,
      arena 0.1, oficial 1.0 y **2 unidades del auxiliar** `AUX`, que a su vez lleva
      cemento 0.1 y varilla 0.25. Cemento por unidad = 0.5 + 2 × 0.1 = 0.7; varilla = 0.5.
    - `ALTA` (partida del catálogo que faltaba) lleva cemento 1 y varilla 1.
    - Cemento y varilla tienen proveedor; la arena, no.
    """
    org = escenario.org_id
    sufijo = uuid.uuid4().hex[:6]
    ids = {nombre: uuid.uuid4() for nombre in (
        "m2", "kg", "muro", "aux", "alta", "cemento", "arena", "varilla", "oficial", "revolvedora"
    )}
    await _admin(
        "insert into unidad (id, org_id, clave, nombre) values "
        "(:m2, :o, :km2, 'Metro cuadrado'), (:kg, :o, :kkg, 'Kilogramo')",
        m2=str(ids["m2"]), kg=str(ids["kg"]), o=str(org),
        km2=f"m2{sufijo}", kkg=f"kg{sufijo}",
    )
    insumos = (
        ("cemento", "material", "CEM", "Cemento gris", "kg", 200, "  Cementos del Norte "),
        ("arena", "material", "ARE", "Arena de río", "m2", 300, None),
        ("varilla", "material", "VAR", "Varilla 3/8", "kg", 25, "Aceros Ruiz"),
        ("oficial", "mano_obra", "OFI", "Oficial albañil", "m2", 500, None),
        ("revolvedora", "equipo", "REV", "Revolvedora", "m2", 80, None),
    )
    for nombre, tipo, pref, desc, unidad, costo, proveedor in insumos:
        await _admin(
            "insert into insumo (id, org_id, tipo, clave, descripcion, unidad_id, costo_base, proveedor_sugerido) "
            "values (:i, :o, cast(:t as tipo_insumo), :k, :d, :u, :c, :p)",
            i=str(ids[nombre]), o=str(org), t=tipo, k=f"{pref}-{sufijo}", d=desc,
            u=str(ids[unidad]), c=costo, p=proveedor,
        )
    for nombre, tipo, pref, desc in (
        ("muro", "concepto", "EST", "Muro de block"),
        ("aux", "auxiliar", "AUX", "Mortero de junteo"),
        ("alta", "concepto", "ACA", "Aplanado fino"),
    ):
        await _admin(
            "insert into concepto (id, org_id, tipo, clave, descripcion, unidad_id) "
            "values (:i, :o, cast(:t as tipo_concepto), :k, :d, :u)",
            i=str(ids[nombre]), o=str(org), t=tipo, k=f"{pref}-{sufijo}", d=desc, u=str(ids["m2"]),
        )
    filas = (
        # (concepto, tipo_hijo, hijo, categoria, cantidad)
        ("muro", "insumo", "cemento", "material", "0.5"),
        ("muro", "insumo", "arena", "material", "0.1"),
        ("muro", "insumo", "oficial", "mano_obra", "1"),
        ("muro", "insumo", "revolvedora", "equipo", "0.02"),
        ("muro", "concepto", "aux", "auxiliar", "2"),
        ("aux", "insumo", "cemento", "material", "0.1"),
        ("aux", "insumo", "varilla", "material", "0.25"),
        ("alta", "insumo", "cemento", "material", "1"),
        ("alta", "insumo", "varilla", "material", "1"),
    )
    for orden, (concepto, tipo_hijo, hijo, categoria, cantidad) in enumerate(filas):
        columna = "insumo_id" if tipo_hijo == "insumo" else "concepto_hijo_id"
        await _admin(
            f"insert into explosion (org_id, concepto_id, tipo_hijo, {columna}, categoria, cantidad, orden) "
            "values (:o, :c, cast(:th as tipo_hijo_explosion), :h, cast(:cat as categoria_explosion), :q, :ord)",
            o=str(org), c=str(ids[concepto]), th=tipo_hijo, h=str(ids[hijo]),
            cat=categoria, q=cantidad, ord=orden,
        )
    await _admin(
        "update actividad set concepto_id = :c where id = :a",
        c=str(ids["muro"]), a=str(escenario.actividad_id),
    )
    ids["sufijo"] = sufijo  # type: ignore[assignment]
    return ids


def _lineas(escenario: Escenario, cat: dict) -> list[dict]:
    return [
        {
            "tipo": "extra_catalogo",
            "actividad_id": str(escenario.actividad_id),
            "cantidad": "130",  # el TOTAL que se necesita: el delta es 30
            "justificacion": "Falta el eje 3",
        },
        {
            "tipo": "alta_catalogo",
            "concepto_id": str(cat["alta"]),
            "cantidad": "25",
            "justificacion": "El plano de acabados lo pedía",
        },
        {
            "tipo": "fuera_catalogo",
            "descripcion": "Demoler muro que el proyecto no traía",
            "unidad_id": str(cat["m2"]),
            "cantidad": "12.5",
            "justificacion": "Apareció al descubrir",
        },
    ]


async def _pedir(residente: httpx.AsyncClient, escenario: Escenario, cat: dict) -> str:
    respuesta = await residente.post(
        f"/api/v1/obras/{escenario.obra_id}/solicitudes-cambio",
        json={"motivo": "Cambios de la semana", "lineas": _lineas(escenario, cat)},
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["id"]


async def _autorizar(
    c: httpx.AsyncClient, solicitud_id: str, *, rechazar: tuple[int, ...] = ()
) -> httpx.Response:
    lineas = (await c.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json()
    decisiones = []
    for posicion, ln in enumerate(lineas):
        d: dict = {"linea_id": ln["id"], "autorizada": posicion not in rechazar}
        if posicion in rechazar:
            d["nota"] = "No procede"
        elif ln["tipo"] == "fuera_catalogo":
            d["precio_unitario"] = "350.50"
        decisiones.append(d)
    return await c.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver",
        json={
            "autorizada": True,
            "causa": "omision_de_proyecto",
            "impacto": "Sube el costo final",
            "orden_cambio": "OC-2026-014",
            "lineas": decisiones,
        },
    )


async def _ingenieria(c: httpx.AsyncClient, solicitud_id: str) -> dict:
    respuesta = await c.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _cantidades(ing: dict, orden: int | None = None) -> dict[str, Decimal]:
    """Cantidad por prefijo de clave de insumo (CEM, ARE…), de una línea o de todas."""
    salida: dict[str, Decimal] = {}
    for i in ing["insumos"]:
        if orden is not None and i["orden"] != orden:
            continue
        prefijo = i["insumo_clave"].split("-")[0]
        salida[prefijo] = salida.get(prefijo, Decimal(0)) + Decimal(i["cantidad"])
    return salida


def _requisiciones(ing: dict) -> dict[str, dict]:
    """Las requisiciones por proveedor (clave: nombre, «» = sin proveedor)."""
    return {r["proveedor"]: r for r in ing["requisiciones"]}


def _renglones(req: dict) -> dict[str, Decimal]:
    return {r["insumo_clave"].split("-")[0]: Decimal(r["cantidad"]) for r in req["renglones"]}


async def test_autorizar_calcula_los_insumos_del_delta_y_la_requisicion_por_proveedor(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)

    # Antes de resolver no hay nada que calcular.
    vacia = await _ingenieria(control, solicitud_id)
    assert vacia["insumos"] == [] and vacia["requisiciones"] == []

    respuesta = await _autorizar(control, solicitud_id)
    assert respuesta.status_code == 200, respuesta.text

    ing = await _ingenieria(control, solicitud_id)
    assert ing["obra_clave"] == "OBRA 01"
    assert ing["orden_cambio"] == "OC-2026-014"

    # Línea 1 (más cantidad: pidió 130 sobre 100 → delta 30): composición × 30, con el auxiliar anidado.
    linea1 = _cantidades(ing, orden=0)
    assert linea1 == {
        "CEM": Decimal("21"),  # (0.5 + 2 × 0.1) × 30
        "ARE": Decimal("3"),
        "VAR": Decimal("15"),  # 2 × 0.25 × 30
        "OFI": Decimal("30"),
        "REV": Decimal("0.6"),
    }
    assert {i["cantidad_adicional"] for i in ing["insumos"] if i["orden"] == 0} == {"30.000000"}
    cemento = next(i for i in ing["insumos"] if i["orden"] == 0 and i["insumo_clave"].startswith("CEM"))
    assert Decimal(cemento["cantidad_por_unidad"]) == Decimal("0.7")
    assert Decimal(cemento["costo_unitario"]) == Decimal("200")
    assert Decimal(cemento["importe"]) == Decimal("4200")

    # Línea 2 (partida del catálogo): composición × 25, sin restarle nada.
    assert _cantidades(ing, orden=1) == {"CEM": Decimal("25"), "VAR": Decimal("25")}

    # Línea 3 (fuera de catálogo): sin composición no hay insumos; solo concepto e importe.
    assert all(i["orden"] != 2 for i in ing["insumos"])
    assert len(ing["lineas_sin_insumos"]) == 1
    fuera = ing["lineas_sin_insumos"][0]
    assert fuera["motivo"] == "fuera_de_catalogo"
    assert fuera["descripcion"] == "Demoler muro que el proyecto no traía"
    assert Decimal(fuera["cantidad_adicional"]) == Decimal("12.5")
    assert Decimal(fuera["importe"]) == Decimal("4381.25")  # 12.5 × 350.50 que fijó Control
    assert Decimal(ing["importe_fuera_de_catalogo"]) == Decimal("4381.25")

    # Requisición: solo materiales, por proveedor, consolidados entre líneas; folio por obra.
    reqs = _requisiciones(ing)
    assert set(reqs) == {"Aceros Ruiz", "Cementos del Norte", ""}
    assert _renglones(reqs["Cementos del Norte"]) == {"CEM": Decimal("46")}
    assert _renglones(reqs["Aceros Ruiz"]) == {"VAR": Decimal("40")}
    assert _renglones(reqs[""]) == {"ARE": Decimal("3")}  # sin proveedor
    assert {r["estatus"] for r in reqs.values()} == {"borrador"}
    assert {r["orden_cambio"] for r in reqs.values()} == {"OC-2026-014"}
    folios = {nombre: r["folio_texto"] for nombre, r in reqs.items()}
    assert folios == {"Aceros Ruiz": "REQ-0001", "Cementos del Norte": "REQ-0002", "": "REQ-0003"}
    # La mano de obra y el equipo no se piden a un proveedor.
    assert all("OFI" not in _renglones(r) and "REV" not in _renglones(r) for r in reqs.values())

    # El delta quedó congelado: la actividad ya subió su techo a 130, y el cálculo sigue en 30.
    actividad = (await control.get(f"/api/v1/actividades/{escenario.actividad_id}")).json()
    assert Decimal(actividad["cant_autorizada"]) == 130
    assert Decimal(actividad["cant_base"]) == 100


async def test_autorizar_dos_veces_y_recalcular_no_duplican_y_conservan_los_folios(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, solicitud_id)).status_code == 200
    primera = await _ingenieria(control, solicitud_id)

    # Una segunda autorización no pasa: la solicitud ya está resuelta.
    otra = await _autorizar(control, solicitud_id)
    assert otra.status_code == 404, otra.text
    assert await _ingenieria(control, solicitud_id) == primera

    # Recalcular es idempotente: misma lista, mismos folios, mismas cifras (el delta es el congelado, no el techo de hoy).
    for _ in range(2):
        respuesta = await control.post(
            f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular"
        )
        assert respuesta.status_code == 200, respuesta.text
        again = respuesta.json()
        assert len(again["insumos"]) == len(primera["insumos"]) == 7
        assert _cantidades(again) == _cantidades(primera)
        assert {r["folio_texto"] for r in again["requisiciones"]} == {
            r["folio_texto"] for r in primera["requisiciones"]
        }
        assert len(again["requisiciones"]) == 3


async def test_la_autorizacion_parcial_solo_calcula_las_lineas_autorizadas(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    # Control rechaza la línea 1 (más cantidad) y autoriza la partida del catálogo y lo fuera de catálogo.
    assert (await _autorizar(control, solicitud_id, rechazar=(0,))).status_code == 200

    ing = await _ingenieria(control, solicitud_id)
    assert ing["estatus"] == "parcial"
    assert _cantidades(ing) == {"CEM": Decimal("25"), "VAR": Decimal("25")}
    reqs = _requisiciones(ing)
    assert set(reqs) == {"Aceros Ruiz", "Cementos del Norte"}  # no hay arena: venía de la línea rechazada
    assert [s["motivo"] for s in ing["lineas_sin_insumos"]] == ["fuera_de_catalogo"]
    # Lo rechazado no subió el techo ni dejó delta.
    actividad = (await control.get(f"/api/v1/actividades/{escenario.actividad_id}")).json()
    assert actividad["cant_autorizada"] is None


async def test_una_linea_que_deja_de_estar_autorizada_sale_y_su_requisicion_se_anula(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, solicitud_id)).status_code == 200
    antes = _requisiciones(await _ingenieria(control, solicitud_id))
    assert antes[""]["folio_texto"] == "REQ-0003"

    # La línea 1 deja de estar autorizada (la revierten/rechazan): ahí vivía la arena.
    await _admin(
        "update solicitud_cambio_linea set estatus = 'rechazada', nota_resolucion = 'Se revirtió' "
        "where solicitud_cambio_id = :s and orden = 0",
        s=solicitud_id,
    )
    recalculada = (
        await control.post(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular")
    ).json()
    assert _cantidades(recalculada) == {"CEM": Decimal("25"), "VAR": Decimal("25")}
    reqs = _requisiciones(recalculada)
    assert _renglones(reqs["Cementos del Norte"]) == {"CEM": Decimal("25")}
    assert _renglones(reqs["Aceros Ruiz"]) == {"VAR": Decimal("25")}
    # El grupo sin proveedor se quedó sin materiales: anulado, con su folio, sin renglones.
    assert reqs[""]["estatus"] == "anulada"
    assert reqs[""]["renglones"] == []
    assert reqs[""]["folio_texto"] == "REQ-0003"

    # Si la línea vuelve a estar autorizada, el grupo se reactiva con el mismo folio.
    await _admin(
        "update solicitud_cambio_linea set estatus = 'autorizada', nota_resolucion = null "
        "where solicitud_cambio_id = :s and orden = 0",
        s=solicitud_id,
    )
    de_vuelta = _requisiciones(
        (await control.post(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular")).json()
    )
    assert de_vuelta[""]["estatus"] == "borrador"
    assert de_vuelta[""]["folio_texto"] == "REQ-0003"
    assert _renglones(de_vuelta[""]) == {"ARE": Decimal("3")}


async def test_el_folio_es_por_obra_y_sigue_en_la_siguiente_solicitud(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    primera = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, primera)).status_code == 200
    segunda = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, segunda)).status_code == 200

    folios = sorted(
        r["folio"] for r in (await _ingenieria(control, segunda))["requisiciones"]
    )
    # La primera solicitud tomó 1 a 3 y no se reutilizan. La segunda ya no trae arena (ver abajo):
    # solo cemento y varilla de la partida del catálogo, dos proveedores.
    assert folios == [4, 5]
    # El delta de la segunda se calcula sobre el techo que dejó la primera (130 → 130 pedido = 0).
    ing = await _ingenieria(control, segunda)
    assert [s["motivo"] for s in ing["lineas_sin_insumos"]] == ["sin_cantidad", "fuera_de_catalogo"]


async def test_quien_ve_y_quien_calcula(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    super_intendente: httpx.AsyncClient,
    costos: httpx.AsyncClient,
    ajeno: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, solicitud_id)).status_code == 200
    url = f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria"

    for quien in (control, super_intendente, costos):
        ing = (await quien.get(url)).json()
        assert len(ing["requisiciones"]) == 3, ing
    assert (await residente.get(url)).status_code == 403
    assert (await residente.get(f"{url}/insumos.csv")).status_code == 403
    # Costos ve y exporta, pero no recalcula: eso es de quien autoriza.
    assert (await costos.get(f"{url}/requisiciones.csv")).status_code == 200
    assert (await costos.post(f"{url}/recalcular")).status_code == 403
    assert (await super_intendente.post(f"{url}/recalcular")).status_code == 200
    # Costos abre las solicitudes (solo lectura) para llegar a su ingeniería; no resuelve.
    assert (await costos.get("/api/v1/solicitudes-cambio")).status_code == 200
    assert (await costos.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).status_code == 200
    ajena = await ajeno.get(url)
    assert ajena.status_code == 404
    assert (await ajeno.post(f"{url}/recalcular")).status_code == 404


async def test_recalcular_una_solicitud_sin_resolver_no_calcula_nada(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    respuesta = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular"
    )
    assert respuesta.status_code == 404, respuesta.text


async def test_el_csv_de_insumos_y_el_de_requisiciones(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, solicitud_id)).status_code == 200
    # Una descripción que una hoja de cálculo tomaría por fórmula.
    await _admin(
        "update insumo set descripcion = '=SUMA(A1)' where id = :i", i=str(catalogo["arena"])
    )
    await control.post(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular")

    insumos = await control.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/insumos.csv")
    assert insumos.status_code == 200
    assert insumos.headers["content-type"].startswith("text/csv")
    assert insumos.headers["content-disposition"].startswith('attachment; filename="ingenieria-insumos-')
    assert insumos.content.startswith(b"\xef\xbb\xbf")  # BOM: Excel respeta los acentos
    filas = list(csv.DictReader(io.StringIO(insumos.content.decode("utf-8-sig"))))
    assert len(filas) == 7
    assert set(filas[0]) >= {"OBRA", "SOLICITUD", "ORDEN_CAMBIO", "CLAVE_INSUMO", "CANTIDAD", "IMPORTE"}
    assert {f["ORDEN_CAMBIO"] for f in filas} == {"OC-2026-014"}
    arena = next(f for f in filas if f["CLAVE_INSUMO"].startswith("ARE"))
    assert arena["DESCRIPCION"] == "'=SUMA(A1)"  # neutralizada
    assert Decimal(arena["CANTIDAD"]) == Decimal("3")
    assert arena["PROVEEDOR"] == ""

    requisiciones = await control.get(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/requisiciones.csv"
    )
    assert requisiciones.status_code == 200
    filas = list(csv.DictReader(io.StringIO(requisiciones.content.decode("utf-8-sig"))))
    assert len(filas) == 3  # cemento, varilla y arena, ya consolidados
    assert {f["PROVEEDOR"] for f in filas} == {"Aceros Ruiz", "Cementos del Norte", "SIN PROVEEDOR"}
    assert {f["FOLIO"] for f in filas} == {"REQ-0001", "REQ-0002", "REQ-0003"}
    assert {f["ESTATUS"] for f in filas} == {"borrador"}


async def test_el_proveedor_sugerido_mueve_el_insumo_de_grupo_al_recalcular(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, solicitud_id)).status_code == 200

    # El residente no toca el catálogo; Control fija el proveedor de la arena.
    assert (
        await residente.put(
            f"/api/v1/insumos/{catalogo['arena']}/proveedor-sugerido",
            json={"proveedor_sugerido": "Arenas del Valle"},
        )
    ).status_code == 403
    fijado = await control.put(
        f"/api/v1/insumos/{catalogo['arena']}/proveedor-sugerido",
        json={"proveedor_sugerido": "  Arenas   del Valle "},
    )
    assert fijado.status_code == 200, fijado.text
    assert fijado.json()["proveedor_sugerido"] == "Arenas del Valle"

    # Lo ya calculado no se mueve solo...
    assert set(_requisiciones(await _ingenieria(control, solicitud_id))) == {
        "Aceros Ruiz", "Cementos del Norte", ""
    }
    # ... se mueve al recalcular: la arena sale del grupo «sin proveedor» (anulado) y abre el suyo.
    reqs = _requisiciones(
        (await control.post(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular")).json()
    )
    assert _renglones(reqs["Arenas del Valle"]) == {"ARE": Decimal("3")}
    assert reqs["Arenas del Valle"]["folio_texto"] == "REQ-0004"
    assert reqs[""]["estatus"] == "anulada"
    # Quitar el proveedor se escribe vacío.
    quitado = await control.put(
        f"/api/v1/insumos/{catalogo['arena']}/proveedor-sugerido", json={"proveedor_sugerido": ""}
    )
    assert quitado.json()["proveedor_sugerido"] is None
    assert (
        await control.put(
            f"/api/v1/insumos/{uuid.uuid4()}/proveedor-sugerido", json={"proveedor_sugerido": "X"}
        )
    ).status_code == 404


async def test_el_excel_trae_insumos_y_requisiciones_con_las_mismas_filas_que_los_csv(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    from openpyxl import load_workbook

    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await _autorizar(control, solicitud_id)).status_code == 200
    await _admin(
        "update insumo set descripcion = '=SUMA(A1)' where id = :i", i=str(catalogo["arena"])
    )
    await control.post(f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular")
    base = f"/api/v1/solicitudes-cambio/{solicitud_id}/ingenieria"

    respuesta = await control.get(f"{base}/ingenieria.xlsx")
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert respuesta.headers["content-disposition"].startswith(
        'attachment; filename="ingenieria-compras-'
    )
    libro = load_workbook(io.BytesIO(respuesta.content))
    assert libro.sheetnames == ["Insumos", "Requisiciones"]

    for hoja, csv_url in (("Insumos", "insumos.csv"), ("Requisiciones", "requisiciones.csv")):
        csv_filas = list(
            csv.reader(io.StringIO((await control.get(f"{base}/{csv_url}")).content.decode("utf-8-sig")))
        )
        xlsx_filas = [
            ["" if c is None else str(c) for c in fila] for fila in libro[hoja].iter_rows(values_only=True)
        ]
        assert xlsx_filas == csv_filas, hoja
        assert len(xlsx_filas) > 1
    insumos = {c.value for fila in libro["Insumos"].iter_rows(min_row=2) for c in fila}
    assert "'=SUMA(A1)" in insumos  # neutralizada igual que en el CSV
