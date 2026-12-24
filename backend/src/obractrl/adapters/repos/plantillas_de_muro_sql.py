"""SQL de las plantillas de muro, el artefacto (migración 0133). RLS por organización."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.muro_plantilla import ErrorDePlantillaDeMuro

__all__ = ["RepositorioPlantillasDeMuroSQL"]

_COLUMNAS = """
    p.id, p.raiz_id, p.version, p.vigente, p.nombre, p.tipo, p.material, p.ubicacion, p.altura_m, p.partes, p.elementos, p.acabado, p.capas,
    p.validacion, p.propuso_id, u1.nombre as propuso_nombre, p.propuso_rol, p.validada_por, u2.nombre as validada_por_nombre,
    p.validada_en, p.created_at, p.updated_at, p.prototipo, p.planta, p.notas, p.por_confirmar, p.clave, p.clave_propuesta,
    p.unidad_id, au.clave as unidad, p.familia_id, af.nombre as familia,
    (select count(*) from trazo t where t.muro_plantilla_id = p.id) as trazos
"""
_DE = """
    from muro_plantilla p
    left join usuario u1 on u1.id = p.propuso_id
    left join usuario u2 on u2.id = p.validada_por
    left join artefacto_unidad au on au.id = p.unidad_id
    left join artefacto_familia af on af.id = p.familia_id
