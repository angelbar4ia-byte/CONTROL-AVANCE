"""Repositorio de la solicitud de cambio capturada sobre el plano (migraciones 0199 y 0200).

Las marcas viven en `solicitud_marca`, una capa aparte: **no son `trazo` ni tienen `enlace_cuantificacion`**, así que ningún camino de aquí llega a `actividad.cant_base`, a
`prototipo_nodo.cantidad` ni a `actividad_matriz`. Lo único que se escribe es la solicitud, sus líneas y sus marcas.

PostGIS entra aquí y solo aquí (§12.11). La medida de una marca sale con la **misma fórmula** que la de un enlace —`ST_Area × escala²`, `ST_Perimeter × escala`, `ST_Length ×
escala`, o el conteo, que vale 1—, con la escala que ya usa el repositorio del Cuantificador (`coalesce(plano.escala_m_por_unidad, 1)`); no se congela: si el plano se
recalibra, la marca se vuelve a leer con la escala nueva.

Mismo predicado de visibilidad que las demás tablas de obra: `app.obra_visible` lo impone la base; ningún método filtra por `org_id` u `obra_id` para decidir qué se ve.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.cuantificacion_sql import _ESCALA_SQL

__all__ = ["RepositorioSolicitudEnPlanoSQL"]

# La métrica de una marca: la misma fórmula de `enlace_cuantificacion` sin huecos, uniones ni vanos (una marca es trazo simple). Une `plano p` (`p.id = m.plano_id`).
_MEDIDA_SQL = f"""
    case m.medida
      when 'area'      then ST_Area(m.geometria) * power({_ESCALA_SQL}, 2)
      when 'perimetro' then ST_Perimeter(m.geometria) * {_ESCALA_SQL}
      when 'longitud'  then ST_Length(m.geometria) * {_ESCALA_SQL}
      when 'conteo'    then 1
    end
