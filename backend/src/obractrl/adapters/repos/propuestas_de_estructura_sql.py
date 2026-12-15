"""SQL de las propuestas de versión de concepto de los elementos de estructura (migración 0131). RLS por organización."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.elementos_parametricos import (
    ErrorDeElementoParametrico,
)

__all__ = ["RepositorioPropuestasDeEstructuraSQL"]

_COLUMNAS = """
    p.id, p.elemento_clave, p.concepto_clave, p.clase, p.estado, p.version, p.resumen, p.detalle,
    p.propuso_id, u1.nombre as propuso_nombre, p.propuso_rol, p.propuesto_en,
    p.decidio_id, u2.nombre as decidio_nombre, p.decidio_rol, p.decidido_en, p.motivo,
    p.prefijo, p.clave_definitiva, p.concepto_id
"""
_DE = """
    from propuesta_de_estructura p
    left join usuario u1 on u1.id = p.propuso_id
    left join usuario u2 on u2.id = p.decidio_id
"""


class RepositorioPropuestasDeEstructuraSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def del_elemento(self, elemento_clave: str) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(f"select {_COLUMNAS} {_DE} where p.elemento_clave = :e order by p.propuesto_en desc, p.concepto_clave"),
                {"e": elemento_clave},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def pendientes(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(f"select {_COLUMNAS} {_DE} where p.estado = 'pendiente' order by p.propuesto_en, p.concepto_clave")
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def bandeja(self, estado: str | None) -> list[dict[str, Any]]:
        """La bandeja de autorización: lo pendiente primero (el más viejo arriba) y, si se pide, lo ya decidido (lo más reciente arriba)."""
        filas = (
            await self._sesion.execute(
                text(
                    f"select {_COLUMNAS} {_DE} where (cast(:e as text) is null or p.estado = cast(:e as text)) "
                    "order by (p.estado <> 'pendiente'), "
                    "case when p.estado = 'pendiente' then p.propuesto_en end asc, coalesce(p.decidido_en, p.propuesto_en) desc, p.concepto_clave"
                ),
                {"e": estado},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obtener(self, propuesta_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(f"select {_COLUMNAS} {_DE} where p.id = :i"), {"i": str(propuesta_id)})
        ).mappings().first()
        return dict(fila) if fila else None

    async def autorizadas(self, concepto_clave: str, clase: str) -> list[int]:
        filas = (
            await self._sesion.execute(
                text(
                    "select version from propuesta_de_estructura "
                    "where concepto_clave = :c and clase = :k and estado = 'autorizada'"
                ),
                {"c": concepto_clave, "k": clase},
            )
        ).scalars().all()
        return [int(v) for v in filas]

    async def bloquear_concepto(self, concepto_clave: str) -> None:
        """Serializa a quienes proponen el mismo concepto: «revisar si ya hay una vigente y registrar» no es atómico, y dos peticiones a la vez
        (el botón y la API, o dos specs en paralelo) creaban la propuesta dos veces. El candado dura hasta el final de la transacción: la
        segunda espera, y su consulta siguiente ya ve lo que la primera confirmó."""
        await self._sesion.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"propuesta_de_estructura:{concepto_clave}"})

    async def vigentes_del_concepto(self, concepto_clave: str) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(f"select {_COLUMNAS} {_DE} where p.concepto_clave = :c and p.estado in ('pendiente', 'autorizada')"),
                {"c": concepto_clave},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def bloquear_prefijo(self, prefijo: str) -> None:
        """Serializa a quienes dan de alta un concepto en el mismo capítulo: «leer la mayor clave y tomar la siguiente» no es atómico, y dos
        autorizaciones a la vez se llevaban la misma clave. El candado dura hasta el final de la transacción."""
        await self._sesion.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"concepto_del_capitulo:{prefijo}:{await self._org()}"},
        )

    async def _org(self) -> str:
        return str((await self._sesion.execute(text("select app.current_org_id()"))).scalar_one())

    async def claves_del_catalogo(self, prefijo: str | None = None) -> list[str]:
        """Las claves de concepto del catálogo con forma `PREFIJO-dígitos` (todas, o las de un capítulo)."""
        filas = (
            await self._sesion.execute(
                text(
                    "select c.clave from concepto c where c.clave ~* '^[A-Za-z]{2,6}-[0-9]+$' "
                    "and (cast(:p as text) is null or upper(c.clave) like cast(:p as text) || '-%')"
                ),
                {"p": prefijo},
            )
        ).scalars().all()
        return [str(f) for f in filas]

    async def enlazar_actividades(self, propuesta_id: UUID, concepto_id: UUID) -> None:
        """Las partidas medidas con la clave provisional de esta solicitud pasan al concepto dado de alta (sin tocar sus cantidades)."""
        await self._sesion.execute(
            text("update actividad set concepto_id = :c where propuesta_concepto_id = :p and concepto_id is null"),
            {"c": str(concepto_id), "p": str(propuesta_id)},
        )

    async def obras_de_la_organizacion(self) -> list[UUID]:
        """Las obras donde hay algo que medir con conceptos (trazos de elementos o zonas de losa, relleno, escalera, cimiento, muro de concreto, zapata e
        instalaciones): solo ahí un concepto recién dado de alta puede cambiar una cantidad. Rehacer las tomas de TODAS las obras crecería con la
        organización."""
        filas = (
            await self._sesion.execute(
                text(
                    "select o.id from obra o where exists (select 1 from plano p where p.obra_id = o.id and ("
                    " exists (select 1 from trazo t where t.plano_id = p.id) or exists (select 1 from losa_zona z where z.plano_id = p.id)))"
                    " or exists (select 1 from relleno_zona z where z.obra_id = o.id) or exists (select 1 from escalera_zona z where z.obra_id = o.id)"
                    " or exists (select 1 from cimiento_zona z where z.obra_id = o.id) or exists (select 1 from muro_concreto_zona z where z.obra_id = o.id)"
                    " or exists (select 1 from zapata_corrida_zona z where z.obra_id = o.id)"
                    " or exists (select 1 from instalacion_electrica_zona z where z.obra_id = o.id)"
                    " or exists (select 1 from instalacion_gas_zona z where z.obra_id = o.id)"
                    " or exists (select 1 from instalacion_hidrosanitaria_zona z where z.obra_id = o.id)"
                )
            )
        ).scalars().all()
        return [UUID(str(f)) for f in filas]

    async def registrar(
        self,
        *,
        elemento_clave: str,
        concepto_clave: str,
        clase: str,
        resumen: str,
        detalle: dict[str, Any],
        propuso_id: UUID | None,
        propuso_rol: str | None,
        prefijo: str | None = None,
    ) -> UUID:
        """Una propuesta, siempre `pendiente`: decidirla es de Control de obra (y la base solo deja decidir a Control de obra)."""
        try:
            async with self._sesion.begin_nested():
                nuevo = (
                    await self._sesion.execute(
                        text(
                            """
                            insert into propuesta_de_estructura (org_id, elemento_clave, concepto_clave, clase, estado, resumen, detalle,
                                                                 propuso_id, propuso_rol, prefijo)
                            values (app.current_org_id(), :e, :c, :k, 'pendiente', :res, cast(:d as jsonb), :pi, :pr, :pf)
                            returning id
                            """
                        ),
                        {
                            "e": elemento_clave, "c": concepto_clave, "k": clase, "res": resumen,
                            "d": json.dumps(detalle, default=str),
                            "pi": str(propuso_id) if propuso_id else None, "pr": propuso_rol, "pf": prefijo,
                        },
                    )
                ).scalar_one()
        except IntegrityError as e:
            if "ux_propuesta_estructura_pendiente" in str(e) or "ux_propuesta_estructura_concepto_nuevo_vigente" in str(e):
                raise ErrorDeElementoParametrico(
                    f"Ya hay una propuesta vigente de {concepto_clave}: espera a que Control de obra la decida."
                ) from e
            raise
        return UUID(str(nuevo))

    async def decidir(
        self,
        propuesta_id: UUID,
        *,
        estado: str,
        version: int | None,
        decidio_id: UUID,
        decidio_rol: str,
        motivo: str | None = None,
        prefijo: str | None = None,
        clave_definitiva: str | None = None,
        concepto_id: UUID | None = None,
    ) -> None:
        try:
            async with self._sesion.begin_nested():
                r = await self._sesion.execute(
                    text(
                        """
                        update propuesta_de_estructura
                           set estado = :s, version = :v, decidio_id = :di, decidio_rol = :dr, decidido_en = now(), motivo = :m,
                               prefijo = coalesce(:pf, prefijo), clave_definitiva = :cd, concepto_id = cast(:ci as uuid)
                         where id = :i and estado = 'pendiente'
                        """
                    ),
                    {
                        "i": str(propuesta_id), "s": estado, "v": version, "di": str(decidio_id), "dr": decidio_rol, "m": motivo,
                        "pf": prefijo, "cd": clave_definitiva, "ci": str(concepto_id) if concepto_id else None,
                    },
                )
        except IntegrityError as e:
            if "ux_propuesta_estructura_numero" in str(e):
                raise ErrorDeElementoParametrico("La versión ya existe: vuelve a intentarlo.") from e
            if "ux_propuesta_estructura_definitiva" in str(e):
                raise ErrorDeElementoParametrico("Esa clave ya la tomó otro concepto: vuelve a intentarlo.") from e
            raise
        if r.rowcount == 0:  # type: ignore[attr-defined]
            raise ErrorDeElementoParametrico("Esta propuesta ya fue decidida o no es tuya de decidir.")