"""


class RepositorioPlantillasDeMuroSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def listar(self) -> list[dict[str, Any]]:
        """Las versiones vigentes de cada plantilla, por nombre."""
        filas = (
            await self._sesion.execute(text(f"select {_COLUMNAS} {_DE} where p.vigente order by lower(p.nombre)"))
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obtener(self, plantilla_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(f"select {_COLUMNAS} {_DE} where p.id = :i"), {"i": str(plantilla_id)})
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def versiones(self, raiz_id: UUID) -> list[dict[str, Any]]:
        """Todas las versiones de la plantilla, de la más nueva a la más vieja (los trazos ya medidos usan las anteriores)."""
        filas = (
            await self._sesion.execute(
                text(f"select {_COLUMNAS} {_DE} where p.raiz_id = :r order by p.version desc"), {"r": str(raiz_id)}
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def todas_las_versiones(self) -> list[dict[str, Any]]:
        """Lo mínimo de TODAS las versiones de todos los artefactos (para decir cuál se traza): una consulta, no una por artefacto."""
        filas = (
            await self._sesion.execute(
                text("select id, raiz_id, version, vigente, nombre, validacion, clave from muro_plantilla order by raiz_id, version desc")
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def _en_conflicto(self, error: IntegrityError, nombre: str) -> ErrorDePlantillaDeMuro:
        if "ux_muro_plantilla_nombre" in str(error.orig):
            return ErrorDePlantillaDeMuro(f"Ya hay una plantilla de muro llamada «{nombre}».")
        if "ux_muro_plantilla_clave" in str(error.orig):
            return ErrorDePlantillaDeMuro("Ya hay un artefacto con esa clave en el catálogo: la clave es única por organización.")
        return ErrorDePlantillaDeMuro("La plantilla choca con otra versión: vuelve a abrirla.")

    async def crear(self, *, plantilla_id: UUID, raiz_id: UUID, version: int, datos: dict[str, Any], autor_id: UUID, rol: str) -> None:
        """Inserta una plantilla (la versión 1 o una versión nueva). Nace por validar."""
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        """
                        insert into muro_plantilla (id, org_id, raiz_id, version, vigente, nombre, tipo, material, ubicacion, altura_m,
                                                    partes, elementos, acabado, capas, propuso_id, propuso_rol,
                                                    prototipo, planta, notas, por_confirmar, clave, clave_propuesta, unidad_id, familia_id)
                        select :id, app.current_org_id(), :raiz, :v, true, :nombre, :tipo, :material, :ubicacion, :altura,
                               cast(:partes as jsonb), cast(:elementos as jsonb), cast(:acabado as jsonb), cast(:capas as jsonb), :autor, :rol,
                               :prototipo, :planta, :notas, :por_confirmar, :clave, :clave_propuesta, :unidad_id, :familia_id
                        """
                    ),
                    self._valores(datos)
                    | {"id": str(plantilla_id), "raiz": str(raiz_id), "v": version, "autor": str(autor_id), "rol": rol},
                )
        except IntegrityError as e:
            raise await self._en_conflicto(e, datos["nombre"]) from e

    @staticmethod
    def _valores(datos: dict[str, Any]) -> dict[str, Any]:
        return {
            "nombre": datos["nombre"],
            "tipo": datos["tipo"],
            "material": datos["material"],
            "ubicacion": datos["ubicacion"],
            "altura": datos["altura_m"],
            "partes": json.dumps(datos["partes"]),
            "elementos": json.dumps(datos["elementos"]),
            "acabado": json.dumps(datos["acabado"]) if datos.get("acabado") is not None else None,
            "capas": json.dumps(datos["capas"]) if datos.get("capas") is not None else None,
            "prototipo": datos.get("prototipo"),
            "planta": datos.get("planta"),
            "notas": datos.get("notas"),
            "por_confirmar": bool(datos.get("por_confirmar")),
            "clave": datos.get("clave"),
            "clave_propuesta": datos.get("clave_propuesta"),
            "unidad_id": str(datos["unidad_id"]) if datos.get("unidad_id") else None,
            "familia_id": str(datos["familia_id"]) if datos.get("familia_id") else None,
        }

    async def reemplazar(self, plantilla_id: UUID, datos: dict[str, Any], *, autor_id: UUID, rol: str) -> None:
        """Edita en el lugar una plantilla aún por validar."""
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        """
                        update muro_plantilla set nombre = :nombre, tipo = :tipo, material = :material, ubicacion = :ubicacion,
                               altura_m = :altura, partes = cast(:partes as jsonb), elementos = cast(:elementos as jsonb),
                               acabado = cast(:acabado as jsonb), capas = cast(:capas as jsonb), propuso_id = :autor, propuso_rol = :rol,
                               prototipo = :prototipo, planta = :planta, notas = :notas, por_confirmar = :por_confirmar,
                               clave = :clave, clave_propuesta = :clave_propuesta, unidad_id = :unidad_id, familia_id = :familia_id
                         where id = :id
                        """
                    ),
                    self._valores(datos) | {"id": str(plantilla_id), "autor": str(autor_id), "rol": rol},
                )
        except IntegrityError as e:
            raise await self._en_conflicto(e, datos["nombre"]) from e

    async def fijar_catalogo(
        self, plantilla_id: UUID, *, clave: str | None, clave_propuesta: str | None, unidad_id: UUID | None, familia_id: UUID | None
    ) -> None:
        """Cambia solo la clave (y la propuesta), la unidad y la familia (datos de catálogo) de una versión, sin tocar su validación ni su receta."""
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        "update muro_plantilla set clave = :clave, clave_propuesta = :propuesta, unidad_id = :unidad, familia_id = :familia where id = :i"
                    ),
                    {
                        "i": str(plantilla_id), "clave": clave, "propuesta": clave_propuesta,
                        "unidad": str(unidad_id) if unidad_id else None, "familia": str(familia_id) if familia_id else None,
                    },
                )
        except IntegrityError as e:
            raise await self._en_conflicto(e, "") from e

    async def nivel_del_plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """La obra de la hoja de plano y el nivel al que pertenece (el nivel del catálogo, con su número); `None` si el plano no existe o está fuera
        de alcance. Un plano sin nivel de obra devuelve la obra y el nivel en `None`: lo que se traza en él no tiene nivel por hoja."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select p.id as plano_id, p.obra_id, nv.id as nivel_id, nv.clave as nivel_clave, nv.descripcion as nivel_descripcion,
                           app.numero_de_planta(p.obra_id, nv.id) as numero_de_nivel
                      from plano p
                      left join nivel_de_obra nd on nd.id = p.nivel_de_obra_id
                      left join nivel nv on nv.id = nd.nivel_id
                     where p.id = :p
                    """
                ),
                {"p": str(plano_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def conceptos_por_clave(self, claves: list[str]) -> dict[str, dict[str, Any]]:
        """La descripción y la unidad de cada concepto del catálogo, por clave en mayúsculas (los que no existen no salen)."""
        if not claves:
            return {}
        filas = (
            await self._sesion.execute(
                text(
                    "select upper(c.clave) as clave, c.descripcion, u.clave as unidad "
                    "from concepto c left join unidad u on u.id = c.unidad_id where upper(c.clave) = any(cast(:k as text[]))"
                ),
                {"k": [c.upper() for c in claves]},
            )
        ).mappings().all()
        return {str(f["clave"]): dict(f) for f in filas}

    async def precios_de_conceptos(self, obra_id: UUID | None, claves: list[str]) -> list[dict[str, Any]]:
        """En UNA consulta, para todas las claves: la ficha del concepto, el precio de su CPU vigente (sin variante, la última versión) y, con obra, una fila por
        cada partida (actividad) de la obra que lo mide, con su precio y su nivel (el propio o el del ancestro más cercano del árbol).
        Un trabajo extra del que solo se sabe el destajo guarda ese mismo número como total (0217): no es su precio completo, así que viaja sin precio."""
        if not claves:
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive c as (
                      select c.id, upper(c.clave) as clave, c.descripcion, u.clave as unidad
                        from concepto c left join unidad u on u.id = c.unidad_id
                       where upper(c.clave) = any(cast(:k as text[]))
                    ), subida as (
                      select a.id, a.concepto_id, a.cant_base,
                             case when a.extra and a.precio_unitario = a.precio_destajo then null else a.precio_unitario end as precio_unitario,
                             a.prototipo_nodo_id, pn.parent_id, coalesce(a.nivel_id, pn.nivel_id) as nivel_id
                        from actividad a join c on c.id = a.concepto_id
                        left join prototipo_nodo pn on pn.id = a.prototipo_nodo_id
                       where a.obra_id = cast(:o as uuid)
                      union all
                      select s.id, s.concepto_id, s.cant_base, s.precio_unitario, s.prototipo_nodo_id, p.parent_id, p.nivel_id
                        from subida s join prototipo_nodo p on p.id = s.parent_id
                       where s.nivel_id is null
                    ), partida as (
                      select distinct on (id) concepto_id, cant_base, precio_unitario, prototipo_nodo_id, nivel_id
                        from subida order by id, (nivel_id is null)
                    )
                    select c.clave, c.descripcion, c.unidad, k.precio_unitario as precio_de_catalogo,
                           pa.concepto_id is not null as hay_partida, pa.cant_base * pa.precio_unitario as presupuestado, pa.precio_unitario as precio_de_obra, pa.prototipo_nodo_id as nodo_id,
                           app.numero_de_planta(cast(:o as uuid), pa.nivel_id) as numero_de_nivel
                      from c
                      left join lateral (select precio_unitario from cpu where concepto_id = c.id and vigente and variante is null
                                          order by version desc limit 1) k on true
                      left join partida pa on pa.concepto_id = c.id
                    """
                ),
                {"k": [x.upper() for x in claves], "o": str(obra_id) if obra_id else None},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def retirar(self, plantilla_id: UUID) -> None:
        """La versión deja de ser la vigente (sigue existiendo para los trazos que la usan)."""
        await self._sesion.execute(text("update muro_plantilla set vigente = false where id = :i"), {"i": str(plantilla_id)})

    async def validar(self, plantilla_id: UUID, *, usuario_id: UUID) -> None:
        await self._sesion.execute(
            text("update muro_plantilla set validacion = 'validada', validada_por = :u, validada_en = now() where id = :i"),
            {"i": str(plantilla_id), "u": str(usuario_id)},
        )

    async def trazos_de_la_raiz(self, raiz_id: UUID) -> int:
        """Cuántos trazos usan alguna versión de la plantilla."""
        return int(
            (
                await self._sesion.execute(
                    text(
                        "select count(*) from trazo t join muro_plantilla p on p.id = t.muro_plantilla_id where p.raiz_id = :r"
                    ),
                    {"r": str(raiz_id)},
                )
            ).scalar_one()
        )

    async def obras_de_la_plantilla(self, plantilla_id: UUID) -> list[UUID]:
        """Las obras con trazos que usan esta versión de la plantilla (para rehacer lo que sus conceptos toman al editarla en el lugar)."""
        filas = (
            await self._sesion.execute(
                text(
                    "select distinct p.obra_id from trazo t join plano p on p.id = t.plano_id "
                    "where t.muro_plantilla_id = :i and t.hueco_de is null and not t.propuesta"
                ),
                {"i": str(plantilla_id)},
            )
        ).scalars().all()
        return [UUID(str(o)) for o in filas]

    async def eliminar_raiz(self, raiz_id: UUID) -> None:
        await self._sesion.execute(text("delete from muro_plantilla where raiz_id = :r"), {"r": str(raiz_id)})