"""


class RepositorioSolicitudEnPlanoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    # --- el plano y lo que se pide ------------------------------------------------

    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{obra_id, version, escala_m_por_unidad}` del plano si se ve; `None` si no existe o no es de tu alcance."""
        fila = (
            await self._sesion.execute(
                text("select id, obra_id, version, escala_m_por_unidad from plano where id = :id"),
                {"id": str(plano_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def unidad_del_objetivo(self, objetivo: dict[str, Any]) -> dict[str, Any] | None:
        """La unidad (clave) y la descripción de aquello que se pide, o `None` si no existe o no se ve.

        - más cantidad: la unidad del concepto de la actividad y la obra de la actividad;
        - partida del catálogo: la unidad del concepto;
        - fuera de catálogo: la unidad que se eligió.
        """
        if objetivo["tipo"] == "extra_catalogo":
            consulta = """
                select a.obra_id, u.clave as unidad_clave, u.id as unidad_id,
                       coalesce(a.descripcion, c.descripcion) as descripcion
                  from actividad a
                  left join concepto c on c.id = a.concepto_id
                  left join unidad u on u.id = c.unidad_id
                 where a.id = cast(:actividad_id as uuid)
            """
        elif objetivo["tipo"] == "alta_catalogo":
            consulta = """
                select null::uuid as obra_id, u.clave as unidad_clave, u.id as unidad_id, c.descripcion
                  from concepto c left join unidad u on u.id = c.unidad_id
                 where c.id = cast(:concepto_id as uuid)
            """
        else:
            consulta = """
                select null::uuid as obra_id, u.clave as unidad_clave, u.id as unidad_id, null::text as descripcion
                  from unidad u where u.id = cast(:unidad_id as uuid)
            """
        fila = (
            await self._sesion.execute(
                text(consulta),
                {
                    "actividad_id": objetivo.get("actividad_id"),
                    "concepto_id": objetivo.get("concepto_id"),
                    "unidad_id": objetivo.get("unidad_id"),
                },
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def medir(self, *, plano_id: UUID, geometria_wkt: str, medida: str) -> Decimal:
        """Lo que mide una geometría con la escala de su plano, sin guardar nada. Una geometría inválida es un error de PostGIS, no un cero silencioso."""
        valor = (
            await self._sesion.execute(
                text(
                    f"""
                    select {_MEDIDA_SQL}
                      from (select ST_GeomFromText(:wkt, 0) as geometria, cast(:medida as medida_cuantificacion) as medida) m
                      join plano p on p.id = :plano_id
                    """
                ),
                {"wkt": geometria_wkt, "medida": medida, "plano_id": str(plano_id)},
            )
        ).scalar_one()
        return Decimal(str(valor or 0))

    # --- el borrador --------------------------------------------------------------

    async def borrador_de(self, obra_id: UUID, usuario_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, obra_id, estatus::text as estatus, motivo, causa_propuesta, nivel_id, etapa_id, solicitado_por
                      from solicitud_cambio
                     where obra_id = :obra_id and solicitado_por = :usuario_id and estatus = 'borrador'
                    """
                ),
                {"obra_id": str(obra_id), "usuario_id": str(usuario_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def solicitud(self, solicitud_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, obra_id, estatus::text as estatus, motivo, causa_propuesta, nivel_id, etapa_id, solicitado_por
                      from solicitud_cambio where id = :id
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def abrir_borrador(self, obra_id: UUID, usuario_id: UUID) -> UUID:
        solicitud_id = uuid4()
        await self._sesion.execute(
            text(
                """
                insert into solicitud_cambio (id, org_id, obra_id, estatus, motivo, solicitado_por)
                values (:id, cast(current_setting('app.org_id') as uuid), :obra_id, 'borrador', '', :usuario_id)
                """
            ),
            {"id": str(solicitud_id), "obra_id": str(obra_id), "usuario_id": str(usuario_id)},
        )
        return solicitud_id

    async def cambiar_encabezado(
        self, solicitud_id: UUID, *, motivo: str | None, causa_propuesta: str | None, cambia_causa: bool
    ) -> None:
        await self._sesion.execute(
            text(
                """
                update solicitud_cambio
                   set motivo = coalesce(:motivo, motivo),
                       causa_propuesta = case when :cambia_causa then :causa else causa_propuesta end
                 where id = :id and estatus = 'borrador'
                """
            ),
            {"id": str(solicitud_id), "motivo": motivo, "causa": causa_propuesta, "cambia_causa": cambia_causa},
        )

    async def cambiar_linea(
        self, linea_id: UUID, *, justificacion: str | None, precio_unitario: Decimal | None
    ) -> bool:
        """Solo las líneas de un borrador se editan: una ya enviada es lo que Control está leyendo."""
        return (
            await self._sesion.execute(
                text(
                    """
                    update solicitud_cambio_linea l
                       set justificacion = coalesce(:justificacion, l.justificacion),
                           precio_unitario = coalesce(:precio, l.precio_unitario)
                      from solicitud_cambio s
                     where l.id = :id and s.id = l.solicitud_cambio_id and s.estatus = 'borrador'
                    """
                ),
                {"id": str(linea_id), "justificacion": justificacion, "precio": precio_unitario},
            )
        ).rowcount > 0

    async def enviar(self, solicitud_id: UUID, *, motivo: str) -> bool:
        """`borrador` → `solicitada`. `False` si ya no era un borrador."""
        return (
            await self._sesion.execute(
                text(
                    """
                    update solicitud_cambio
                       set estatus = 'solicitada', motivo = :motivo, solicitado_en = now()
                     where id = :id and estatus = 'borrador'
                    """
                ),
                {"id": str(solicitud_id), "motivo": motivo},
            )
        ).rowcount > 0

    async def descartar(self, solicitud_id: UUID) -> bool:
        """Borra el borrador con sus líneas y sus marcas (en cascada). Una solicitud ya enviada no se descarta."""
        return (
            await self._sesion.execute(
                text("delete from solicitud_cambio where id = :id and estatus = 'borrador'"),
                {"id": str(solicitud_id)},
            )
        ).rowcount > 0

    # --- líneas y marcas ----------------------------------------------------------

    async def linea_del_objetivo(self, solicitud_id: UUID, objetivo: dict[str, Any]) -> dict[str, Any] | None:
        """La línea del plano que ya existe para este objetivo (las marcas del mismo objetivo suman en una sola línea)."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id from solicitud_cambio_linea
                     where solicitud_cambio_id = :solicitud_id and origen = 'plano'
                       and tipo = cast(:tipo as tipo_control_cambio)
                       and actividad_id is not distinct from cast(:actividad_id as uuid)
                       and concepto_id is not distinct from cast(:concepto_id as uuid)
                       and unidad_id is not distinct from cast(:unidad_id as uuid)
                       and lower(btrim(coalesce(descripcion, ''))) = lower(btrim(coalesce(cast(:descripcion as text), '')))
                    """
                ),
                {
                    "solicitud_id": str(solicitud_id),
                    "tipo": objetivo["tipo"],
                    "actividad_id": objetivo.get("actividad_id"),
                    "concepto_id": objetivo.get("concepto_id"),
                    "unidad_id": objetivo.get("unidad_id") if objetivo["tipo"] == "fuera_catalogo" else None,
                    "descripcion": objetivo.get("descripcion") if objetivo["tipo"] == "fuera_catalogo" else None,
                },
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def crear_linea(self, solicitud_id: UUID, objetivo: dict[str, Any], *, cantidad: Decimal, cantidad_medida: Decimal) -> UUID:
        linea_id = uuid4()
        fuera = objetivo["tipo"] == "fuera_catalogo"
        await self._sesion.execute(
            text(
                """
                insert into solicitud_cambio_linea
                    (id, org_id, solicitud_cambio_id, orden, tipo, actividad_id, concepto_id, descripcion, cantidad, unidad_id,
                     justificacion, origen, cantidad_medida)
                values
                    (:id, cast(current_setting('app.org_id') as uuid), :solicitud_id,
                     (select coalesce(max(orden) + 1, 0) from solicitud_cambio_linea where solicitud_cambio_id = :solicitud_id),
                     cast(:tipo as tipo_control_cambio), cast(:actividad_id as uuid), cast(:concepto_id as uuid), :descripcion,
                     :cantidad, cast(:unidad_id as uuid), '', 'plano', :medida)
                """
            ),
            {
                "id": str(linea_id),
                "solicitud_id": str(solicitud_id),
                "tipo": objetivo["tipo"],
                "actividad_id": objetivo.get("actividad_id"),
                "concepto_id": objetivo.get("concepto_id"),
                "descripcion": objetivo.get("descripcion") if fuera else None,
                "unidad_id": objetivo.get("unidad_id") if fuera else None,
                "cantidad": cantidad,
                "medida": cantidad_medida,
            },
        )
        return linea_id

    async def agregar_marca(
        self,
        *,
        solicitud_id: UUID,
        linea_id: UUID,
        plano_id: UUID,
        version_plano: int,
        geometria_wkt: str,
        fuente: str,
        medida: str,
        factor: Decimal,
        autor_id: UUID,
    ) -> UUID:
        marca_id = uuid4()
        await self._sesion.execute(
            text(
                """
                insert into solicitud_marca
                    (id, org_id, solicitud_cambio_id, linea_id, plano_id, version_plano, geometria, fuente, medida, factor, autor_id)
                values
                    (:id, cast(current_setting('app.org_id') as uuid), :solicitud_id, :linea_id, :plano_id, :version,
                     ST_GeomFromText(:wkt, 0), cast(:fuente as fuente_trazo), cast(:medida as medida_cuantificacion), :factor, :autor_id)
                """
            ),
            {
                "id": str(marca_id),
                "solicitud_id": str(solicitud_id),
                "linea_id": str(linea_id),
                "plano_id": str(plano_id),
                "version": version_plano,
                "wkt": geometria_wkt,
                "fuente": fuente,
                "medida": medida,
                "factor": factor,
                "autor_id": str(autor_id),
            },
        )
        return marca_id

    async def marca(self, marca_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select m.id, m.solicitud_cambio_id, m.linea_id, s.estatus::text as estatus, s.solicitado_por
                      from solicitud_marca m join solicitud_cambio s on s.id = m.solicitud_cambio_id
                     where m.id = :id
                    """
                ),
                {"id": str(marca_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def quitar_marca(self, marca_id: UUID) -> None:
        await self._sesion.execute(text("delete from solicitud_marca where id = :id"), {"id": str(marca_id)})

    async def suma_de_la_linea(self, linea_id: UUID) -> Decimal:
        """Lo que suman las marcas de la línea: `Σ medida × factor`, leído con la escala de cada plano."""
        valor = (
            await self._sesion.execute(
                text(
                    f"""
                    select coalesce(sum(({_MEDIDA_SQL}) * m.factor), 0)
                      from solicitud_marca m join plano p on p.id = m.plano_id
                     where m.linea_id = :id
                    """
                ),
                {"id": str(linea_id)},
            )
        ).scalar_one()
        return Decimal(str(valor))

    async def base_de_la_linea(self, linea_id: UUID) -> dict[str, Any] | None:
        """El tipo de la línea y, si es de más cantidad, lo que su actividad ya tiene autorizado: `cant_autorizada`, o `cant_base` si nunca se ha autorizado más."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select l.id, l.tipo::text as tipo, l.solicitud_cambio_id,
                           coalesce(a.cant_autorizada, a.cant_base) as base_vigente
                      from solicitud_cambio_linea l left join actividad a on a.id = l.actividad_id
                     where l.id = :id
                    """
                ),
                {"id": str(linea_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def fijar_cantidades(self, linea_id: UUID, *, cantidad: Decimal, cantidad_medida: Decimal) -> None:
        await self._sesion.execute(
            text("update solicitud_cambio_linea set cantidad = :cantidad, cantidad_medida = :medida where id = :id"),
            {"id": str(linea_id), "cantidad": cantidad, "medida": cantidad_medida},
        )

    async def quitar_linea(self, linea_id: UUID) -> None:
        await self._sesion.execute(text("delete from solicitud_cambio_linea where id = :id"), {"id": str(linea_id)})

    # --- lectura ------------------------------------------------------------------

    async def lineas_del_borrador(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Las líneas con lo que el residente necesita para decidir: lo que dice el proyecto, el techo vigente, el precio, cuántas marcas y la parte de la actividad con su
        estado (para el aviso de que la solicitud convive con lo aceptado)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select l.id, l.tipo::text as tipo, l.actividad_id, l.concepto_id, l.descripcion, l.cantidad, l.cantidad_medida,
                           l.unidad_id, l.precio_unitario, l.justificacion, l.origen,
                           act.cant_base, act.cant_autorizada, act.precio_unitario as precio_actividad,
                           coalesce(act.descripcion, con.descripcion, l.descripcion) as nombre,
                           con.clave as concepto_clave,
                           coalesce(u.clave, uc.clave) as unidad_clave,
                           (select count(*) from solicitud_marca m where m.linea_id = l.id) as marcas,
                           case when act.id is null then null
                                when act.parte_independiente then 'concepto:' || act.id::text
                                when act.etapa_id is not null then 'etapa:' || act.etapa_id::text
                                else 'sin_etapa:-' end as parte_clave,
                           case when act.id is null then null
                                when act.parte_independiente then coalesce(act.descripcion, con.descripcion)
                                when act.etapa_id is not null then coalesce(nv.clave || ' · ', '') || et.descripcion
                                else 'Sin etapa' end as parte_nombre
                      from solicitud_cambio_linea l
                      left join actividad act on act.id = l.actividad_id
                      left join concepto con on con.id = coalesce(l.concepto_id, act.concepto_id)
                      left join unidad u on u.id = l.unidad_id
                      left join unidad uc on uc.id = con.unidad_id
                      left join etapa_constructiva et on et.id = act.etapa_id
                      left join nivel nv on nv.id = coalesce(act.nivel_id, et.nivel_id)
                     where l.solicitud_cambio_id = :id
                     order by l.orden, l.id
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def estados_de_partes(self, obra_id: UUID) -> dict[str, str]:
        filas = (
            await self._sesion.execute(
                text("select clave, estado::text as estado from parte_estado where obra_id = :id"), {"id": str(obra_id)}
            )
        ).mappings().all()
        return {f["clave"]: f["estado"] for f in filas}

    async def marcas_del_plano(self, plano_id: UUID, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Las marcas de una solicitud sobre un plano, con su cantidad ya medida y su geometría para pintarlas."""
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select m.id, m.linea_id, m.medida::text as medida, m.factor, m.version_plano,
                           ST_AsGeoJSON(m.geometria, 9, 0) as geojson,
                           (({_MEDIDA_SQL}) * m.factor) as cantidad
                      from solicitud_marca m join plano p on p.id = m.plano_id
                     where m.plano_id = :plano_id and m.solicitud_cambio_id = :solicitud_id
                     order by m.created_at, m.id
                    """
                ),
                {"plano_id": str(plano_id), "solicitud_id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def marcas_de_la_solicitud(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Dónde está cada marca (plano y hoja), para decirle a Control de obra que lo pedido tiene ubicación."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select m.linea_id, m.plano_id, p.nombre as plano_nombre, count(*) as marcas
                      from solicitud_marca m join plano p on p.id = m.plano_id
                     where m.solicitud_cambio_id = :id
                     group by m.linea_id, m.plano_id, p.nombre
                     order by p.nombre
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]
