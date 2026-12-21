"""Entrega al ERP externo de punta a punta contra Postgres real (S6, migración 0210).

Lo que solo se ve cruzando router -> caso de uso -> repositorio -> RLS:

 1. solo se entrega lo **autorizado** (las líneas rechazadas y pendientes no salen)
    y la fila trae folio, cantidades, delta, precio, causa, quién paga (D-559),
    orden de cambio y quién autorizó;
 2. la entrega se registra (quién, cuándo, filtros, hash, filas) y marca las líneas:
    «solo lo no exportado» ya no las ofrece y re-exportar pide confirmación;
 3. el mismo contenido tiene el mismo hash, y bajar de nuevo da el mismo archivo;
 4. CSV con BOM, coma y encabezados fijos; JSON con `esquema_version`; Excel con
    sus hojas; diccionario completo;
 5. solo Control de obra y Costos; el resto, 403, y la base lo repite;
 6. dos entregas simultáneas de «lo no exportado» no se llevan lo mismo;
 7. entregar no cambia nada de las solicitudes, las líneas ni la obra.
"""

from __future__ import annotations

import asyncio
import csv
import io
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.domain.obras.entrega_erp import CAMPOS_DE_LINEAS
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

ENCABEZADOS = [c.nombre for c in CAMPOS_DE_LINEAS]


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
async def supervisor(contexto_supervisor: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_supervisor) as c:
        yield c


@pytest.fixture
async def super_intendente(
    contexto_super_intendente: ContextoSesion,
) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_super_intendente) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    """Un usuario de Costos de la misma organización (el escenario no trae uno)."""
    usuario = uuid.uuid4()
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "insert into usuario (id, org_id, nombre, email, rol) "
                    "values (:id, :org, 'Costos Test', :email, 'costos')"
                ),
                {"id": str(usuario), "org": str(escenario.org_id), "email": f"cos-{usuario.hex[:8]}@test.mx"},
            )
    finally:
        await engine.dispose()
    contexto = ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol="costos")
    async with _cliente(contexto) as c:
        yield c


@pytest.fixture
async def catalogo(escenario: Escenario) -> dict[str, uuid.UUID]:
    unidad, concepto, vieja = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sufijo = unidad.hex[:6]
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, :k, 'Metro cuadrado')"),
                {"i": str(unidad), "o": str(escenario.org_id), "k": f"m2{sufijo}"},
            )
            await conn.execute(
                text(
                    "insert into concepto (id, org_id, clave, descripcion, unidad_id) "
                    "values (:i, :o, :k, 'Aplanado fino', :u)"
                ),
                {"i": str(concepto), "o": str(escenario.org_id), "k": f"ACA-{sufijo}", "u": str(unidad)},
            )
            await conn.execute(
                text(
                    "insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada, cant_ejecutada) "
                    "values (:i, :o, :b, 'Muro de tabique', 40, 40, 10)"
                ),
                {"i": str(vieja), "o": str(escenario.org_id), "b": str(escenario.obra_id)},
            )
            # Una composición para la partida del catálogo: lo que S4 convierte en insumos y requisición.
            insumo = uuid.uuid4()
            await conn.execute(
                text(
                    "insert into insumo (id, org_id, tipo, clave, descripcion, unidad_id, costo_base, proveedor_sugerido) "
                    "values (:i, :o, 'material', :k, 'Cemento gris', :u, 200, 'Cementos del Norte')"
                ),
                {"i": str(insumo), "o": str(escenario.org_id), "k": f"CEM-{sufijo}", "u": str(unidad)},
            )
            await conn.execute(
                text(
                    "insert into explosion (org_id, concepto_id, tipo_hijo, insumo_id, categoria, cantidad, orden) "
                    "values (:o, :c, 'insumo', :i, 'material', 2, 0)"
                ),
                {"o": str(escenario.org_id), "c": str(concepto), "i": str(insumo)},
            )
    finally:
        await engine.dispose()
    return {"unidad": unidad, "concepto": concepto, "vieja": vieja}


