"""Los muros se leen juntos al recalcular, y leerlos juntos da lo mismo que leerlos uno por uno.

``leer_muros_de_una_vez`` y ``leer_tramos_de_una_vez`` llenan la memoria de lectura con una consulta por dato; aquí cada lectura suelta se compara con la que sale de ahí, muro por muro y con su
tipo. Y ``muros_de_la_obra`` calcula cada geometría una sola vez: con estadísticas viejas el plan la repetía por cada pareja de muro y losa (se vigila contando llamadas, no midiendo tiempo).
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from obractrl.adapters.repos.cuantificacion_sql import RepositorioTrazosSQL
from obractrl.adapters.repos.memoria_de_lectura import recordar_lecturas
from obractrl.adapters.repos.niveles_de_piso_a_techo_sql import (
    RepositorioNivelesDePisoATechoSQL,
)
from obractrl.adapters.repos.red_de_muros_sql import RepositorioRedDeMurosSQL
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

_LECTURAS = ("largo_del_eje", "muro_de_trazo", "altura_de_la_conversion", "conversion_de_altura", "altura_base_de_trazo", "vanos_de_trazo")


@asynccontextmanager
async def _sesion_que_se_deshace() -> AsyncIterator[AsyncSession]:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with AsyncSession(motor) as sesion:
            try:
                yield sesion
            finally:
                await sesion.rollback()
    finally:
        await motor.dispose()


class _Obra:
    """Arma con SQL, dentro de la transacción de la prueba, una planta con cotas, una hoja y los muros que se le pidan."""

    def __init__(self, sesion: AsyncSession, escenario: Escenario) -> None:
        self.sesion = sesion
        self.ids = {"org": str(escenario.org_id), "obra": str(escenario.obra_id), "actividad": str(escenario.actividad_id)}

    async def sql(self, sentencia: str, **mas: object) -> None:
        await self.sesion.execute(text(sentencia), {k: v for k, v in {**self.ids, **mas}.items() if f":{k}" in sentencia})

    async def planta(self) -> None:
        self.ids |= {"nivel": str(uuid.uuid4()), "planta": str(uuid.uuid4())}
        await self.sql("insert into nivel (id, org_id, clave, descripcion) values (:nivel, :org, 'PB-UNA', 'Planta baja')")
        await self.sql(
            "insert into nivel_de_obra (id, org_id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m) "
            "values (:planta, :org, :obra, :nivel, 'planta', 0, 2.8, 0.2)"
        )

    async def hoja(self, *, escala: float | None, con_planta: bool = True) -> str:
        plano = str(uuid.uuid4())
        await self.sql(
            "insert into plano (id, org_id, obra_id, nombre, archivo_url, escala_m_por_unidad, escala_referencia, nivel_de_obra_id) "
            "values (:plano, :org, :obra, 'P', 'r2://p', :escala, cast(:referencia as jsonb), cast(:planta_de_la_hoja as uuid))",
            plano=plano, escala=escala, referencia="{}" if escala else None, planta_de_la_hoja=self.ids["planta"] if con_planta else None,
        )
        return plano

    async def muro(self, hoja: str, y: float, *, altura: float | None = None, partes: list[dict[str, float]] | None = None, largo: float = 7.3) -> str:
        trazo = str(uuid.uuid4())
        await self.sql(
            "insert into trazo (id, org_id, plano_id, version_plano, fuente, geometria, grosor_m, alineacion, muro_altura_m, muro_partes) "
            "values (:id, :org, :plano, 1, 'pdf', ST_MakeLine(ST_MakePoint(0, :y), ST_MakePoint(:x, :y)), 0.15, 'centro', :altura, cast(:partes as jsonb))",
            id=trazo, plano=hoja, y=y, x=largo, altura=altura, partes=json.dumps(partes) if partes else None,
        )
        return trazo

    async def enlace(self, trazo: str, conversion: dict[str, Any], *, minuto: int = 0, vigente: bool = True, id_: str | None = None) -> None:
        await self.sql(
            "insert into enlace_cuantificacion (id, org_id, trazo_id, tipo_nodo, actividad_id, medida, factor, vigente, conversion, created_at) "
            "values (:id, :org, :trazo, 'actividad', :actividad, 'longitud', 1, :vigente, cast(:conversion as jsonb), timestamptz '2026-01-01' + make_interval(mins => :minuto))",
            id=id_ or str(uuid.uuid4()), trazo=trazo, vigente=vigente, conversion=json.dumps(conversion), minuto=minuto,
        )

    async def en_la_red(self, hoja: str, trazo: str) -> None:
        nodos = [str(uuid.uuid4()), str(uuid.uuid4())]
        for nodo, punta in zip(nodos, ("ST_StartPoint", "ST_EndPoint"), strict=True):
            await self.sql(
                f"insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) select :id, :org, :plano, 1, {punta}(geometria) from trazo where id = :trazo",  # noqa: S608
                id=nodo, plano=hoja, trazo=trazo,
            )
        await self.sql(
            "insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values (:trazo, :org, :plano, :a, :b)",
            trazo=trazo, plano=hoja, a=nodos[0], b=nodos[1],
        )

    async def vano(self, trazo: str, clave: str, tipo: str, posicion: float | None) -> None:
        await self.sql(
            "insert into vano (org_id, trazo_id, clave, tipo, ancho_m, alto_m, posicion_m, created_at) "
            "values (:org, :trazo, :clave, :tipo, 0.9, 2.1, :posicion, timestamptz '2026-01-01')",
            trazo=trazo, clave=clave, tipo=tipo, posicion=posicion,
        )


def _con_tipos(valor: Any) -> Any:
    """El valor y el tipo de cada cosa que trae: ``Decimal("2.7") == 2.7`` no basta."""
    if isinstance(valor, dict):
        return {k: _con_tipos(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_con_tipos(v) for v in valor]
    return (type(valor).__name__, str(valor))


async def test_leer_los_muros_juntos_da_lo_mismo_que_leer_cada_uno(escenario: Escenario) -> None:
    async with _sesion_que_se_deshace() as sesion:
        obra = _Obra(sesion, escenario)
        await obra.planta()
        hoja = await obra.hoja(escala=0.5)
        sin_escala = await obra.hoja(escala=None, con_planta=False)
        m = {
            "altura_propia": await obra.muro(hoja, 0, altura=2.7),
            "muro_partes": await obra.muro(hoja, 1, partes=[{"desde_m": 0, "hasta_m": 1.0}, {"desde_m": 1.0, "hasta_m": 2.4}]),
            "conversion_alt": await obra.muro(hoja, 2),
            "conversion_partes": await obra.muro(hoja, 3),
            "dos_enlaces": await obra.muro(hoja, 4),
            "empate": await obra.muro(hoja, 5),
            "sin_altura": await obra.muro(hoja, 6),
            "dos_vanos": await obra.muro(hoja, 7),
            "sin_vanos": await obra.muro(hoja, 8),
            "suelto": await obra.muro(hoja, 9, altura=2.3),
            "de_la_red": await obra.muro(hoja, 10),
            "hoja_sin_escala": await obra.muro(sin_escala, 0, largo=4.1),
        }
        await obra.enlace(m["conversion_alt"], {"modo": "area", "alt": 2.55})
        await obra.enlace(m["conversion_partes"], {"modo": "vol", "partes": [{"hasta_m": 2.2}, {"hasta_m": 2.9}]})
        # El más nuevo se guarda primero: manda la fecha, no el orden en que entró. Uno que ya no es vigente no cuenta.
        await obra.enlace(m["dos_enlaces"], {"modo": "area", "alt": 3.3}, minuto=2)
        await obra.enlace(m["dos_enlaces"], {"modo": "area", "alt": 2.1}, minuto=1)
        await obra.enlace(m["dos_enlaces"], {"modo": "area", "alt": 9.0}, minuto=0, vigente=False)
        ids_de_empate = sorted(str(uuid.uuid4()) for _ in range(2))
        await obra.enlace(m["empate"], {"modo": "area", "alt": 2.6}, id_=ids_de_empate[1])
        await obra.enlace(m["empate"], {"modo": "area", "alt": 2.2}, id_=ids_de_empate[0])
        for nombre in ("dos_vanos", "de_la_red"):
            await obra.en_la_red(hoja, m[nombre])
        await obra.vano(m["dos_vanos"], "V-02", "ventana", 2.5)
        await obra.vano(m["dos_vanos"], "K-01", "castillo", None)
        await obra.vano(m["dos_vanos"], "P-01", "puerta", 0.6)
        m["sin_fila"] = str(uuid.uuid4())

        trazos = RepositorioTrazosSQL(sesion)
        red = RepositorioRedDeMurosSQL(sesion)

        async def leer() -> dict[str, dict[str, Any]]:
            salida = {}
            for nombre, trazo in m.items():
                lecturas = {lectura: await getattr(trazos, lectura)(uuid.UUID(trazo)) for lectura in _LECTURAS}
                salida[nombre] = lecturas | {"tramo": await red.tramo(uuid.UUID(trazo))}
            return salida

        sueltas = await leer()
        consultas: list[str] = []

        def anota(conn: Any, cur: Any, sentencia: str, *resto: Any) -> None:
            consultas.append(sentencia)

        with recordar_lecturas(sesion):
            await trazos.leer_muros_de_una_vez(list(m.values()))
            await red.leer_tramos_de_una_vez(list(m.values()))
            event.listen(Engine, "before_cursor_execute", anota)
            try:
                juntas = await leer()
            finally:
                event.remove(Engine, "before_cursor_execute", anota)

    assert consultas == [], "lo leído de una vez no se vuelve a leer"
    for nombre in m:
        for lectura in (*_LECTURAS, "tramo"):
            assert _con_tipos(juntas[nombre][lectura]) == _con_tipos(sueltas[nombre][lectura]), f"{nombre} · {lectura}"
    # Y lo leído es lo que se armó.
    assert juntas["altura_propia"]["largo_del_eje"] == Decimal("3.65")
    assert juntas["hoja_sin_escala"]["largo_del_eje"] == Decimal("4.1")
    assert [juntas[n]["altura_de_la_conversion"] for n in ("conversion_alt", "conversion_partes", "dos_enlaces", "empate", "sin_altura")] == [
        Decimal("2.55"), Decimal("2.9"), Decimal("2.1"), Decimal("2.2"), None,
    ]
    assert juntas["dos_enlaces"]["conversion_de_altura"]["alt"] == 2.1
    assert juntas["sin_altura"]["altura_base_de_trazo"] == Decimal("2.6")  # la de su planta: entrepiso menos losa
    assert juntas["hoja_sin_escala"]["altura_base_de_trazo"] == Decimal("3.00")
    assert [v["clave"] for v in juntas["dos_vanos"]["vanos_de_trazo"]] == ["P-01", "V-02", "K-01"]
    assert juntas["sin_vanos"]["vanos_de_trazo"] == [] and juntas["suelto"]["tramo"] is None and juntas["de_la_red"]["tramo"] is not None
    assert juntas["sin_fila"]["largo_del_eje"] == 0 and juntas["sin_fila"]["muro_de_trazo"]["caras"] == 2


_MUROS, _LOSAS = 40, 3


async def test_los_muros_de_la_obra_calculan_cada_geometria_una_sola_vez(escenario: Escenario) -> None:
    async with _sesion_que_se_deshace() as sesion:
        obra = _Obra(sesion, escenario)
        await obra.planta()
        hoja = await obra.hoja(escala=1.0)
        for i in range(_LOSAS):
            zona = str(uuid.uuid4())
            await obra.sql(
                "insert into losa_zona (id, org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m) values (:zona, :org, :plano, :planta, :nombre, 2.4, 0.2)",
                zona=zona, plano=hoja, nombre=f"Losa {i}",
            )
            await obra.sql(
                "insert into trazo (org_id, plano_id, version_plano, fuente, geometria, losa_zona_id) values (:org, :plano, 1, 'pdf', ST_MakeEnvelope(0, :y, 8, :y2), :zona)",
                plano=hoja, y=i * 20, y2=i * 20 + 19, zona=zona,
            )
        for i in range(_MUROS):
            await obra.muro(hoja, 0.5 + i * 1.4)
        await obra.sql("delete from pg_statistic where starelid in ('trazo'::regclass, 'losa_zona'::regclass, 'plano'::regclass)")
        await obra.sql("set local track_functions = 'all'")

        muros = await RepositorioNivelesDePisoATechoSQL(sesion).muros_de_la_obra(escenario.obra_id)

        llamadas = (
            await sesion.execute(text("select coalesce(sum(calls), 0) from pg_stat_xact_user_functions where schemaname = 'app' and funcname = 'geometria_efectiva'"))
        ).scalar_one()

    assert len(muros) == _MUROS and sum(1 for f in muros if f["cubiertos"]) > _MUROS // 2
    assert 0 < llamadas <= _MUROS + _LOSAS, llamadas
