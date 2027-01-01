"""SQL de la alineación declarada de dos hojas del mismo nivel (migración 0197). RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.alineacion_de_hojas import (
    TEXTO_DE_INVALIDEZ,
    motivo_de_invalidez,
)

__all__ = ["RepositorioAlineacionDeHojasSQL"]

_SELECCION = """
    select al.id, al.plano_id, al.plano_base_id, b.nombre as plano_base_nombre, al.obra_id,
           al.a1_x, al.a1_y, al.a2_x, al.a2_y, al.b1_x, al.b1_y, al.b2_x, al.b2_y,
           al.escala, al.giro_rad, al.tx, al.ty,
           al.distancia_hoja_m, al.distancia_base_m, al.residuo_m, al.discrepancia_de_escala,
           al.version_plano, al.version_base, al.escala_plano_m_por_unidad, al.escala_base_m_por_unidad,
           al.confirmada_por, al.confirmada_en,
           p.version as version_plano_actual, b.version as version_base_actual,
           p.escala_m_por_unidad as escala_plano_actual, b.escala_m_por_unidad as escala_base_actual,
           {niveles} as mismo_nivel
      from {tabla} al
      join plano p on p.id = al.plano_id
      join plano b on b.id = al.plano_base_id
"""


def con_vigencia(fila: dict[str, Any]) -> dict[str, Any]:
    """La alineación guardada más si SIGUE VIGENTE: `vigente`, `motivo_de_invalidez` (código) y `texto_de_invalidez`. Compara lo guardado contra lo que las dos hojas tienen hoy."""
    motivo = motivo_de_invalidez(
        version_hoja=fila["version_plano"],
        version_hoja_actual=fila["version_plano_actual"],
        version_base=fila["version_base"],
        version_base_actual=fila["version_base_actual"],
        escala_hoja=fila["escala_plano_m_por_unidad"],
        escala_hoja_actual=fila["escala_plano_actual"],
        escala_base=fila["escala_base_m_por_unidad"],
        escala_base_actual=fila["escala_base_actual"],
        mismo_nivel=bool(fila["mismo_nivel"]),
    )
    return {**fila, "vigente": motivo is None, "motivo_de_invalidez": motivo, "texto_de_invalidez": TEXTO_DE_INVALIDEZ.get(motivo) if motivo else None}


class RepositorioAlineacionDeHojasSQL:
    """La subclase de la hoja de apoyo (`apoyo_de_hojas_sql.py`) guarda lo mismo en otra tabla y exige niveles DISTINTOS."""

    _TABLA = "plano_alineacion"
    _NIVELES = "(p.nivel_de_obra_id is not null and p.nivel_de_obra_id = b.nivel_de_obra_id)"

    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, obra_id, nombre, version, escala_m_por_unidad, nivel_de_obra_id from plano where id = :p"), {"p": str(plano_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def candidatas(self, plano_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select o.id, o.nombre, o.version, o.escala_m_por_unidad
                      from plano p
                      join plano o on o.obra_id = p.obra_id and o.nivel_de_obra_id = p.nivel_de_obra_id and o.id <> p.id
                     where p.id = :p and p.nivel_de_obra_id is not null
                     order by o.nombre, o.id
                    """
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def de_la_hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        seleccion = _SELECCION.format(tabla=self._TABLA, niveles=self._NIVELES)
        fila = (await self._sesion.execute(text(seleccion + " where al.plano_id = :p"), {"p": str(plano_id)})).mappings().first()
        return con_vigencia(dict(fila)) if fila else None

    async def guardar(
        self,
        *,
        plano_id: UUID,
        plano_base_id: UUID,
        puntos_hoja: tuple[tuple[float, float], tuple[float, float]],
        puntos_base: tuple[tuple[float, float], tuple[float, float]],
        ajuste: dict[str, float],
        autor_id: UUID,
    ) -> None:
        await self._sesion.execute(
            text(
                f"""
                insert into {self._TABLA} (
                    org_id, obra_id, plano_id, plano_base_id, a1_x, a1_y, a2_x, a2_y, b1_x, b1_y, b2_x, b2_y,
                    escala, giro_rad, tx, ty, distancia_hoja_m, distancia_base_m, residuo_m, discrepancia_de_escala,
                    version_plano, version_base, escala_plano_m_por_unidad, escala_base_m_por_unidad, confirmada_por, confirmada_en)
                select app.current_org_id(), p.obra_id, p.id, b.id, :a1x, :a1y, :a2x, :a2y, :b1x, :b1y, :b2x, :b2y,
                       :escala, :giro, :tx, :ty, :dh, :db, :residuo, :disc,
                       p.version, b.version, p.escala_m_por_unidad, b.escala_m_por_unidad, :autor, now()
                  from plano p, plano b where p.id = :p and b.id = :b
                on conflict (plano_id) do update set
                    plano_base_id = excluded.plano_base_id,
                    a1_x = excluded.a1_x, a1_y = excluded.a1_y, a2_x = excluded.a2_x, a2_y = excluded.a2_y,
                    b1_x = excluded.b1_x, b1_y = excluded.b1_y, b2_x = excluded.b2_x, b2_y = excluded.b2_y,
                    escala = excluded.escala, giro_rad = excluded.giro_rad, tx = excluded.tx, ty = excluded.ty,
                    distancia_hoja_m = excluded.distancia_hoja_m, distancia_base_m = excluded.distancia_base_m,
                    residuo_m = excluded.residuo_m, discrepancia_de_escala = excluded.discrepancia_de_escala,
                    version_plano = excluded.version_plano, version_base = excluded.version_base,
                    escala_plano_m_por_unidad = excluded.escala_plano_m_por_unidad, escala_base_m_por_unidad = excluded.escala_base_m_por_unidad,
                    confirmada_por = excluded.confirmada_por, confirmada_en = excluded.confirmada_en
                """  # noqa: S608
            ),
            {
                "p": str(plano_id),
                "b": str(plano_base_id),
                "a1x": puntos_hoja[0][0], "a1y": puntos_hoja[0][1], "a2x": puntos_hoja[1][0], "a2y": puntos_hoja[1][1],
                "b1x": puntos_base[0][0], "b1y": puntos_base[0][1], "b2x": puntos_base[1][0], "b2y": puntos_base[1][1],
                "escala": ajuste["escala"], "giro": ajuste["giro_rad"], "tx": ajuste["tx"], "ty": ajuste["ty"],
                "dh": ajuste["distancia_hoja_m"], "db": ajuste["distancia_base_m"], "residuo": ajuste["residuo_m"], "disc": ajuste["discrepancia_de_escala"],
                "autor": str(autor_id),
            },
        )

    async def borrar(self, plano_id: UUID) -> bool:
        resultado = await self._sesion.execute(text(f"delete from {self._TABLA} where plano_id = :p returning id"), {"p": str(plano_id)})  # noqa: S608
        return resultado.first() is not None
