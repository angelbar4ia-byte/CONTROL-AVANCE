"""SQL del catálogo de versiones de vano (migración 0117). RLS por organización."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.carpinteria import (
    TIPOS_DE_PIEZA,
    versiones_de_partida,
)

__all__ = ["CONCEPTO_DE_PARTIDA", "PREFIJO_DEL_TIPO", "VERSIONES_DE_PARTIDA", "RepositorioVanosVersionSQL"]

PREFIJO_DEL_TIPO = {"puerta": "P", "ventana": "V", "cancel": "C", "arco": "A", "paso": "PS", "castillo": "K"} | {t: p.prefijo for t, p in TIPOS_DE_PIEZA.items() if t != "ventana"}
"""El prefijo de la clave de cada tipo de catálogo: P-01, V-01, C-01…; y, desde la 2.6, VT-01 (ventanal), CA-01 (cancel de acceso), CB-01 (cancel de baño) y D-01 (domo)."""

# Las versiones con que nace el catálogo de una organización (las del mockup).
VERSIONES_DE_PARTIDA: tuple[tuple[str, str, str, str, str], ...] = (
    ("puerta", "P-01", "0.9", "2.1", "0"),
    ("puerta", "P-02", "1", "2.1", "0"),
    ("puerta", "P-03", "0.7", "2.1", "0"),
    ("ventana", "V-01", "1.2", "1.2", "0.9"),
    ("ventana", "V-02", "1.5", "1.2", "1"),
    ("cancel", "C-01", "1.5", "2.1", "0"),
    ("arco", "A-01", "1", "2.1", "0"),
    ("paso", "PS-01", "0.9", "2.1", "0"),
    ("castillo", "K-01", "0.15", "3", "0"),  # alto = altura_estandar (3.00 m); un castillo sube lo alto del muro al colocarse
    # Fase 2.6: ventanas, ventanales y canceles de fachada, canceles de acceso corredizos, canceles de baño y domos (el «alto» del domo es su largo en planta).
    *((v.tipo, v.clave, v.ancho_m, v.alto_m, v.antepecho_m) for v in versiones_de_partida()),
)

CONCEPTO_DE_PARTIDA = {"P-01": "CAR-02010", "P-02": "CAR-02010", "P-03": "CAR-02020"}
"""Los conceptos por pieza que el catálogo semilla sí trae: las puertas de intercomunicación (CAR-02010, y la de baño CAR-02020). El catálogo NO trae una ventana por pieza (solo
«Cancelería» por modelo de casa): se propone por la bandeja de conceptos nuevos (fase 1.4) y no se inventa ninguna clave."""

# El tipo con su concepto por pieza: el que se le puso o, si propuso uno nuevo por la bandeja y ya se autorizó, el que se dio de alta.
_SELECT = """
    select vv.id, vv.tipo, vv.clave, vv.ancho_m, vv.alto_m, vv.antepecho_m, vv.jambas, vv.como_abre, vv.propuesta_clave, vv.propuesta_subcontrato_clave, vv.artefacto_raiz_id,
           cc.id as concepto_id, cc.clave as concepto_clave, cc.descripcion as concepto_descripcion, uc.clave as concepto_unidad,
           (select p.estado from propuesta_de_estructura p
             where vv.propuesta_clave is not null and p.org_id = vv.org_id and upper(p.concepto_clave) = upper(vv.propuesta_clave) and p.clase = 'concepto_nuevo'
             order by (p.estado = 'autorizada') desc, p.propuesto_en desc limit 1) as propuesta_estado,
           cs.id as concepto_subcontrato_id, cs.clave as subcontrato_clave, cs.descripcion as subcontrato_descripcion, us.clave as subcontrato_unidad,
           (select p.estado from propuesta_de_estructura p
             where vv.propuesta_subcontrato_clave is not null and p.org_id = vv.org_id and upper(p.concepto_clave) = upper(vv.propuesta_subcontrato_clave) and p.clase = 'concepto_nuevo'
             order by (p.estado = 'autorizada') desc, p.propuesto_en desc limit 1) as propuesta_subcontrato_estado
      from vano_version vv
      left join lateral (
        select p.concepto_id from propuesta_de_estructura p
         where vv.propuesta_clave is not null and p.org_id = vv.org_id and upper(p.concepto_clave) = upper(vv.propuesta_clave)
           and p.clase = 'concepto_nuevo' and p.estado = 'autorizada' and p.concepto_id is not null
         limit 1
      ) ap on true
      left join concepto cc on cc.id = coalesce(vv.concepto_id, ap.concepto_id)
      left join unidad uc on uc.id = cc.unidad_id
      left join lateral (
        select p.concepto_id from propuesta_de_estructura p
         where vv.propuesta_subcontrato_clave is not null and p.org_id = vv.org_id and upper(p.concepto_clave) = upper(vv.propuesta_subcontrato_clave)
           and p.clase = 'concepto_nuevo' and p.estado = 'autorizada' and p.concepto_id is not null
         limit 1
      ) aps on true
      left join concepto cs on cs.id = coalesce(vv.concepto_subcontrato_id, aps.concepto_id)
      left join unidad us on us.id = cs.unidad_id
