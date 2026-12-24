"""Repositorio de conceptos, su explosión y sus versiones de CPU.

Spec §12.11 (adaptador de persistencia) · §7.3 (APU) · §10.1 (catálogo de
conceptos con composición y versión) · §10.8 (versionado) · §3.3 (la CLAVE
manda) · §12.4 (RLS).

`concepto`, `explosion` y `cpu` están en el bloque A de `rls_policies`
(`database/migrations/20260814000012`): lectura para toda la organización,
escritura solo para `app.es_config()`. `org_id` en los INSERT sale de
`current_setting('app.org_id')`.

**El repositorio no calcula el CPU.** Solo trae la materia prima —las filas
de `Explosion` de todo concepto alcanzable, con sus claves ya resueltas— y el
dominio (`domain.catalogos.apu`) hace la recursión, la detección de ciclos y
la aritmética. Es la misma división que con el CPM: SQL trae el grafo, el
dominio lo recorre.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.application.puertos.repositorios import (
    RegistroNoEncontrado,
    VersionVigenteNoEliminable,
)

__all__ = ["RepositorioConceptosSQL"]

_COLUMNAS = """
    id, tipo, clave, descripcion, unidad_id, familia_id, estatus, especialidad_id
"""

_CORTA_DISPONIBLE = False
"""Se vuelve `True` cuando la columna `concepto.descripcion_corta` (0121) ya existe y no se vuelve a preguntar."""
_DATOS_DISPONIBLES = False
"""Ídem para `concepto.datos_catalogo` (0122)."""


async def _hay_datos(sesion: AsyncSession) -> bool:
    global _DATOS_DISPONIBLES
    if not _DATOS_DISPONIBLES:
        _DATOS_DISPONIBLES = bool(
            (
                await sesion.execute(
                    text(
                        "select exists (select 1 from information_schema.columns where table_schema = 'public' "
                        "and table_name = 'concepto' and column_name = 'datos_catalogo')"
                    )
                )
            ).scalar_one()
        )
    return _DATOS_DISPONIBLES


async def _hay_corta(sesion: AsyncSession) -> bool:
    """Expand → contract: el código puede llegar antes que la migración 0121 y no debe tumbar las lecturas."""
    global _CORTA_DISPONIBLE
    if not _CORTA_DISPONIBLE:
        _CORTA_DISPONIBLE = bool(
            (
                await sesion.execute(
                    text(
                        "select exists (select 1 from information_schema.columns where table_schema = 'public' "
                        "and table_name = 'concepto' and column_name = 'descripcion_corta')"
                    )
                )
            ).scalar_one()
        )
    return _CORTA_DISPONIBLE


_CAMPOS_EDITABLES: dict[str, str] = {
    "descripcion_corta": "descripcion_corta = :descripcion_corta",
    "datos_catalogo": "datos_catalogo = cast(:datos_catalogo as jsonb)",
    "tipo": "tipo = cast(:tipo as tipo_concepto)",
    "descripcion": "descripcion = :descripcion",
    "unidad_id": "unidad_id = cast(:unidad_id as uuid)",
    "familia_id": "familia_id = cast(:familia_id as uuid)",
    "estatus": "estatus = cast(:estatus as estatus_registro)",
    "especialidad_id": "especialidad_id = cast(:especialidad_id as uuid)",
}
"""Lista blanca de campos editables; también evita armar SQL con nombres que
vengan de un archivo externo. La `clave` no está: es la identidad (§3.3)."""

_COLUMNAS_EXPLOSION = """
    id, concepto_id, cpu_id, tipo_hijo, insumo_id, concepto_hijo_id,
    categoria, cantidad, rendimiento, costo_unitario, importe, orden
"""

MATRIZ_EN_JSON = """
    (select jsonb_agg(jsonb_build_object(
                'viva', e.cpu_id is null, 'tipo_hijo', e.tipo_hijo, 'insumo_id', e.insumo_id, 'concepto_hijo_id', e.concepto_hijo_id,
                'categoria', e.categoria, 'cantidad', e.cantidad, 'rendimiento', e.rendimiento, 'costo_unitario', e.costo_unitario,
                'importe', e.importe, 'orden', e.orden, 'formula', e.formula,
                'costo', coalesce(nullif(e.costo_unitario, 0), nullif(i.costo_base_actualizado, 0), nullif(i.costo_base, 0),
                                  (select h.precio_unitario from cpu h
                                    where h.concepto_id = e.concepto_hijo_id and h.vigente and h.variante is null))
             ) order by e.orden, e.id)
       from explosion e left join insumo i on i.id = e.insumo_id
      where e.concepto_id = v.concepto_id and (e.cpu_id is null or e.cpu_id = v.cpu_id))
