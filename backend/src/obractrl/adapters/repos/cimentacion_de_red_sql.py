"""SQL de la cimentación como red por nodos (migración 0171). RLS por organización y obra visible."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioCimentacionDeRedSQL"]


class RepositorioCimentacionDeRedSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select p.id, p.obra_id, p.escala_m_por_unidad, p.nivel_de_obra_id, n.tipo as nivel_tipo, n.cota_piso_m as nivel_cota_piso_m, nv.numero_de_nivel as nivel_numero "
                    "from plano p left join nivel_de_obra n on n.id = p.nivel_de_obra_id left join nivel nv on nv.id = n.nivel_id where p.id = :p"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def piso_de_planta_baja(self, obra_id: UUID) -> float:
        valor = (
            await self._sesion.execute(
                text(
                    "select coalesce(n.cota_piso_m, 0) from nivel_de_obra n join nivel nv on nv.id = n.nivel_id "
                    "where n.obra_id = :o and n.tipo = 'planta' order by (nv.numero_de_nivel = 1) desc nulls last, n.cota_piso_m nulls last, nv.orden limit 1"
                ),
                {"o": str(obra_id)},
            )
        ).scalar_one_or_none()
        return float(valor) if valor is not None else 0.0

    async def tipos_de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[UUID, dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select c.trazo_id, c.tipo, c.elemento_clave from cimentacion_tramo c join muro_tramo mt on mt.trazo_id = c.trazo_id "
                    "join trazo t on t.id = c.trazo_id where mt.plano_id = :p and t.version_plano = :v"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return {UUID(str(f["trazo_id"])): {"tipo": f["tipo"], "elemento_clave": f["elemento_clave"]} for f in filas}

    async def elementos_de_los_trazos(self, trazo_ids: list[UUID]) -> dict[UUID, list[str]]:
        salida: dict[UUID, list[str]] = {}
        if not trazo_ids:
            return salida
        ids = [str(i) for i in trazo_ids]
        consultas = (
            ("cimiento", "select trazo_id from cimiento_zona where trazo_id = any(cast(:ids as uuid[]))"),
            ("zapata_corrida", "select trazo_id from zapata_corrida_zona where trazo_id = any(cast(:ids as uuid[]))"),
            ("muro_concreto", "select trazo_id from muro_concreto_zona where trazo_id = any(cast(:ids as uuid[]))"),
            ("contratrabe", "select trazo_id from losa_elemento where trazo_id = any(cast(:ids as uuid[]))"),
        )
        for nombre, sql in consultas:
            for t in (await self._sesion.execute(text(sql), {"ids": ids})).scalars().all():
                salida.setdefault(UUID(str(t)), []).append(nombre)
        return salida

    async def fijar_tipo(self, trazo_id: UUID, *, obra_id: UUID, nivel_de_obra_id: UUID, tipo: str, elemento_clave: str | None, autor_id: UUID) -> None:
        await self._sesion.execute(
            text(
                "insert into cimentacion_tramo (trazo_id, org_id, obra_id, nivel_de_obra_id, tipo, elemento_clave, autor_id) "
                "values (:t, cast(current_setting('app.org_id') as uuid), :o, :n, :tipo, :c, :a) "
                "on conflict (trazo_id) do update set tipo = excluded.tipo, elemento_clave = excluded.elemento_clave, autor_id = excluded.autor_id"
            ),
            {"t": str(trazo_id), "o": str(obra_id), "n": str(nivel_de_obra_id), "tipo": tipo, "c": elemento_clave, "a": str(autor_id)},
        )

    async def copiar_trazo_a_tramo(self, *, de_trazo_id: UUID, nuevo_trazo_id: UUID, plano_id: UUID, version_plano: int, wkt: str, autor_id: UUID) -> None:
        await self._sesion.execute(
            text(
                "insert into trazo (id, org_id, plano_id, version_plano, capa, geometria, fuente, autor_id, grosor_m, alineacion) "
                "select :n, org_id, :p, :v, capa, ST_GeomFromText(:w, 0), fuente, :a, grosor_m, alineacion from trazo where id = :t"
            ),
            {"n": str(nuevo_trazo_id), "p": str(plano_id), "v": version_plano, "w": wkt, "a": str(autor_id), "t": str(de_trazo_id)},
        )