"""


class RepositorioVanosVersionSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def listar(self, tipo: str | None = None) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(_SELECT + " where cast(:t as text) is null or vv.tipo = :t order by vv.tipo, lower(vv.clave)"),
                {"t": tipo},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def hay_alguna(self) -> bool:
        return bool((await self._sesion.execute(text("select exists (select 1 from vano_version)"))).scalar_one())

    async def sembrar(self, autor_id: UUID) -> None:
        for tipo, clave, ancho, alto, antepecho in VERSIONES_DE_PARTIDA:
            await self._sesion.execute(
                text(
                    "insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m, autor_id, concepto_id) "
                    "values (cast(current_setting('app.org_id') as uuid), :tipo, :clave, :a, :h, :s, :autor, "
                    "(select c.id from concepto c where c.org_id = cast(current_setting('app.org_id') as uuid) and c.clave = :concepto)) "
                    "on conflict do nothing"
                ),
                {
                    "tipo": tipo, "clave": clave, "a": Decimal(ancho), "h": Decimal(alto), "s": Decimal(antepecho), "autor": str(autor_id),
                    "concepto": CONCEPTO_DE_PARTIDA.get(clave),
                },
            )

    async def obtener(self, version_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(_SELECT + " where vv.id = :i"), {"i": str(version_id)})
        ).mappings().first()
        return dict(fila) if fila else None

    async def clave_en_uso(self, clave: str, *, salvo: UUID | None = None) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        "select exists (select 1 from vano_version where lower(btrim(clave)) = lower(btrim(:c)) "
                        "and (cast(:s as uuid) is null or id <> cast(:s as uuid)))"
                    ),
                    {"c": clave, "s": str(salvo) if salvo else None},
                )
            ).scalar_one()
        )

    async def crear(
        self, *, tipo: str, clave: str, ancho_m: Decimal, alto_m: Decimal, antepecho_m: Decimal, autor_id: UUID,
        concepto_id: UUID | None = None, jambas: bool = False, propuesta_clave: str | None = None,
        concepto_subcontrato_id: UUID | None = None, propuesta_subcontrato_clave: str | None = None, artefacto_raiz_id: UUID | None = None,
        como_abre: str | None = None,
    ) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    "insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m, autor_id, concepto_id, jambas, propuesta_clave, concepto_subcontrato_id, propuesta_subcontrato_clave, artefacto_raiz_id, como_abre) "
                    "values (cast(current_setting('app.org_id') as uuid), :tipo, :clave, :a, :h, :s, :autor, cast(:concepto as uuid), :jambas, :propuesta, cast(:subcontrato as uuid), :propuesta_sub, "
                    "cast(:artefacto as uuid), :como_abre) returning id"
                ),
                {
                    "tipo": tipo, "clave": clave, "a": ancho_m, "h": alto_m, "s": antepecho_m, "autor": str(autor_id),
                    "concepto": str(concepto_id) if concepto_id else None, "jambas": jambas, "propuesta": propuesta_clave,
                    "subcontrato": str(concepto_subcontrato_id) if concepto_subcontrato_id else None, "propuesta_sub": propuesta_subcontrato_clave,
                    "artefacto": str(artefacto_raiz_id) if artefacto_raiz_id else None, "como_abre": como_abre,
                },
            )
        ).scalar_one()

    async def actualizar(self, version_id: UUID, cambios: dict[str, Any]) -> None:
        if not cambios:
            return
        campos_uuid = ("concepto_id", "concepto_subcontrato_id", "artefacto_raiz_id")
        parametros = {k: (str(v) if k in campos_uuid and v is not None else v) for k, v in cambios.items()}
        asignaciones = ", ".join(f"{k} = cast(:{k} as uuid)" if k in campos_uuid else f"{k} = :{k}" for k in cambios)
        await self._sesion.execute(
            text(f"update vano_version set {asignaciones} where id = :id"), {**parametros, "id": str(version_id)}  # noqa: S608
        )
        if "clave" in cambios:
            # Los vanos puestos siguen a su tipo: el nombre que muestran sigue a la clave nueva (sus medidas no cambian).
            for tabla in ("vano", "cancel_de_bano", "domo"):
                await self._sesion.execute(text(f"update {tabla} set clave = :c where version_id = :id"), {"c": cambios["clave"], "id": str(version_id)})  # noqa: S608

    async def concepto_existe(self, concepto_id: UUID) -> bool:
        return bool((await self._sesion.execute(text("select exists (select 1 from concepto where id = :i)"), {"i": str(concepto_id)})).scalar_one())

    async def cuantas_del_tipo(self, tipo: str) -> int:
        return int((await self._sesion.execute(text("select count(*) from vano_version where tipo = :t"), {"t": tipo})).scalar_one())

    async def eliminar(self, version_id: UUID) -> None:
        await self._sesion.execute(text("delete from vano_version where id = :i"), {"i": str(version_id)})
