"""Los materiales que hacen falta esta semana y las siguientes, contra Postgres real.

Lo que solo se ve cruzando router -> caso de uso -> SQL:

 1. sin elegir obra («todas las mías») también entra lo que no tiene fechas capturadas:
    su ventana la pone el CPM de cada obra;
 2. `solo_pendiente` descuenta lo ejecutado y trae a hoy lo atrasado;
 3. lo que Control autorizó de más se pide, aunque lo programado siga igual;
 4. lo concluido no pide nada.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

HOY = date.today()


@pytest.fixture
async def cemento(escenario: Escenario) -> uuid.UUID:
    """Un concepto que lleva 2 bultos por unidad, puesto en la actividad de la obra."""
    ids = {k: uuid.uuid4() for k in ("insumo", "concepto", "cpu")}
    base = {"org": escenario.org_id, "act": escenario.actividad_id, **ids}
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        for sentencia in (
            "insert into insumo (id, org_id, tipo, clave, descripcion, costo_base) "
            "values (:insumo, :org, 'material', 'CEM-SEM', 'Cemento', 200)",
            "insert into concepto (id, org_id, clave, descripcion) "
            "values (:concepto, :org, 'MUR-SEM', 'Muro')",
            "insert into cpu (id, org_id, concepto_id, precio_unitario) "
            "values (:cpu, :org, :concepto, 400)",
            "insert into explosion (org_id, concepto_id, cpu_id, tipo_hijo, insumo_id, "
            "                       categoria, cantidad) "
            "values (:org, :concepto, :cpu, 'insumo', :insumo, 'material', 2)",
            "update actividad set concepto_id = :concepto, cant_base = 100, "
            "       cant_programada = 100, cant_ejecutada = 0, duracion_dias = 5 "
            " where id = :act",
        ):
            usados = {k: v for k, v in base.items() if f":{k}" in sentencia}
            await conn.execute(text(sentencia), usados)
        # Las columnas salen del calendario de cada año que toca el rango. Los primeros
        # días de enero, la semana de hoy todavía es del año anterior.
        for anio in (HOY.year - 1, HOY.year, HOY.year + 1):
            await conn.execute(
                text(
                    "select app.generar_calendario(cast(:org as uuid), "
                    "'ordinaria'::tipo_semana, cast(:anio as smallint))"
                ),
                {"org": str(escenario.org_id), "anio": anio},
            )
    await engine.dispose()
    return ids["insumo"]


async def _cambiar(escenario: Escenario, sets: str, **valores: object) -> None:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text(f"update actividad set {sets} where id = :act"),
            {"act": escenario.actividad_id, **valores},
        )
    await engine.dispose()


async def _pedir(contexto: ContextoSesion, **parametros: object) -> dict:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as cliente:
        respuesta = await cliente.get(
            "/api/v1/insumos-programados",
            params={
                "desde": HOY.isoformat(),
                "hasta": (HOY + timedelta(days=21)).isoformat(),
                "tipo": "material",
                **parametros,
            },
        )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _totales(respuesta: dict) -> dict[str, Decimal]:
    return {f["clave"]: Decimal(f["total"]) for f in respuesta["filas"]}


async def test_todas_mis_obras_usa_las_fechas_del_cpm(
    escenario: Escenario, contexto_residente: ContextoSesion, cemento: uuid.UUID
) -> None:
    await _cambiar(escenario, "fecha_inicio = null, fecha_termino = null")

    una = await _pedir(
        contexto_residente, obra_id=str(escenario.obra_id), solo_pendiente="true"
    )
    todas = await _pedir(contexto_residente, solo_pendiente="true")

    assert _totales(una) == {"CEM-SEM": Decimal(200)}
    assert _totales(todas) == _totales(una)
    assert str(escenario.actividad_id) not in todas["sin_programar"]


async def test_lo_atrasado_se_pide_esta_semana_y_solo_lo_que_falta(
    escenario: Escenario, contexto_residente: ContextoSesion, cemento: uuid.UUID
) -> None:
    await _cambiar(
        escenario,
        "fecha_inicio = :i, fecha_termino = :f, cant_ejecutada = 70",
        i=HOY - timedelta(days=30),
        f=HOY - timedelta(days=20),
    )

    assert _totales(await _pedir(contexto_residente)) == {}
    pendiente = await _pedir(contexto_residente, solo_pendiente="true")
    assert _totales(pendiente) == {"CEM-SEM": Decimal(60)}
    assert Decimal(pendiente["filas"][0]["cantidades"][0]) > 0


async def test_lo_autorizado_de_mas_tambien_se_compra_y_lo_concluido_no(
    escenario: Escenario, contexto_residente: ContextoSesion, cemento: uuid.UUID
) -> None:
    await _cambiar(
        escenario,
        "fecha_inicio = :i, fecha_termino = :f, cant_autorizada = 130",
        i=HOY,
        f=HOY + timedelta(days=5),
    )
    pendiente = await _pedir(contexto_residente, solo_pendiente="true")
    assert _totales(pendiente) == {"CEM-SEM": Decimal(260)}

    await _cambiar(escenario, "estatus = 'concluida'")
    assert _totales(await _pedir(contexto_residente, solo_pendiente="true")) == {}