def _lineas(escenario: Escenario, catalogo: dict[str, uuid.UUID]) -> list[dict]:
    return [
        {"tipo": "extra_catalogo", "actividad_id": str(escenario.actividad_id), "cantidad": "130",
         "justificacion": "Falta el eje 3"},
        {"tipo": "alta_catalogo", "concepto_id": str(catalogo["concepto"]), "cantidad": "25",
         "justificacion": "El plano de acabados lo pedía"},
        {"tipo": "fuera_catalogo", "descripcion": "Demoler muro que el proyecto no traía",
         "unidad_id": str(catalogo["unidad"]), "cantidad": "12.5", "justificacion": "Apareció al descubrir"},
        {"tipo": "sustitucion", "sustituye_a": str(catalogo["vieja"]), "descripcion": "Muro de block",
         "cantidad": "40", "justificacion": "El cliente cambió el material"},
    ]


async def _pedir(residente: httpx.AsyncClient, escenario: Escenario, lineas: list[dict], **extra: object) -> str:
    cuerpo = {"motivo": "Cambios de la semana", "causa_propuesta": "omision_de_proyecto", "lineas": lineas, **extra}
    r = await residente.post(f"/api/v1/obras/{escenario.obra_id}/solicitudes-cambio", json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()["id"]


AUTORIZAR = {
    "causa": "peticion_nueva_del_cliente",
    "impacto": "Sube el costo final; lo paga el cliente",
    "orden_cambio": "OC-2026-014",
}


async def _autorizar(c: httpx.AsyncClient, solicitud_id: str, *, rechazar: tuple[str, ...] = ()) -> None:
    """Autoriza la solicitud con el precio de Control en lo que lo pide; rechaza los tipos de `rechazar`."""
    lineas = (await c.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json()
    decisiones = []
    for ln in lineas:
        if ln["tipo"] in rechazar:
            decisiones.append({"linea_id": ln["id"], "autorizada": False, "nota": "No procede"})
        elif ln["tipo"] == "fuera_catalogo" or (ln["tipo"] == "sustitucion" and ln["concepto_id"] is None):
            decisiones.append({"linea_id": ln["id"], "autorizada": True, "precio_unitario": "350.50"})
    r = await c.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver",
        json={"autorizada": True, "lineas": decisiones, **AUTORIZAR},
    )
    assert r.status_code == 200, r.text


def _base(escenario: Escenario) -> str:
    return f"/api/v1/obras/{escenario.obra_id}"


async def _vista(c: httpx.AsyncClient, escenario: Escenario, **params: object) -> dict:
    r = await c.get(f"{_base(escenario)}/entrega-erp/vista-previa", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _generar(c: httpx.AsyncClient, escenario: Escenario, **cuerpo: object) -> httpx.Response:
    return await c.post(f"{_base(escenario)}/entregas-erp", json=cuerpo)


def _por_tipo(filas: list[dict]) -> dict[str, dict]:
    return {f["tipo_linea"]: f for f in filas}


async def test_sin_nada_autorizado_no_hay_que_entregar(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    await _pedir(residente, escenario, _lineas(escenario, catalogo))  # solicitada, sin resolver
    vista = await _vista(control, escenario)
    assert vista["total"] == 0 and vista["filas"] == []
    assert vista["esquema_version"] == "1.0"
    assert vista["campos"] == ENCABEZADOS

    r = await _generar(control, escenario)
    assert r.status_code == 422, r.text
    assert (await control.get(f"{_base(escenario)}/entregas-erp")).json() == []


async def test_la_fila_trae_todo_lo_que_pide_el_esquema(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, _lineas(escenario, catalogo))
    await _autorizar(control, solicitud_id)

    vista = await _vista(control, escenario)
    assert (vista["total"], vista["nuevas"], vista["ya_exportadas"]) == (4, 4, 0)
    filas = _por_tipo(vista["filas"])
    assert set(filas) == {"extra_catalogo", "alta_catalogo", "fuera_catalogo", "sustitucion"}

    extra = filas["extra_catalogo"]
    assert extra["folio_solicitud"].startswith("SC-") and len(extra["folio_solicitud"]) == 9
    assert extra["obra"] == "OBRA 01"
    assert extra["numero_linea"] == "1"
    assert (extra["cantidad_anterior"], extra["cantidad_autorizada"], extra["cantidad_delta"]) == ("100", "130", "30")
    assert extra["causa"] == "peticion_nueva_del_cliente"
    assert extra["quien_paga"] == "cliente"
    assert extra["orden_cambio"] == "OC-2026-014"
    assert extra["impacto"].startswith("Sube el costo")
    assert extra["autorizado_por"] == "Control Test"
    assert extra["solicitado_por"] == "Residente Test"
    assert extra["autorizado_en"].endswith("Z") and extra["solicitado_en"].endswith("Z")
    assert extra["estatus_solicitud"] == "autorizada"
    assert extra["origen"] == "tecleada"
    assert extra["precio_fuente"] == "sin_precio" and extra["importe"] == ""
    assert extra["id_control_cambio"]
    assert extra["ya_exportada"] is False

    alta = filas["alta_catalogo"]
    assert alta["concepto_clave"].startswith("ACA-") and alta["concepto_descripcion"] == "Aplanado fino"
    assert alta["unidad"].startswith("m2")
    assert (alta["cantidad_anterior"], alta["cantidad_delta"]) == ("0", "25")

    fuera = filas["fuera_catalogo"]
    assert fuera["concepto_clave"] == "" and fuera["concepto_descripcion"] == "Demoler muro que el proyecto no traía"
    assert fuera["precio_unitario"] == "350.5" and fuera["precio_fuente"] == "autorizado_por_control"
    assert Decimal(fuera["importe"]) == Decimal("12.5") * Decimal("350.50")

    sustitucion = filas["sustitucion"]
    assert sustitucion["sustituye_a"] == "Muro de tabique"


async def test_una_segunda_subida_parte_del_techo_anterior(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    primera = [{"tipo": "extra_catalogo", "actividad_id": str(escenario.actividad_id), "cantidad": "130", "justificacion": "a"}]
    segunda = [{"tipo": "extra_catalogo", "actividad_id": str(escenario.actividad_id), "cantidad": "150", "justificacion": "b"}]
    await _autorizar(control, await _pedir(residente, escenario, primera))
    await _autorizar(control, await _pedir(residente, escenario, segunda))

    filas = (await _vista(control, escenario))["filas"]
    assert [(f["cantidad_anterior"], f["cantidad_autorizada"], f["cantidad_delta"]) for f in filas] == [
        ("100", "130", "30"),
        ("130", "150", "20"),
    ]


async def test_solo_lo_autorizado_sale_y_la_parcial_deja_fuera_lo_rechazado(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, _lineas(escenario, catalogo))
    await _autorizar(control, solicitud_id, rechazar=("alta_catalogo", "sustitucion"))

    filas = (await _vista(control, escenario))["filas"]
    assert sorted(f["tipo_linea"] for f in filas) == ["extra_catalogo", "fuera_catalogo"]
    assert {f["estatus_solicitud"] for f in filas} == {"parcial"}

    # Filtro por tipo.
    solo_fuera = await _vista(control, escenario, tipos=["fuera_catalogo"])
    assert [f["tipo_linea"] for f in solo_fuera["filas"]] == ["fuera_catalogo"]


async def test_las_fechas_acotan_por_cuando_se_autorizo(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    assert (await _vista(control, escenario, desde="2000-01-01", hasta="2999-12-31"))["total"] == 4
    assert (await _vista(control, escenario, desde="2999-01-01"))["total"] == 0
    assert (await _vista(control, escenario, hasta="2000-01-01"))["total"] == 0
    malo = await control.get(
        f"{_base(escenario)}/entrega-erp/vista-previa", params={"desde": "2026-12-31", "hasta": "2026-01-01"}
    )
    assert malo.status_code == 422


async def test_entregar_registra_marca_y_pide_confirmar_lo_ya_entregado(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))

    r = await _generar(control, escenario, formato="csv", nota="Corte de diciembre")
    assert r.status_code == 201, r.text
    primera = r.json()
    assert primera["numero"] >= 1 and primera["filas"] == 4 and primera["filas_reexportadas"] == 0
    assert primera["esquema_version"] == "1.0" and len(primera["hash_contenido"]) == 64

    # Lo entregado ya no se ofrece como nuevo.
    assert (await _vista(control, escenario))["total"] == 0
    r = await _generar(control, escenario)
    assert r.status_code == 422

    # Incluir lo ya entregado lo marca, con el número de la entrega.
    con_todo = await _vista(control, escenario, solo_no_exportado="false")
    assert (con_todo["total"], con_todo["nuevas"], con_todo["ya_exportadas"]) == (4, 0, 4)
    assert {f["ultima_entrega"] for f in con_todo["filas"]} == {primera["numero"]}
    assert all(f["ya_exportada"] for f in con_todo["filas"])
    # El mismo contenido tiene el mismo hash que ya se entregó.
    assert con_todo["hash_contenido"] == primera["hash_contenido"]

    # Re-exportar sin confirmar: 409; confirmando: se registra aparte con el aviso.
    sin_confirmar = await _generar(control, escenario, solo_no_exportado=False)
    assert sin_confirmar.status_code == 409, sin_confirmar.text
    assert "ya se entregaron" in sin_confirmar.json()["detail"]
    segunda = await _generar(control, escenario, solo_no_exportado=False, confirmar_reexportacion=True, formato="json")
    assert segunda.status_code == 201, segunda.text
    assert segunda.json()["filas_reexportadas"] == 4
    assert segunda.json()["numero"] > primera["numero"]
    assert segunda.json()["hash_contenido"] == primera["hash_contenido"]

    # La bitácora: las dos, la más reciente primero, con quién y con qué filtros.
    bitacora = (await control.get(f"{_base(escenario)}/entregas-erp")).json()
    assert [b["numero"] for b in bitacora] == [segunda.json()["numero"], primera["numero"]]
    assert bitacora[1]["nota"] == "Corte de diciembre"
    assert bitacora[1]["generado_por_nombre"] == "Control Test"
    assert bitacora[1]["generado_por"] == str(escenario.control_id)
    assert bitacora[1]["filtros"]["solo_no_exportado"] is True
    assert bitacora[0]["filtros"]["solo_no_exportado"] is False
    assert bitacora[1]["obra_clave"] == "OBRA 01"


async def test_lo_que_se_autoriza_despues_es_lo_unico_nuevo(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    assert (await _generar(control, escenario)).status_code == 201

    nueva = [{"tipo": "fuera_catalogo", "descripcion": "Registro pluvial", "unidad_id": str(catalogo["unidad"]),
              "cantidad": "2", "justificacion": "Apareció"}]
    await _autorizar(control, await _pedir(residente, escenario, nueva))

    vista = await _vista(control, escenario)
    assert (vista["total"], vista["nuevas"]) == (1, 1)
    assert vista["filas"][0]["concepto_descripcion"] == "Registro pluvial"
    segunda = await _generar(control, escenario)
    assert segunda.status_code == 201 and segunda.json()["filas"] == 1
    assert segunda.json()["filas_reexportadas"] == 0


async def test_los_archivos_son_el_mismo_contenido_en_cada_formato(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    entrega = (await _generar(control, escenario, formato="csv")).json()
    ruta = f"/api/v1/entregas-erp/{entrega['id']}/descargar"

    # CSV: UTF-8 con BOM, coma, encabezados fijos.
    r = await control.get(ruta, params={"formato": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith(b"\xef\xbb\xbf")
    assert "entrega-erp-OBRA-01-" in r.headers["content-disposition"]
    assert r.headers["x-esquema-version"] == "1.0" and r.headers["x-hash-contenido"] == entrega["hash_contenido"]
    filas_csv = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert filas_csv[0] == ENCABEZADOS
    assert len(filas_csv) == 1 + 4
    assert all(len(f) == len(ENCABEZADOS) for f in filas_csv)

    # Bajarlo otra vez da exactamente el mismo archivo.
    otra = await control.get(ruta, params={"formato": "csv"})
    assert otra.content == r.content

    # JSON: esquema, entrega, hojas y diccionario, con las mismas filas.
    j = (await control.get(ruta, params={"formato": "json"})).json()
    assert j["esquema_version"] == "1.0"
    assert j["entrega"]["hash_contenido"] == entrega["hash_contenido"]
    assert j["entrega"]["numero"] == entrega["numero"] and j["entrega"]["obra"] == "OBRA 01"
    assert j["hojas"]["lineas"]["campos"] == ENCABEZADOS
    assert len(j["hojas"]["lineas"]["filas"]) == 4
    assert [list(f.values()) for f in j["hojas"]["lineas"]["filas"]] == filas_csv[1:]
    assert [c["campo"] for c in j["diccionario"]["lineas"]] == ENCABEZADOS

    # Las hojas de compras (S4): el cemento de la partida del catálogo (25 por 2) y su requisición.
    assert set(j["hojas"]) == {"lineas", "insumos_compras", "requisiciones"}
    insumos = j["hojas"]["insumos_compras"]["filas"]
    assert [list(f) for f in insumos] == [j["hojas"]["insumos_compras"]["campos"]] * len(insumos)
    assert len(insumos) == 1
    assert insumos[0]["cantidad_adicional_linea"] == "25" and insumos[0]["cantidad"] == "50"
    assert insumos[0]["proveedor_sugerido"] == "Cementos del Norte"
    reqs = j["hojas"]["requisiciones"]["filas"]
    assert len(reqs) == 1 and reqs[0]["folio_requisicion"] == "REQ-0001" and reqs[0]["cantidad"] == "50"
    assert reqs[0]["folio_solicitud"] == insumos[0]["folio_solicitud"]
    assert j["entrega"]["filas_por_hoja"] == {"lineas": 4, "insumos_compras": 1, "requisiciones": 1}
    for hoja, n in (("insumos_compras", 1), ("requisiciones", 1)):
        h = await control.get(ruta, params={"formato": "csv", "hoja": hoja})
        assert h.status_code == 200 and h.content.startswith(b"\xef\xbb\xbf")
        assert len(list(csv.reader(io.StringIO(h.content.decode("utf-8-sig"))))) == 1 + n

    # Excel: lineas, diccionario y entrega.
    x = await control.get(ruta, params={"formato": "xlsx"})
    libro = load_workbook(io.BytesIO(x.content))
    assert libro.sheetnames == ["lineas", "insumos_compras", "requisiciones", "diccionario", "entrega"]
    assert [c.value for c in libro["lineas"][1]] == ENCABEZADOS
    assert libro["lineas"].max_row == 5
    assert libro["insumos_compras"].max_row == 2 and libro["requisiciones"].max_row == 2
    assert libro["diccionario"].max_row > 1 + len(ENCABEZADOS)

    # El diccionario como CSV y por la API.
    d = await control.get(ruta, params={"formato": "csv", "hoja": "diccionario"})
    tabla = list(csv.reader(io.StringIO(d.content.decode("utf-8-sig"))))
    assert tabla[0] == ["hoja", "campo", "tipo", "obligatorio", "valores", "ejemplo", "descripcion"]
    assert [f[1] for f in tabla[1:] if f[0] == "lineas"] == ENCABEZADOS
    assert {f[0] for f in tabla[1:]} == {"lineas", "insumos_compras", "requisiciones"}
    api = (await control.get("/api/v1/entrega-erp/diccionario")).json()
    assert api["esquema_version"] == "1.0"
    assert [c["campo"] for c in api["hojas"]["lineas"]] == ENCABEZADOS
    assert set(api["hojas"]) == {"lineas", "insumos_compras", "requisiciones"}

    malo = await control.get(ruta, params={"formato": "csv", "hoja": "secreta"})
    assert malo.status_code == 422
    assert (await control.get(f"/api/v1/entregas-erp/{uuid.uuid4()}/descargar")).status_code == 404
    assert (await control.get(f"/api/v1/entregas-erp/{uuid.uuid4()}")).status_code == 404


async def test_un_texto_que_parece_formula_no_se_ejecuta_en_la_hoja_de_calculo(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    peligrosa = [{"tipo": "fuera_catalogo", "descripcion": "=HYPERLINK(\"http://x\",\"a\")", "unidad_id": str(catalogo["unidad"]),
                  "cantidad": "1", "justificacion": "ok"}]
    await _autorizar(control, await _pedir(residente, escenario, peligrosa))
    entrega = (await _generar(control, escenario)).json()
    ruta = f"/api/v1/entregas-erp/{entrega['id']}/descargar"
    filas = list(csv.DictReader(io.StringIO((await control.get(ruta)).content.decode("utf-8-sig"))))
    assert filas[0]["concepto_descripcion"].startswith("'=HYPERLINK")
    # El JSON conserva el dato tal cual.
    j = (await control.get(ruta, params={"formato": "json"})).json()
    assert j["hojas"]["lineas"]["filas"][0]["concepto_descripcion"].startswith("=HYPERLINK")


async def test_costos_tambien_entrega_y_lo_ve_la_misma_bitacora(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient,
    costos: httpx.AsyncClient,
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    r = await _generar(costos, escenario)
    assert r.status_code == 201, r.text
    bitacora = (await control.get(f"{_base(escenario)}/entregas-erp")).json()
    assert [b["generado_por_nombre"] for b in bitacora] == ["Costos Test"]
    assert (await control.get(f"/api/v1/entregas-erp/{r.json()['id']}/descargar")).status_code == 200


async def test_entregan_control_costos_y_super_intendente(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient,
    supervisor: httpx.AsyncClient, super_intendente: httpx.AsyncClient,
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    entrega = (await _generar(control, escenario)).json()
    for cliente in (residente, supervisor):
        assert (await cliente.get(f"{_base(escenario)}/entrega-erp/vista-previa")).status_code == 403
        assert (await _generar(cliente, escenario)).status_code == 403
        assert (await cliente.get(f"{_base(escenario)}/entregas-erp")).status_code == 403
        assert (await cliente.get(f"/api/v1/entregas-erp/{entrega['id']}")).status_code == 403
        assert (await cliente.get(f"/api/v1/entregas-erp/{entrega['id']}/descargar")).status_code == 403
        assert (await cliente.get("/api/v1/entrega-erp/diccionario")).status_code == 403

    # El super intendente (decisión del usuario) exporta y ve la bitácora, también en la base.
    assert (await super_intendente.get(f"{_base(escenario)}/entrega-erp/vista-previa")).status_code == 200
    propia = await _generar(super_intendente, escenario, confirmar_reexportacion=True, solo_no_exportado=False)
    assert propia.status_code == 201, propia.text
    bitacora = (await super_intendente.get(f"{_base(escenario)}/entregas-erp")).json()
    assert {e["numero"] for e in bitacora} == {entrega["numero"], propia.json()["numero"]}
    assert (await super_intendente.get(f"/api/v1/entregas-erp/{entrega['id']}/descargar?formato=xlsx")).status_code == 200
    assert (await super_intendente.get("/api/v1/entrega-erp/diccionario")).status_code == 200


async def test_dos_entregas_a_la_vez_de_lo_no_exportado_no_se_llevan_lo_mismo(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient,
    costos: httpx.AsyncClient,
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    a, b = await asyncio.gather(_generar(control, escenario), _generar(costos, escenario))
    assert sorted([a.status_code, b.status_code]) == [201, 422], (a.text, b.text)
    bitacora = (await control.get(f"{_base(escenario)}/entregas-erp")).json()
    assert [x["filas"] for x in bitacora] == [4]


async def test_entregar_no_cambia_nada_de_lo_autorizado(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, _lineas(escenario, catalogo))
    await _autorizar(control, solicitud_id)
    antes = (await control.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json()
    solicitud_antes = (await control.get("/api/v1/solicitudes-cambio")).json()
    actividad_antes = (await control.get(f"/api/v1/actividades/{escenario.actividad_id}")).json()

    assert (await _generar(control, escenario)).status_code == 201
    assert (await _generar(control, escenario, solo_no_exportado=False, confirmar_reexportacion=True)).status_code == 201

    assert (await control.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json() == antes
    assert (await control.get("/api/v1/solicitudes-cambio")).json() == solicitud_antes
    assert (await control.get(f"/api/v1/actividades/{escenario.actividad_id}")).json() == actividad_antes


async def test_la_vista_previa_cuenta_las_filas_de_cada_hoja_y_su_hash_es_el_de_la_entrega(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    await _autorizar(control, await _pedir(residente, escenario, _lineas(escenario, catalogo)))
    vista = await _vista(control, escenario)
    assert vista["filas_por_hoja"] == {"lineas": 4, "insumos_compras": 1, "requisiciones": 1}
    entrega = (await _generar(control, escenario, formato="json")).json()
    assert entrega["filas_por_hoja"] == vista["filas_por_hoja"]
    # El hash del paquete (todas las hojas) es el mismo que anunció la vista previa.
    assert entrega["hash_contenido"] == vista["hash_contenido"]
    detalle = (await control.get(f"/api/v1/entregas-erp/{entrega['id']}")).json()
    assert detalle["filas_por_hoja"] == vista["filas_por_hoja"]
