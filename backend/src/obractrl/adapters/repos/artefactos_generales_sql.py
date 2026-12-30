"""SQL del artefacto general (0231): la ficha con sus versiones y lo que lleva, lo colocado y lo que mide. RLS por organización y, lo colocado, por obra."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.artefacto_general import (
    TIPOS_DE_VANO_SIN_ARTEFACTO,
    ErrorDeArtefactoGeneral,
)

__all__ = ["RepositorioArtefactosGeneralesSQL"]

_COLUMNAS = """
    p.id, p.raiz_id, p.version, p.vigente, p.nombre, p.forma, p.clave, p.clave_propuesta, p.unidad_id, au.clave as unidad, p.familia_id,
    af.nombre as familia, p.rama, p.simbolo, p.tipos, p.validacion, p.propuso_id, u1.nombre as propuso_nombre, p.propuso_rol, p.validada_por,
    u2.nombre as validada_por_nombre, p.validada_en, p.created_at, p.updated_at,
    (select count(*) from artefacto_colocado ac where ac.artefacto_id = p.id) as colocados
"""
_DE = """
    from artefacto p
    left join usuario u1 on u1.id = p.propuso_id
    left join usuario u2 on u2.id = p.validada_por
    left join artefacto_unidad au on au.id = p.unidad_id
    left join artefacto_familia af on af.id = p.familia_id
