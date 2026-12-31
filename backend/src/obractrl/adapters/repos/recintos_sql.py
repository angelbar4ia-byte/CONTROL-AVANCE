"""SQL de los recintos de la red de muros (migración 0167). RLS por organización y obra visible; solo Control de obra escribe la estructura de los espacios."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.tipos_de_espacio_sql import claves_de_tipos
from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio
from obractrl.domain.cuantificacion.subzonas_de_espacio import ErrorDeSubzona

__all__ = ["RepositorioRecintosSQL"]

_ESPACIO = """
    select e.id, e.obra_id, e.nombre, e.tipo, e.contorno_origen, e.plano_id, e.version_plano, e.firma_recinto, e.area_m2, e.area_ejes_m2, e.area_pano_m2,
           e.area_ajustada, e.recinto_cerrado, e.herencia
      from espacio e
"""


def _conflicto_de_espacio(error: IntegrityError, nombre: str) -> ErrorDeEspacio:
    texto = str(error.orig)
    if "ux_espacio_nombre" in texto:
        return ErrorDeEspacio(f"Ya hay un espacio llamado «{nombre}» en esta obra.")
    if "espacio_nivel_id_fkey" in texto:
        return ErrorDeEspacio("El nivel no existe.")
    return ErrorDeEspacio("Los datos del espacio no valen.")


class RepositorioRecintosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def claves_de_tipos(self) -> list[str]:
        """Las claves de tipo de espacio que acepta la organización (catálogo, 0177)."""
        return await claves_de_tipos(self._sesion)

    # ── Lectura de la hoja ──────────────────────────────────────────────────────────────────────────────

    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select p.id, p.obra_id, p.escala_m_por_unidad, n.nivel_id from plano p "
                    "left join nivel_de_obra n on n.id = p.nivel_de_obra_id where p.id = :p"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def segmentos(self, plano_id: UUID, version_plano: int) -> dict[str, list[dict[str, Any]]]:
        parametros = {"p": str(plano_id), "v": version_plano}
        tramos = (
            await self._sesion.execute(
                text(
                    """
                    select mt.trazo_id, ST_X(a.geometria) as ax, ST_Y(a.geometria) as ay, ST_X(b.geometria) as bx, ST_Y(b.geometria) as by,
                           t.grosor_m, t.alineacion, mt.espacio_izq_id, mt.espacio_der_id
                      from muro_tramo mt
                      join trazo t on t.id = mt.trazo_id
                      join muro_nodo a on a.id = mt.nodo_ini_id
                      join muro_nodo b on b.id = mt.nodo_fin_id
                     where t.plano_id = :p and t.version_plano = :v
                     order by mt.orden
                    """
                ),
                parametros,
            )
        ).mappings().all()
        return {
            "tramos": [dict(t) for t in tramos],
            "divisorias": await self.divisorias(plano_id, version_plano),
            "nodos": [
                dict(n)
                for n in (
                    await self._sesion.execute(
                        text("select id, ST_X(geometria) as x, ST_Y(geometria) as y from muro_nodo where plano_id = :p and version_plano = :v order by created_at, id"),
                        parametros,
                    )
                ).mappings().all()
            ],
        }

    async def notas(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select ST_X(ubicacion) as x, ST_Y(ubicacion) as y, texto from nota_plano where plano_id = :p and version_plano = :v order by created_at, id"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def confirmados(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select e.id, e.obra_id, e.nombre, e.tipo, e.firma_recinto, ST_X(e.punto_interior) as x, ST_Y(e.punto_interior) as y,
                           e.area_m2, e.area_pano_m2, e.area_ajustada, e.recinto_cerrado
                      from espacio e
                     where e.plano_id = :p and e.version_plano = :v and e.contorno_origen = 'red'
                     order by e.id
                    """
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def versiones_con_cuartos(self, plano_id: UUID) -> list[int]:
        filas: list[Any] = list((
            await self._sesion.execute(
                text("select distinct version_plano from espacio where plano_id = :p and contorno_origen = 'red' order by version_plano"), {"p": str(plano_id)}
            )
        ).scalars().all())
        return [int(v) for v in filas]

    async def reescalar_lo_dibujado(self, plano_id: UUID) -> None:
        await self._sesion.execute(text("select app.plano_reescalar_dibujados(:p)"), {"p": str(plano_id)})

    async def hay_caras(self, plano_id: UUID, version_plano: int) -> bool:
        fila = (
            await self._sesion.execute(
                text(
                    "select 1 from muro_tramo mt join trazo t on t.id = mt.trazo_id "
                    "where t.plano_id = :p and t.version_plano = :v and (mt.espacio_izq_id is not null or mt.espacio_der_id is not null) limit 1"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).first()
        return fila is not None

    async def nombres_de_espacios(self, obra_id: UUID) -> list[str]:
        filas = (await self._sesion.execute(text("select nombre from espacio where obra_id = :o"), {"o": str(obra_id)})).scalars().all()
        return [str(n) for n in filas]

    async def espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_ESPACIO + " where e.id = :e"), {"e": str(espacio_id)})).mappings().one_or_none()
        return dict(fila) if fila else None

    async def nodo_cercano(self, plano_id: UUID, version_plano: int, x: float, y: float, tolerancia: float) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, ST_X(geometria) as x, ST_Y(geometria) as y from muro_nodo
                     where plano_id = :p and version_plano = :v
                       and ST_DWithin(geometria, ST_SetSRID(ST_MakePoint(:x, :y), 0), :t)
                     order by ST_Distance(geometria, ST_SetSRID(ST_MakePoint(:x, :y), 0)), id limit 1
                    """
                ),
                {"p": str(plano_id), "v": version_plano, "x": x, "y": y, "t": tolerancia},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    # ── Escritura de los espacios confirmados ───────────────────────────────────────────────────────────

    async def crear_espacio_de_recinto(self, *, obra_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        try:
            async with self._sesion.begin_nested():
                nuevo = (
                    await self._sesion.execute(
                        text(
                            """
                            insert into espacio (org_id, obra_id, nombre, tipo, nivel_id, area_m2, orden, autor_id, contorno_origen, plano_id, version_plano, firma_recinto,
                                                 geometria_ejes, geometria_pano, punto_interior, area_ejes_m2, area_pano_m2, recinto_cerrado)
                            select app.current_org_id(), :o, :nombre, :tipo, cast(:nivel as uuid),
                                   case when cast(:area_pano as numeric) > 0 then round(cast(:area_pano as numeric), 2) end,
                                   coalesce((select max(orden) + 1 from espacio where obra_id = :o), 0), :autor, 'red', :plano, :version, :firma,
                                   ST_GeomFromText(:ejes, 0), case when cast(:pano as text) is null then null else ST_GeomFromText(:pano, 0) end, ST_GeomFromText(:punto, 0),
                                   round(cast(:area_ejes as numeric), 2), round(cast(:area_pano as numeric), 2), true
                            returning id
                            """
                        ),
                        self._valores(datos) | {"o": str(obra_id), "autor": str(autor_id), "nombre": datos["nombre"], "tipo": datos["tipo"]},
                    )
                ).scalar_one()
        except IntegrityError as e:
            raise _conflicto_de_espacio(e, datos["nombre"]) from e
        return UUID(str(nuevo))

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "nivel": str(d["nivel_id"]) if d.get("nivel_id") else None, "plano": str(d["plano_id"]), "version": d["version_plano"], "firma": d["firma"],
            "ejes": d["ejes"], "pano": d["pano"], "punto": d["punto"], "area_ejes": d["area_ejes_m2"], "area_pano": d["area_pano_m2"],
        }

    async def vincular_espacio_a_recinto(self, espacio_id: UUID, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                """
                update espacio set contorno_origen = 'red', plano_id = :plano, version_plano = :version, firma_recinto = :firma, recinto_cerrado = true,
                       geometria_ejes = ST_GeomFromText(:ejes, 0), geometria_pano = case when cast(:pano as text) is null then null else ST_GeomFromText(:pano, 0) end,
                       punto_interior = ST_GeomFromText(:punto, 0), area_ejes_m2 = round(cast(:area_ejes as numeric), 2), area_pano_m2 = round(cast(:area_pano as numeric), 2),
                       area_m2 = case when area_m2 is null and cast(:area_pano as numeric) > 0 then round(cast(:area_pano as numeric), 2) else area_m2 end,
                       area_ajustada = (area_m2 is not null and area_m2 is distinct from round(cast(:area_pano as numeric), 2))
                 where id = :e
                """
            ),
            self._valores(datos) | {"e": str(espacio_id)},
        )

    async def fijar_recinto(
        self, espacio_id: UUID, *, ejes: str | None, pano: str | None, punto: str | None, area_ejes_m2: float | None, area_pano_m2: float | None, firma: str | None, cerrado: bool
    ) -> bool:
        fila = (
            await self._sesion.execute(
                text("select app.espacio_fijar_recinto(:e, :ejes, :pano, :punto, :ae, :ap, :firma, :cerrado)"),
                {"e": str(espacio_id), "ejes": ejes, "pano": pano, "punto": punto, "ae": area_ejes_m2, "ap": area_pano_m2, "firma": firma, "cerrado": cerrado},
            )
        ).scalar_one()
        return bool(fila)

    async def fijar_caras(self, plano_id: UUID, version_plano: int, caras: dict[UUID, tuple[UUID | None, UUID | None]]) -> int:
        actuales = {
            UUID(str(t["trazo_id"])): (t["espacio_izq_id"], t["espacio_der_id"])
            for t in (await self.segmentos(plano_id, version_plano))["tramos"]
        }
        cambiados = 0
        for trazo_id, (izq, der) in sorted(caras.items()):
            actual = actuales.get(trazo_id)
            if actual is None or (actual[0], actual[1]) == (izq, der):
                continue
            await self._sesion.execute(
                text("update muro_tramo set espacio_izq_id = cast(:i as uuid), espacio_der_id = cast(:d as uuid) where trazo_id = :t"),
                {"t": str(trazo_id), "i": str(izq) if izq else None, "d": str(der) if der else None},
            )
            cambiados += 1
        return cambiados

    async def fijar_contorno_dibujado(self, espacio_id: UUID, *, plano_id: UUID, version_plano: int, pano: str, area_pano_m2: float) -> None:
        await self._sesion.execute(
            text(
                """
                update espacio set contorno_origen = 'dibujado', plano_id = :plano, version_plano = :version, firma_recinto = null, recinto_cerrado = true,
                       geometria_ejes = null, geometria_pano = ST_GeomFromText(:pano, 0), punto_interior = null, area_ejes_m2 = null,
                       area_pano_m2 = round(cast(:area as numeric), 2),
                       area_m2 = case when area_ajustada and area_m2 is not null then area_m2 else round(cast(:area as numeric), 2) end
                 where id = :e
                """
            ),
            {"e": str(espacio_id), "plano": str(plano_id), "version": version_plano, "pano": pano, "area": area_pano_m2},
        )
        await self._soltar_caras(espacio_id)

    async def _soltar_caras(self, espacio_id: UUID) -> None:
        await self._sesion.execute(text("update muro_tramo set espacio_izq_id = null where espacio_izq_id = :e"), {"e": str(espacio_id)})
        await self._sesion.execute(text("update muro_tramo set espacio_der_id = null where espacio_der_id = :e"), {"e": str(espacio_id)})

    async def quitar_contorno(self, espacio_id: UUID) -> None:
        await self._sesion.execute(
            text(
                """
                update espacio set contorno_origen = 'manual', plano_id = null, version_plano = null, firma_recinto = null, recinto_cerrado = true, area_ajustada = false,
                       geometria_ejes = null, geometria_pano = null, punto_interior = null, area_ejes_m2 = null, area_pano_m2 = null
                 where id = :e
                """
            ),
            {"e": str(espacio_id)},
        )
        await self._soltar_caras(espacio_id)

    async def contorno_del_espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select ST_AsGeoJSON(geometria_pano) as pano, ST_AsGeoJSON(geometria_ejes) as ejes from espacio where id = :e and geometria_pano is not null"
                ),
                {"e": str(espacio_id)},
            )
        ).mappings().one_or_none()
        if fila is None:
            return None
        pano = json.loads(fila["pano"])["coordinates"]
        ejes = json.loads(fila["ejes"])["coordinates"] if fila["ejes"] else None
        return {
            "pano": [(float(x), float(y)) for x, y in pano[0][:-1]],
            "huecos_pano": [[(float(x), float(y)) for x, y in h[:-1]] for h in pano[1:]],
            "ejes": [(float(x), float(y)) for x, y in ejes[0][:-1]] if ejes else None,
        }

    # ── Línea divisoria ─────────────────────────────────────────────────────────────────────────────────

    async def crear_divisoria(
        self, divisoria_id: UUID, *, plano_id: UUID, version_plano: int, x1: float, y1: float, x2: float, y2: float,
        nodo_ini_id: UUID | None, nodo_fin_id: UUID | None, autor_id: UUID,
    ) -> None:
        await self._sesion.execute(
            text(
                """
                insert into linea_divisoria (id, org_id, plano_id, version_plano, geometria, nodo_ini_id, nodo_fin_id, autor_id)
                values (:id, cast(current_setting('app.org_id') as uuid), :p, :v,
                        ST_SetSRID(ST_MakeLine(ST_MakePoint(:x1, :y1), ST_MakePoint(:x2, :y2)), 0), cast(:ni as uuid), cast(:nf as uuid), :autor)
                """
            ),
            {
                "id": str(divisoria_id), "p": str(plano_id), "v": version_plano, "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "ni": str(nodo_ini_id) if nodo_ini_id else None, "nf": str(nodo_fin_id) if nodo_fin_id else None, "autor": str(autor_id),
            },
        )

    _DIVISORIA = (
        "select id, plano_id, version_plano, ST_X(ST_StartPoint(geometria)) as x1, ST_Y(ST_StartPoint(geometria)) as y1, "
        "ST_X(ST_EndPoint(geometria)) as x2, ST_Y(ST_EndPoint(geometria)) as y2, nodo_ini_id, nodo_fin_id, autor_id from linea_divisoria"
    )

    async def divisoria(self, divisoria_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(self._DIVISORIA + " where id = :d"), {"d": str(divisoria_id)})).mappings().one_or_none()
        return dict(fila) if fila else None

    async def divisorias(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(self._DIVISORIA + " where plano_id = :p and version_plano = :v order by created_at, id"), {"p": str(plano_id), "v": version_plano}
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def quitar_divisoria(self, divisoria_id: UUID) -> None:
        await self._sesion.execute(text("delete from linea_divisoria where id = :d"), {"d": str(divisoria_id)})

    # ── Recintos descartados (0176) ─────────────────────────────────────────────────────────────────────

    async def descartados(self, plano_id: UUID, version_plano: int) -> list[str]:
        filas = (
            await self._sesion.execute(
                text("select firma from recinto_descartado where plano_id = :p and version_plano = :v order by created_at, id"), {"p": str(plano_id), "v": version_plano}
            )
        ).all()
        return [str(f[0]) for f in filas]

    async def descartar(self, plano_id: UUID, version_plano: int, firma: str, *, autor_id: UUID) -> None:
        await self._sesion.execute(
            text(
                """
                insert into recinto_descartado (org_id, plano_id, version_plano, firma, autor_id)
                values (cast(current_setting('app.org_id') as uuid), :p, :v, :f, :a)
                on conflict (plano_id, version_plano, firma) do nothing
                """
            ),
            {"p": str(plano_id), "v": version_plano, "f": firma, "a": str(autor_id)},
        )

    async def recuperar(self, plano_id: UUID, version_plano: int, firma: str) -> bool:
        r = await self._sesion.execute(
            text("delete from recinto_descartado where plano_id = :p and version_plano = :v and firma = :f"), {"p": str(plano_id), "v": version_plano, "f": firma}
        )
        return (r.rowcount or 0) > 0

    # ── Subzonas de piso ────────────────────────────────────────────────────────────────────────────────

    _SUBZONA = "select id, espacio_id, obra_id, nombre, acabado, concepto_id, area_m2, ST_AsGeoJSON(geometria) as g from espacio_subzona"

    @staticmethod
    def _subzona(f: Any) -> dict[str, Any]:
        d = dict(f)
        anillo = json.loads(d.pop("g"))["coordinates"][0][:-1]
        d["vertices"] = [(float(x), float(y)) for x, y in anillo]
        return d

    async def subzonas(self, espacio_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(self._SUBZONA + " where espacio_id = :e order by created_at, id"), {"e": str(espacio_id)})).mappings().all()
        return [self._subzona(f) for f in filas]

    async def subzona(self, subzona_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(self._SUBZONA + " where id = :s"), {"s": str(subzona_id)})).mappings().one_or_none()
        return self._subzona(fila) if fila else None

    async def crear_subzona(
        self, *, espacio_id: UUID, obra_id: UUID, nombre: str, acabado: str | None, poligono: str, area_m2: Any, autor_id: UUID, concepto_id: UUID | None = None
    ) -> UUID:
        try:
            async with self._sesion.begin_nested():
                nuevo = (
                    await self._sesion.execute(
                        text(
                            "insert into espacio_subzona (org_id, obra_id, espacio_id, nombre, acabado, concepto_id, geometria, area_m2, autor_id) "
                            "values (app.current_org_id(), :o, :e, :n, :a, cast(:c as uuid), ST_GeomFromText(:g, 0), :area, :autor) returning id"
                        ),
                        {
                            "o": str(obra_id), "e": str(espacio_id), "n": nombre, "a": acabado, "c": str(concepto_id) if concepto_id else None, "g": poligono, "area": area_m2,
                            "autor": str(autor_id),
                        },
                    )
                ).scalar_one()
        except IntegrityError as e:
            raise ErrorDeSubzona(f"Ya hay una subzona llamada «{nombre}» en este espacio.") from e
        return UUID(str(nuevo))

    async def cambiar_subzona(
        self, subzona_id: UUID, *, nombre: str, acabado: str | None, poligono: str, area_m2: Any, concepto_id: UUID | None = None
    ) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        "update espacio_subzona set nombre = :n, acabado = :a, concepto_id = cast(:c as uuid), geometria = ST_GeomFromText(:g, 0), area_m2 = :area where id = :s"
                    ),
                    {"s": str(subzona_id), "n": nombre, "a": acabado, "c": str(concepto_id) if concepto_id else None, "g": poligono, "area": area_m2},
                )
        except IntegrityError as e:
            raise ErrorDeSubzona(f"Ya hay una subzona llamada «{nombre}» en este espacio.") from e

    async def borrar_subzona(self, subzona_id: UUID) -> None:
        await self._sesion.execute(text("delete from espacio_subzona where id = :s"), {"s": str(subzona_id)})
