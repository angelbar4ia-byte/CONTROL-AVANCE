"""Repositorio de la solicitud de cambio (SOV de obra, migración 0198).

Mismo predicado que `control_cambio`: `app.obra_visible(obra_id)` lo impone la
base, y la línea hereda la visibilidad de su encabezado por `exists`. Ningún
método de aquí filtra por `org_id` u `obra_id` para decidir qué es visible.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioSolicitudCambioSQL"]


class RepositorioSolicitudCambioSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(self, datos: dict[str, Any]) -> UUID:
        """Abre la solicitud con sus líneas en una sola transacción."""
        solicitud_id = uuid4()
        await self._sesion.execute(
            text(
                """
                insert into solicitud_cambio
                    (id, org_id, obra_id, nivel_id, etapa_id, motivo,
                     causa_propuesta, solicitado_por)
                values
                    (:id, cast(current_setting('app.org_id') as uuid),
                     cast(:obra_id as uuid), cast(:nivel_id as uuid),
                     cast(:etapa_id as uuid), :motivo, :causa_propuesta,
                     cast(:solicitado_por as uuid))
                """
            ),
            {
                "id": str(solicitud_id),
                "obra_id": str(datos["obra_id"]),
                "nivel_id": _o_nulo(datos.get("nivel_id")),
                "etapa_id": _o_nulo(datos.get("etapa_id")),
                "motivo": datos["motivo"],
                "causa_propuesta": datos.get("causa_propuesta"),
                "solicitado_por": str(datos["solicitado_por"]),
            },
        )
        for orden, linea in enumerate(datos["lineas"]):
            await self._sesion.execute(
                text(
                    """
                    insert into solicitud_cambio_linea
                        (org_id, solicitud_cambio_id, orden, tipo, actividad_id,
                         concepto_id, descripcion, cantidad, unidad_id,
                         precio_unitario, sustituye_a, justificacion,
                         adjunto_url, ampliacion_tipo, ampliacion_nivel_id)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         :solicitud_id, :orden, cast(:tipo as tipo_control_cambio),
                         cast(:actividad_id as uuid),
                         cast(:concepto_id as uuid), :descripcion, :cantidad,
                         cast(:unidad_id as uuid), :precio_unitario,
                         cast(:sustituye_a as uuid), :justificacion,
                         :adjunto_url, :ampliacion_tipo,
                         cast(:ampliacion_nivel_id as uuid))
                    """
                ),
                {
                    "solicitud_id": str(solicitud_id),
                    "orden": orden,
                    "tipo": linea["tipo"],
                    "actividad_id": _o_nulo(linea.get("actividad_id")),
                    "concepto_id": _o_nulo(linea.get("concepto_id")),
                    "descripcion": linea.get("descripcion"),
                    "cantidad": linea["cantidad"],
                    "unidad_id": _o_nulo(linea.get("unidad_id")),
                    "precio_unitario": linea.get("precio_unitario") or Decimal(0),
                    "sustituye_a": _o_nulo(linea.get("sustituye_a")),
                    "justificacion": linea["justificacion"],
                    "adjunto_url": linea.get("adjunto_url"),
                    "ampliacion_tipo": linea.get("ampliacion_tipo"),
                    "ampliacion_nivel_id": _o_nulo(linea.get("ampliacion_nivel_id")),
                },
            )
        return solicitud_id

    async def nivel_existe(self, nivel_id: UUID) -> bool:
        """¿El nivel del catálogo existe y es de mi organización? (de él cuelga la etapa de una ampliación)"""
        return bool(
            (await self._sesion.execute(text("select 1 from nivel where id = :id"), {"id": str(nivel_id)})).scalar()
        )

    async def obtener(self, solicitud_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(f"select {_COLUMNAS} from solicitud_cambio s where s.id = :id"),
                {"id": str(solicitud_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def lineas_de(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Las líneas con la actividad afectada resuelta, para decidir sin abrir
        otra pantalla."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select l.id, l.tipo, l.actividad_id, l.concepto_id,
                           l.descripcion, l.cantidad, l.unidad_id,
                           l.precio_unitario, l.sustituye_a, l.justificacion,
                           l.adjunto_url, l.origen, l.cantidad_medida,
                           l.estatus, l.nota_resolucion, l.precio_autorizado,
                           l.ampliacion_tipo, l.ampliacion_nivel_id,
                           l.nivel_creado_id, l.etapa_creada_id,
                           l.precio_m2_referencia, l.cotizacion_referencia,
                           niv.descripcion as ampliacion_nivel_descripcion,
                           nc.clave as nivel_creado_clave,
                           nc.descripcion as nivel_creado_descripcion,
                           ec.clave as etapa_creada_clave,
                           ec.descripcion as etapa_creada_descripcion,
                           ndo.id as nivel_creado_de_obra_id,
                           act.cant_base, act.cant_programada, act.cant_ejecutada,
                           act.tolerancia_pct, act.cant_autorizada,
                           act.cant_programada_respetada,
                           coalesce(act.descripcion, con.descripcion)
                               as actividad_descripcion,
                           con.clave as concepto_clave,
                           coalesce(u.clave, uc.clave) as unidad_clave,
                           sus.descripcion as sustituye_descripcion
                      from solicitud_cambio_linea l
                      left join actividad act on act.id = l.actividad_id
                      left join concepto  con on con.id
                                = coalesce(l.concepto_id, act.concepto_id)
                      left join unidad u  on u.id = l.unidad_id
                      left join unidad uc on uc.id = con.unidad_id
                      left join actividad sus on sus.id = l.sustituye_a
                      left join nivel niv on niv.id = l.ampliacion_nivel_id
                      left join nivel nc on nc.id = l.nivel_creado_id
                      left join etapa_constructiva ec on ec.id = l.etapa_creada_id
                      left join nivel_de_obra ndo on ndo.nivel_id = l.nivel_creado_id
                     where l.solicitud_cambio_id = :id
                     order by l.orden, l.id
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def listar(
        self, *, obra_id: UUID | None = None, estatus: str | None = None
    ) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select {_COLUMNAS},
                           (select coalesce(sum(l.cantidad * l.precio_unitario), 0)
                              from solicitud_cambio_linea l
                             where l.solicitud_cambio_id = s.id) as importe,
                           (select count(*)
                              from solicitud_cambio_linea l
                             where l.solicitud_cambio_id = s.id) as renglones,
                           (select count(*)
                              from solicitud_cambio_linea l
                             where l.solicitud_cambio_id = s.id
                               and l.estatus = 'autorizada') as renglones_autorizados,
                           (select count(*)
                              from solicitud_cambio_linea l
                             where l.solicitud_cambio_id = s.id
                               and l.estatus = 'rechazada') as renglones_rechazados
                      from solicitud_cambio s
                     where s.estatus <> 'borrador'  -- el borrador del plano (0199) no es de Control ni aparece en la bandeja
                       and (cast(:obra_id as uuid) is null
                            or s.obra_id = cast(:obra_id as uuid))
                       and (cast(:estatus as estatus_solicitud_cambio) is null
                            or s.estatus = cast(:estatus as estatus_solicitud_cambio))
                     order by s.solicitado_en desc
                    """
                ),
                {
                    "obra_id": str(obra_id) if obra_id else None,
                    "estatus": estatus,
                },
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def resolver(
        self,
        solicitud_id: UUID,
        *,
        estatus: str,
        usuario_id: UUID,
        causa: str | None,
        impacto: str | None,
        orden_cambio: str | None,
        nota: str | None,
        descuenta_ejecutado: bool = False,
    ) -> bool:
        """Cierra la solicitud con el estatus que salió de sus líneas
        (`autorizada`, `rechazada` o `parcial`). `False` si ya estaba resuelta.

        El `where estatus = 'solicitada'` es la guarda contra la doble
        autorización: dos personas abriendo la misma solicitud a la vez abrirían
        dos juegos de controles y el costo de la obra subiría el doble.
        """
        return (
            await self._sesion.execute(
                text(
                    """
                    update solicitud_cambio
                       set estatus = cast(:estatus as estatus_solicitud_cambio),
                           causa = :causa,
                           impacto = :impacto,
                           orden_cambio = :orden_cambio,
                           autorizado_por = cast(:usuario_id as uuid),
                           nota_resolucion = :nota,
                           descuenta_ejecutado = :descuenta,
                           resuelto_en = now()
                     where id = :id and estatus = 'solicitada'
                    """
                ),
                {
                    "id": str(solicitud_id),
                    "estatus": estatus,
                    "causa": causa,
                    "impacto": impacto,
                    "orden_cambio": orden_cambio,
                    "usuario_id": str(usuario_id),
                    "nota": nota,
                    "descuenta": descuenta_ejecutado,
                },
            )
        ).rowcount > 0

    async def resolver_lineas(
        self, decisiones: list[dict[str, Any]], *, usuario_id: UUID
    ) -> None:
        """Guarda lo que Control decidió de cada línea: estatus, el motivo del
        rechazo y el precio que fijó. Solo toca líneas aún pendientes."""
        for d in decisiones:
            await self._sesion.execute(
                text(
                    """
                    update solicitud_cambio_linea
                       set estatus = :estatus,
                           nota_resolucion = :nota,
                           precio_autorizado = :precio,
                           autorizado_por = cast(:usuario_id as uuid),
                           resuelto_en = now()
                     where id = :id and estatus = 'pendiente'
                    """
                ),
                {
                    "id": str(d["linea_id"]),
                    "estatus": "autorizada" if d["autorizada"] else "rechazada",
                    "nota": d.get("nota"),
                    "precio": d.get("precio_unitario"),
                    "usuario_id": str(usuario_id),
                },
            )

    async def fijar_cantidad(self, linea_id: UUID, cantidad: Decimal) -> None:
        """La cantidad que se autorizó de una línea del plano: su total se recalcula sobre el techo del momento de autorizar (0200)."""
        await self._sesion.execute(
            text("update solicitud_cambio_linea set cantidad = :cantidad where id = :id"),
            {"id": str(linea_id), "cantidad": cantidad},
        )

    async def catalogo_para_solicitar(self) -> dict[str, list[dict[str, Any]]]:
        """Lo que el residente elige al armar una solicitud: conceptos del
        catálogo, unidades, niveles y etapas.

        Los endpoints de catálogo son de Control de obra y Costos; el residente
        solo **elige** de aquí, no los edita ni inventa claves. Solo activos.
        """

        async def filas(consulta: str) -> list[dict[str, Any]]:
            resultado = await self._sesion.execute(text(consulta))
            return [dict(f) for f in resultado.mappings().all()]

        return {
            "conceptos": await filas(
                """
                select c.id, c.clave, c.descripcion, u.clave as unidad_clave
                  from concepto c
                  left join unidad u on u.id = c.unidad_id
                 where c.estatus = 'activo' and c.tipo = 'concepto'
                 order by c.clave
                """
            ),
            "unidades": await filas(
                "select id, clave, nombre from unidad where estatus = 'activo' order by clave"
            ),
            "niveles": await filas(
                "select id, clave, descripcion from nivel order by orden, clave"
            ),
            "etapas": await filas(
                "select id, clave, descripcion from etapa_constructiva order by orden, clave"
            ),
        }

    async def controles_de(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Los controles de cambio que nacieron de la solicitud al autorizarse."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select id, tipo, estatus, orden_cambio
                      from control_cambio
                     where solicitud_cambio_id = :id
                     order by created_at, id
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]


_COLUMNAS = """
    s.id, s.obra_id, s.estatus, s.nivel_id, s.etapa_id, s.motivo,
    s.causa_propuesta, s.solicitado_por, s.solicitado_en, s.causa, s.impacto,
    s.orden_cambio, s.autorizado_por, s.resuelto_en, s.nota_resolucion,
    s.descuenta_ejecutado
"""


def _o_nulo(valor: object) -> str | None:
    return str(valor) if valor else None
