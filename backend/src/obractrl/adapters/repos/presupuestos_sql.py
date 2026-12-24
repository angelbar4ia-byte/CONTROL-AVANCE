"""Presupuesto y rendimientos (§5.1, §11.2, §7.3).

Spec §12.11 (adaptador de persistencia) · §12.4 (RLS) · §11.1.

## El presupuesto es del prototipo, no de la obra

`presupuesto` cuelga de `prototipo` (migración 0006), y tiene sentido: el
presupuesto describe **el modelo de vivienda**. La obra guarda con cuál versión
arrancó (`obra.presupuesto_id`, 0221), y `app.presupuesto_de_obra` decide: esa
versión, o el vigente si no hay una fijada o la obra tiene su árbol propio.

Consecuencia práctica: una obra URBA —sin prototipo (§7.2)— **no tiene
presupuesto**, y eso no es un error sino su naturaleza. Los métodos devuelven
vacío y quien llama lo dice con esas palabras.

## Dos alcances distintos en el mismo archivo, a propósito

· `presupuesto` y `partida_presupuesto` son **catálogo**: alcance de
  organización (migración 0012, array de catálogos). Cualquier usuario de la org
  los lee; quién los ve en su pantalla lo decide el RBAC del borde, no RLS.
· Los rendimientos parten de **`obra`**, que sí trae alcance por rol. Un
  supervisor compara solo las obras de sus clusters porque la consulta arranca
  en una tabla que ya lo sabe.

Que sean distintos es correcto y conviene tenerlo escrito: si algún día alguien
se extraña de que un residente pueda leer el presupuesto de un prototipo, la
respuesta está aquí y no en una política olvidada.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioPresupuestosSQL"]

_COMPARADO = """
    alcance as (
        select o.id as obra_id, app.presupuesto_de_obra(o.id) as presupuesto_id
          from obra o
         where (cast(:obra_id as uuid) is null or o.id = cast(:obra_id as uuid))
    ),
    -- Las actividades extra no tienen concepto: la llave usa un uuid en ceros en lugar de `null`
    -- porque Postgres no admite `full join` con `is not distinct from`.
    presupuestado as (
        select a.obra_id, pp.concepto_id,
               coalesce(pp.concepto_id, cast('00000000-0000-0000-0000-000000000000' as uuid)) as llave,
               sum(pp.cantidad) as cantidad,
               sum(pp.importe)  as importe
          from alcance a
          join partida_presupuesto pp on pp.presupuesto_id = a.presupuesto_id
         group by a.obra_id, pp.concepto_id
    ),
    ejecutado as (
        select act.obra_id, act.concepto_id,
               coalesce(act.concepto_id, cast('00000000-0000-0000-0000-000000000000' as uuid)) as llave,
               count(*) as actividades,
               sum(act.cant_ejecutada) as cantidad,
               -- Al precio total, el mismo del presupuesto: el destajo es una porción (§7.3).
               sum(act.cant_ejecutada * act.precio_unitario) as importe,
               count(*) filter (where act.cant_ejecutada > 0 and act.precio_unitario = 0) as sin_precio,
               -- El avance sale de lo presupuestable: un extra es gasto, no avance.
               sum(act.cant_base) filter (where not act.extra) as base,
               sum(least(act.cant_ejecutada, act.cant_base)) filter (where not act.extra) as hecha,
               sum(act.cant_base * act.precio_destajo)
                   filter (where not act.extra and act.modo_pago = 'destajo') as destajo_de_la_base,
               bool_or(act.extra) as hay_extra
          from actividad act
          join alcance a on a.obra_id = act.obra_id
         group by act.obra_id, act.concepto_id
    ),
    comparado as (
        select coalesce(pre.obra_id, eje.obra_id) as obra_id,
               coalesce(pre.concepto_id, eje.concepto_id) as concepto_id,
               coalesce(pre.cantidad, 0) as cantidad_presupuestada,
               coalesce(pre.importe, 0)  as importe_presupuestado,
               coalesce(pre.importe * eje.hecha / nullif(eje.base, 0), 0) as importe_al_avance,
               coalesce(eje.cantidad, 0) as cantidad_ejecutada,
               coalesce(eje.importe, 0)  as importe_ejecutado,
               coalesce(eje.actividades, 0) as actividades,
               coalesce(eje.sin_precio, 0) as sin_precio,
               coalesce(eje.hay_extra, false) as extra,
               pre.cantidad * nullif(eje.destajo_de_la_base, 0) / nullif(eje.base, 0) as destajo_presupuestado,
               pre.cantidad * nullif(eje.destajo_de_la_base, 0) / nullif(eje.base, 0)
                   * eje.hecha / nullif(eje.base, 0) as destajo_al_avance
          from presupuestado pre
          full join ejecutado eje on eje.obra_id = pre.obra_id and eje.llave = pre.llave
    )
