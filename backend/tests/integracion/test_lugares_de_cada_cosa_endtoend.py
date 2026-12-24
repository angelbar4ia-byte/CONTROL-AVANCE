"""El lugar de cada cosa trazada no recalcula geometrías: se vigila contando llamadas, no midiendo tiempo.

Con estadísticas viejas (una obra que crece rápido) el plan de Postgres repetía ``app.geometria_efectiva`` por cada pareja de cosa y losa: la consulta corre en cada
gesto y pasaba de centésimas a segundos.

Aquí se vigilan las dos consultas de ``lugares`` (trazos y espacios). La hoja no trae muros: los lee otra consulta (``muros_de_la_obra``), que esta prueba no cubre.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from obractrl.adapters.repos.parametrico_sql import RepositorioParametricoSQL
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

_COSAS, _LOSAS, _ESPACIOS = 60, 3, 6


async def test_cada_geometria_se_calcula_una_sola_vez_por_consulta(escenario: Escenario) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with AsyncSession(motor) as sesion:  # todo en una transacción que al final se deshace
            ids = {"org": str(escenario.org_id), "obra": str(escenario.obra_id), "plano": str(uuid.uuid4()), "elemento": str(uuid.uuid4())}

            async def sql(sentencia: str, **mas: object) -> None:
                await sesion.execute(text(sentencia), {k: v for k, v in {**ids, **mas}.items() if f":{k}" in sentencia})

            await sql("insert into plano (id, org_id, obra_id, nombre, archivo_url) values (:plano, :org, :obra, 'P', 'r2://p')")
            await sql(
                "insert into elemento_parametrico (id, org_id, clave, nombre, tipo, categoria, subcategoria) "
                "values (:elemento, :org, 'K-LUG', 'Castillo', 'castillo', 'castillo', 'castillo')"
            )
            ids |= {"nivel": str(uuid.uuid4()), "planta": str(uuid.uuid4())}
            await sql("insert into nivel (id, org_id, clave, descripcion) values (:nivel, :org, 'PB-LUG', 'Planta baja')")
            await sql("insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo) values (:planta, :org, :obra, :nivel, 'planta')")
            await sql("update plano set nivel_de_obra_id = :planta where id = :plano")
            zonas: list[str] = []
            for i in range(_LOSAS):
                zonas.append(str(uuid.uuid4()))
                await sql(
                    "insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m) values (:zona, :org, :plano, :planta, :nombre, 2.4, 0.2)",
                    zona=zonas[i], nombre=f"Losa {i}",
                )
                await sql(
                    "insert into trazo (org_id, plano_id, version_plano, fuente, geometria, losa_zona_id) "
                    "values (:org, :plano, 1, 'pdf', ST_MakeEnvelope(:x, 0, :x2, 10), :zona)",
                    x=i * 10, x2=(i + 1) * 10, zona=zonas[i],
                )
            for i in range(_COSAS):
                await sql(
                    "insert into trazo (org_id, plano_id, version_plano, fuente, geometria, elemento_parametrico_id) "
                    "values (:org, :plano, 1, 'pdf', ST_MakePoint(:x, 5), :elemento)",
                    x=0.25 + i * 0.49,
                )
            for i in range(_ESPACIOS):
                await sql(
                    "insert into espacio (org_id, obra_id, plano_id, nombre, geometria_ejes) values (:org, :obra, :plano, :nombre, ST_MakeEnvelope(:x, 1, :x2, 4))",
                    nombre=f"Cuarto {i}", x=i * 5 + 1, x2=i * 5 + 3,
                )
            await sql("delete from pg_statistic where starelid in ('trazo'::regclass, 'losa_zona'::regclass, 'plano'::regclass)")
            await sql("set local track_functions = 'all'")

            lugares = await RepositorioParametricoSQL(sesion).lugares(escenario.obra_id)

            llamadas = (
                await sesion.execute(
                    text("select coalesce(sum(calls), 0) from pg_stat_xact_user_functions where schemaname = 'app' and funcname = 'geometria_efectiva'")
                )
            ).scalar_one()
            await sesion.rollback()
    finally:
        await motor.dispose()

    # Lo leído es lo de la hoja: cada cosa (las losas también lo son) y cada espacio sabe qué losa la cubre.
    assert len(lugares["trazos"]) == _COSAS + _LOSAS and all(t["cubiertos"] for t in lugares["trazos"])
    assert len(lugares["espacios"]) == _ESPACIOS and all(str(e["zona_id"]) in zonas for e in lugares["espacios"])
    # Trazos: una por cosa y una por losa. Espacios: una por losa.
    assert 0 < llamadas <= (_COSAS + _LOSAS) + _LOSAS + _LOSAS, llamadas
