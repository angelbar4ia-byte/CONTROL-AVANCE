"""Hojas de presupuesto, sus gastos indirectos, el Excel con que empezaron y las solicitudes de precio (0225, 0234, 0235). El alcance lo ponen las políticas de RLS."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.application.puertos.excel_del_cliente import ArchivoDelCliente

__all__ = ["RepositorioHojasSQL"]

_DEL_CATALOGO = """
    left join version_concepto propia on propia.id = r.version_id
    left join lateral (
        -- Si alguien eligió la versión, se sigue la activa de esos mismos parámetros; si no, o si ya no hay, la principal.
        select v.id, v.version, v.pu, v.precio_destajo
          from version_concepto v left join cpu k on k.id = v.cpu_id
         where v.concepto_id = r.concepto_id and v.estado = 'activa' and v.pu > 0
           and ((k.vigente and k.variante is null) or (r.version_fija and v.huella is not distinct from propia.huella))
         order by (r.version_fija and v.huella is not distinct from propia.huella) desc nulls last, v.version desc
         limit 1) hoy on true
"""

_SOBRECOSTO = ("sobrecosto_modo", "factor", "ajusta", "pct_indirectos", "pct_financiamiento", "pct_utilidad", "pct_cargos")
_PROGRAMA = ("semanas", "arranque", "anticipo_pct", "estimaciones_cada", "dias_de_cobro", "tasa_anual_pct")
_COLUMNAS_HOJA = {
    "nombre", "cliente", "notas", "archivada_en", "archivo_cliente_id", *_SOBRECOSTO, *_PROGRAMA,
    "minimo_autorizado_pct", "minimo_autorizado_por", "minimo_autorizado_en",
}
_COLUMNAS_RENGLON = {
    "parent_id", "orden", "concepto_id", "clave", "descripcion", "unidad", "cantidad",
    "version_id", "version_fija", "precio_unitario", "precio_destajo", "clave_cliente", "descripcion_cliente", "unidad_cliente",
    "semana", "semanas",
}
_COLUMNAS_SOLICITUD = {"concepto_id", "estado", "respuesta", "resuelta_por", "resuelta_en"}


def _valor(v: Any) -> Any:
    return str(v) if isinstance(v, UUID) else v


class RepositorioHojasSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **p: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), {k: _valor(v) for k, v in p.items()})).mappings()]

    async def _una(self, sql: str, **p: Any) -> dict[str, Any] | None:
        filas = await self._filas(sql, **p)
        return filas[0] if filas else None

    async def _cambiar(self, tabla: str, fila_id: UUID, cambios: dict[str, Any], permitidas: set[str]) -> None:
        columnas = [c for c in cambios if c in permitidas]
        if not columnas:
            return
        asignaciones = ", ".join(f"{c} = :{c}" for c in columnas)
        await self._sesion.execute(
            text(f"update {tabla} set {asignaciones} where id = :fila_id"),
            {"fila_id": str(fila_id), **{c: _valor(cambios[c]) for c in columnas}},
        )

    # --- Hojas ------------------------------------------------------------------------------------------------

    async def origenes(self) -> list[dict[str, Any]]:
        return await self._filas(
            """
            select p.id as presupuesto_id, p.version, pr.clave, pr.nombre, pr.de_una_obra, count(pp.id) as partidas
              from presupuesto p
              join prototipo pr on pr.id = p.prototipo_id
              join partida_presupuesto pp on pp.presupuesto_id = p.id
             where p.vigente and p.estado = 'confirmada'
             group by p.id, pr.id
             order by pr.de_una_obra, pr.clave
            """
        )

    async def origen(self, presupuesto_id: UUID) -> dict[str, Any] | None:
        return await self._una(
            "select p.id, p.version, pr.clave, pr.nombre from presupuesto p join prototipo pr on pr.id = p.prototipo_id "
            "where p.id = :id and p.estado = 'confirmada'",
            id=presupuesto_id,
        )

    _HOJA = f"""
        select h.id, h.folio, h.nombre, h.cliente, h.notas, h.origen, h.archivo_cliente_id, h.archivada_en, h.updated_at, h.created_at,
               u.nombre as creada_por,
               {", ".join(f"h.{c}" for c in (*_SOBRECOSTO, *_PROGRAMA))}, h.minimo_autorizado_pct, h.minimo_autorizado_en, m.nombre as minimo_autorizado_por,
               (select g.nombre from organizacion g where g.id = h.org_id) as organizacion
          from hoja_presupuesto h left join usuario u on u.id = h.creada_por left join usuario m on m.id = h.minimo_autorizado_por
    """

    async def listar(self) -> list[dict[str, Any]]:
        return await self._filas(
            f"""
            select h.*, q.folio as cotizacion_folio, q.estado as cotizacion_estado, q.vence_en as cotizacion_vence_en
              from ({self._HOJA}) h
              left join lateral (
                  select x.folio, x.estado, x.vence_en from cotizacion_de_hoja x
                   where x.hoja_id = h.id order by x.creada_en desc, x.folio desc limit 1) q on true
             order by h.archivada_en is not null, h.updated_at desc
            """
        )

    async def obtener(self, hoja_id: UUID, *, bloquear: bool = False) -> dict[str, Any] | None:
        return await self._una(f"{self._HOJA} where h.id = :id {'for update of h' if bloquear else ''}", id=hoja_id)

    async def renglones(self, hoja_id: UUID | None) -> list[dict[str, Any]]:
        return await self._filas(
            f"""
            select r.id, r.hoja_id, r.parent_id, r.tipo, r.orden, r.concepto_id, r.clave, r.descripcion, r.unidad, r.cantidad,
                   r.clave_cliente, r.descripcion_cliente, r.unidad_cliente, r.fila_cliente, r.semana, r.semanas,
                   r.version_id, r.version_fija, propia.version, r.precio_unitario, r.precio_destajo,
                   hoy.id as catalogo_version_id, hoy.version as catalogo_version, hoy.pu as catalogo_precio,
                   case when s.estado = 'pendiente' then s.id end as solicitud_id,
                   case when s.estado = 'rechazada' and r.precio_unitario is null then s.respuesta end as rechazo
              from hoja_renglon r
              {_DEL_CATALOGO}
              left join lateral (
                  select x.id, x.estado, x.respuesta from solicitud_precio x
                   where x.renglon_id = r.id or x.concepto_id = r.concepto_id
                   order by x.estado = 'pendiente' desc, x.pedida_en desc limit 1) s on true
             where cast(:hoja as uuid) is null or r.hoja_id = cast(:hoja as uuid)
             order by r.orden, r.id
            """,
            hoja=hoja_id,
        )

    async def crear(self, datos: dict[str, Any]) -> UUID:
        # El folio es consecutivo por organización: quien crea otra al mismo tiempo espera su turno.
        await self._sesion.execute(text("select pg_advisory_xact_lock(hashtextextended('hoja_presupuesto:' || current_setting('app.org_id'), 0))"))
        fila = await self._una(
            """
            insert into hoja_presupuesto (org_id, folio, nombre, cliente, presupuesto_id, origen, creada_por)
            select app.current_org_id(),
                   'PRE-' || lpad((coalesce(max(substring(folio from '[0-9]+$')::int), 0) + 1)::text, 4, '0'),
                   :nombre, :cliente, cast(:presupuesto_id as uuid), :origen, cast(:usuario_id as uuid)
              from hoja_presupuesto where org_id = app.current_org_id()
            returning id
            """,
            **datos,
        )
        assert fila is not None
        return UUID(str(fila["id"]))

    async def cambiar(self, hoja_id: UUID, cambios: dict[str, Any]) -> None:
        await self._cambiar("hoja_presupuesto", hoja_id, cambios, _COLUMNAS_HOJA)

    async def tocar(self, hoja_id: UUID) -> None:
        await self._sesion.execute(text("update hoja_presupuesto set updated_at = now() where id = :id"), {"id": str(hoja_id)})

    async def guardar_archivo_del_cliente(self, archivo: ArchivoDelCliente) -> UUID:
        [fila] = await self._filas(
            "insert into archivo_del_cliente (org_id, nombre, hoja, contenido) values (app.current_org_id(), :nombre, :hoja, :contenido) returning id",
            nombre=archivo.nombre, hoja=archivo.hoja, contenido=archivo.contenido,
        )
        return UUID(str(fila["id"]))

    async def archivo_del_cliente(self, hoja_id: UUID) -> ArchivoDelCliente | None:
        fila = await self._una(
            "select a.nombre, a.hoja, a.contenido from hoja_presupuesto h join archivo_del_cliente a on a.id = h.archivo_cliente_id where h.id = :id",
            id=hoja_id,
        )
        return None if fila is None else ArchivoDelCliente(**fila)

    # --- Renglones --------------------------------------------------------------------------------------------

    async def agregar_renglones(self, hoja_id: UUID, filas: list[dict[str, Any]]) -> None:
        if not filas:
            return
        await self._sesion.execute(
            text(
                """
                insert into hoja_renglon (id, org_id, hoja_id, parent_id, tipo, orden, concepto_id, clave, descripcion, unidad, cantidad,
                                          version_id, version_fija, precio_unitario, precio_destajo, clave_cliente, descripcion_cliente,
                                          unidad_cliente, fila_cliente, semana, semanas)
                values (:id, app.current_org_id(), :hoja_id, :parent_id, :tipo, :orden, :concepto_id, :clave, :descripcion, :unidad, :cantidad,
                        :version_id, :version_fija, :precio_unitario, :precio_destajo, :clave_cliente, :descripcion_cliente, :unidad_cliente,
                        :fila_cliente, :semana, :semanas)
                """
            ),
            [
                {
                    "hoja_id": str(hoja_id),
                    **{
                        c: _valor(f.get(c))
                        for c in (
                            "parent_id", "concepto_id", "clave", "unidad", "cantidad", "version_id", "precio_unitario", "precio_destajo",
                            "clave_cliente", "descripcion_cliente", "unidad_cliente", "fila_cliente", "semana", "semanas",
                        )
                    },
                    "id": str(f.get("id") or uuid4()),
                    "tipo": str(f["tipo"]),
                    "orden": f["orden"],
                    "descripcion": f["descripcion"],
                    "version_fija": bool(f.get("version_fija")),
                }
                for f in filas
            ],
        )

    async def cambiar_renglon(self, renglon_id: UUID, cambios: dict[str, Any]) -> None:
        await self._cambiar("hoja_renglon", renglon_id, cambios, _COLUMNAS_RENGLON)

    async def borrar_renglon(self, renglon_id: UUID) -> None:
        await self._sesion.execute(text("delete from hoja_renglon where id = :id"), {"id": str(renglon_id)})

    async def tomar_precios(self, hoja_id: UUID, renglones: list[UUID] | None) -> int:
        cambiados = await self._filas(
            f"""
            update hoja_renglon d
               set version_id = n.id, precio_unitario = n.pu, precio_destajo = n.precio_destajo
              from (select r.id as renglon_id, hoy.*
                      from hoja_renglon r {_DEL_CATALOGO}
                     where r.hoja_id = :hoja and hoy.id is not null
                       and (cast(:solo as uuid[]) is null or r.id = any(cast(:solo as uuid[])))
                       and (r.precio_unitario is distinct from hoy.pu or r.version_id is distinct from hoy.id)) n
             where d.id = n.renglon_id
            returning d.id
            """,
            hoja=hoja_id,
            solo=None if renglones is None else [str(x) for x in renglones],
        )
        return len(cambiados)

    # --- Catálogo ---------------------------------------------------------------------------------------------

    async def conceptos(self, ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        filas = await self._filas(
            """
            select c.id, c.clave, c.descripcion, u.clave as unidad, k.precio_unitario as precio
              from concepto c
              left join unidad u on u.id = c.unidad_id
              left join cpu k on k.concepto_id = c.id and k.vigente and k.variante is null
             where c.id = any(cast(:ids as uuid[])) and c.estatus = 'activo'
            """,
            ids=[str(x) for x in ids],
        )
        return {f["id"]: f for f in filas}

    async def ligados(self) -> list[dict[str, Any]]:
        return await self._filas(
            """
            select descripcion_cliente as descripcion, unidad_cliente as unidad, concepto_id
              from hoja_renglon
             where descripcion_cliente is not null and concepto_id is not null
             group by 1, 2, 3
             order by max(updated_at) desc
            """
        )

    async def version_activa(self, version_id: UUID, concepto_id: UUID) -> bool:
        return (
            await self._una(
                "select 1 from version_concepto where id = :id and concepto_id = :c and estado = 'activa' and pu > 0", id=version_id, c=concepto_id
            )
            is not None
        )

    # --- Solicitudes de precio --------------------------------------------------------------------------------

    _SOLICITUD = """
        select s.id, s.concepto_id, c.clave as concepto_clave, s.descripcion, s.unidad, s.nota, s.estado, s.respuesta, s.renglon_id,
               s.hoja_id, h.folio as hoja_folio, h.nombre as hoja_nombre, s.pedida_en, p.nombre as pedida_por,
               s.resuelta_en, q.nombre as resuelta_por
          from solicitud_precio s
          left join concepto c on c.id = s.concepto_id
          left join hoja_presupuesto h on h.id = s.hoja_id
          left join usuario p on p.id = s.pedida_por
          left join usuario q on q.id = s.resuelta_por
    """

    async def solicitudes(self, estado: str | None) -> list[dict[str, Any]]:
        return await self._filas(
            f"{self._SOLICITUD} where cast(:estado as text) is null or s.estado = :estado order by s.estado <> 'pendiente', s.pedida_en desc",
            estado=estado,
        )

    async def resumen_de_precios(self, usuario_id: UUID) -> dict[str, int]:
        fila = await self._una(
            """
            select (select count(*) from solicitud_precio where estado = 'pendiente') as pedidos,
                   (select count(*) from version_concepto v join concepto c on c.id = v.concepto_id
                     where v.estado = 'por_autorizar' and c.estatus = 'activo') as por_autorizar,
                   (select count(distinct s.renglon_id)
                      from solicitud_precio s
                      join hoja_renglon r on r.id = s.renglon_id
                      join hoja_presupuesto h on h.id = r.hoja_id
                     where s.pedida_por = :yo and s.estado <> 'pendiente' and r.precio_unitario is null and h.archivada_en is null
                       and not exists (select 1 from solicitud_precio p where p.renglon_id = r.id and p.estado = 'pendiente')) as resueltos
            """,
            yo=usuario_id,
        )
        return fila or {}

    async def tomar_por_avisar(self) -> list[dict[str, Any]]:
        return await self._filas("select * from app.tomar_precios_por_avisar()")

    async def solicitud(self, solicitud_id: UUID, *, bloquear: bool = False) -> dict[str, Any] | None:
        return await self._una(f"{self._SOLICITUD} where s.id = :id {'for update of s' if bloquear else ''}", id=solicitud_id)

    async def solicitud_pendiente(self, *, concepto_id: UUID | None, renglon_id: UUID | None) -> UUID | None:
        fila = await self._una(
            "select id from solicitud_precio where estado = 'pendiente' "
            "and (concepto_id = cast(:c as uuid) or renglon_id = cast(:r as uuid)) order by pedida_en limit 1",
            c=concepto_id,
            r=renglon_id,
        )
        return UUID(str(fila["id"])) if fila else None

    async def crear_solicitud(self, datos: dict[str, Any]) -> UUID:
        fila = await self._una(
            """
            insert into solicitud_precio (org_id, concepto_id, renglon_id, hoja_id, descripcion, unidad, nota, pedida_por)
            values (app.current_org_id(), :concepto_id, :renglon_id, :hoja_id, :descripcion, :unidad, :nota, :usuario_id)
            returning id
            """,
            **datos,
        )
        assert fila is not None
        return UUID(str(fila["id"]))

    async def cambiar_solicitud(self, solicitud_id: UUID, cambios: dict[str, Any]) -> None:
        await self._cambiar("solicitud_precio", solicitud_id, cambios, _COLUMNAS_SOLICITUD)

    # --- Gastos indirectos (0234) ------------------------------------------------------------------------------

    _GASTO = "select id, hoja_id, descripcion, importe, cada, veces from gasto_indirecto"

    async def gastos(self, hoja_id: UUID | None) -> list[dict[str, Any]]:
        return await self._filas(f"{self._GASTO} where hoja_id is not distinct from cast(:hoja as uuid) order by created_at, id", hoja=hoja_id)

    async def gasto(self, gasto_id: UUID) -> dict[str, Any] | None:
        return await self._una(f"{self._GASTO} where id = :id", id=gasto_id)

    async def crear_gasto(self, hoja_id: UUID | None, datos: dict[str, Any]) -> UUID:
        fila = await self._una(
            """
            insert into gasto_indirecto (org_id, hoja_id, descripcion, importe, cada, veces)
            values (app.current_org_id(), cast(:hoja_id as uuid), :descripcion, :importe, :cada, :veces)
            returning id
            """,
            hoja_id=hoja_id,
            **datos,
        )
        assert fila is not None
        return UUID(str(fila["id"]))

    async def cambiar_gasto(self, gasto_id: UUID, cambios: dict[str, Any]) -> None:
        await self._cambiar("gasto_indirecto", gasto_id, cambios, {"descripcion", "importe", "cada", "veces"})

    async def borrar_gasto(self, gasto_id: UUID) -> None:
        await self._sesion.execute(text("delete from gasto_indirecto where id = :id"), {"id": str(gasto_id)})

    async def copiar_gastos(self, *, de: UUID, a: UUID) -> None:
        # Con su fecha, que es lo que les da el orden.
        await self._sesion.execute(
            text(
                """
                insert into gasto_indirecto (org_id, hoja_id, descripcion, importe, cada, veces, created_at)
                select org_id, :a, descripcion, importe, cada, veces, created_at from gasto_indirecto where hoja_id = :de
                """
            ),
            {"a": str(a), "de": str(de)},
        )