"""
"""La matriz de la versión `v` con todo lo necesario para volver a ponerla en vigor. `costo` es el que se usó, para mostrarla."""

_PROFUNDIDAD_MAXIMA = 32
"""Espeja `domain.catalogos.apu._PROFUNDIDAD_MAXIMA`.

El corte de aquí es solo para que un catálogo mal cargado no haga trabajar de
más al motor recursivo; quien reporta el problema —ciclo o anidamiento
absurdo— es el dominio, con un error legible.
"""

_ALCANCE = f"""
    with recursive alcance as (
        -- Se siembra desde un ARREGLO y no desde un id suelto: explotar los
        -- ~150 conceptos de una obra uno por uno serían 150 recorridos
        -- recursivos, y los auxiliares compartidos se recorrerían una vez por
        -- padre. Con varias raíces el motor los visita una sola vez, y el
        -- resultado ya viene agrupado por `concepto_clave`, que es como el
        -- dominio lo indexa.
        select raiz as concepto_id, array[raiz] as camino
        from unnest(cast(:ids as uuid[])) as raiz
        union all
        select e.concepto_hijo_id, a.camino || e.concepto_hijo_id
        from explosion e
        join alcance a on e.concepto_id = a.concepto_id
        where e.tipo_hijo = 'concepto'
          and e.concepto_hijo_id is not null
          -- Corta el ciclo para que el CTE termine; la arista que lo cierra
          -- SÍ sale en el resultado (el padre ya está en `alcance`), y es el
          -- dominio quien la reporta como `CicloEnExplosion` (§7.3).
          and not (e.concepto_hijo_id = any(a.camino))
          and cardinality(a.camino) <= {_PROFUNDIDAD_MAXIMA}
    )
