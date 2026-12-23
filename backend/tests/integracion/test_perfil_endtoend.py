"""`GET /me` trae la semana activa que fijó el admin (§3.1)."""

from __future__ import annotations

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.infrastructure.db.sesion import ContextoSesion
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_edicion_de_programa_endtoend import _cliente


async def test_me_trae_la_semana_activa_de_obra(
    escenario: Escenario, contexto_residente: ContextoSesion
) -> None:
    async with _cliente(contexto_residente) as residente:
        await _comprobar(escenario, residente)


async def _comprobar(escenario: Escenario, residente: httpx.AsyncClient) -> None:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text("delete from ancla_semana where org_id = :o"), {"o": escenario.org_id}
        )
    assert (await residente.get("/api/v1/me")).json()["semana_activa"] is None

    async with engine.begin() as conn:
        # La ordinaria es otra ancla y no debe confundirse con la de obra.
        for tipo, semana in (("obra", 33), ("ordinaria", 7)):
            await conn.execute(
                text(
                    "insert into ancla_semana (org_id, tipo, anio, semana) "
                    "values (:o, :t, 2026, :s)"
                ),
                {"o": escenario.org_id, "t": tipo, "s": semana},
            )
    await engine.dispose()
    perfil = (await residente.get("/api/v1/me")).json()
    assert perfil["semana_activa"] == {"semana": 33, "anio": 2026}