"""


def _ids(ids: Sequence[Any]) -> list[str]:
    return [str(i) for i in ids]


class RepositorioArtefactosGeneralesSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **valores: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), valores)).mappings().all()]

    # -- La ficha ---------------------------------------------------------------------------------------------------------------------------------

    async def listar(self) -> list[dict[str, Any]]:
        return await self._filas(f"select {_COLUMNAS} {_DE} where p.vigente order by lower(p.nombre)")  # noqa: S608

    async def obra_visible(self, obra_id: UUID) -> bool:
        return bool(await self._filas("select 1 from obra where id = :o and app.obra_visible(id)", o=str(obra_id)))

    async def por_ids(self, ids: Sequence[Any]) -> list[dict[str, Any]]:
        if not ids:
            return []
        return await self._filas(f"select {_COLUMNAS} {_DE} where p.id = any(cast(:i as uuid[]))", i=_ids(ids))  # noqa: S608

    async def obtener(self, artefacto_id: UUID) -> dict[str, Any] | None:
        filas = await self.por_ids([artefacto_id])
        return filas[0] if filas else None

    async def versiones(self, raiz_id: UUID) -> list[dict[str, Any]]:
        return await self._filas(f"select {_COLUMNAS} {_DE} where p.raiz_id = :r order by p.version desc", r=str(raiz_id))  # noqa: S608

    async def todas_las_versiones(self) -> list[dict[str, Any]]:
        return await self._filas("select id, raiz_id, version, vigente, nombre, validacion, clave from artefacto order by raiz_id, version desc")

    async def elementos_de(self, ids: Sequence[Any]) -> dict[str, list[dict[str, Any]]]:
        """Lo que lleva cada versión, con sus equivalentes en orden: una consulta para todas."""
        if not ids:
            return {}
        filas = await self._filas(
            """
            select e.artefacto_id, e.uid, e.nombre, e.servicio, e.regla, e.cantidad, e.cada_m, e.con_extremos, e.lados, e.cara, e.lugar, e.va, e.tipos, e.recibe_recorridos,
                   ec.concepto_id, ec.etiqueta, ec.cubre_m, c.clave, c.descripcion, u.clave as unidad, c.estatus = 'activo' as activo
              from artefacto_elemento e
              left join artefacto_elemento_concepto ec on ec.elemento_id = e.id
              left join concepto c on c.id = ec.concepto_id
              left join unidad u on u.id = c.unidad_id
             where e.artefacto_id = any(cast(:i as uuid[]))
             order by e.artefacto_id, e.orden, e.uid, ec.orden
            """,
            i=_ids(ids),
        )
        salida: dict[str, list[dict[str, Any]]] = {}
        vistos: dict[tuple[str, str], dict[str, Any]] = {}
        for f in filas:
            llave = (str(f["artefacto_id"]), str(f["uid"]))
            elemento = vistos.get(llave)
            if elemento is None:
                elemento = vistos[llave] = {
                    k: f[k]
                    for k in ("uid", "nombre", "servicio", "regla", "cantidad", "cada_m", "con_extremos", "lados", "cara", "lugar", "va", "tipos", "recibe_recorridos")
                } | {"conceptos": []}
                salida.setdefault(llave[0], []).append(elemento)
            if f["concepto_id"] is not None:
                elemento["conceptos"].append({k: f[k] for k in ("concepto_id", "etiqueta", "cubre_m", "clave", "descripcion", "unidad", "activo")})
        return salida

    async def conceptos(self, ids: Sequence[Any]) -> dict[str, dict[str, Any]]:
        """La ficha de catálogo de cada concepto pedido, por id."""
        filas = await self._filas(
            "select c.id, c.clave, c.descripcion, u.clave as unidad, c.estatus = 'activo' as activo, c.tipo::text as tipo "
            "from concepto c left join unidad u on u.id = c.unidad_id where c.id = any(cast(:i as uuid[]))",
            i=_ids(ids),
        )
        return {str(f["id"]): f for f in filas}

    async def hechos_de_conceptos(self, ids: Sequence[Any]) -> list[dict[str, Any]]:
        """Para avisar antes de validar: si tiene precio (en el catálogo o en alguna obra), si está en solicitud y si algún presupuesto lo lleva."""
        return await self._filas(
            """
            select c.id,
                   exists (select 1 from cpu k where k.concepto_id = c.id and k.vigente)
                     or exists (select 1 from actividad a where a.concepto_id = c.id and a.precio_unitario > 0) as con_precio,
                   coalesce(c.datos_catalogo->>'clave_provisional' = 'true', false)
                     or exists (select 1 from solicitud_precio s where s.concepto_id = c.id and s.estado = 'pendiente') as en_solicitud,
                   exists (select 1 from actividad a where a.concepto_id = c.id) as en_algun_presupuesto
              from concepto c where c.id = any(cast(:i as uuid[]))
            """,
            i=_ids(ids),
        )

    def _en_conflicto(self, error: IntegrityError, nombre: str) -> ErrorDeArtefactoGeneral:
        motivo = str(error.orig)
        if "ux_artefacto_nombre" in motivo:
            return ErrorDeArtefactoGeneral(f"Ya hay un artefacto llamado «{nombre}».")
        if "ux_artefacto_clave" in motivo:
            return ErrorDeArtefactoGeneral("Ya hay un artefacto con esa clave en el catálogo: la clave es única por organización.")
        return ErrorDeArtefactoGeneral("El artefacto choca con otra versión: vuelve a abrirlo.")

    @staticmethod
    def _valores(datos: dict[str, Any]) -> dict[str, Any]:
        return {
            **{k: datos.get(k) for k in ("nombre", "forma", "clave", "clave_propuesta", "rama", "simbolo")},
            "unidad_id": str(datos["unidad_id"]) if datos.get("unidad_id") else None,
            "familia_id": str(datos["familia_id"]) if datos.get("familia_id") else None,
            "tipos": json.dumps(datos.get("tipos") or []),
        }

    async def _escribir_elementos(self, artefacto_id: UUID, elementos: Sequence[dict[str, Any]]) -> None:
        if not elementos:
            return
        await self._sesion.execute(
            text(
                """
                with e as (
                  insert into artefacto_elemento (org_id, artefacto_id, uid, orden, nombre, servicio, regla, cantidad, cada_m, con_extremos, lados, lugar, va, tipos,
                                                  recibe_recorridos, cara)
                  select app.current_org_id(), :a, x->>'uid', (x->>'orden')::int, x->>'nombre', x->>'servicio', x->>'regla', (x->>'cantidad')::numeric,
                         (x->>'cada_m')::numeric, (x->>'con_extremos')::boolean, (x->>'lados')::smallint, x->>'lugar', (x->>'va')::boolean,
                         case when jsonb_typeof(x->'tipos') = 'array' then array(select jsonb_array_elements_text(x->'tipos')) end,
                         coalesce((x->>'recibe_recorridos')::boolean, false), x->>'cara'
                    from jsonb_array_elements(cast(:e as jsonb)) x
                  returning id, uid
                )
                insert into artefacto_elemento_concepto (org_id, elemento_id, concepto_id, orden, etiqueta, cubre_m)
                select app.current_org_id(), e.id, (c->>'concepto_id')::uuid, n::int, c->>'etiqueta', (c->>'cubre_m')::numeric
                  from jsonb_array_elements(cast(:e as jsonb)) x
                  join e on e.uid = x->>'uid'
                  cross join lateral jsonb_array_elements(x->'conceptos') with ordinality as q(c, n)
                """
            ),
            {"a": str(artefacto_id), "e": json.dumps([{**e, "orden": i} for i, e in enumerate(elementos)], default=str)},
        )

    async def crear(self, *, artefacto_id: UUID, raiz_id: UUID, version: int, datos: dict[str, Any], autor_id: UUID, rol: str) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        """
                        insert into artefacto (id, org_id, raiz_id, version, vigente, nombre, forma, clave, clave_propuesta, unidad_id, familia_id,
                                               rama, simbolo, tipos, propuso_id, propuso_rol)
                        values (:id, app.current_org_id(), :raiz, :v, true, :nombre, :forma, :clave, :clave_propuesta, :unidad_id, :familia_id,
                                :rama, :simbolo, cast(:tipos as jsonb), :autor, :rol)
                        """
                    ),
                    self._valores(datos) | {"id": str(artefacto_id), "raiz": str(raiz_id), "v": version, "autor": str(autor_id), "rol": rol},
                )
                await self._escribir_elementos(artefacto_id, datos["elementos"])
        except IntegrityError as e:
            raise self._en_conflicto(e, datos["nombre"]) from e

    async def reemplazar(self, artefacto_id: UUID, datos: dict[str, Any], *, autor_id: UUID, rol: str) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        """
                        update artefacto set nombre = :nombre, forma = :forma, clave = :clave, clave_propuesta = :clave_propuesta, unidad_id = :unidad_id,
                               familia_id = :familia_id, rama = :rama, simbolo = :simbolo, tipos = cast(:tipos as jsonb), propuso_id = :autor, propuso_rol = :rol
                         where id = :id
                        """
                    ),
                    self._valores(datos) | {"id": str(artefacto_id), "autor": str(autor_id), "rol": rol},
                )
                await self._sesion.execute(text("delete from artefacto_elemento where artefacto_id = :a"), {"a": str(artefacto_id)})
                await self._escribir_elementos(artefacto_id, datos["elementos"])
        except IntegrityError as e:
            raise self._en_conflicto(e, datos["nombre"]) from e

    async def fijar_catalogo(self, artefacto_id: UUID, *, clave: str | None, clave_propuesta: str | None, unidad_id: Any, familia_id: Any) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text("update artefacto set clave = :clave, clave_propuesta = :propuesta, unidad_id = :unidad, familia_id = :familia where id = :i"),
                    {
                        "i": str(artefacto_id), "clave": clave, "propuesta": clave_propuesta,
                        "unidad": str(unidad_id) if unidad_id else None, "familia": str(familia_id) if familia_id else None,
                    },
                )
        except IntegrityError as e:
            raise self._en_conflicto(e, "") from e

    async def retirar(self, artefacto_id: UUID) -> None:
        await self._sesion.execute(text("update artefacto set vigente = false where id = :i"), {"i": str(artefacto_id)})

    async def claves_en_uso(self) -> list[dict[str, Any]]:
        """Las claves definitivas que ya tienen dueño: de los artefactos generales y de los muros."""
        return await self._filas(
            "select clave, nombre, raiz_id from artefacto where vigente and clave is not null "
            "union all select clave, nombre, raiz_id from muro_plantilla where vigente and nullif(clave, '') is not null"
        )

    async def validar(self, artefacto_id: UUID, *, usuario_id: UUID) -> None:
        await self._sesion.execute(
            text("update artefacto set validacion = 'validada', validada_por = :u, validada_en = now() where id = :i"),
            {"i": str(artefacto_id), "u": str(usuario_id)},
        )

    async def colocados_de_la_raiz(self, raiz_id: UUID) -> int:
        """Cuántos puestos en planos usan alguna versión. Los de obras que no ves también cuentan: la llave no deja borrarlos."""
        return int(
            (
                await self._sesion.execute(
                    text("select count(*) from artefacto_colocado ac join artefacto a on a.id = ac.artefacto_id where a.raiz_id = :r"), {"r": str(raiz_id)}
                )
            ).scalar_one()
        )

    async def eliminar_raiz(self, raiz_id: UUID) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(text("delete from artefacto where raiz_id = :r"), {"r": str(raiz_id)})
        except IntegrityError as e:
            raise ErrorDeArtefactoGeneral("Está puesto en algún plano: no se borra.") from e

    async def obras_con_el_artefacto(self, artefacto_id: UUID) -> list[UUID]:
        filas = await self._filas("select distinct obra_id from artefacto_colocado where artefacto_id = :a", a=str(artefacto_id))
        return [UUID(str(f["obra_id"])) for f in filas]

    # -- El artefacto de cada tipo de vano (A3) -------------------------------------------------------------------------------------------------

    async def tipo_del_vano(self, vano_id: UUID) -> dict[str, Any] | None:
        """La obra de un vano y el artefacto que lleva su tipo (``artefacto_raiz_id``, vacío si ninguno o si es un castillo)."""
        filas = await self._filas(
            """
            select v.id, p.obra_id, v.clave, case when v.tipo <> 'castillo' then vv.artefacto_raiz_id end as artefacto_raiz_id
              from vano v
              join trazo t on t.id = v.trazo_id
              join plano p on p.id = t.plano_id
              left join vano_version vv on vv.id = v.version_id
             where v.id = :v
            """,
            v=str(vano_id),
        )
        return filas[0] if filas else None

    async def vanos_sin_artefacto(self, obra_id: UUID, ids: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        """Las puertas y ventanas de la obra que no llevan artefacto y cuyo tipo sí trae uno."""
        return await self._filas(
            """
            select v.id, v.clave, vv.artefacto_raiz_id
              from vano v
              join muro_tramo mt on mt.trazo_id = v.trazo_id
              join trazo t on t.id = v.trazo_id and t.hueco_de is null and not t.propuesta
              join plano p on p.id = t.plano_id
              join vano_version vv on vv.id = v.version_id
             where p.obra_id = :o and v.tipo <> 'castillo' and vv.artefacto_raiz_id is not null
               and (cast(:i as uuid[]) is null or v.id = any(cast(:i as uuid[])))
               and not exists (select 1 from artefacto_colocado ac where ac.vano_id = v.id)
             order by v.created_at, v.id
            """,
            o=str(obra_id), i=_ids(ids) if ids is not None else None,
        )

    async def colocados_en_vanos(self, obra_id: UUID, vano_ids: Sequence[Any]) -> list[dict[str, Any]]:
        return await self._filas(
            "select id, vano_id from artefacto_colocado where obra_id = :o and vano_id = any(cast(:v as uuid[]))", o=str(obra_id), v=_ids(vano_ids)
        )

    async def asignar_a_los_tipos_sin_artefacto(self, raiz_id: UUID) -> int:
        """Los tipos de vano que no llevan artefacto toman este; los castillos, domos y canceles de baño no llevan ninguno."""
        filas = await self._filas(
            "update vano_version set artefacto_raiz_id = :r where artefacto_raiz_id is null and tipo::text <> all(cast(:sin as text[])) returning id",
            r=str(raiz_id), sin=list(TIPOS_DE_VANO_SIN_ARTEFACTO),
        )
        return len(filas)

    # -- Lo colocado ------------------------------------------------------------------------------------------------------------------------------

    async def medidos(self, obra_id: UUID, cosa_id: UUID | None = None, ids: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        """Lo colocado en la obra con lo que mide, en una consulta. Con ``cosa_id`` (su trazo o su puerta) o ``ids``, solo eso y, si es un tramo de una línea que
        se cuenta por su largo, la línea completa. La geometría de cada trazo se calcula una vez."""
        return await self._filas(
            """
            with puestos as materialized (
              select ac.id, ac.artefacto_id, ac.trazo_id, ac.vano_id, ac.tipo, ac.espacio_id, ac.opciones, ac.subida_m, a.raiz_id, a.version,
                     coalesce(ac.trazo_id, v.trazo_id) as en_trazo, v.ancho_m, v.alto_m, v.piezas, v.llega_al_piso
                from artefacto_colocado ac
                join artefacto a on a.id = ac.artefacto_id
                left join vano v on v.id = ac.vano_id
               where ac.obra_id = :o
            ), largos as materialized (
              select distinct a.raiz_id from artefacto a join artefacto_elemento e on e.artefacto_id = a.id
               where e.regla = 'por_largo' and a.id in (select artefacto_id from puestos)
            ), hojas as materialized (
              select c.*, p.id as plano_id, coalesce(p.nivel_de_obra_id, p.id) as planta, c.raiz_id in (select raiz_id from largos) as de_linea
                from puestos c join trazo t on t.id = c.en_trazo join plano p on p.id = t.plano_id
               where t.hueco_de is null and not t.propuesta
            ), pedidos as materialized (
              select * from hojas h
               where (cast(:c as uuid) is null or h.trazo_id = cast(:c as uuid) or h.vano_id = cast(:c as uuid) or h.id = cast(:c as uuid))
                 and (cast(:i as uuid[]) is null or h.id = any(cast(:i as uuid[])))
            ), cosas as materialized (
              select * from pedidos
              union
              select h.* from hojas h join pedidos p on p.de_linea and h.raiz_id = p.raiz_id and h.planta = p.planta and h.tipo is not distinct from p.tipo
            ), medidas as materialized (
              select t.id, app.geometria_efectiva(t.id, t.geometria) as g, p.escala_m_por_unidad as e, coalesce(t.pendiente_pct, 0) / 100 as s
                from trazo t join plano p on p.id = t.plano_id
               where t.id in (select en_trazo from cosas)
            )
            select c.id, c.artefacto_id, c.trazo_id, c.vano_id, c.en_trazo, c.tipo, c.espacio_id, c.opciones, c.ancho_m, c.alto_m, c.piezas, c.llega_al_piso, c.subida_m,
                   c.raiz_id, c.version, c.planta, c.plano_id, c.de_linea,
                   ST_Length(m.g) * m.e * sqrt(1 + m.s * m.s) as largo_m, ST_Area(m.g) * m.e * m.e as area_m2, ST_Perimeter(m.g) * m.e as perimetro_m
              from cosas c join medidas m on m.id = c.en_trazo
             order by c.artefacto_id, c.id
            """,
            o=str(obra_id), c=str(cosa_id) if cosa_id else None, i=_ids(ids) if ids is not None else None,
        )

    async def colocados(self, *, obra_id: UUID | None = None, plano_id: UUID | None = None, ids: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        return await self._filas(
            """
            select ac.id, ac.obra_id, ac.trazo_id, ac.vano_id, coalesce(ac.trazo_id, v.trazo_id) as en_trazo, t.plano_id, ac.artefacto_id, a.raiz_id,
                   a.version, ac.tipo, ac.espacio_id, ac.opciones, ac.giro_grados, ac.subida_m
              from artefacto_colocado ac
              join artefacto a on a.id = ac.artefacto_id
              left join vano v on v.id = ac.vano_id
              join trazo t on t.id = coalesce(ac.trazo_id, v.trazo_id)
             where (cast(:o as uuid) is null or ac.obra_id = cast(:o as uuid)) and (cast(:p as uuid) is null or t.plano_id = cast(:p as uuid))
               and (cast(:i as uuid[]) is null or ac.id = any(cast(:i as uuid[])))
             order by ac.created_at, ac.id
            """,
            o=str(obra_id) if obra_id else None, p=str(plano_id) if plano_id else None, i=_ids(ids) if ids is not None else None,
        )

    async def colocado_en(self, *, trazo_id: UUID | None = None, vano_id: UUID | None = None, colocado_id: UUID | None = None) -> dict[str, Any] | None:
        filas = await self._filas(
            """
            select ac.id, ac.obra_id, ac.trazo_id, ac.vano_id, coalesce(ac.trazo_id, v.trazo_id) as en_trazo, t.plano_id, ac.artefacto_id, a.raiz_id,
                   a.version, ac.tipo, ac.espacio_id, ac.opciones, ac.giro_grados, ac.subida_m
              from artefacto_colocado ac
              join artefacto a on a.id = ac.artefacto_id
              left join vano v on v.id = ac.vano_id
              join trazo t on t.id = coalesce(ac.trazo_id, v.trazo_id)
             where ac.trazo_id = cast(:t as uuid) or ac.vano_id = cast(:v as uuid) or ac.id = cast(:i as uuid)
            """,
            t=str(trazo_id) if trazo_id else None, v=str(vano_id) if vano_id else None, i=str(colocado_id) if colocado_id else None,
        )
        return filas[0] if filas else None

    async def motivos_de_las_geometrias(self, wkts: Sequence[str]) -> list[tuple[str | None, str | None]]:
        """Por cada WKT y en una sola consulta: su tipo y por qué no sirve para medir. Uno que ni siquiera se lee aborta la consulta: solo entonces se
        leen uno por uno, para decir cuál fue."""
        sql = """
            select ST_GeometryType(g) as tipo,
                   case when ST_IsEmpty(g) then 'La geometría está vacía.' when not ST_IsValid(g) then 'La geometría es inválida: ' || ST_IsValidReason(g) || '.' end as motivo
              from (select ST_GeomFromText(w, 0) as g, n from unnest(cast(:w as text[])) with ordinality as x(w, n)) s
             order by n
        """
        try:
            async with self._sesion.begin_nested():
                return [(f["tipo"], f["motivo"]) for f in await self._filas(sql, w=list(wkts))]
        except DBAPIError:
            if len(wkts) == 1:
                return [(None, "No es una geometría WKT válida (revisa que tenga los puntos que su forma exige).")]
            return [(await self.motivos_de_las_geometrias([w]))[0] for w in wkts]

    async def crear_trazos(self, plano_id: UUID, trazos: Sequence[tuple[UUID, str]], *, version_plano: int, fuente: str, autor_id: UUID) -> None:
        """Los trazos de varios artefactos, en una sola sentencia."""
        await self._sesion.execute(
            text(
                """
                insert into trazo (id, org_id, plano_id, version_plano, geometria, fuente, autor_id)
                select (x->>'id')::uuid, app.current_org_id(), :p, :v, ST_GeomFromText(x->>'wkt', 0), cast(:f as fuente_trazo), :u
                  from jsonb_array_elements(cast(:t as jsonb)) x
                """
            ),
            {"p": str(plano_id), "v": version_plano, "f": fuente, "u": str(autor_id), "t": json.dumps([{"id": str(i), "wkt": w} for i, w in trazos])},
        )

    async def colocar(self, obra_id: UUID, filas: Sequence[dict[str, Any]], *, autor_id: UUID) -> list[UUID]:
        nuevas = await self._filas(
            """
            insert into artefacto_colocado (id, org_id, obra_id, trazo_id, vano_id, artefacto_id, tipo, espacio_id, opciones, giro_grados, subida_m, autor_id)
            select (x->>'id')::uuid, app.current_org_id(), :o, (x->>'trazo_id')::uuid, (x->>'vano_id')::uuid, (x->>'artefacto_id')::uuid, x->>'tipo',
                   (x->>'espacio_id')::uuid, coalesce(x->'opciones', '{}'::jsonb), coalesce((x->>'giro_grados')::numeric, 0), coalesce((x->>'subida_m')::numeric, 0), :u
              from jsonb_array_elements(cast(:f as jsonb)) x
            returning id
            """,
            o=str(obra_id), u=str(autor_id), f=json.dumps(list(filas), default=str),
        )
        return [f["id"] for f in nuevas]

    async def tramos_de_sus_lineas(self, ids: Sequence[Any]) -> list[dict[str, Any]]:
        """De los colocados que son tramo de una línea (se cuentan por su largo), todos los tramos de su línea: mismo artefacto y tipo en la misma planta."""
        return await self._filas(
            """
            with puestos as materialized (
              select ac.artefacto_id, ac.obra_id, ac.tipo, ac.trazo_id from artefacto_colocado ac where ac.id = any(cast(:i as uuid[]))
            ), mios as materialized (
              select distinct a.raiz_id, u.obra_id, u.tipo, coalesce(p.nivel_de_obra_id, p.id) as planta
                from puestos u
                join artefacto a on a.id = u.artefacto_id and a.forma = 'linea'
                join trazo t on t.id = u.trazo_id
                join plano p on p.id = t.plano_id
            )
            select ac.id, ac.artefacto_id, ac.opciones, a.raiz_id, a.version, ac.tipo, m.planta
              from mios m
              join artefacto a on a.raiz_id = m.raiz_id
              join artefacto_colocado ac on ac.artefacto_id = a.id and ac.obra_id = m.obra_id and ac.tipo is not distinct from m.tipo
              join trazo t on t.id = ac.trazo_id
              join plano p on p.id = t.plano_id and coalesce(p.nivel_de_obra_id, p.id) = m.planta
             where not t.propuesta and t.hueco_de is null
             order by ac.id
            """,
            i=_ids(ids),
        )

    async def cambiar_opciones(self, filas: Sequence[tuple[Any, dict[str, Any]]]) -> None:
        if not filas:
            return
        await self._sesion.execute(
            text(
                "update artefacto_colocado c set opciones = x.opciones from jsonb_to_recordset(cast(:f as jsonb)) as x(id uuid, opciones jsonb) "
                "where c.id = x.id"
            ),
            {"f": json.dumps([{"id": str(i), "opciones": o} for i, o in filas])},
        )

    async def cambiar_colocado(
        self, colocado_id: UUID, *, artefacto_id: Any, tipo: str | None, espacio_id: Any, opciones: dict[str, Any], giro_grados: Any = None,
        subida_m: Any = None,
    ) -> None:
        await self._sesion.execute(
            text(
                "update artefacto_colocado set artefacto_id = :a, tipo = :t, espacio_id = :e, opciones = cast(:op as jsonb), "
                "giro_grados = coalesce(cast(:g as numeric), giro_grados), subida_m = coalesce(cast(:s as numeric), subida_m) where id = :i"
            ),
            {
                "i": str(colocado_id), "a": str(artefacto_id), "t": tipo, "e": str(espacio_id) if espacio_id else None, "op": json.dumps(opciones),
                "g": giro_grados, "s": subida_m,
            },
        )

    async def quitar(self, colocado_id: UUID) -> None:
        await self._sesion.execute(text("delete from artefacto_colocado where id = :i"), {"i": str(colocado_id)})

    async def colocados_de_versiones_viejas(self, obra_id: UUID, raiz_id: UUID, a_la_version: UUID) -> list[dict[str, Any]]:
        return await self._filas(
            "select ac.id, ac.tipo, ac.espacio_id, ac.opciones, ac.trazo_id from artefacto_colocado ac join artefacto a on a.id = ac.artefacto_id "
            "where ac.obra_id = :o and a.raiz_id = :r and ac.artefacto_id <> :n and a.version < (select version from artefacto where id = :n)",
            o=str(obra_id), r=str(raiz_id), n=str(a_la_version),
        )

    # -- Sobre qué se pone ------------------------------------------------------------------------------------------------------------------------

    async def trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """Lo que decide si un trazo puede llevar artefacto: ``que_es`` dice qué es ya, si ya cuenta por otro lado."""
        filas = await self._filas(
            """
            select t.id, t.plano_id, p.obra_id, ST_GeometryType(t.geometria) as geometria, p.escala_m_por_unidad as escala,
                   coalesce(
                     (select 'un recorrido eléctrico' from instalacion_electrica_zona i where i.trazo_id = t.id and i.elemento_clave like 'REC-%' limit 1),
                     (select 'un recorrido de agua o drenaje' from instalacion_hidrosanitaria_zona i where i.trazo_id = t.id and i.elemento_clave like 'REC-%' limit 1),
                     (select 'un recorrido de gas' from instalacion_gas_zona i where i.trazo_id = t.id and i.elemento_clave like 'REC-%' limit 1),
                     case
                       when t.hueco_de is not null then 'un hueco'
                       when t.propuesta then 'una propuesta sin aceptar'
                       when t.grosor_m is not null or t.muro_plantilla_id is not null or exists (select 1 from muro_tramo x where x.trazo_id = t.id) then 'un muro'
                       when t.revestimiento_de is not null then 'un revestimiento'
                       when t.elemento_parametrico_id is not null then 'un elemento'
                       when t.losa_zona_id is not null then 'una losa'
                       when t.domo_id is not null then 'un domo'
                       when exists (select 1 from muro_concreto_zona x where x.trazo_id = t.id) then 'un muro de concreto'
                       when exists (select 1 from cimiento_zona x where x.trazo_id = t.id) then 'un cimiento'
                       when exists (select 1 from zapata_corrida_zona x where x.trazo_id = t.id) then 'una zapata corrida'
                       when exists (select 1 from relleno_zona x where x.trazo_id = t.id)
                         or exists (select 1 from relleno_bajada x where x.trazo_id = t.id or x.linea_trazo_id = t.id) then 'un relleno'
                       when exists (select 1 from escalera_zona x where x.trazo_id = t.id)
                         or exists (select 1 from escalera_descanso x where x.trazo_id = t.id) then 'una escalera'
                       when exists (select 1 from losa_elemento x where x.trazo_id = t.id) then 'un elemento de la losa'
                       when exists (select 1 from origen_de_instalacion x where x.trazo_id = t.id) then 'el origen de una instalación'
                       when t.medicion_id is not null then 'parte de una medición'
                     end
                   ) as que_es,
                   salida.elemento_clave as salida_clave, salida.aparato as salida_aparato
              from trazo t join plano p on p.id = t.plano_id
              left join lateral (
                select elemento_clave, aparato from instalacion_electrica_zona i where i.trazo_id = t.id and i.elemento_clave like 'SAL-%'
                union all select elemento_clave, aparato from instalacion_hidrosanitaria_zona i where i.trazo_id = t.id and i.elemento_clave like 'SAL-%'
                union all select elemento_clave, aparato from instalacion_gas_zona i where i.trazo_id = t.id and i.elemento_clave like 'SAL-%'
                limit 1
              ) salida on true
             where t.id = :t
            """,
            t=str(trazo_id),
        )
        return filas[0] if filas else None

    async def quitar_recorrido_de_agua(self, trazo_id: UUID) -> None:
        """La línea dibujada deja de ser un recorrido de agua o drenaje (su unión con la salida se borra sola). El trazo se queda."""
        await self._sesion.execute(
            text("delete from instalacion_hidrosanitaria_zona where trazo_id = :t and elemento_clave like 'REC-%'"), {"t": str(trazo_id)}
        )

    async def enlaces_del_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Los enlaces vigentes del trazo, con el nombre de su partida."""
        return await self._filas(
            """
            select e.id, e.tipo_nodo::text as tipo_nodo, e.actividad_id, e.prototipo_nodo_id, e.matriz_concepto_id, coalesce(a.descripcion, pn.nombre) as partida
              from enlace_cuantificacion e
              left join actividad a on a.id = e.actividad_id
              left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
             where e.trazo_id = :t and e.vigente order by e.created_at, e.id
            """,
            t=str(trazo_id),
        )

    async def vano(self, vano_id: UUID) -> dict[str, Any] | None:
        filas = await self._filas(
            "select v.id, v.trazo_id, v.ancho_m, v.alto_m, v.piezas, t.plano_id, p.obra_id from vano v "
            "join trazo t on t.id = v.trazo_id join plano p on p.id = t.plano_id where v.id = :v",
            v=str(vano_id),
        )
        return filas[0] if filas else None

    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        filas = await self._filas(
            """
            select p.id, p.obra_id, p.version, p.escala_m_por_unidad as escala,
                   (select nd.id from nivel_de_obra nd where nd.id = p.nivel_de_obra_id) as planta_id
              from plano p where p.id = :p
            """,
            p=str(plano_id),
        )
        return filas[0] if filas else None

    async def espacios_de(self, trazo_ids: Sequence[Any]) -> dict[str, str]:
        """El espacio dibujado de la hoja donde cae cada trazo (su punto o su centro), solo si es uno."""
        filas = await self._filas(
            """
            with centros as materialized (
              select id, plano_id, ST_Centroid(geometria) as g from trazo where id = any(cast(:t as uuid[]))
            ), cuartos as materialized (
              select e.id, e.plano_id, ST_MakeValid(coalesce(e.geometria_pano, e.geometria_ejes)) as g
                from espacio e
               where e.plano_id in (select plano_id from centros)
            )
            select t.id, min(c.id::text) as espacio_id
              from centros t join cuartos c on c.plano_id = t.plano_id and ST_Contains(c.g, t.g)
             group by t.id having count(*) = 1
            """,
            t=_ids(trazo_ids),
        )
        return {str(f["id"]): f["espacio_id"] for f in filas}

    async def espacio_de_la_obra(self, obra_id: UUID, espacio_ids: Sequence[Any]) -> bool:
        pedidos = set(_ids(espacio_ids))
        filas = await self._filas("select id from espacio where obra_id = :o and id = any(cast(:i as uuid[]))", o=str(obra_id), i=list(pedidos))
        return len(filas) == len(pedidos)

    # -- Desde una rama del presupuesto ------------------------------------------------------------------------------------------------------------

    async def ramas(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Cada rama del árbol de la obra con los conceptos con actividad que cuelgan de ella (a cualquier profundidad) y cuánto lleva cada uno."""
        return await self._filas(
            """
            with recursive sube as (
              select n.id as hoja, n.parent_id as rama, a.concepto_id, a.cant_base as cantidad, a.precio_unitario, n.orden,
                     coalesce(nullif(btrim(a.descripcion), ''), n.nombre) as partida
                from actividad a join prototipo_nodo n on n.id = a.prototipo_nodo_id
               where a.obra_id = :o and a.concepto_id is not null
              union all
              select s.hoja, p.parent_id, s.concepto_id, s.cantidad, s.precio_unitario, s.orden, s.partida
                from sube s join prototipo_nodo p on p.id = s.rama where p.parent_id is not null
            )
            select r.id, r.nombre, r.parent_id, s.concepto_id, c.clave, c.descripcion, u.clave as unidad, sum(s.cantidad) as cantidad,
                   sum(s.cantidad * s.precio_unitario) as importe, min(s.orden) as orden, r.orden as orden_de_la_rama,
                   (array_agg(s.partida order by s.orden, s.hoja))[1] as partida
              from sube s
              join prototipo_nodo r on r.id = s.rama
              join concepto c on c.id = s.concepto_id and c.estatus = 'activo'
              left join unidad u on u.id = c.unidad_id
             group by r.id, r.nombre, r.parent_id, s.concepto_id, c.clave, c.descripcion, u.clave, r.orden
             order by r.orden, r.id, min(s.orden), c.clave
            """,
            o=str(obra_id),
        )
