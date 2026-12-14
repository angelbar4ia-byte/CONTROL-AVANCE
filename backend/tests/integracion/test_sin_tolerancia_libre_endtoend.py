"""Sin tolerancia libre (S3, D-660): toda diferencia con el proyecto pasa por solicitud.

La actividad del escenario tiene `cant_base = 100`. Antes de la 0203 se podía
programar hasta 120 sin pedirle nada a nadie; ahora el techo es
`cant_autorizada ?? cant_base`, y lo que ya estaba programado por encima del
proyecto se respeta en `cant_programada_respetada` sin poder crecer.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.repos.actividades_sql import RepositorioActividadesSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.application.casos_uso.capturar_avance import (
    CapturarAvance,
    ComandoCapturarAvance,
)
from obractrl.domain.avance.reglas import ErrorDeCaptura
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario


async def _admin(sql: str, **params: object) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    async with motor.begin() as conn:
        await conn.execute(text(sql), params)
    await motor.dispose()


async def _leer(escenario: Escenario) -> dict[str, Decimal | None]:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    async with motor.connect() as conn:
        fila = (
            await conn.execute(
                text(
                    "select cant_programada, cant_autorizada, cant_programada_respetada "
                    "from actividad where id = :id"
                ),
                {"id": str(escenario.actividad_id)},
            )
        ).mappings().one()
    await motor.dispose()
    return dict(fila)


async def _capturar(
    ctx: ContextoSesion, escenario: Escenario, *, programada: str | None, ejecutada: str
) -> None:
    async with sesion_con_rls(ctx) as sesion:
        caso_uso = CapturarAvance(
            actividades=RepositorioActividadesSQL(sesion),
            uow=UnidadDeTrabajoSQL(sesion),
        )
        await caso_uso.ejecutar(
            ComandoCapturarAvance(
                actividad_id=escenario.actividad_id,
                usuario_id=escenario.residente_id,
                cant_programada=Decimal(programada) if programada else None,
                cant_ejecutada=Decimal(ejecutada),
            )
        )


async def _dejar_programada_heredada(escenario: Escenario, programada: str) -> None:
    """Arma lo que la 0203 deja en una fila programada bajo la regla vieja.

    El trigger impide escribir `cant_programada_respetada` a mano (solo la migración
    la escribe), así que se arma con los triggers apagados en esa sesión.
    """
    motor = create_async_engine(DATABASE_URL_ADMIN)
    async with motor.begin() as conn:
        await conn.execute(text("set local session_replication_role = replica"))
        await conn.execute(
            text(
                "update actividad set cant_programada = :p, cant_programada_respetada = :p "
                "where id = :id"
            ),
            {"p": programada, "id": str(escenario.actividad_id)},
        )
    await motor.dispose()


async def test_programar_sobre_el_proyecto_falla_y_remite_a_la_solicitud(
    escenario: Escenario, contexto_residente: ContextoSesion
) -> None:
    with pytest.raises(ErrorDeCaptura) as exc:
        await _capturar(contexto_residente, escenario, programada="101", ejecutada="0")
    assert "Solicitud de cambio" in str(exc.value)
    assert exc.value.campo == "cant_programada"
    assert (await _leer(escenario))["cant_programada"] == Decimal("100")


async def test_el_veinte_por_ciento_de_antes_ya_no_cabe(
    escenario: Escenario, contexto_residente: ContextoSesion
) -> None:
    with pytest.raises(ErrorDeCaptura):
        await _capturar(contexto_residente, escenario, programada="120", ejecutada="0")


async def test_con_una_solicitud_autorizada_si_se_puede_programar_arriba(
    escenario: Escenario, contexto_residente: ContextoSesion
) -> None:
    # Lo que deja `ResolverControlDeCambio` al autorizar: `cant_autorizada`.
    await _admin(
        "update actividad set cant_autorizada = 130 where id = :id",
        id=str(escenario.actividad_id),
    )
    await _capturar(contexto_residente, escenario, programada="120", ejecutada="10")
    assert (await _leer(escenario))["cant_programada"] == Decimal("120")
    with pytest.raises(ErrorDeCaptura):
        await _capturar(contexto_residente, escenario, programada="131", ejecutada="10")


async def test_la_base_rechaza_programar_sobre_el_proyecto_aunque_no_pase_por_la_app(
    escenario: Escenario,
) -> None:
    """La ruta offline no pasa por el backend: la frontera es el CHECK."""
    with pytest.raises(DBAPIError) as exc:
        await _admin(
            "update actividad set cant_programada = 100.01 where id = :id",
            id=str(escenario.actividad_id),
        )
    assert "ck_actividad_programada_vs_base" in str(exc.value)


async def test_lo_ya_programado_de_mas_se_respeta_y_el_avance_sigue(
    escenario: Escenario, contexto_residente: ContextoSesion
) -> None:
    await _dejar_programada_heredada(escenario, "118")
    # Capturar avance sin tocar lo programado funciona: la fila no se rompió.
    await _capturar(contexto_residente, escenario, programada=None, ejecutada="50")
    fila = await _leer(escenario)
    assert fila["cant_programada"] == Decimal("118")
    assert fila["cant_programada_respetada"] == Decimal("118")
    # Pero no puede crecer: ni por la app ni por la base.
    with pytest.raises(ErrorDeCaptura):
        await _capturar(contexto_residente, escenario, programada="119", ejecutada="50")
    with pytest.raises(DBAPIError):
        await _admin(
            "update actividad set cant_programada = 119 where id = :id",
            id=str(escenario.actividad_id),
        )


async def test_lo_respetado_se_encoge_con_lo_programado_y_no_vuelve(
    escenario: Escenario, contexto_residente: ContextoSesion
) -> None:
    await _dejar_programada_heredada(escenario, "118")
    await _capturar(contexto_residente, escenario, programada="105", ejecutada="0")
    fila = await _leer(escenario)
    assert fila["cant_programada"] == Decimal("105")
    assert fila["cant_programada_respetada"] == Decimal("105")
    # El margen viejo no queda vivo como un permiso permanente.
    with pytest.raises(ErrorDeCaptura):
        await _capturar(contexto_residente, escenario, programada="118", ejecutada="0")
    # Al caber en el proyecto, lo respetado se apaga.
    await _capturar(contexto_residente, escenario, programada="100", ejecutada="0")
    assert (await _leer(escenario))["cant_programada_respetada"] is None


async def test_lo_respetado_no_puede_crecer_ni_escribirse_a_mano(
    escenario: Escenario,
) -> None:
    with pytest.raises(DBAPIError) as exc:
        await _admin(
            "update actividad set cant_programada_respetada = 110 where id = :id",
            id=str(escenario.actividad_id),
        )
    assert "no puede crecer" in str(exc.value)
    await _dejar_programada_heredada(escenario, "118")
    with pytest.raises(DBAPIError):
        await _admin(
            "update actividad set cant_programada_respetada = 119 where id = :id",
            id=str(escenario.actividad_id),
        )


async def test_una_autorizacion_que_cubre_lo_programado_apaga_lo_respetado(
    escenario: Escenario,
) -> None:
    await _dejar_programada_heredada(escenario, "118")
    await _admin(
        "update actividad set cant_autorizada = 150 where id = :id",
        id=str(escenario.actividad_id),
    )
    fila = await _leer(escenario)
    assert fila["cant_programada_respetada"] is None
    assert fila["cant_programada"] == Decimal("118")
