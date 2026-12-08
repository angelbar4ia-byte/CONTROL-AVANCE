"""SQL del cancel de baño y del domo (fase 2.6, migración 0173). RLS por organización y obra visible.

El cancel de baño es una línea dentro de un espacio de tipo baño; el domo, un rectángulo sobre la losa. Los dos traen su tipo del catálogo (`vano_version`) y de él sale el concepto por
pieza y la matriz de subcontrato por m² (el mismo camino que el vano de un muro). Aquí solo se lee y se guarda: las cantidades las escribe la función de aportes.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.cuantificacion_sql import UNIR_CONCEPTO_DEL_VANO_SQL

__all__ = ["RepositorioCarpinteriaSQL"]

_CONCEPTOS = """
    v.version_id, v.concepto_id as concepto_propio_id,
    cc.id as concepto_id, cc.clave as concepto_clave, cc.descripcion as concepto_descripcion, uc.clave as concepto_unidad,
    case when v.concepto_id is not null then 'vano' when cc.id is not null then 'tipo' end as concepto_origen,
    (cc.id is null and vv.propuesta_clave is not null) as concepto_propuesto,
    cs.id as subcontrato_id, cs.clave as subcontrato_clave, cs.descripcion as subcontrato_descripcion, us.clave as subcontrato_unidad,
    (cs.id is null and vv.propuesta_subcontrato_clave is not null) as subcontrato_propuesto
"""

_CANCELES = f"""
    select v.id, v.obra_id, v.espacio_id, v.plano_id, v.version_plano, v.clave, v.alto_m, v.autor_id,
           ST_X(ST_StartPoint(v.geometria)) as x1, ST_Y(ST_StartPoint(v.geometria)) as y1, ST_X(ST_EndPoint(v.geometria)) as x2, ST_Y(ST_EndPoint(v.geometria)) as y2,
           ST_Length(v.geometria) as largo_plano, p.escala_m_por_unidad, n.id as nivel_id, {_CONCEPTOS}
      from cancel_de_bano v
      join plano p on p.id = v.plano_id
      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
      left join nivel n on n.id = coalesce(nh.nivel_id, (select e.nivel_id from espacio e where e.id = v.espacio_id))
      {UNIR_CONCEPTO_DEL_VANO_SQL}
"""  # noqa: S608

_DOMOS = f"""
    select v.id, v.obra_id, v.plano_id, v.version_plano, v.clave, v.ancho_m, v.largo_m, v.angulo_grados, v.losa_trazo_id, v.autor_id,
           ST_X(v.centro) as x, ST_Y(v.centro) as y, p.escala_m_por_unidad, n.id as nivel_id, t.espacio_id, {_CONCEPTOS}
      from domo v
      join plano p on p.id = v.plano_id
      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
      left join nivel n on n.id = nh.nivel_id
      left join trazo t on t.id = v.losa_trazo_id
      {UNIR_CONCEPTO_DEL_VANO_SQL}
