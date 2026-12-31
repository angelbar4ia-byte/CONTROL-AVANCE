"""SQL de los elementos paramétricos (migración 0104). RLS por organización."""

from __future__ import annotations

import json
from contextlib import AbstractContextManager
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.cuantificacion_sql import _hay_columna
from obractrl.adapters.repos.memoria_de_lectura import recordar_lecturas
from obractrl.domain.cuantificacion.clasificacion_de_elementos import ElementoDuplicado

__all__ = ["RepositorioElementosParametricosSQL"]

_COLUMNAS = "id, clave, nombre, tipo, parametros, categoria, subcategoria, firma, materiales, autor_id"
_INDICE_DE_FIRMA = "ux_elemento_parametrico_firma"


class RepositorioElementosParametricosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    def recordando_lecturas(self) -> AbstractContextManager[None]:
        """Mientras dura el bloque, las lecturas marcadas con `recordada` se hacen una vez (solo para cálculos que no escriben)."""
        return recordar_lecturas(self._sesion)

    async def _con_versiones(self) -> bool:
        return await _hay_columna(self._sesion, "elemento_parametrico", "vigente")

    async def _columnas(self) -> str:
        base = _COLUMNAS + (", version, raiz_id" if await self._con_versiones() else ", 1 as version, id as raiz_id")
        if not await _hay_columna(self._sesion, "elemento_parametrico", "estado_autorizacion"):
            return base + ", 'autorizado' as estado_autorizacion, 0 as version_autorizada, 0 as revisiones_pendientes"
        # La versión que sube al autorizar (0130) y cuántas propuestas esperan a Control de obra; todas las versiones de la receta
        # (0120) comparten raíz.
        return (
            base
            + ", estado_autorizacion"
            + ", coalesce((select max(v.version) from elemento_version v where v.raiz_id = coalesce(elemento_parametrico.raiz_id, elemento_parametrico.id)"
            " and v.fila_id is null and v.estado = 'autorizada'), 0) as version_autorizada"
            + ", (select count(*) from elemento_version v where v.raiz_id = coalesce(elemento_parametrico.raiz_id, elemento_parametrico.id)"
            " and v.estado = 'pendiente') as revisiones_pendientes"
        )

    async def listar(self) -> list[dict[str, Any]]:
        """El catálogo: las versiones vigentes."""
        donde = " where vigente" if await self._con_versiones() else ""
        filas = (
            await self._sesion.execute(
                text(f"select {await self._columnas()} from elemento_parametrico{donde} order by lower(clave)")
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def listar_todos(self) -> list[dict[str, Any]]:
        """Todas las versiones, también las anteriores: las que aún usan los trazos de obras asignadas."""
        filas = (
            await self._sesion.execute(text(f"select {await self._columnas()} from elemento_parametrico order by lower(clave), version"))
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obtener(self, elemento_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(f"select {await self._columnas()} from elemento_parametrico where id = :id"), {"id": str(elemento_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def obras_congeladas_con(self, elemento_id: UUID) -> list[UUID]:
        """Las obras con trazos de este elemento que ya tienen una parte asignada: conservan la versión con que midieron."""
        filas = (
            await self._sesion.execute(
                text(
                    "select distinct p.obra_id from trazo t join plano p on p.id = t.plano_id "
                    "where t.elemento_parametrico_id = :e "
                    "and exists (select 1 from parte_estado pe where pe.obra_id = p.obra_id and pe.estado = 'asignada')"
                ),
                {"e": str(elemento_id)},
            )
        ).scalars().all()
        return [UUID(str(f)) for f in filas]

    async def crear_version(
        self,
        elemento_id: UUID,
        *,
        clave: str,
        nombre: str,
        parametros: dict[str, Any],
        autor_id: UUID,
        categoria: str,
        subcategoria: str,
        firma: str,
        materiales: dict[str, Any] | None = None,
    ) -> UUID:
        """Una versión nueva del elemento: la anterior deja de estar vigente; los trazos de obras no asignadas y los vínculos
        con conceptos pasan a la nueva."""
        antes = (
            await self._sesion.execute(
                text(
                    "select tipo, coalesce(raiz_id, id) as raiz_id, version, estado_autorizacion from elemento_parametrico where id = :id"
                ),
                {"id": str(elemento_id)},
            )
        ).mappings().one()
        await self._sesion.execute(text("update elemento_parametrico set vigente = false where id = :id"), {"id": str(elemento_id)})
        nueva = UUID(
            str(
                (
                    await self._sesion.execute(
                        text(
                            """
                            insert into elemento_parametrico
                                (org_id, clave, nombre, tipo, parametros, autor_id, version, raiz_id, categoria, subcategoria, firma, materiales,
                                 estado_autorizacion)
                            values (app.current_org_id(), :clave, :nombre, :tipo, cast(:p as jsonb), :autor, :v, :raiz,
                                    :cat, :sub, :firma, cast(:mat as jsonb), :est)
                            returning id
                            """
                        ),
                        {
                            "clave": clave, "nombre": nombre, "tipo": antes["tipo"], "p": json.dumps(parametros),
                            "autor": str(autor_id), "v": int(antes["version"]) + 1, "raiz": str(antes["raiz_id"]),
                            "cat": categoria, "sub": subcategoria, "firma": firma, "mat": json.dumps(materiales or {}),
                            "est": antes["estado_autorizacion"],
                        },
                    )
                ).scalar_one()
            )
        )
        # Los insumos agregados al elemento pasan a la versión nueva.
        await self._sesion.execute(
            text(
                "insert into elemento_insumo (org_id, elemento_id, insumo_id, clase, cantidad, autor_id) "
                "select org_id, :n, insumo_id, clase, cantidad, autor_id from elemento_insumo where elemento_id = :a"
            ),
            {"n": str(nueva), "a": str(elemento_id)},
        )
        # Los conceptos que tomaban del elemento toman de la versión nueva (y siguen tomando de la anterior en lo congelado).
        await self._sesion.execute(
            text(
                "insert into elemento_concepto (org_id, elemento_id, concepto_id, unidad, toma, autor_id, nivel_min, nivel_max, ubicacion, "
                "alto_hasta_m, estado, clave_propuesta, descripcion) "
                "select org_id, :n, concepto_id, unidad, toma, autor_id, nivel_min, nivel_max, ubicacion, "
                "alto_hasta_m, estado, clave_propuesta, descripcion from elemento_concepto where elemento_id = :a"
            ),
            {"n": str(nueva), "a": str(elemento_id)},
        )
        # El historial de cada concepto pasa con él (la fila copiada se reconoce por su concepto, contexto y escalón).
        await self._sesion.execute(
            text(
                """
                insert into elemento_version (org_id, elemento_id, raiz_id, fila_id, clase, estado, version, resumen, detalle, propuso_id,
                                              propuso_rol, propuesto_en, decidio_id, decidio_rol, decidido_en, motivo)
                select v.org_id, :n, v.raiz_id, nuevo.id, v.clase, v.estado, v.version, v.resumen, v.detalle, v.propuso_id,
                       v.propuso_rol, v.propuesto_en, v.decidio_id, v.decidio_rol, v.decidido_en, v.motivo
                  from elemento_version v
                  join elemento_concepto viejo on viejo.id = v.fila_id and viejo.elemento_id = :a
                  join elemento_concepto nuevo on nuevo.elemento_id = :n
                   and nuevo.concepto_id is not distinct from viejo.concepto_id
                   and nuevo.clave_propuesta is not distinct from viejo.clave_propuesta
                   and nuevo.nivel_min is not distinct from viejo.nivel_min
                   and nuevo.nivel_max is not distinct from viejo.nivel_max
                   and nuevo.ubicacion is not distinct from viejo.ubicacion
                   and nuevo.alto_hasta_m is not distinct from viejo.alto_hasta_m
                 where v.estado <> 'pendiente'
                """
            ),
            {"n": str(nueva), "a": str(elemento_id)},
        )
        # Los trazos de obras sin parte asignada pasan a la versión nueva.
        await self._sesion.execute(
            text(
                "update trazo t set elemento_parametrico_id = :n from plano p "
                "where p.id = t.plano_id and t.elemento_parametrico_id = :a "
                "and not exists (select 1 from parte_estado pe where pe.obra_id = p.obra_id and pe.estado = 'asignada')"
            ),
            {"n": str(nueva), "a": str(elemento_id)},
        )
        return nueva

    async def clave_en_uso(self, clave: str, *, salvo: UUID | None = None) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        "select exists (select 1 from elemento_parametrico "
                        "where lower(btrim(clave)) = lower(btrim(:c)) "
                        + ("and vigente " if await self._con_versiones() else "")
                        + "and (cast(:salvo as uuid) is null or id <> cast(:salvo as uuid)))"
                    ),
                    {"c": clave, "salvo": str(salvo) if salvo else None},
                )
            ).scalar_one()
        )

    async def buscar_duplicado(self, firma: str, *, salvo: UUID | None = None) -> dict[str, Any] | None:
        """El elemento vigente con esa firma (otro que `salvo`). Los anteriores a la 0127 que quedaron sin firma se comparan
        con la que calcula la base al vuelo, así el duplicado de un elemento viejo tampoco pasa."""
        fila = (
            await self._sesion.execute(
                text(
                    "select id, clave from elemento_parametrico "
                    "where vigente and coalesce(firma, app.firma_elemento(categoria, subcategoria, tipo, parametros, materiales)) = :f "
                    "and (cast(:salvo as uuid) is null or id <> cast(:salvo as uuid)) order by created_at, id limit 1"
                ),
                {"f": firma, "salvo": str(salvo) if salvo else None},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def _dar_por_duplicado(self, error: IntegrityError, firma: str, salvo: UUID | None) -> None:
        """Dos altas idénticas a la vez: el índice único de la firma ataja a la segunda (la 1.ª ya está confirmada)."""
        if _INDICE_DE_FIRMA not in str(error.orig) and _INDICE_DE_FIRMA not in str(error):
            raise error
        igual = await self.buscar_duplicado(firma, salvo=salvo)
        raise ElementoDuplicado(igual["clave"] if igual else "otro", igual["id"] if igual else None) from error

    async def crear(
        self,
        *,
        clave: str,
        nombre: str,
        tipo: str,
        parametros: dict[str, Any],
        autor_id: UUID,
        categoria: str,
        subcategoria: str,
        firma: str,
        materiales: dict[str, Any] | None = None,
        estado_autorizacion: str = "autorizado",
    ) -> UUID:
        try:
            async with self._sesion.begin_nested():
                fila = (
                    await self._sesion.execute(
                        text(
                            """
                            insert into elemento_parametrico (org_id, clave, nombre, tipo, parametros, autor_id, categoria, subcategoria, firma, materiales,
                                                              estado_autorizacion)
                            values (app.current_org_id(), :clave, :nombre, :tipo, cast(:p as jsonb), :autor, :cat, :sub, :firma, cast(:mat as jsonb), :est)
                            returning id
                            """
                        ),
                        {
                            "clave": clave, "nombre": nombre, "tipo": tipo, "p": json.dumps(parametros), "autor": str(autor_id),
                            "cat": categoria, "sub": subcategoria, "firma": firma, "mat": json.dumps(materiales or {}),
                            "est": estado_autorizacion,
                        },
                    )
                ).scalar_one()
        except IntegrityError as e:
            await self._dar_por_duplicado(e, firma, None)
            raise
        if await self._con_versiones():
            # La primera versión es su propia raíz: las siguientes comparten la raíz (0120).
            await self._sesion.execute(text("update elemento_parametrico set raiz_id = id where id = :id"), {"id": str(fila)})
        return UUID(str(fila))

    async def actualizar(
        self,
        elemento_id: UUID,
        *,
        clave: str,
        nombre: str,
        parametros: dict[str, Any],
        categoria: str,
        subcategoria: str,
        firma: str | None,
        materiales: dict[str, Any] | None = None,
    ) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        "update elemento_parametrico set clave = :clave, nombre = :nombre, parametros = cast(:p as jsonb), "
                        "categoria = :cat, subcategoria = :sub, firma = :firma, materiales = cast(:mat as jsonb) where id = :id"
                    ),
                    {
                        "id": str(elemento_id), "clave": clave, "nombre": nombre, "p": json.dumps(parametros),
                        "cat": categoria, "sub": subcategoria, "firma": firma, "mat": json.dumps(materiales or {}),
                    },
                )
        except IntegrityError as e:
            if firma is None:
                raise
            await self._dar_por_duplicado(e, firma, elemento_id)
            raise

    async def eliminar(self, elemento_id: UUID) -> None:
        if await self._con_versiones():
            # Todas las versiones del elemento (comparten raíz).
            await self._sesion.execute(
                text(
                    "delete from elemento_parametrico where id = :id "
                    "or raiz_id = (select raiz_id from elemento_parametrico where id = :id)"
                ),
                {"id": str(elemento_id)},
            )
            return
        await self._sesion.execute(
            text("delete from elemento_parametrico where id = :id"), {"id": str(elemento_id)}
        )

    async def tipo_de_geometria(self, trazo_id: UUID) -> str | None:
        """`punto`, `linea` o `area` según la geometría del trazo; `None` si no existe o es un hueco."""
        fila = (
            await self._sesion.execute(
                text("select ST_GeometryType(geometria) from trazo where id = :id and hueco_de is null"),
                {"id": str(trazo_id)},
            )
        ).scalar_one_or_none()
        if fila is None:
            return None
        return {"ST_Point": "punto", "ST_LineString": "linea", "ST_Polygon": "area"}.get(str(fila))

    async def poner_en_trazo(
        self,
        trazo_id: UUID,
        elemento_id: UUID | None,
        lados: int | None,
        *,
        actividad_guia_id: UUID | None = None,
        concepto_guia_id: UUID | None = None,
    ) -> None:
        """Marca el trazo con el elemento y, en la manera 3 (0205), con la partida y el concepto con que se eligió trazarlo. Quitar el elemento quita la guía."""
        await self._sesion.execute(
            text(
                "update trazo set elemento_parametrico_id = cast(:e as uuid), lados_cimbra = :l, "
                "actividad_guia_id = cast(:a as uuid), concepto_guia_id = cast(:c as uuid) where id = :id"
            ),
            {
                "id": str(trazo_id), "e": str(elemento_id) if elemento_id else None, "l": lados,
                "a": str(actividad_guia_id) if elemento_id and actividad_guia_id else None,
                "c": str(concepto_guia_id) if elemento_id and concepto_guia_id else None,
            },
        )

    async def concepto_es_del_elemento(self, elemento_id: UUID, concepto_id: UUID) -> bool:
        """Si el concepto toma una parte de este elemento (en cualquiera de sus contextos)."""
        return bool(
            (
                await self._sesion.execute(
                    text("select exists (select 1 from elemento_concepto where elemento_id = :e and concepto_id = :c)"),
                    {"e": str(elemento_id), "c": str(concepto_id)},
                )
            ).scalar_one()
        )

    async def actividad_de_la_obra_del_trazo(self, trazo_id: UUID, actividad_id: UUID) -> bool:
        """Si la partida es de la misma obra que el plano del trazo (no se guía con la partida de otra obra)."""
        return bool(
            (
                await self._sesion.execute(
                    text(
                        "select exists (select 1 from trazo t join plano p on p.id = t.plano_id "
                        "join actividad a on a.obra_id = p.obra_id where t.id = :t and a.id = :a)"
                    ),
                    {"t": str(trazo_id), "a": str(actividad_id)},
                )
            ).scalar_one()
        )

    async def trazo_de(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, elemento_parametrico_id, lados_cimbra, actividad_guia_id, concepto_guia_id, to_jsonb(trazo)->>'muro_plantilla_id' as muro_plantilla_id, exists (select 1 from muro_tramo mt where mt.trazo_id = trazo.id) as es_tramo, losa_zona_id is not null as es_losa, nivel_exterior_m is not null as es_nivel_exterior, "
                     "to_jsonb(trazo)->>'revestimiento_de' is not null as es_revestimiento, "
                     "exists (select 1 from artefacto_colocado ac left join vano v on v.id = ac.vano_id where ac.trazo_id = trazo.id or v.trazo_id = trazo.id) as con_artefacto, "
                     "exists (select 1 from instalacion_electrica_zona i where i.trazo_id = trazo.id) or exists (select 1 from instalacion_hidrosanitaria_zona i where i.trazo_id = trazo.id) "
                     "or exists (select 1 from instalacion_gas_zona i where i.trazo_id = trazo.id) as con_instalacion from trazo where id = :id"),
                {"id": str(trazo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def obra_del_plano_con_trazos(self, plano_id: UUID) -> UUID | None:
        """La obra de la hoja, si tiene algo trazado o algún espacio con su contorno en ella: cambiarle la escala cambia lo que mide."""
        obra = (
            await self._sesion.execute(
                text(
                    "select p.obra_id from plano p where p.id = :p and (exists (select 1 from trazo t where t.plano_id = p.id) "
                    "or exists (select 1 from espacio e where e.plano_id = p.id))"
                ),
                {"p": str(plano_id)},
            )
        ).scalar()
        return UUID(str(obra)) if obra is not None else None

    async def trazos_del_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Cada trazo del plano que es un elemento, con lo que aporta: 1 pieza, sus metros o sus m² (ya con la escala)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.elemento_parametrico_id, t.lados_cimbra, t.actividad_guia_id, t.concepto_guia_id,
                           case ep.tipo
                             when 'lineal' then ST_Length(app.geometria_efectiva(t.id, t.geometria))
                                                * coalesce(p.escala_m_por_unidad, 1)
                                                * sqrt(1 + power(coalesce(t.pendiente_pct, 0) / 100.0, 2))
                             when 'losa'   then ST_Area(app.geometria_efectiva(t.id, t.geometria))
                                                * power(coalesce(p.escala_m_por_unidad, 1), 2)
                             else 1
                           end as cantidad
                      from trazo t
                      join plano p on p.id = t.plano_id
                      join elemento_parametrico ep on ep.id = t.elemento_parametrico_id
                     where t.plano_id = :plano and t.hueco_de is null and not t.propuesta
                    """
                ),
                {"plano": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def trazos_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Cada trazo de la obra (de todos sus planos) que es un elemento, con lo que aporta: 1 pieza, sus metros o sus m² (ya con la escala), y dónde está: su nivel
        (el que se le fijó o el de la partida que ya mide con un enlace) y su espacio. Ese contexto decide en qué actividad se escribe su toma."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.elemento_parametrico_id, t.lados_cimbra,
                           case ep.tipo
                             when 'lineal' then ST_Length(app.geometria_efectiva(t.id, t.geometria))
                                                * coalesce(p.escala_m_por_unidad, 1)
                                                * sqrt(1 + power(coalesce(t.pendiente_pct, 0) / 100.0, 2))
                             when 'losa'   then ST_Area(app.geometria_efectiva(t.id, t.geometria))
                                                * power(coalesce(p.escala_m_por_unidad, 1), 2)
                             else 1
                           end as cantidad,
                           coalesce(t.muro_nivel_id, ag.nivel_id, nh.nivel_id, x.nivel_id) as nivel_id, t.espacio_id
                      from trazo t
                      join plano p on p.id = t.plano_id
                      left join actividad ag on ag.id = t.actividad_guia_id
                      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
                      join elemento_parametrico ep on ep.id = t.elemento_parametrico_id
                      left join lateral (
                        select coalesce(a.nivel_id, pn.nivel_id) as nivel_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.nivel_id, pn.nivel_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                     where p.obra_id = :obra and t.hueco_de is null and not t.propuesta
                    """
                ),
                {"obra": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def contexto_de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """Dónde se mide un muro: su obra, el nivel y la etapa de la partida que ya mide (la primera actividad o nodo del prototipo a la que
        está enlazado) y su ubicación. `numero_de_nivel` es el número de nivel con que se eligen los conceptos del elemento (el orden del nivel
        del árbol: PB = 1). Sin partida, el nivel y la etapa quedan en `None` y un dato que falta no descarta nada."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select p.obra_id, t.muro_ubicacion as ubicacion, t.muro_plantilla_id, t.nivel_piso_techo_id,
                           t.espacio_id, t.espacio_comparte_id, t.espacio_reparto_pct,
                           n.id as nivel_id, app.numero_de_planta(p.obra_id, n.id) as numero_de_nivel, coalesce(t.muro_etapa_id, x.etapa_id) as etapa_id,
                           (t.muro_nivel_id is null and nh.id is null and x.nivel_id is not null) as nivel_inferido,
                           (t.muro_etapa_id is null and x.etapa_id is not null) as etapa_inferida,
                           (t.muro_nivel_id is not null or nh.id is not null) as nivel_explicito,
                           (t.muro_nivel_id is null and nh.id is not null) as nivel_de_hoja
                      from trazo t join plano p on p.id = t.plano_id
                      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
                      left join lateral (
                        select coalesce(a.nivel_id, pn.nivel_id) as nivel_id, coalesce(a.etapa_id, pn.etapa_id) as etapa_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.nivel_id, pn.nivel_id, a.etapa_id, pn.etapa_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                      left join nivel n on n.id = coalesce(t.muro_nivel_id, nh.nivel_id, x.nivel_id)
                     where t.id = :t
                    """
                ),
                {"t": str(trazo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def instancias_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los castillos colocados desde la plantilla de un muro de la obra (0135), cada uno con el elemento de que es instancia (un uso de
        la plantilla o, si el castillo se sembró a mano con otro K, ese K del catálogo por su clave), lo alto que sube y el nivel y la
        ubicación donde se mide. Es lo que alimenta los conceptos del contexto."""
        if not await _hay_columna(self._sesion, "vano", "elemento_uid"):
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select v.id as vano_id, v.trazo_id, v.alto_m, v.piezas, v.elemento_uid, t.muro_ubicacion as ubicacion,
                           t.espacio_id, t.espacio_comparte_id, t.espacio_reparto_pct,
                           ep.id as elemento_id, ep.clave as ref, app.numero_de_planta(p.obra_id, n.id) as numero_de_nivel, n.id as nivel_id, coalesce(t.muro_etapa_id, x.etapa_id) as etapa_id
                      from vano v
                      join trazo t on t.id = v.trazo_id and t.hueco_de is null and not t.propuesta
                      join plano p on p.id = t.plano_id
                      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
                      join muro_plantilla mp on mp.id = t.muro_plantilla_id
                      left join lateral (
                        select el from jsonb_array_elements(mp.elementos) el where el->>'uid' = v.elemento_uid limit 1
                      ) inst on true
                      join elemento_parametrico ep on ep.clave = coalesce(inst.el->>'ref', v.elemento_uid) and ep.vigente
                      left join lateral (
                        select coalesce(a.nivel_id, pn.nivel_id) as nivel_id, coalesce(a.etapa_id, pn.etapa_id) as etapa_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.nivel_id, pn.nivel_id, a.etapa_id, pn.etapa_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                      left join nivel n on n.id = coalesce(t.muro_nivel_id, nh.nivel_id, x.nivel_id)
                     where p.obra_id = :o and v.elemento_uid is not null and v.tipo = 'castillo'
                     order by v.created_at, v.id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def trazos_con_plantilla_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los muros (líneas) de la obra que eligieron una plantilla, con los elementos de la versión que eligieron, la ubicación y el nivel y la
        etapa donde se miden. De ahí salen las cadenas y los castillos estimados de la plantilla: no hace falta colocarlos en el plano."""
        if not await _hay_columna(self._sesion, "trazo", "muro_plantilla_id"):
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id as trazo_id, mp.elementos, mp.tipo as tipo_de_plantilla, to_jsonb(mp)->>'material' as plantilla_material, t.muro_castillos_m2, t.muro_ubicacion as ubicacion,
                           mp.id as plantilla_id, mp.raiz_id as plantilla_raiz_id, to_jsonb(mp)->>'clave' as plantilla_clave, mp.nombre as plantilla_nombre,
                           mp.version as plantilla_version, mp.validacion as plantilla_validacion,
                           p.id as plano_id, p.nombre as hoja, t.rotulo, t.created_at, n.descripcion as nivel_nombre,
                           app.numero_de_planta(p.obra_id, n.id) as numero_de_nivel, n.id as nivel_id, coalesce(t.muro_etapa_id, x.etapa_id) as etapa_id,
                           (t.muro_nivel_id is null and nh.id is null and x.nivel_id is not null) as nivel_inferido,
                           t.espacio_id, t.espacio_comparte_id, t.espacio_reparto_pct,
                           exists (select 1 from muro_tramo mt where mt.trazo_id = t.id) as es_tramo
                      from trazo t
                      join plano p on p.id = t.plano_id
                      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
                      join muro_plantilla mp on mp.id = t.muro_plantilla_id
                      left join lateral (
                        select coalesce(a.nivel_id, pn.nivel_id) as nivel_id, coalesce(a.etapa_id, pn.etapa_id) as etapa_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.nivel_id, pn.nivel_id, a.etapa_id, pn.etapa_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                      left join nivel n on n.id = coalesce(t.muro_nivel_id, nh.nivel_id, x.nivel_id)
                     where p.obra_id = :o and t.hueco_de is null and not t.propuesta
                       and ST_GeometryType(t.geometria) = 'ST_LineString'
                     order by t.id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_contexto_del_muro(self, trazo_id: UUID, *, nivel_id: UUID | None, etapa_id: UUID | None, conservar: bool = False) -> None:
        """Fija el nivel y la etapa EXPLÍCITOS del muro (0154). Con `conservar`, lo que ya tiene el muro no se pisa con un `None`."""
        await self._sesion.execute(
            text(
                "update trazo set muro_nivel_id = " + ("coalesce(cast(:n as uuid), muro_nivel_id)" if conservar else "cast(:n as uuid)")
                + ", muro_etapa_id = " + ("coalesce(cast(:e as uuid), muro_etapa_id)" if conservar else "cast(:e as uuid)") + " where id = :t"
            ),
            {"n": str(nivel_id) if nivel_id else None, "e": str(etapa_id) if etapa_id else None, "t": str(trazo_id)},
        )

    async def fijar_castillos_del_muro(self, trazo_id: UUID, m2_por_cara: Any) -> None:
        """Lo que ocupan por cara los castillos estimados de la plantilla confinada: `app.cantidad_conversion` lo resta (0154)."""
        await self._sesion.execute(
            text("update trazo set muro_castillos_m2 = :m where id = :t"), {"m": m2_por_cara, "t": str(trazo_id)}
        )

    async def descuento_de_castillos(self, trazo_id: UUID) -> Any:
        """Lo que restan por cara los castillos estimados del muro (0154); 0 si no hay."""
        valor = (await self._sesion.execute(text("select muro_castillos_m2 from trazo where id = :t"), {"t": str(trazo_id)})).scalar_one_or_none()
        return valor if valor is not None else 0

    async def trazos_con_descuento_de_castillos(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los muros de la obra que traen un descuento de castillos guardado (para ponerlo en 0 si ya no aplica)."""
        filas = (
            await self._sesion.execute(
                text(
                    "select t.id as trazo_id, t.muro_castillos_m2 from trazo t join plano p on p.id = t.plano_id "
                    "where p.obra_id = :o and t.muro_castillos_m2 > 0"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def actividades_de_concepto(self, obra_id: UUID, clave: str) -> list[dict[str, Any]]:
        """Las actividades de la obra que miden ese concepto, con su nivel y su etapa (la partida donde un muro puede medirlo), en el orden del presupuesto: por su
        lugar en el árbol de la obra (rama por rama, cada una por su `orden` y su nombre, como se ven) y después las que no cuelgan del árbol. El `id` solo desempata
        al final: al generar una obra todas nacen con el mismo `created_at` y el `id` es al azar."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive arbol as (
                      select n.id, array[lpad((n.orden + 32768)::text, 6, '0') || ' ' || n.nombre] as lugar
                        from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id
                       where o.id = :o and n.parent_id is null
                      union all
                      select h.id, a.lugar || (lpad((h.orden + 32768)::text, 6, '0') || ' ' || h.nombre)
                        from arbol a join prototipo_nodo h on h.parent_id = a.id
                    )
                    select a.id, coalesce(a.nivel_id, pn.nivel_id) as nivel_id, coalesce(a.etapa_id, pn.etapa_id) as etapa_id,
                           a.prototipo_nodo_id, c.id as concepto_id, c.clave as concepto_clave
                      from actividad a join concepto c on c.id = a.concepto_id
                      left join prototipo_nodo pn on pn.id = a.prototipo_nodo_id
                      left join arbol t on t.id = a.prototipo_nodo_id
                     where a.obra_id = :o and upper(c.clave) = upper(:k)
                     order by t.lugar nulls last, a.orden nulls last, a.created_at, a.id
                    """
                ),
                {"o": str(obra_id), "k": clave},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def conceptos_enlazados_del_trazo(self, trazo_id: UUID) -> list[str]:
        """Las claves de los conceptos a los que el trazo está enlazado (vigente) por su actividad, sin las matrices internas."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select c.clave from enlace_cuantificacion e
                      join actividad a on a.id = e.actividad_id join concepto c on c.id = a.concepto_id
                     where e.trazo_id = :t and e.vigente and e.matriz_concepto_id is null order by e.created_at, e.id
                    """
                ),
                {"t": str(trazo_id)},
            )
        ).scalars().all()
        return [str(f) for f in filas]

    async def obra_del_plano(self, plano_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select obra_id from plano where id = :p"), {"p": str(plano_id)})).scalar_one_or_none()
        return UUID(str(fila)) if fila else None

    async def obra_del_trazo(self, trazo_id: UUID) -> UUID | None:
        fila = (
            await self._sesion.execute(
                text("select p.obra_id from trazo t join plano p on p.id = t.plano_id where t.id = :t"), {"t": str(trazo_id)}
            )
        ).scalar_one_or_none()
        return UUID(str(fila)) if fila else None

    async def obras_con_el_elemento(self, elemento_id: UUID | None = None) -> list[UUID]:
        """Las obras con trazos marcados como este elemento (o como cualquiera, sin `elemento_id`)."""
        filas = (
            await self._sesion.execute(
                text(
                    "select distinct p.obra_id from trazo t join plano p on p.id = t.plano_id "
                    "where t.elemento_parametrico_id is not null "
                    "and (cast(:e as uuid) is null or t.elemento_parametrico_id = cast(:e as uuid))"
                ),
                {"e": str(elemento_id) if elemento_id else None},
            )
        ).scalars().all()
        return [UUID(str(f)) for f in filas]

    async def conceptos_de(self, elemento_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select ec.concepto_id, c.clave, c.descripcion, ec.unidad, ec.toma
                      from elemento_concepto ec join concepto c on c.id = ec.concepto_id
                     where ec.elemento_id = :e and ec.concepto_id is not null and ec.nivel_min is null and ec.nivel_max is null and ec.ubicacion is null and ec.alto_hasta_m is null order by lower(c.clave)
                    """
                ),
                {"e": str(elemento_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def de_todos_los_elementos(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select ec.elemento_id, ec.concepto_id, c.clave, c.descripcion, ec.unidad, ec.toma
                      from elemento_concepto ec join concepto c on c.id = ec.concepto_id
                     where true and ec.concepto_id is not null and ec.nivel_min is null and ec.nivel_max is null and ec.ubicacion is null and ec.alto_hasta_m is null order by lower(c.clave)
                    """
                )
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_concepto(
        self, *, elemento_id: UUID, concepto_id: UUID, unidad: str, toma: dict[str, bool], autor_id: UUID
    ) -> None:
        await self._sesion.execute(
            text(
                """
                insert into elemento_concepto (org_id, elemento_id, concepto_id, unidad, toma, autor_id)
                select e.org_id, e.id, :c, :u, cast(:t as jsonb), :a from elemento_parametrico e where e.id = :e
                on conflict (elemento_id, concepto_id, coalesce(nivel_min, 0), coalesce(nivel_max, 0), coalesce(ubicacion, ''),
                             coalesce(alto_hasta_m, 0)) where concepto_id is not null do update set unidad = excluded.unidad, toma = excluded.toma,
                                                                      autor_id = excluded.autor_id
                """
            ),
            {"e": str(elemento_id), "c": str(concepto_id), "u": unidad, "t": json.dumps(toma), "a": str(autor_id)},
        )

    async def quitar_concepto(self, *, elemento_id: UUID, concepto_id: UUID) -> None:
        await self._sesion.execute(
            text(
                "delete from elemento_concepto where elemento_id = :e and concepto_id = :c and nivel_min is null and nivel_max is null "
                "and ubicacion is null and alto_hasta_m is null"
            ),
            {"e": str(elemento_id), "c": str(concepto_id)},
        )

    async def concepto_existe(self, concepto_id: UUID) -> bool:
        return bool(
            (await self._sesion.execute(text("select 1 from concepto where id = :c"), {"c": str(concepto_id)})).first()
        )

    # --- Conceptos por contexto y escalón (0128) -----------------------------------------------------------------

    async def conceptos_por_contexto(self, elemento_id: UUID) -> list[dict[str, Any]]:
        """Todos los conceptos del elemento: los del catálogo y los propuestos, con su contexto, escalón y estado."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select ec.id, ec.concepto_id, coalesce(c.clave, ec.clave_propuesta) as clave,
                           coalesce(ec.descripcion, c.descripcion) as descripcion, c.descripcion as descripcion_catalogo,
                           ec.unidad, ec.toma, ec.ranura, ec.estado, ec.nivel_min, ec.nivel_max, ec.ubicacion, ec.alto_hasta_m, ec.autor_id,
                           (select max(v.version) from elemento_version v where v.fila_id = ec.id and v.estado = 'autorizada') as version,
                           exists (select 1 from elemento_version v where v.fila_id = ec.id and v.estado = 'pendiente') as con_propuesta
                      from elemento_concepto ec left join concepto c on c.id = ec.concepto_id
                     where ec.elemento_id = :e
                     order by coalesce(ec.nivel_min, 0), coalesce(ec.ubicacion, ''), ec.ranura, coalesce(ec.alto_hasta_m, 0),
                              lower(coalesce(c.clave, ec.clave_propuesta))
                    """
                ),
                {"e": str(elemento_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def concepto_por_contexto(self, elemento_id: UUID, fila_id: UUID) -> dict[str, Any] | None:
        for f in await self.conceptos_por_contexto(elemento_id):
            if f["id"] == fila_id:
                return f
        return None

    async def clave_de_concepto(self, concepto_id: UUID) -> str | None:
        fila = (await self._sesion.execute(text("select clave from concepto where id = :c"), {"c": str(concepto_id)})).first()
        return str(fila[0]) if fila else None

    async def concepto_id_de_clave(self, clave: str) -> UUID | None:
        """El id del concepto del catálogo de la organización con esa clave, o `None` si aún no está cargado."""
        fila = (
            await self._sesion.execute(text("select id from concepto where upper(clave) = upper(:k) limit 1"), {"k": clave})
        ).first()
        return UUID(str(fila[0])) if fila else None

    async def concepto_con_clave(self, clave: str) -> bool:
        return bool(
            (await self._sesion.execute(text("select 1 from concepto where upper(clave) = upper(:k)"), {"k": clave})).first()
        )

    async def agregar_concepto_por_contexto(
        self,
        *,
        elemento_id: UUID,
        concepto_id: UUID | None,
        clave_propuesta: str | None,
        descripcion: str | None,
        unidad: str,
        toma: dict[str, bool],
        nivel_min: int | None,
        nivel_max: int | None,
        ubicacion: str | None,
        alto_hasta_m: Any,
        estado: str,
        autor_id: UUID,
    ) -> UUID:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into elemento_concepto (org_id, elemento_id, concepto_id, clave_propuesta, descripcion, unidad, toma,
                                                   nivel_min, nivel_max, ubicacion, alto_hasta_m, estado, autor_id)
                    select e.org_id, e.id, cast(:c as uuid), :k, :d, :u, cast(:t as jsonb), :nmin, :nmax, :ub, :h, :s, :a
                      from elemento_parametrico e where e.id = :e
                    returning id
                    """
                ),
                {
                    "e": str(elemento_id), "c": str(concepto_id) if concepto_id else None, "k": clave_propuesta, "d": descripcion,
                    "u": unidad, "t": json.dumps(toma), "nmin": nivel_min, "nmax": nivel_max, "ub": ubicacion, "h": alto_hasta_m,
                    "s": estado, "a": str(autor_id),
                },
            )
        ).scalar_one()
        return UUID(str(fila))

    async def cambiar_descripcion_de_concepto(self, fila_id: UUID, descripcion: str | None) -> None:
        await self._sesion.execute(
            text("update elemento_concepto set descripcion = :d where id = :i"), {"d": descripcion, "i": str(fila_id)}
        )

    async def quitar_concepto_por_contexto(self, fila_id: UUID) -> None:
        await self._sesion.execute(text("delete from elemento_concepto where id = :i"), {"i": str(fila_id)})

    # --- Autorización (0130) ----------------------------------------------------------------------------------------

    async def fijar_estado_de_autorizacion(self, elemento_id: UUID, estado: str) -> None:
        await self._sesion.execute(
            text("update elemento_parametrico set estado_autorizacion = :s where id = :i"), {"s": estado, "i": str(elemento_id)}
        )

    async def enlazar_filas_propuestas(self, clave_provisional: str, concepto_id: UUID) -> int:
        """El concepto nuevo ya se dio de alta en el catálogo: todas las filas de elemento que lo proponían con esa clave provisional lo enlazan y dejan
        de ser propuestas."""
        r = await self._sesion.execute(
            text(
                "update elemento_concepto set concepto_id = :c, estado = 'autorizado', clave_propuesta = null "
                "where concepto_id is null and upper(clave_propuesta) = upper(:k)"
            ),
            {"c": str(concepto_id), "k": clave_provisional},
        )
        return int(r.rowcount or 0)  # type: ignore[attr-defined]

    async def quitar_filas_propuestas(self, clave_provisional: str) -> int:
        """Control de obra rechazó el concepto nuevo: las filas de elemento que lo proponían se quitan (no quedan propuestas colgadas)."""
        r = await self._sesion.execute(
            text("delete from elemento_concepto where concepto_id is null and upper(clave_propuesta) = upper(:k)"),
            {"k": clave_provisional},
        )
        return int(r.rowcount or 0)  # type: ignore[attr-defined]

    async def autorizar_concepto(self, fila_id: UUID, concepto_id: UUID) -> None:
        """El concepto nuevo ya existe en el catálogo: la fila lo enlaza y deja de ser una propuesta."""
        await self._sesion.execute(
            text(
                "update elemento_concepto set concepto_id = :c, estado = 'autorizado', clave_propuesta = null where id = :i"
            ),
            {"c": str(concepto_id), "i": str(fila_id)},
        )