"""
"""Presupuestado contra ejecutado, por obra y concepto. Es la base del resumen y del detalle.

`importe_al_avance` es lo que el presupuesto preveía para el avance del concepto: la regla está en
`domain.presupuesto.rendimiento.desviacion_al_avance`."""

_COLUMNAS_VERSION = "id, prototipo_id, version, vigente, origen, carga_id, monto_total, created_at"


class RepositorioPresupuestosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    # --- Escritura (cargador de presupuesto jerárquico, §10.8) ----------

    async def crear_version(
        self, prototipo_id: UUID, *, origen: str, carga_id: UUID | None
    ) -> dict[str, Any]:
        """Retira el vigente anterior e inserta la versión siguiente como
        vigente, en **dos sentencias separadas y secuenciales** — mismo
        patrón que `RepositorioConceptos.publicar_version_cpu`.

        No es una sola sentencia con CTEs: `uq_presupuesto_vigente` es un
        índice único parcial y no diferible, y dos CTEs independientes
        (`update ... returning` e `insert ... returning`) que no se
        referencian entre sí **no tienen orden de ejecución garantizado**
        entre ellas en Postgres — solo lo tienen frente a lo que sí las
        referencia. Un intento con una sola sentencia violó la restricción
        en CI: el `insert` alcanzó a correr antes de que el `update`
        aterrizara. Dos `execute()` awaited, uno tras otro, sí garantizan el
        orden porque son dos sentencias distintas en la misma transacción.
        """
        anterior = (
            await self._sesion.execute(
                text(
                    """
                    update presupuesto
                       set vigente = false
                     where org_id = cast(current_setting('app.org_id') as uuid)
                       and prototipo_id = :prototipo_id
                       and vigente
                    returning id
                    """
                ),
                {"prototipo_id": str(prototipo_id)},
            )
        ).first()

        fila = (
            await self._sesion.execute(
                text(
                    f"""
                    insert into presupuesto (org_id, prototipo_id, version, vigente, origen, carga_id)
                    select cast(current_setting('app.org_id') as uuid), :prototipo_id,
                           coalesce(max(version), 0) + 1, true, :origen, cast(:carga_id as uuid)
                      from presupuesto
                     where org_id = cast(current_setting('app.org_id') as uuid)
                       and prototipo_id = :prototipo_id
                    returning {_COLUMNAS_VERSION}
                    """
                ),
                {
                    "prototipo_id": str(prototipo_id),
                    "origen": origen,
                    "carga_id": str(carga_id) if carga_id else None,
                },
            )
        ).mappings().one()
        return {**fila, "anterior_id": anterior.id if anterior else None}

    async def agregar_partidas(
        self, presupuesto_id: UUID, partidas: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Inserta las partidas y devuelve las filas persistidas, completas,
        para el snapshot del lote (§10.8). Claves esperadas por partida:
        ``concepto_id``, ``prototipo_nodo_id``, ``cantidad``,
        ``precio_unitario``, ``importe``, ``orden``.
        """
        insertadas: list[dict[str, Any]] = []
        for partida in partidas:
            fila = (
                await self._sesion.execute(
                    text(
                        """
                        insert into partida_presupuesto
                            (org_id, presupuesto_id, concepto_id, prototipo_nodo_id,
                             cantidad, precio_unitario, importe, orden)
                        values
                            (cast(current_setting('app.org_id') as uuid), :presupuesto_id,
                             cast(:concepto_id as uuid), cast(:prototipo_nodo_id as uuid),
                             cast(:cantidad as numeric), cast(:precio_unitario as numeric),
                             cast(:importe as numeric), :orden)
                        returning id, concepto_id, prototipo_nodo_id, cantidad,
                                  precio_unitario, importe, orden
                        """
                    ),
                    {
                        "presupuesto_id": str(presupuesto_id),
                        "concepto_id": str(partida["concepto_id"]),
                        "prototipo_nodo_id": str(partida["prototipo_nodo_id"]),
                        "cantidad": partida["cantidad"],
                        "precio_unitario": partida["precio_unitario"],
                        "importe": partida["importe"],
                        "orden": partida.get("orden", 0),
                    },
                )
            ).mappings().one()
            insertadas.append(dict(fila))
        return insertadas

    async def actualizar_monto_total(self, presupuesto_id: UUID, monto_total: Decimal) -> None:
        await self._sesion.execute(
            text("update presupuesto set monto_total = :monto where id = :id"),
            {"id": str(presupuesto_id), "monto": monto_total},
        )

    async def otros_prototipos_con_partida_vigente(
        self, concepto_id: UUID, *, excluir_prototipo_id: UUID
    ) -> list[UUID]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select distinct p.prototipo_id
                      from partida_presupuesto pp
                      join presupuesto p on p.id = pp.presupuesto_id and p.vigente
                     where p.org_id = cast(current_setting('app.org_id') as uuid)
                       and pp.concepto_id = :concepto_id
                       and p.prototipo_id != :excluir_prototipo_id
                    """
                ),
                {
                    "concepto_id": str(concepto_id),
                    "excluir_prototipo_id": str(excluir_prototipo_id),
                },
            )
        ).all()
        return [fila.prototipo_id for fila in filas]

    async def tiene_partida_vigente(
        self, concepto_id: UUID, prototipo_id: UUID
    ) -> bool:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select 1
                      from partida_presupuesto pp
                      join presupuesto p on p.id = pp.presupuesto_id and p.vigente
                     where p.org_id = cast(current_setting('app.org_id') as uuid)
                       and pp.concepto_id = :concepto_id
                       and p.prototipo_id = :prototipo_id
                    """
                ),
                {"concepto_id": str(concepto_id), "prototipo_id": str(prototipo_id)},
            )
        ).first()
        return fila is not None

    # --- Presupuesto ----------------------------------------------------

    async def vigente_de_prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        """El presupuesto vigente de un prototipo (§7.3).

        `uq_presupuesto_vigente` garantiza que haya **uno**: el índice único
        parcial `where vigente` es lo que impide que dos versiones se declaren
        vigentes a la vez. Por eso aquí no hay `order by version desc limit 1`,
        que sería tratar como ambiguo algo que la base ya resolvió.
        """
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select p.id, p.prototipo_id, p.version, p.origen,
                           p.monto_total, p.created_at,
                           pr.clave as prototipo_clave, pr.nombre as prototipo_nombre
                      from presupuesto p
                      join prototipo pr on pr.id = p.prototipo_id
                     where p.prototipo_id = :prototipo_id and p.vigente
                    """
                ),
                {"prototipo_id": str(prototipo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def presupuesto_de_obra(self, obra_id: UUID) -> dict[str, Any] | None:
        """La versión contra la que se compara la obra (`app.presupuesto_de_obra`, 0221).

        Devuelve `None` si la obra no es visible, si es URBA —sin prototipo, y
        por lo tanto sin presupuesto— o si su prototipo todavía no tiene uno
        cargado. Las tres son "no hay presupuesto que mostrar"; quien llama
        distingue el motivo consultando la obra, que ya tiene.
        """
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select p.id, p.prototipo_id, p.version, p.origen, p.vigente,
                           p.monto_total, p.created_at,
                           pr.clave as prototipo_clave, pr.nombre as prototipo_nombre,
                           pr.de_una_obra as arbol_propio,
                           o.clave as obra_clave, o.es_urba
                      from obra o
                      join prototipo pr on pr.id = o.prototipo_id
                      join presupuesto p on p.id = app.presupuesto_de_obra(o.id)
                     where o.id = :obra_id
                    """
                ),
                {"obra_id": str(obra_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def fijar_presupuesto_de_obra(self, obra_id: UUID, presupuesto_id: UUID) -> bool:
        """La obra pasa a compararse contra esa versión. `False` si no es una versión confirmada de
        su prototipo, si la obra tiene árbol propio (ahí se activa la versión) o si no es visible."""
        r = await self._sesion.execute(
            text(
                """
                update obra o set presupuesto_id = p.id
                  from presupuesto p join prototipo pr on pr.id = p.prototipo_id
                 where o.id = :obra_id and p.id = :presupuesto_id
                   and p.prototipo_id = o.prototipo_id
                   and p.estado = 'confirmada' and not pr.de_una_obra
                returning o.id
                """
            ),
            {"obra_id": str(obra_id), "presupuesto_id": str(presupuesto_id)},
        )
        return r.first() is not None

    async def version(self, presupuesto_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, prototipo_id, version, estado, monto_total from presupuesto where id = :id"),
                {"id": str(presupuesto_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def version_anterior(self, prototipo_id: UUID, version: int) -> dict[str, Any] | None:
        """La versión confirmada inmediatamente anterior; `None` si es la primera."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, prototipo_id, version, estado, monto_total from presupuesto
                     where prototipo_id = :p and version < :v and estado = 'confirmada'
                     order by version desc limit 1
                    """
                ),
                {"p": str(prototipo_id), "v": version},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def partidas(self, presupuesto_id: UUID) -> list[dict[str, Any]]:
        """Las partidas con la descripción de su concepto.

        `left join` sobre `concepto`: una partida puede apuntar a un concepto
        que ya no está —el catálogo se versiona (§10.8)— y perderla del listado
        haría que las partidas no sumaran el `monto_total` del presupuesto.
        """
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive subida as (
                        -- El concepto rara vez trae su nivel y su etapa: los hereda del padre
                        -- más cercano que los tenga, igual que al generar la obra.
                        select pp.id as partida_id, n.parent_id, n.nivel_id, n.etapa_id
                          from partida_presupuesto pp
                          join prototipo_nodo n on n.id = pp.prototipo_nodo_id
                         where pp.presupuesto_id = :presupuesto_id
                        union all
                        select s.partida_id, n.parent_id,
                               coalesce(s.nivel_id, n.nivel_id), coalesce(s.etapa_id, n.etapa_id)
                          from subida s join prototipo_nodo n on n.id = s.parent_id
                    ),
                    lugar as (
                        select partida_id, nivel_id, etapa_id from subida where parent_id is null
                    )
                    select pp.id, pp.concepto_id, pp.prototipo_nodo_id,
                           pp.cantidad, pp.precio_unitario, pp.importe, pp.orden,
                           c.clave as concepto_clave,
                           c.descripcion as concepto_descripcion,
                           u.clave as unidad_clave,
                           ni.descripcion as nivel, ni.orden as nivel_orden,
                           et.descripcion as etapa, et.orden as etapa_orden
                      from partida_presupuesto pp
                      left join concepto c on c.id = pp.concepto_id
                      left join unidad u   on u.id = c.unidad_id
                      left join lugar l on l.partida_id = pp.id
                      left join etapa_constructiva et on et.id = l.etapa_id
                      left join nivel ni on ni.id = coalesce(l.nivel_id, et.nivel_id)
                     where pp.presupuesto_id = :presupuesto_id
                     order by pp.orden, c.clave
                    """
                ),
                {"presupuesto_id": str(presupuesto_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def versiones_de_prototipo(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        """El historial (§10.8): qué versión estuvo vigente y de qué carga vino."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select p.id, p.version, p.vigente, p.origen, p.carga_id,
                           p.monto_total, p.created_at, p.estado, p.nota
                      from presupuesto p
                     where p.prototipo_id = :prototipo_id
                     order by p.version desc
                    """
                ),
                {"prototipo_id": str(prototipo_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    # --- Rendimientos ---------------------------------------------------

    async def rendimiento_por_concepto(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Presupuestado contra ejecutado, concepto por concepto (§5.1).

        Las dos caras tienen filas que la otra no: un concepto presupuestado que nunca se ejecutó y
        una actividad ejecutada que no estaba presupuestada (§11.2). Los extras son justamente los
        que explican por qué la obra costó más.

        El ejecutado se valúa con el precio de la **actividad**: usar el presupuestado daría una
        comparación de cantidades disfrazada de comparación de dinero.
        """
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    with {_COMPARADO}
                    select k.concepto_id, c.clave as concepto_clave,
                           c.descripcion as concepto_descripcion, u.clave as unidad_clave,
                           k.cantidad_presupuestada, k.importe_presupuestado, k.importe_al_avance,
                           k.cantidad_ejecutada, k.importe_ejecutado, k.sin_precio, k.extra,
                           k.destajo_presupuestado, k.destajo_al_avance
                      from comparado k
                      left join concepto c on c.id = k.concepto_id
                      left join unidad u on u.id = c.unidad_id
                     -- Lo que más se desvía en dinero, primero: es lo que hay que explicar.
                     order by abs(k.importe_ejecutado - k.importe_al_avance) desc, c.clave
                    """
                ),
                {"obra_id": str(obra_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def rendimiento_por_cuadrilla(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Lo ejecutado por cada cuadrilla (§5.1).

        No hay contraparte presupuestada: el presupuesto es por concepto y no
        reparte el trabajo entre cuadrillas. Lo comparable es su `rendimiento` de
        catálogo, que es **por jornada y en su unidad**: por eso solo cuentan los
        avances de conceptos en esa unidad, repartidos entre los días en que se
        capturaron y entre las cuadrillas que trabajaron la actividad (0218).
        """
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with por_dia as (
                        select act.cuadrilla_id, ra.fecha,
                               sum(ra.delta_ejecutado / act.cuadrillas) as cantidad
                          from actividad act
                          join cuadrilla cu on cu.id = act.cuadrilla_id
                          join concepto c on c.id = act.concepto_id and c.unidad_id = cu.unidad_id
                          join registro_avance ra on ra.actividad_id = act.id
                         where act.obra_id = :obra_id
                         group by act.cuadrilla_id, ra.fecha
                    ),
                    jornadas as (
                        -- Un día que solo trae correcciones a la baja no es una jornada.
                        select cuadrilla_id, sum(cantidad) as cantidad,
                               count(*) filter (where cantidad > 0) as dias
                          from por_dia group by cuadrilla_id
                    )
                    select cu.id as cuadrilla_id,
                           cu.clave as cuadrilla_clave,
                           cu.nombre as cuadrilla_nombre,
                           cu.rendimiento as rendimiento_esperado,
                           u.clave as unidad_clave,
                           coalesce(j.cantidad, 0) as cantidad_en_su_unidad,
                           coalesce(j.dias, 0) as dias_con_avance,
                           ct.razon_social as contratista_nombre,
                           count(act.id) as actividades,
                           sum(act.cant_ejecutada) as cantidad_ejecutada,
                           -- Aquí sí el precio al que se le paga (§7.3): es su trabajo, no el costo.
                           sum(act.cant_ejecutada * case
                                 when act.modo_pago = 'destajo'
                                   then act.precio_destajo
                                 else act.precio_unitario
                               end) as importe_ejecutado,
                           count(*) filter (where act.estatus = 'concluida')
                               as concluidas
                      from actividad act
                      join cuadrilla cu on cu.id = act.cuadrilla_id
                      left join unidad u on u.id = cu.unidad_id
                      left join jornadas j on j.cuadrilla_id = cu.id
                      left join contratista ct on ct.id = cu.contratista_id
                     where act.obra_id = :obra_id
                     group by cu.id, cu.clave, cu.nombre, cu.rendimiento, u.clave,
                              j.cantidad, j.dias, ct.razon_social
                     order by importe_ejecutado desc nulls last
                    """
                ),
                {"obra_id": str(obra_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def resumen_por_obra(
        self, *, proyecto_id: UUID | None = None
    ) -> list[dict[str, Any]]:
        """Una fila por obra visible: presupuestado contra ejecutado (§5.1).

        Arranca en `obra`, así que el alcance por rol lo impone RLS y no se
        filtra a mano. Las obras sin presupuesto aparecen y lo dicen
        (`tiene_presupuesto`): una obra que se está ejecutando tiene que verse
        aunque no tenga con qué compararse.
        """
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    with {_COMPARADO},
                    totales as (
                        select obra_id,
                               sum(importe_al_avance) as al_avance,
                               sum(importe_ejecutado) as ejecutado,
                               sum(actividades) as actividades,
                               sum(sin_precio) as sin_precio,
                               sum(destajo_presupuestado) as destajo_presupuestado,
                               sum(destajo_al_avance) as destajo_al_avance
                          from comparado group by obra_id
                    ),
                    pagado as (
                        select e.obra_id, sum(ec.importe) as importe
                          from estimacion e
                          join estimacion_concepto ec on ec.estimacion_id = e.id
                         where e.estatus = 'validada' and e.modo = 'destajo'
                         group by e.obra_id
                    )
                    select
                        o.id as obra_id,
                        o.clave as obra_clave,
                        o.estatus as obra_estatus,
                        o.avance_pct,
                        o.es_urba,
                        case when pr.de_una_obra then po.clave else pr.clave end as prototipo_clave,
                        coalesce(pr.de_una_obra, false) as arbol_propio,
                        c.clave  as cluster_clave,
                        pj.clave as proyecto_clave,
                        pj.id    as proyecto_id,
                        p.id is not null as tiene_presupuesto,
                        p.version as presupuesto_version,
                        coalesce(p.vigente, true) as presupuesto_vigente,
                        coalesce(p.monto_total, 0) as monto_presupuestado,
                        coalesce(t.al_avance, 0)   as monto_al_avance,
                        coalesce(t.ejecutado, 0)   as monto_ejecutado,
                        coalesce(t.actividades, 0) as actividades,
                        coalesce(t.sin_precio, 0)  as actividades_sin_precio,
                        t.destajo_presupuestado,
                        t.destajo_al_avance,
                        coalesce(pg.importe, 0) as destajo_validado
                      from obra o
                      join cluster c   on c.id = o.cluster_id
                      join proyecto pj on pj.id = c.proyecto_id
                      left join prototipo pr on pr.id = o.prototipo_id
                      left join prototipo po on po.id = o.prototipo_origen_id
                      left join alcance a on a.obra_id = o.id
                      left join presupuesto p on p.id = a.presupuesto_id
                      left join totales t on t.obra_id = o.id
                      left join pagado pg on pg.obra_id = o.id
                     where (cast(:proyecto_id as uuid) is null
                            or pj.id = cast(:proyecto_id as uuid))
                     -- La desviación más grande primero, igual que la Torre
                     -- pone delante lo que estorba.
                     order by abs(coalesce(t.ejecutado, 0) - coalesce(t.al_avance, 0)) desc, o.clave
                    """
                ),
                {"obra_id": None, "proyecto_id": str(proyecto_id) if proyecto_id else None},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]