"""  # noqa: S608


class RepositorioCarpinteriaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    # ── de las dos piezas ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select p.id, p.obra_id, p.escala_m_por_unidad, p.nivel_de_obra_id, nd.tipo as nivel_tipo from plano p "
                    "left join nivel_de_obra nd on nd.id = p.nivel_de_obra_id where p.id = :p"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def version(self, version_id: UUID | None = None, *, clave: str | None = None, tipo: str | None = None) -> dict[str, Any] | None:
        if version_id is not None:
            fila = (await self._sesion.execute(text("select id, tipo, clave, ancho_m, alto_m, antepecho_m from vano_version where id = :i"), {"i": str(version_id)})).mappings().one_or_none()
        else:
            fila = (
                await self._sesion.execute(
                    text("select id, tipo, clave, ancho_m, alto_m, antepecho_m from vano_version where lower(btrim(clave)) = lower(btrim(:c)) and tipo = :t order by id limit 1"),
                    {"c": clave, "t": tipo},
                )
            ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def sembrar_catalogo(self, autor_id: UUID) -> bool:
        """Si el catálogo de tipos de la organización aún no existe, nace con los de partida. Devuelve si lo sembró."""
        from obractrl.adapters.repos.vanos_version_sql import RepositorioVanosVersionSQL

        repo = RepositorioVanosVersionSQL(self._sesion)
        if await repo.hay_alguna():
            return False
        await repo.sembrar(autor_id)
        return True

    async def concepto_existe(self, concepto_id: UUID) -> bool:
        return bool((await self._sesion.execute(text("select exists (select 1 from concepto where id = :i)"), {"i": str(concepto_id)})).scalar_one())

    async def ajustar_version(self, tabla: str, pieza_id: UUID, autor_id: UUID, *, ancho_m: Any, alto_m: Any, tipo: str) -> tuple[UUID, str]:
        """El tipo de la pieza sigue a sus medidas: el del catálogo con esas medidas o uno nuevo (que hereda el concepto y la matriz de subcontrato del que deja). `ancho_m` en el cancel de
        baño es el largo de su línea; en el domo, su ancho (y `alto_m` su largo en planta)."""
        existente = (
            await self._sesion.execute(
                text("select id, clave from vano_version where tipo = :t and ancho_m = :a and alto_m = :h and antepecho_m = 0 order by lower(clave) limit 1"),
                {"t": tipo, "a": ancho_m, "h": alto_m},
            )
        ).mappings().first()
        if existente is None:
            from obractrl.adapters.repos.vanos_version_sql import PREFIJO_DEL_TIPO

            prefijo = PREFIJO_DEL_TIPO[tipo]
            n = int((await self._sesion.execute(text("select count(*) from vano_version where tipo = :t"), {"t": tipo})).scalar_one()) + 1
            while True:
                clave = f"{prefijo}-{n:02d}"
                if not (await self._sesion.execute(text("select exists (select 1 from vano_version where lower(btrim(clave)) = lower(:c))"), {"c": clave})).scalar_one():
                    break
                n += 1
            existente = (
                await self._sesion.execute(
                    text(
                        f"select id, clave from vano_version where id = (select version_id from {tabla} where id = :p)"  # noqa: S608
                    ),
                    {"p": str(pieza_id)},
                )
            ).mappings().first()
            origen = existente["id"] if existente else None
            existente = (
                await self._sesion.execute(
                    text(
                        "insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m, autor_id, concepto_subcontrato_id, propuesta_subcontrato_clave) "
                        "select cast(current_setting('app.org_id') as uuid), :t, :c, :a, :h, 0, :autor, o.concepto_subcontrato_id, o.propuesta_subcontrato_clave "
                        "from (select 1) x left join vano_version o on o.id = cast(:origen as uuid) returning id, clave"
                    ),
                    {"t": tipo, "c": clave, "a": ancho_m, "h": alto_m, "autor": str(autor_id), "origen": str(origen) if origen else None},
                )
            ).mappings().one()
        return UUID(str(existente["id"])), str(existente["clave"])

    # ── cancel de baño ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
    async def espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, obra_id, nombre, tipo, plano_id, version_plano, geometria_pano is not null as tiene_contorno from espacio where id = :e"), {"e": str(espacio_id)}
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def linea_dentro_del_espacio(self, espacio_id: UUID, wkt: str, tolerancia_plano: float) -> bool:
        """Si la línea cae dentro del contorno (a paño) del espacio, con una tolerancia; un espacio sin contorno dibujado no limita."""
        return bool(
            (
                await self._sesion.execute(
                    text(
                        "select coalesce(ST_Covers(ST_Buffer(e.geometria_pano, :tol), ST_GeomFromText(:w, 0)), true) from espacio e where e.id = :e"
                    ),
                    {"e": str(espacio_id), "w": wkt, "tol": tolerancia_plano},
                )
            ).scalar_one()
        )

    async def crear_cancel(
        self, *, obra_id: UUID, espacio_id: UUID, plano_id: UUID, version_plano: int, wkt: str, clave: str, version_id: UUID | None, alto_m: Any, concepto_id: UUID | None, autor_id: UUID
    ) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    "insert into cancel_de_bano (org_id, obra_id, espacio_id, plano_id, version_plano, geometria, clave, version_id, alto_m, concepto_id, autor_id) "
                    "values (cast(current_setting('app.org_id') as uuid), :o, :e, :p, :v, ST_GeomFromText(:w, 0), :c, cast(:ver as uuid), :h, cast(:con as uuid), :a) returning id"
                ),
                {
                    "o": str(obra_id), "e": str(espacio_id), "p": str(plano_id), "v": version_plano, "w": wkt, "c": clave, "ver": str(version_id) if version_id else None,
                    "h": alto_m, "con": str(concepto_id) if concepto_id else None, "a": str(autor_id),
                },
            )
        ).scalar_one()

    async def cancel(self, cancel_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_CANCELES + " where v.id = :i"), {"i": str(cancel_id)})).mappings().one_or_none()
        return dict(fila) if fila else None

    async def canceles_del_plano(self, plano_id: UUID, version_plano: int | None = None) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(_CANCELES + " where v.plano_id = :p and (cast(:ver as int) is null or v.version_plano = :ver) order by v.created_at, v.id"),
                {"p": str(plano_id), "ver": version_plano},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def canceles_del_espacio(self, espacio_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(_CANCELES + " where v.espacio_id = :e order by v.created_at, v.id"), {"e": str(espacio_id)})).mappings().all()
        return [dict(f) for f in filas]

    async def canceles_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(_CANCELES + " where v.obra_id = :o order by v.created_at, v.id"), {"o": str(obra_id)})).mappings().all()
        return [dict(f) for f in filas]

    async def cambiar_cancel(self, cancel_id: UUID, cambios: dict[str, Any]) -> None:
        columnas = {"alto_m": "alto_m = :alto_m", "wkt": "geometria = ST_GeomFromText(:wkt, 0)", "version_id": "version_id = cast(:version_id as uuid)",
                    "concepto_id": "concepto_id = cast(:concepto_id as uuid)", "clave": "clave = :clave"}
        sets = [columnas[k] for k in cambios if k in columnas]
        if sets:
            await self._sesion.execute(text(f"update cancel_de_bano set {', '.join(sets)} where id = :id"), {**cambios, "id": str(cancel_id)})  # noqa: S608

    async def quitar_cancel(self, cancel_id: UUID) -> None:
        await self._sesion.execute(text("delete from cancel_de_bano where id = :i"), {"i": str(cancel_id)})

    # ── domo ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
    async def losas_bajo(self, plano_id: UUID, version_plano: int, rectangulo_wkt: str, centro_wkt: str) -> list[dict[str, Any]]:
        """Los polígonos de losa de la hoja que toca el rectángulo del domo, con su zona (uso y si es un vacío) y si contienen su centro."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.losa_zona_id as zona_id, t.espacio_id, z.uso_de_losa, z.sin_losa,
                           ST_Contains(t.geometria, ST_GeomFromText(:c, 0)) as contiene_el_centro,
                           ST_Area(ST_Intersection(ST_MakeValid(t.geometria), ST_MakeValid(ST_GeomFromText(:r, 0)))) as area_cubierta
                      from trazo t join losa_zona z on z.id = t.losa_zona_id
                     where t.plano_id = :p and t.version_plano = :v and t.hueco_de is null and not t.propuesta
                       and ST_Intersects(t.geometria, ST_GeomFromText(:r, 0))
                     order by t.created_at, t.id
                    """
                ),
                {"p": str(plano_id), "v": version_plano, "r": rectangulo_wkt, "c": centro_wkt},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def crear_domo(
        self, *, obra_id: UUID, plano_id: UUID, version_plano: int, centro_wkt: str, ancho_m: Any, largo_m: Any, angulo: Any, clave: str, version_id: UUID | None,
        concepto_id: UUID | None, losa_trazo_id: UUID | None, autor_id: UUID,
    ) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    "insert into domo (org_id, obra_id, plano_id, version_plano, centro, ancho_m, largo_m, angulo_grados, clave, version_id, concepto_id, losa_trazo_id, autor_id) "
                    "values (cast(current_setting('app.org_id') as uuid), :o, :p, :v, ST_GeomFromText(:c, 0), :a, :l, :g, :k, cast(:ver as uuid), cast(:con as uuid), cast(:t as uuid), :u) returning id"
                ),
                {
                    "o": str(obra_id), "p": str(plano_id), "v": version_plano, "c": centro_wkt, "a": ancho_m, "l": largo_m, "g": angulo, "k": clave,
                    "ver": str(version_id) if version_id else None, "con": str(concepto_id) if concepto_id else None, "t": str(losa_trazo_id) if losa_trazo_id else None, "u": str(autor_id),
                },
            )
        ).scalar_one()

    async def rehacer_huecos(self, domo_id: UUID, rectangulo_wkt: str, losas: list[UUID], autor_id: UUID) -> int:
        """Borra los huecos que el domo dejó y los rehace: uno por cada polígono de losa que cubre (la parte del rectángulo que cae dentro de él)."""
        await self._sesion.execute(text("delete from trazo where domo_id = :d"), {"d": str(domo_id)})
        creados = 0
        for losa in losas:
            r = await self._sesion.execute(
                text(
                    """
                    insert into trazo (org_id, plano_id, version_plano, capa, geometria, fuente, autor_id, hueco_de, domo_id)
                    select t.org_id, t.plano_id, t.version_plano, t.capa, g.geom, t.fuente, :a, t.id, :d
                      from trazo t
                     cross join lateral (
                       select (ST_Dump(ST_CollectionExtract(ST_Intersection(ST_MakeValid(t.geometria), ST_MakeValid(ST_GeomFromText(:r, 0))), 3))).geom as geom
                     ) g
                     where t.id = :t and ST_Area(g.geom) > 0
                    """
                ),
                {"a": str(autor_id), "d": str(domo_id), "r": rectangulo_wkt, "t": str(losa)},
            )
            creados += int(getattr(r, "rowcount", 0) or 0)
        return creados

    async def domo(self, domo_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_DOMOS + " where v.id = :i"), {"i": str(domo_id)})).mappings().one_or_none()
        return dict(fila) if fila else None

    async def domos_del_plano(self, plano_id: UUID, version_plano: int | None = None) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(_DOMOS + " where v.plano_id = :p and (cast(:ver as int) is null or v.version_plano = :ver) order by v.created_at, v.id"),
                {"p": str(plano_id), "ver": version_plano},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def domos_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(_DOMOS + " where v.obra_id = :o order by v.created_at, v.id"), {"o": str(obra_id)})).mappings().all()
        return [dict(f) for f in filas]

    async def cambiar_domo(self, domo_id: UUID, cambios: dict[str, Any]) -> None:
        columnas = {"ancho_m": "ancho_m = :ancho_m", "largo_m": "largo_m = :largo_m", "angulo_grados": "angulo_grados = :angulo_grados",
                    "centro_wkt": "centro = ST_GeomFromText(:centro_wkt, 0)", "version_id": "version_id = cast(:version_id as uuid)",
                    "concepto_id": "concepto_id = cast(:concepto_id as uuid)", "losa_trazo_id": "losa_trazo_id = cast(:losa_trazo_id as uuid)", "clave": "clave = :clave"}
        sets = [columnas[k] for k in cambios if k in columnas]
        if sets:
            await self._sesion.execute(text(f"update domo set {', '.join(sets)} where id = :id"), {**cambios, "id": str(domo_id)})  # noqa: S608

    async def quitar_domo(self, domo_id: UUID) -> None:
        await self._sesion.execute(text("delete from domo where id = :i"), {"i": str(domo_id)})  # los huecos se van con él (on delete cascade de trazo.domo_id)

    async def obra_del_plano(self, plano_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select obra_id from plano where id = :p"), {"p": str(plano_id)})).first()
        return UUID(str(fila[0])) if fila else None
