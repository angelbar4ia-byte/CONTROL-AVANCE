"""Adaptador SQL de `version_concepto` (migración 0096, MODELO §4, D-227) y del catálogo global (0223).

La tabla tiene RLS por organización: las consultas no filtran por `org_id` a
mano, lo hace la política con `app.current_org_id()`.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.conceptos_sql import MATRIZ_EN_JSON, RepositorioConceptosSQL

_MATRIZ_DE_LA_VERSION = f"""
    case when k.vigente then coalesce({MATRIZ_EN_JSON}, '[]'::jsonb)
         else coalesce(v.matriz, (select jsonb_agg(x) from jsonb_array_elements({MATRIZ_EN_JSON}) x where not (x->>'viva')::boolean))
    end"""


class RepositorioVersionesConceptoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(self, datos: dict[str, Any]) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into version_concepto
                        (org_id, concepto_id, version, vigente_desde, huella, pu, elemento_id, parametros, motivo, estado)
                    values (cast(current_setting('app.org_id') as uuid),
                            cast(:concepto_id as uuid), :version,
                            coalesce(cast(:vigente_desde as date), current_date),
                            :huella, cast(:pu as numeric), cast(:elemento_id as uuid), cast(:parametros as jsonb), :motivo, :estado)
                    returning id
                    """
                ),
                {
                    "concepto_id": str(datos["concepto_id"]),
                    "version": int(datos["version"]),
                    "vigente_desde": datos.get("vigente_desde"),
                    "huella": datos.get("huella"),
                    "pu": str(datos["pu"]),
                    "elemento_id": str(datos["elemento_id"]) if datos.get("elemento_id") else None,
                    "parametros": json.dumps(datos["parametros"]) if datos.get("parametros") is not None else None,
                    "motivo": datos.get("motivo"),
                    "estado": datos["estado"],
                },
            )
        ).scalar_one()

    async def listar(self, concepto_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select v.id, v.concepto_id, v.version, v.vigente_desde, v.huella, v.pu,
                           v.elemento_id, e.clave as elemento_clave, v.parametros, v.motivo
                    from version_concepto v
                    left join elemento_parametrico e on e.id = v.elemento_id
                    where v.concepto_id = cast(:concepto_id as uuid)
                    order by v.version
                    """
                ),
                {"concepto_id": str(concepto_id)},
            )
        ).mappings()
        return [dict(f) for f in filas]

    async def pu_del_cpu_vigente(self, concepto_id: UUID) -> Decimal | None:
        """El PU del CPU vigente del concepto: de ahí parte la versión 1 cuando el concepto aún no tenía versiones (no se inventa precio)."""
        pu = (
            await self._sesion.execute(
                text(
                    "select precio_unitario from cpu where concepto_id = cast(:c as uuid) and vigente order by version desc limit 1"
                ),
                {"c": str(concepto_id)},
            )
        ).scalar_one_or_none()
        return Decimal(str(pu)) if pu is not None else None

    async def anotar_parametros(
        self, version_id: UUID, *, elemento_id: UUID, huella: str, parametros: dict[str, Any], motivo: str
    ) -> None:
        """La versión nació de un precio: ahora se sabe con qué parámetros."""
        await self._sesion.execute(
            text(
                "update version_concepto set elemento_id = :e, huella = :h, parametros = cast(:p as jsonb), motivo = :m "
                "where id = :id and huella is null"
            ),
            {"id": str(version_id), "e": str(elemento_id), "h": huella, "p": json.dumps(parametros), "m": motivo},
        )

    async def retirar_sin_precio(self, concepto_id: UUID, *, elemento_id: UUID) -> None:
        await self._sesion.execute(
            text(
                "update version_concepto set estado = 'retirada' "
                "where concepto_id = :c and elemento_id = :e and estado = 'precio_por_actualizar'"
            ),
            {"c": str(concepto_id), "e": str(elemento_id)},
        )

    # --- Catálogo global (0223) -------------------------------------------------------------------------------

    async def catalogo(self) -> list[dict[str, Any]]:
        """Un renglón por concepto activo con su versión principal y lo que tiene pendiente."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select c.id as concepto_id, c.clave, c.descripcion, c.tipo::text as tipo, u.clave as unidad, f.nombre as familia,
                           p.id as version_id, p.version, p.pu as precio_unitario, p.precio_destajo,
                           coalesce(p.autorizada_en::date, p.vigente_desde) as precio_desde, e.clave as elemento_clave,
                           coalesce(n.activas, 0) as activas, coalesce(n.borradores, 0) as borradores,
                           coalesce(n.por_autorizar, 0) as por_autorizar, coalesce(n.por_actualizar, 0) as por_actualizar
                      from concepto c
                      left join unidad u on u.id = c.unidad_id
                      left join familia f on f.id = c.familia_id
                      left join cpu k on k.concepto_id = c.id and k.vigente and k.variante is null
                      left join version_concepto p on p.cpu_id = k.id
                      left join elemento_parametrico e on e.id = p.elemento_id
                      left join (select concepto_id,
                                        count(*) filter (where estado = 'activa') as activas,
                                        count(*) filter (where estado = 'borrador') as borradores,
                                        count(*) filter (where estado = 'por_autorizar') as por_autorizar,
                                        count(*) filter (where estado = 'precio_por_actualizar') as por_actualizar
                                   from version_concepto group by concepto_id) n on n.concepto_id = c.id
                     where c.estatus = 'activo'
                     order by c.clave
                    """
                )
            )
        ).mappings()
        return [dict(f) for f in filas]

    async def concepto(self, concepto_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select c.id as concepto_id, c.clave, c.descripcion, c.tipo::text as tipo, u.clave as unidad, "
                    "(select g.nombre from organizacion g where g.id = c.org_id) as organizacion "
                    "from concepto c left join unidad u on u.id = c.unidad_id where c.id = :id"
                ),
                {"id": str(concepto_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def versiones(self, concepto_id: UUID) -> list[dict[str, Any]]:
        """Todas las versiones del concepto, la más reciente primero, con su matriz.

        La de la principal es la que rige hoy; la de las demás, la que se guardó (o los renglones ligados a su precio, si es anterior
        al catálogo global). `matriz` nula: esa versión no guardó la suya.
        """
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select v.id, v.concepto_id, v.version, v.estado, v.vigente_desde, v.huella, v.pu, v.precio_destajo, v.cpu_id,
                           v.elemento_id, e.clave as elemento_clave, v.parametros::text as parametros, v.motivo, v.motivo_precio, v.nota, v.matriz_base,
                           v.propuesta_en, v.propuesta_por as propuesta_por_id, pp.nombre as propuesta_por, v.autorizada_en, pa.nombre as autorizada_por,
                           coalesce(k.vigente, false) as es_principal,
                           {_MATRIZ_DE_LA_VERSION}::text as matriz
                      from version_concepto v
                      left join cpu k on k.id = v.cpu_id
                      left join elemento_parametrico e on e.id = v.elemento_id
                      left join usuario pp on pp.id = v.propuesta_por
                      left join usuario pa on pa.id = v.autorizada_por
                     where v.concepto_id = :id
                     order by v.version desc
                    """
                ),
                {"id": str(concepto_id)},
            )
        ).mappings()
        return [
            {
                **f,
                "parametros": json.loads(f["parametros"]) if f["parametros"] is not None else None,
                "matriz": json.loads(f["matriz"], parse_float=Decimal) if f["matriz"] is not None else None,
            }
            for f in filas
        ]

    async def matrices_de(self, versiones: list[UUID]) -> dict[UUID, list[dict[str, Any]] | None]:
        filas = (
            await self._sesion.execute(
                text(
                    f"select v.id, {_MATRIZ_DE_LA_VERSION}::text as matriz from version_concepto v left join cpu k on k.id = v.cpu_id "
                    "where v.id = any(cast(:ids as uuid[]))"
                ),
                {"ids": [str(x) for x in versiones]},
            )
        ).all()
        return {f.id: json.loads(f.matriz, parse_float=Decimal) if f.matriz is not None else None for f in filas}

    async def composicion_sin_precio(self, concepto_id: UUID) -> list[dict[str, Any]]:
        matriz = (
            await self._sesion.execute(
                text(f"select {MATRIZ_EN_JSON}::text from (select cast(:id as uuid) as concepto_id, cast(null as uuid) as cpu_id) v"),
                {"id": str(concepto_id)},
            )
        ).scalar_one()
        return list(json.loads(matriz)) if matriz else []

    async def concepto_de(self, version_id: UUID) -> UUID | None:
        return (
            await self._sesion.execute(text("select concepto_id from version_concepto where id = :id"), {"id": str(version_id)})
        ).scalar_one_or_none()

    async def bloquear(self, concepto_id: UUID) -> None:
        """Quien prepara o autoriza versiones de un concepto pasa de uno en uno (hasta terminar la transacción)."""
        await self._sesion.execute(
            text("select pg_advisory_xact_lock(hashtextextended('version_concepto:' || :id, 0))"), {"id": str(concepto_id)}
        )

    async def huella_de_la_matriz(self, concepto_id: UUID) -> str:
        """Identifica la matriz en vigor: si cambia entre que se prepara el precio y se autoriza, se nota."""
        return str(
            (
                await self._sesion.execute(
                    text(
                        """
                        select md5(coalesce(string_agg(concat_ws('|', e.tipo_hijo, e.insumo_id, e.concepto_hijo_id, e.categoria, e.cantidad,
                                                                 e.rendimiento, e.costo_unitario), ';' order by e.orden, e.id), ''))
                          from explosion e
                         where e.concepto_id = :id
                           and (e.cpu_id is null or e.cpu_id = (select k.id from cpu k where k.concepto_id = :id and k.vigente and k.variante is null))
                        """
                    ),
                    {"id": str(concepto_id)},
                )
            ).scalar_one()
        )

    async def hijos(self, insumos: list[str], conceptos: list[str]) -> dict[tuple[str, str], dict[str, Any]]:
        """Insumos y conceptos por clave, con su descripción, unidad y costo de catálogo (el de un concepto se calcula aparte)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select 'insumo' as tipo, i.id, i.clave, i.descripcion, u.clave as unidad,
                           coalesce(nullif(i.costo_base_actualizado, 0), nullif(i.costo_base, 0)) as costo
                      from insumo i left join unidad u on u.id = i.unidad_id
                     where i.clave = any(cast(:insumos as text[]))
                    union all
                    select 'concepto', c.id, c.clave, c.descripcion, u.clave, null
                      from concepto c left join unidad u on u.id = c.unidad_id
                     where c.clave = any(cast(:conceptos as text[]))
                    """
                ),
                {"insumos": insumos, "conceptos": conceptos},
            )
        ).mappings()
        return {(f["tipo"], f["clave"]): dict(f) for f in filas}

    async def claves_de(self, insumos: list[str], conceptos: list[str]) -> dict[str, str]:
        """Las claves de esos ids: la matriz guardada apunta por id."""
        filas = (
            await self._sesion.execute(
                text(
                    "select id, clave from insumo where id = any(cast(:i as uuid[])) "
                    "union all select id, clave from concepto where id = any(cast(:c as uuid[]))"
                ),
                {"i": insumos, "c": conceptos},
            )
        ).all()
        return {str(f.id): str(f.clave) for f in filas}

    async def guardar_propuesta(self, version_id: UUID, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                """
                update version_concepto
                   set estado = :estado, pu = cast(:pu as numeric), precio_destajo = cast(:destajo as numeric),
                       matriz = cast(:matriz as jsonb), matriz_base = :matriz_base, motivo_precio = :motivo, nota = null,
                       propuesta_por = :usuario, propuesta_en = now()
                 where id = :id
                """
            ),
            {
                "id": str(version_id), "estado": datos["estado"], "pu": str(datos["pu"]), "destajo": str(datos["destajo"]),
                "matriz": json.dumps(datos["matriz"], default=str), "matriz_base": datos["matriz_base"], "motivo": datos["motivo"],
                "usuario": str(datos["usuario_id"]),
            },
        )

    async def cambiar_estado(self, version_id: UUID, estado: str, *, nota: str | None = None) -> None:
        await self._sesion.execute(
            text("update version_concepto set estado = :e, nota = :n where id = :id"), {"id": str(version_id), "e": estado, "n": nota}
        )

    async def poner_en_vigor(self, version: dict[str, Any]) -> None:
        """La versión pasa a ser la principal: su precio es el vigente y su matriz, la del concepto.

        La que sale guarda antes la suya. El estado lo pone el disparador de `cpu`, igual que para cualquier precio que entra en vigor.
        """
        concepto_id, version_id = str(version["concepto_id"]), str(version["id"])
        await RepositorioConceptosSQL(self._sesion).guardar_matriz_vigente(version["concepto_id"])
        cpu_id = version["cpu_id"]
        if cpu_id is None:
            cpu_id = (
                await self._sesion.execute(
                    text(
                        """
                        insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente)
                        select app.current_org_id(), :c,
                               coalesce((select max(version) from cpu where concepto_id = :c and variante is null), 0) + 1,
                               cast(:pu as numeric), cast(:pd as numeric), false
                        returning id
                        """
                    ),
                    {"c": concepto_id, "pu": str(version["pu"]), "pd": str(version["precio_destajo"] or 0)},
                )
            ).scalar_one()
            await self._sesion.execute(
                text("update version_concepto set cpu_id = :k where id = :v"), {"k": str(cpu_id), "v": version_id}
            )
        if version["matriz"] is not None:
            await self._sesion.execute(
                text("delete from explosion where concepto_id = :c and (cpu_id is null or cpu_id = :k)"), {"c": concepto_id, "k": str(cpu_id)}
            )
            await self._sesion.execute(
                text(
                    """
                    insert into explosion (org_id, concepto_id, cpu_id, tipo_hijo, insumo_id, concepto_hijo_id, categoria,
                                           cantidad, rendimiento, costo_unitario, importe, orden, formula)
                    select app.current_org_id(), :c, case when r.viva then null else cast(:k as uuid) end,
                           cast(r.tipo_hijo as tipo_hijo_explosion), r.insumo_id, r.concepto_hijo_id, cast(r.categoria as categoria_explosion),
                           r.cantidad, r.rendimiento, r.costo_unitario, r.importe, r.orden, nullif(r.formula, 'null'::jsonb)
                      from jsonb_to_recordset(cast(:m as jsonb)) as r(
                           viva boolean, tipo_hijo text, insumo_id uuid, concepto_hijo_id uuid, categoria text, cantidad numeric,
                           rendimiento numeric, costo_unitario numeric, importe numeric, orden integer, formula jsonb)
                    """
                ),
                {"c": concepto_id, "k": str(cpu_id), "m": json.dumps(version["matriz"], default=str)},
            )
        await self._sesion.execute(
            text("update cpu set vigente = false where concepto_id = :c and vigente and variante is null"), {"c": concepto_id}
        )
        await self._sesion.execute(text("update cpu set vigente = true where id = :k"), {"k": str(cpu_id)})