"""


class RepositorioConceptosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _columnas(self) -> str:
        extra = (", descripcion_corta" if await _hay_corta(self._sesion) else "") + (
            ", datos_catalogo" if await _hay_datos(self._sesion) else ""
        )
        return _COLUMNAS.rstrip() + extra + "\n"

    async def crear(self, datos: dict[str, Any]) -> UUID:
        """Alta de concepto (§11.2 `POST /conceptos`, rol C).

        Claves esperadas: ``tipo``, ``clave`` y ``descripcion``, ya
        normalizados por `domain.catalogos.reglas.Concepto`. Opcionales:
        ``unidad_id``, ``familia_id``.
        """
        con_corta = await _hay_corta(self._sesion)
        con_datos = await _hay_datos(self._sesion)
        return (
            await self._sesion.execute(
                text(
                    f"""
                    insert into concepto
                        (org_id, tipo, clave, descripcion, unidad_id, familia_id{", descripcion_corta" if con_corta else ""}{", datos_catalogo" if con_datos else ""})
                    values (cast(current_setting('app.org_id') as uuid),
                            cast(:tipo as tipo_concepto), :clave, :descripcion,
                            cast(:unidad_id as uuid), cast(:familia_id as uuid){", :descripcion_corta" if con_corta else ""}{", cast(:datos_catalogo as jsonb)" if con_datos else ""})
                    returning id
                    """
                ),
                {
                    **({"descripcion_corta": datos.get("descripcion_corta")} if con_corta else {}),
                    **({"datos_catalogo": json.dumps(datos.get("datos_catalogo") or {}, ensure_ascii=False)} if con_datos else {}),
                    "tipo": datos["tipo"],
                    "clave": datos["clave"],
                    "descripcion": datos["descripcion"],
                    "unidad_id": (
                        str(datos["unidad_id"]) if datos.get("unidad_id") else None
                    ),
                    "familia_id": (
                        str(datos["familia_id"]) if datos.get("familia_id") else None
                    ),
                },
            )
        ).scalar_one()

    async def actualizar(self, concepto_id: UUID, cambios: dict[str, Any]) -> None:
        """Edición parcial; solo las claves presentes en ``cambios`` se escriben.

        La usa el cargador de CPU (§10.6) cuando el archivo trae un concepto
        que ya existe: en modo Actualizar se refresca descripción, unidad y
        familia (§10.2). La `clave` no es editable — es la identidad (§3.3).
        """
        if not await _hay_corta(self._sesion):
            cambios = {c: v for c, v in cambios.items() if c != "descripcion_corta"}
        if not await _hay_datos(self._sesion):
            cambios = {c: v for c, v in cambios.items() if c != "datos_catalogo"}
        elif "datos_catalogo" in cambios:
            cambios = {**cambios, "datos_catalogo": json.dumps(cambios["datos_catalogo"] or {}, ensure_ascii=False)}
        asignaciones = [
            _CAMPOS_EDITABLES[campo] for campo in cambios if campo in _CAMPOS_EDITABLES
        ]
        if not asignaciones:
            return

        parametros: dict[str, Any] = {"id": str(concepto_id)}
        for campo in cambios:
            if campo not in _CAMPOS_EDITABLES:
                continue
            valor = cambios[campo]
            parametros[campo] = (
                str(valor) if campo.endswith("_id") and valor is not None else valor
            )

        await self._sesion.execute(
            text(f"update concepto set {', '.join(asignaciones)} where id = :id"),
            parametros,
        )

    async def obtener(self, concepto_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(f"select {await self._columnas()} from concepto where id = :id"),
                {"id": str(concepto_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def obtener_por_clave(self, clave: str) -> dict[str, Any] | None:
        """Para `ResolverPendiente` (§10.3): un `CPU_NUEVO` rechazado se
        identifica por `valor_origen` (la clave), no por id."""
        fila = (
            await self._sesion.execute(
                text(f"select {await self._columnas()} from concepto where clave = :clave"),
                {"clave": clave},
            )
        ).mappings().first()
        if fila is None:
            # Una clave provisional (EJ-…) ya autorizada resuelve al concepto dado de alta con su clave definitiva (fase 1.4).
            fila = (
                await self._sesion.execute(
                    text(
                        f"select {await self._columnas()} from concepto where clave = ("
                        "select p.clave_definitiva from propuesta_de_estructura p where upper(p.concepto_clave) = upper(:clave) "
                        "and p.clase = 'concepto_nuevo' and p.estado = 'autorizada' limit 1)"
                    ),
                    {"clave": clave},
                )
            ).mappings().first()
        return dict(fila) if fila is not None else None

    async def listar(
        self,
        *,
        tipo: str | None = None,
        familia_id: UUID | None = None,
        solo_activos: bool = True,
    ) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select {await self._columnas()}
                    from concepto
                    -- El cast del lado `is null` fija el tipo del parámetro;
                    -- sin él asyncpg levanta AmbiguousParameterError.
                    where (cast(:tipo as tipo_concepto) is null
                           or tipo = cast(:tipo as tipo_concepto))
                      and (cast(:familia_id as uuid) is null
                           or familia_id = cast(:familia_id as uuid))
                      and (not cast(:solo_activos as boolean) or estatus = 'activo')
                    order by clave
                    """
                ),
                {
                    "tipo": tipo,
                    "familia_id": str(familia_id) if familia_id else None,
                    "solo_activos": solo_activos,
                },
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def composicion_recursiva(self, concepto_id: UUID) -> list[dict[str, Any]]:
        """La composición de UN concepto. Ver `composicion_recursiva_de`."""
        return await self.composicion_recursiva_de([concepto_id])

    async def composicion_recursiva_de(
        self, ids: Sequence[UUID]
    ) -> list[dict[str, Any]]:
        """Filas de `Explosion` de todo concepto alcanzable desde las raíces (§7.3).

        Recibe **varias** raíces de una vez porque quien las necesita en lote
        —los insumos programados de una obra— tendría que hacer una consulta
        por concepto, cada una con su propio recorrido recursivo, y los
        auxiliares que comparten se recorrerían una vez por padre. El
        resultado ya viene agrupado por `concepto_clave`, así que el dominio
        explota N conceptos sobre un solo mapa de composiciones.

        Las claves vienen resueltas porque el dominio explota por CLAVE
        (§3.3). ``costo_insumo_vigente`` es el costo del catálogo
        (`costo_base_actualizado` = costo vigente, y `costo_base` como
        respaldo, §10.1); lo usa el dominio cuando la fila del APU no trae PU
        propio (columna F del archivo, §10.6).

        **Qué filas cuentan (§10.8):** una fila sin `cpu_id` es la composición
        viva del concepto; una con `cpu_id` pertenece a la versión que la
        coteó. Se leen ambas mientras esa versión sea la **vigente**; las
        filas de versiones retiradas quedan en el histórico y no entran al
        cálculo.
        """
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    {_ALCANCE}
                    select
                        padre.clave                as concepto_clave,
                        e.tipo_hijo                as tipo_hijo,
                        e.categoria                as categoria,
                        e.cantidad                 as cantidad,
                        e.rendimiento              as rendimiento,
                        e.costo_unitario           as costo_unitario,
                        e.orden                    as orden,
                        i.clave                    as insumo_clave,
                        coalesce(i.costo_base_actualizado, i.costo_base)
                                                   as costo_insumo_vigente,
                        hijo.clave                 as concepto_hijo_clave
                    from explosion e
                    join concepto padre on padre.id = e.concepto_id
                    left join insumo   i    on i.id    = e.insumo_id
                    left join concepto hijo on hijo.id = e.concepto_hijo_id
                    where e.concepto_id in (select concepto_id from alcance)
                      and (e.cpu_id is null
                           or e.cpu_id in (select id from cpu where vigente))
                    order by padre.clave, e.orden, e.id
                    """
                ),
                {"ids": [str(cid) for cid in ids]},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def explosion_directa(self, concepto_id: UUID) -> list[dict[str, Any]]:
        """Filas de `Explosion` **propias** del concepto, sin recursión (§7.3).

        A diferencia de `composicion_recursiva`, esto no explota el árbol: es
        lo que el cargador de CPU necesita para saber qué composición va a
        sustituir y guardar su `antes` en el snapshot del lote (§10.8).
        """
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select {_COLUMNAS_EXPLOSION}
                    from explosion
                    where concepto_id = :id
                    order by orden, id
                    """
                ),
                {"id": str(concepto_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def cpu_vigente(self, concepto_id: UUID) -> dict[str, Any] | None:
        """La versión vigente del CPU del concepto (sin variante), si la hay."""
        fila = (
            await self._sesion.execute(
                text(
                    "select id, version, precio_unitario, precio_destajo from cpu "
                    "where concepto_id = :id and vigente and variante is null"
                ),
                {"id": str(concepto_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def renglones_del_apu(self, concepto_id: UUID) -> list[dict[str, Any]]:
        """Los renglones **propios** del APU que están en vigor: la composición viva (`cpu_id` nulo) y la de la versión vigente,
        con la clave del insumo. Es lo que «Confirmar cálculo → actualizar APU» cambia y copia a la versión nueva."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select e.id, e.cpu_id, e.tipo_hijo, e.insumo_id, i.clave as insumo_clave, e.concepto_hijo_id,
                           e.categoria, e.cantidad, e.rendimiento, e.costo_unitario, e.importe, e.orden
                      from explosion e left join insumo i on i.id = e.insumo_id
                     where e.concepto_id = :id
                       and (e.cpu_id is null
                            or e.cpu_id = (select c.id from cpu c where c.concepto_id = :id and c.vigente and c.variante is null))
                     order by e.orden, e.id
                    """
                ),
                {"id": str(concepto_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def actualizar_renglon_del_apu(
        self, renglon_id: UUID, *, cantidad: Decimal, rendimiento: Decimal, importe: Decimal
    ) -> None:
        await self._sesion.execute(
            text(
                "update explosion set cantidad = cast(:c as numeric), rendimiento = cast(:r as numeric), "
                "importe = cast(:i as numeric), updated_at = now() where id = :id"
            ),
            {"id": str(renglon_id), "c": cantidad, "r": rendimiento, "i": importe},
        )

    async def fijar_precio_del_cpu(self, cpu_id: UUID, *, precio_unitario: Decimal, precio_destajo: Decimal) -> None:
        await self._sesion.execute(
            text(
                "update cpu set precio_unitario = cast(:pu as numeric), precio_destajo = cast(:pd as numeric), updated_at = now() "
                "where id = :id"
            ),
            {"id": str(cpu_id), "pu": precio_unitario, "pd": precio_destajo},
        )

    async def alcanza(self, desde: UUID, objetivo: UUID) -> bool:
        """¿`objetivo` está dentro de la composición (a cualquier profundidad) de `desde`?

        Es la pregunta del ciclo: antes de poner a `hijo` bajo `padre` hay que ver que `padre` no
        esté ya dentro de `hijo`.
        """
        hay = (
            await self._sesion.execute(
                text(f"{_ALCANCE} select exists (select 1 from alcance where concepto_id = :objetivo)"),
                {"ids": [str(desde)], "objetivo": str(objetivo)},
            )
        ).scalar_one()
        return bool(hay)

    async def matriz_directa(self, padre_id: UUID, hijo_id: UUID) -> dict[str, Any] | None:
        """La fila viva (sin versión de CPU) que pone a `hijo` directamente bajo `padre`."""
        fila = (
            await self._sesion.execute(
                text(
                    f"""
                    select {_COLUMNAS_EXPLOSION} from explosion
                     where concepto_id = :padre and concepto_hijo_id = :hijo
                       and tipo_hijo = 'concepto' and cpu_id is null
                    """
                ),
                {"padre": str(padre_id), "hijo": str(hijo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def poner_matriz(
        self, padre_id: UUID, hijo_id: UUID, cantidad: Decimal, formula: dict[str, Any] | None = None
    ) -> UUID:
        """Alta o cambio de cantidad de una matriz directa. Devuelve el id de la fila.

        `formula` es cómo se formó la cantidad (0094), o `None` si se capturó a mano; al cambiarla se reemplaza.
        """
        existente = await self.matriz_directa(padre_id, hijo_id)
        carga = json.dumps(formula) if formula is not None else None
        if existente is not None:
            await self._sesion.execute(
                text("update explosion set cantidad = :c, formula = cast(:f as jsonb) where id = :id"),
                {"c": cantidad, "f": carga, "id": str(existente["id"])},
            )
            return UUID(str(existente["id"]))
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into explosion
                        (org_id, concepto_id, cpu_id, tipo_hijo, concepto_hijo_id, categoria,
                         cantidad, rendimiento, costo_unitario, importe, orden, formula)
                    values (cast(current_setting('app.org_id') as uuid), :padre, null, 'concepto',
                            :hijo, 'matriz', cast(:c as numeric), 0, 0, 0,
                            coalesce((select max(orden) + 1 from explosion where concepto_id = :padre), 0),
                            cast(:f as jsonb))
                    returning id
                    """
                ),
                {"padre": str(padre_id), "hijo": str(hijo_id), "c": cantidad, "f": carga},
            )
        ).scalar_one()

    async def poner_destajo(self, concepto_id: UUID, insumo_id: UUID, factor: Decimal) -> UUID:
        """Un destajo en la receta del concepto: renglón de insumo, categoría destajo, `factor` unidades del destajo por
        cada unidad del concepto. Si ya estaba, solo cambia el factor. Composición viva (sin versión de CPU)."""
        existente = (
            await self._sesion.execute(
                text(
                    "select id from explosion where concepto_id = :c and insumo_id = :i and tipo_hijo = 'insumo' "
                    "and categoria = 'destajo' and cpu_id is null"
                ),
                {"c": str(concepto_id), "i": str(insumo_id)},
            )
        ).scalar_one_or_none()
        if existente is not None:
            await self._sesion.execute(
                text("update explosion set cantidad = cast(:f as numeric) where id = :id"),
                {"f": factor, "id": str(existente)},
            )
            return UUID(str(existente))
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into explosion
                        (org_id, concepto_id, cpu_id, tipo_hijo, insumo_id, categoria,
                         cantidad, rendimiento, costo_unitario, importe, orden)
                    values (cast(current_setting('app.org_id') as uuid), :c, null, 'insumo', :i, 'destajo',
                            cast(:f as numeric), 0, 0, 0,
                            coalesce((select max(orden) + 1 from explosion where concepto_id = :c), 0))
                    returning id
                    """
                ),
                {"c": str(concepto_id), "i": str(insumo_id), "f": factor},
            )
        ).scalar_one()

    async def quitar_destajo(self, concepto_id: UUID, insumo_id: UUID) -> bool:
        resultado = await self._sesion.execute(
            text(
                "delete from explosion where concepto_id = :c and insumo_id = :i and tipo_hijo = 'insumo' "
                "and categoria = 'destajo' and cpu_id is null"
            ),
            {"c": str(concepto_id), "i": str(insumo_id)},
        )
        return bool(resultado.rowcount)

    async def quitar_matriz(self, padre_id: UUID, hijo_id: UUID) -> bool:
        resultado = await self._sesion.execute(
            text(
                "delete from explosion where concepto_id = :padre and concepto_hijo_id = :hijo "
                "and tipo_hijo = 'concepto' and cpu_id is null"
            ),
            {"padre": str(padre_id), "hijo": str(hijo_id)},
        )
        return bool(resultado.rowcount)

    async def eliminar_explosion(self, concepto_id: UUID) -> None:
        """Borra la composición vigente del concepto.

        El cargador de CPU **sustituye** la composición en vez de acumularla:
        `v_consumo_vs_presupuesto` (migración 0008) suma `explosion` por
        `concepto_id` sin filtrar versión, así que dejar las filas viejas al
        publicar una versión nueva duplicaría el consumo teórico (§7.7).
        Lo borrado queda en el snapshot del lote y la reversa lo repone
        (§10.8), y la versión vigente guarda la suya para el catálogo global.
        """
        await self.guardar_matriz_vigente(concepto_id)
        await self._sesion.execute(
            text("delete from explosion where concepto_id = :id"),
            {"id": str(concepto_id)},
        )

    async def guardar_matriz_vigente(self, concepto_id: UUID) -> None:
        """Copia la matriz de hoy a la versión principal del concepto (0223), antes de que otra la sustituya."""
        await self._sesion.execute(
            text(
                f"""
                update version_concepto v
                   set matriz = coalesce({MATRIZ_EN_JSON}, '[]'::jsonb)
                  from cpu k
                 where k.id = v.cpu_id and k.vigente and k.variante is null and v.concepto_id = :id
                """
            ),
            {"id": str(concepto_id)},
        )

    async def agregar_explosion(
        self, concepto_id: UUID, *, cpu_id: UUID | None, filas: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Inserta la composición nueva y devuelve las filas ya persistidas.

        Devuelve el registro completo —no solo el id— porque el snapshot del
        §10.8 guarda el ``despues`` de cada operación, y armarlo desde el
        `returning` evita releer.
        """
        insertadas: list[dict[str, Any]] = []
        for orden, fila in enumerate(filas):
            registro = (
                await self._sesion.execute(
                    text(
                        f"""
                        insert into explosion
                            (org_id, concepto_id, cpu_id, tipo_hijo, insumo_id,
                             concepto_hijo_id, categoria, cantidad, rendimiento,
                             costo_unitario, importe, orden)
                        values (cast(current_setting('app.org_id') as uuid),
                                :concepto_id, cast(:cpu_id as uuid),
                                cast(:tipo_hijo as tipo_hijo_explosion),
                                cast(:insumo_id as uuid),
                                cast(:concepto_hijo_id as uuid),
                                cast(:categoria as categoria_explosion),
                                -- El cast a numeric no es decorativo: sin él
                                -- asyncpg puede inferir entero y perder los
                                -- decimales del rendimiento en silencio.
                                cast(:cantidad as numeric),
                                cast(:rendimiento as numeric),
                                cast(:costo_unitario as numeric),
                                cast(:importe as numeric),
                                :orden)
                        returning {_COLUMNAS_EXPLOSION}
                        """
                    ),
                    {
                        "concepto_id": str(concepto_id),
                        "cpu_id": str(cpu_id) if cpu_id else None,
                        "tipo_hijo": fila["tipo_hijo"],
                        "insumo_id": (
                            str(fila["insumo_id"]) if fila.get("insumo_id") else None
                        ),
                        "concepto_hijo_id": (
                            str(fila["concepto_hijo_id"])
                            if fila.get("concepto_hijo_id")
                            else None
                        ),
                        "categoria": fila["categoria"],
                        "cantidad": fila.get("cantidad", 0),
                        "rendimiento": fila.get("rendimiento", 0),
                        "costo_unitario": fila.get("costo_unitario", 0),
                        "importe": fila.get("importe", 0),
                        "orden": fila.get("orden", orden),
                    },
                )
            ).mappings().one()
            insertadas.append(dict(registro))
        return insertadas

    async def versiones_cpu(self, concepto_id: UUID) -> list[dict[str, Any]]:
        """Historial de CPU del concepto, todas sus variantes (§7.3, §10.8)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select id, concepto_id, version, variante, precio_unitario,
                           precio_destajo, vigente, created_at
                    from cpu
                    where concepto_id = :id
                    order by coalesce(variante, ''), version
                    """
                ),
                {"id": str(concepto_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def publicar_version_cpu(
        self,
        concepto_id: UUID,
        *,
        version: int,
        precio_unitario: Decimal,
        precio_destajo: Decimal,
        variante: str | None,
        retirar: list[int],
        version_concepto_id: UUID | None = None,
    ) -> UUID:
        """Retira las versiones indicadas e inserta la nueva como vigente.

        `version_concepto_id` es la versión del catálogo global a la que pertenece el precio; sin ella, la base crea una (0223).

        El orden importa y por eso las dos escrituras van juntas:
        `uq_cpu_vigente` es un índice único parcial —no diferible—, así que
        insertar el nuevo vigente antes de bajar el anterior violaría la
        restricción. Qué versión se retira lo decidió el dominio
        (`apu.publicar_version`), no este método.
        """
        if retirar:
            await self._sesion.execute(
                text(
                    """
                    update cpu
                       set vigente = false
                     where concepto_id = :id
                       and coalesce(variante, '') = coalesce(:variante, '')
                       and version = any(cast(:retirar as integer[]))
                    """
                ),
                {
                    "id": str(concepto_id),
                    "variante": variante,
                    "retirar": list(retirar),
                },
            )

        cpu_id: UUID = (
            await self._sesion.execute(
                text(
                    """
                    insert into cpu
                        (org_id, concepto_id, version, variante,
                         precio_unitario, precio_destajo, vigente)
                    values (cast(current_setting('app.org_id') as uuid),
                            :id, :version, :variante,
                            -- El cast fija el tipo del parámetro; sin él un
                            -- Decimal puede viajar como entero y perder los
                            -- decimales en silencio.
                            cast(:precio_unitario as numeric),
                            cast(:precio_destajo as numeric), :vigente)
                    returning id
                    """
                ),
                {
                    "id": str(concepto_id),
                    "version": version,
                    "variante": variante,
                    "precio_unitario": precio_unitario,
                    "precio_destajo": precio_destajo,
                    "vigente": version_concepto_id is None,
                },
            )
        ).scalar_one()
        if version_concepto_id is not None:
            # Primero se liga y después entra en vigor: el disparador de `cpu` encuentra la versión y la activa.
            await self._sesion.execute(
                text("update version_concepto set cpu_id = :k where id = :v"), {"k": str(cpu_id), "v": str(version_concepto_id)}
            )
            await self._sesion.execute(text("update cpu set vigente = true where id = :k"), {"k": str(cpu_id)})
        return cpu_id

    async def version_sin_precio(self, concepto_id: UUID, elemento_id: UUID) -> UUID | None:
        """La versión que dejó el último cambio de parámetros del elemento y todavía no tiene su precio (0223)."""
        return (
            await self._sesion.execute(
                text(
                    "select id from version_concepto where concepto_id = :c and elemento_id = :e and estado = 'precio_por_actualizar' "
                    "order by version desc limit 1"
                ),
                {"c": str(concepto_id), "e": str(elemento_id)},
            )
        ).scalar_one_or_none()

    async def eliminar_version_cpu(
        self, concepto_id: UUID, *, version: int, variante: str | None = None
    ) -> None:
        """Borra una versión de CPU ya retirada (mantenimiento directo,
        §10.8, no ligado a una carga). La `explosion` atada a ese `cpu_id`
        se va con `on delete cascade`; la composición "viva" (`cpu_id is
        null`) no se toca. Se identifica por versión + variante, como
        `publicar_version_cpu` — no por el id interno de la fila."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, vigente from cpu
                    where concepto_id = cast(:concepto_id as uuid)
                      and version = :version
                      and coalesce(variante, '') = coalesce(:variante, '')
                    """
                ),
                {"concepto_id": str(concepto_id), "version": version, "variante": variante},
            )
        ).mappings().first()
        if fila is None:
            raise RegistroNoEncontrado(
                f"La versión {version} (variante {variante!r}) no existe para "
                f"el concepto {concepto_id}."
            )
        if fila["vigente"]:
            raise VersionVigenteNoEliminable(
                f"La versión {version} es la vigente: no se puede eliminar (§10.8)."
            )
        await self._sesion.execute(
            text("delete from cpu where id = cast(:id as uuid)"),
            {"id": str(fila["id"])},
        )
