"""Repositorios del cuantificador (`plano`, `trazo`, `enlace_cuantificacion`,
`nota_plano`, migración 0057).

Spec §12.11 (adaptador de persistencia) · cerebro MODELO.md §1b · §12.4
(RLS).

Las cuatro tablas entran a sus propias políticas (`plano_scope`/
`trazo_scope`/`enlace_cuantificacion_scope`/`nota_plano_scope`, migración
0057), todas por `app.obra_visible` encadenado hasta `plano.obra_id`:
ningún método de aquí filtra por `org_id`, `obra_id` o visibilidad a mano
— eso lo impone la base. `org_id` en cada INSERT sale de
`current_setting('app.org_id')`, igual que en `expediente_sql.py`.

**Aquí, y solo aquí, PostGIS entra en juego** (§12.11: el dominio nunca lo
toca). `ST_GeomFromText` convierte el WKT de captura a geometría nativa al
escribir; `ST_Area`/`ST_Perimeter`/`ST_Length` —o el literal `1` para
`conteo`, que no es una función de PostGIS— calculan la medida al leer.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.memoria_de_lectura import recordada, recordar_juntas
from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    AvisoDeToma,
    LoMedido,
    avisos_de_tomas_ambiguas,
    lo_medido,
    repartir_aportes,
)
from obractrl.domain.cuantificacion.muro import ALTURA_POR_DEFECTO_M
from obractrl.domain.cuantificacion.niveles_de_obra import (
    UBICACIONES_SIN_LOSA,
    NivelDeObra,
    altura_de_nivel_para,
)
from obractrl.domain.cuantificacion.plan_de_escritura import (
    ActividadDestino,
    MatrizDestino,
    PlanDeEscritura,
    candidatas_de_la_obra,
    planear_escritura,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "RepositorioEnlacesCuantificacionSQL",
    "RepositorioNotasPlanoSQL",
    "RepositorioPlanosSQL",
    "RepositorioTrazosSQL",
]

# `ST_Area`/`ST_Perimeter`/`ST_Length` sobre la geometría nativa; `conteo`
# es un literal (MODELO.md §1b: "cuántas filas de trazo enlaza, no una
# función de PostGIS") — este `case` es la única fórmula que decide cuál
# aplicar, y la usan todas las consultas que leen `medida_valor`.
#
# La medida se lee **ya escalada** (migración 0069): `p.escala_m_por_unidad` son
# los metros por unidad de plano, `null` = sin calibrar = 1. Un área escala con el
# cuadrado, un largo con la escala, un conteo no escala. Toda consulta que use
# esta fórmula debe unir `plano p` (`p.id = t.plano_id`).
_ESCALA_SQL = "coalesce(p.escala_m_por_unidad, 1)"
#
# La geometría que se mide es la **efectiva** (0086): la del trazo menos sus huecos. Y el
# área de una línea con grosor es largo × grosor (un muro), no el área de un segmento.
_GEOMETRIA_SQL = "app.geometria_efectiva(t.id, t.geometria)"
# Una línea inclinada mide más que su proyección en planta: × √(1 + (pendiente/100)²) (0087).
_PENDIENTE_SQL = "sqrt(1 + power(coalesce(t.pendiente_pct, 0) / 100.0, 2))"
# Los vanos de la línea (0103) descuentan lo que mide, en las unidades de `medida_valor` (metros de largo):
# con factor 1 (concepto en ml) se resta el ancho de los que llegan al piso; con un factor de área
# (largo × altura × caras) se resta el área del vano × las 2 caras por defecto, dividida entre ese factor, para
# que `medida_valor × factor` baje exactamente ancho × alto × piezas × caras.
_DESCUENTO_DE_VANOS_SQL = """
    case when e.factor = 1
      then coalesce((select sum(v.ancho_m * v.piezas) from vano v where v.trazo_id = t.id and v.llega_al_piso), 0)
      else coalesce((select sum(v.ancho_m * v.alto_m * v.piezas) from vano v where v.trazo_id = t.id), 0)
           * {caras} / nullif(e.factor, 0)
    end
"""
# Las uniones de muro (0111) recortan el largo: la unión a tope pierde medio grosor del otro muro y el empalme el tramo
# que se solapa con él (se cuenta una sola vez). Un tramo de la red de muros (0165) recorta lo que dicen sus nodos (`muro_tramo.recorte_*_m`) y pierde el ancho de los castillos que se le cargan (0166: un castillo resta su
# ancho del largo del muro). En metros, como `medida_valor`.
_UNIONES_DE_MURO_SQL = """
    coalesce((select sum(coalesce(o.grosor_m, 0) / 2.0)
                from trazo_union u join trazo o on o.id = u.con_trazo_id
               where u.trazo_id = t.id and u.op = 'union'), 0)
  + coalesce((select sum(ST_Length(ST_Intersection(t.geometria, o.geometria)) * {escala})
                from trazo_union u join trazo o on o.id = u.con_trazo_id
               where u.trazo_id = t.id and u.op = 'empalme'), 0)
  + coalesce((select mt.recorte_ini_m + mt.recorte_fin_m from muro_tramo mt where mt.trazo_id = t.id), 0)
  + coalesce((select sum(c.ancho_m) from muro_castillo c where c.cargo_tramo_id = t.id and not c.suprimido), 0)
"""
_CONVERSION_DISPONIBLE = False
"""Se vuelve `True` cuando `enlace_cuantificacion.conversion` y `app.cantidad_conversion` (0114) ya existen."""
_UNIONES_DISPONIBLES = False
"""Se vuelve `True` cuando la tabla `trazo_union` (0111) ya existe y no se vuelve a preguntar."""
_MURO_DISPONIBLE = False
"""Se vuelve `True` cuando las columnas `trazo.muro_*` (0110) ya existen y no se vuelve a preguntar."""
# El concepto por pieza de un vano (0171): el del vano, si no el de su tipo (`vano_version`), y si el tipo propuso uno nuevo por la bandeja de la fase 1.4, el que se dio de alta
# al autorizarse. Lo comparten la lista de vanos, el plano y las tomas de la obra.
UNIR_CONCEPTO_DEL_VANO_SQL = """
  left join vano_version vv on vv.id = v.version_id
  left join lateral (
    select p.concepto_id from propuesta_de_estructura p
     where vv.propuesta_clave is not null and p.org_id = v.org_id and upper(p.concepto_clave) = upper(vv.propuesta_clave)
       and p.clase = 'concepto_nuevo' and p.estado = 'autorizada' and p.concepto_id is not null
     limit 1
  ) ap on true
  left join concepto cc on cc.id = coalesce(v.concepto_id, vv.concepto_id, ap.concepto_id)
  left join unidad uc on uc.id = cc.unidad_id
  left join lateral (
    select p.concepto_id from propuesta_de_estructura p
     where vv.propuesta_subcontrato_clave is not null and p.org_id = v.org_id and upper(p.concepto_clave) = upper(vv.propuesta_subcontrato_clave)
       and p.clase = 'concepto_nuevo' and p.estado = 'autorizada' and p.concepto_id is not null
     limit 1
  ) aps on true
  left join concepto cs on cs.id = coalesce(vv.concepto_subcontrato_id, aps.concepto_id)
  left join unidad us on us.id = cs.unidad_id
"""
COLUMNAS_DEL_CONCEPTO_DEL_VANO_SQL = """
  v.version_id, v.concepto_id as concepto_propio_id, v.jambas as jambas_propias, coalesce(v.jambas, vv.jambas, false) as con_jambas,
  cc.id as concepto_id, cc.clave as concepto_clave, cc.descripcion as concepto_descripcion, uc.clave as concepto_unidad,
  case when v.concepto_id is not null then 'vano' when cc.id is not null then 'tipo' end as concepto_origen,
  (cc.id is null and vv.propuesta_clave is not null) as concepto_propuesto,
  cs.id as subcontrato_id, cs.clave as subcontrato_clave, cs.descripcion as subcontrato_descripcion, us.clave as subcontrato_unidad,
  (cs.id is null and vv.propuesta_subcontrato_clave is not null) as subcontrato_propuesto
"""

_RECORRIDOS_DEL_PLANO_SQL = " union all ".join(
    f"select z.trazo_id, z.elemento_clave, {agua} as servicio_de_agua from {tabla} z join trazo t on t.id = z.trazo_id "  # noqa: S608
    "where t.plano_id = :plano_id and z.elemento_clave like 'REC-%'"
    for tabla, agua in (
        ("instalacion_hidrosanitaria_zona", "z.servicio_de_agua"),
        ("instalacion_electrica_zona", "null::text"),
        ("instalacion_gas_zona", "null::text"),
    )
)

ESCALA_DE_CANTIDAD_MEDIDA = Decimal("0.000001")
"""La escala de `actividad_matriz.cantidad_medida`, `numeric(18,6)` (0085): la base redondea a ella lo que recibe."""

_VANOS_DISPONIBLES = False
"""Se vuelve `True` cuando la tabla `vano` (0103) ya existe y no se vuelve a preguntar."""


async def _hay_hoja(sesion: AsyncSession) -> bool:
    return await _hay_columna(sesion, "vano", "apertura_grados")


async def _hay_conversion(sesion: AsyncSession) -> bool:
    return bool(
        (
            await sesion.execute(
                text(
                    "select exists (select 1 from information_schema.columns where table_schema = 'public' "
                    "and table_name = 'enlace_cuantificacion' and column_name = 'conversion') "
                    "and to_regprocedure('app.cantidad_conversion(uuid,jsonb)') is not null"
                )
            )
        ).scalar_one()
    )


async def _hay_columna(sesion: AsyncSession, tabla: str, columna: str) -> bool:
    # Lo que ya existe no se vuelve a preguntar en la misma sesión: leer la obra entera lo preguntaba cientos de veces (una o más por muro).
    vistas: set[tuple[str, str]] = sesion.info.setdefault("columnas_que_existen", set())
    if (tabla, columna) in vistas:
        return True
    hay = bool(
        (
            await sesion.execute(
                text(
                    "select exists (select 1 from information_schema.columns where table_schema = 'public' "
                    "and table_name = :t and column_name = :c)"
                ),
                {"t": tabla, "c": columna},
            )
        ).scalar_one()
    )
    if hay:
        vistas.add((tabla, columna))
    return hay


async def _hay_tabla(sesion: AsyncSession, nombre: str) -> bool:
    return bool((await sesion.execute(text("select to_regclass(:n) is not null"), {"n": f"public.{nombre}"})).scalar_one())


async def _hay_muro(sesion: AsyncSession) -> bool:
    return await _hay_columna(sesion, "trazo", "muro_caras")


async def _medida_valor_sql(sesion: AsyncSession) -> str:
    """La fórmula de `medida_valor`. Descuenta los vanos solo si la tabla existe: un despliegue del código puede
    llegar antes que la migración 0103 (expand → contract) y no debe tumbar toda lectura de trazos."""
    global _VANOS_DISPONIBLES
    if not _VANOS_DISPONIBLES:
        _VANOS_DISPONIBLES = bool(
            (await sesion.execute(text("select to_regclass('public.vano') is not null"))).scalar_one()
        )
    global _MURO_DISPONIBLE
    if not _MURO_DISPONIBLE:
        _MURO_DISPONIBLE = await _hay_muro(sesion)
    caras = "coalesce(t.muro_caras, 2)" if _MURO_DISPONIBLE else "2"
    global _UNIONES_DISPONIBLES
    if not _UNIONES_DISPONIBLES:
        _UNIONES_DISPONIBLES = bool(
            (await sesion.execute(text("select to_regclass('public.trazo_union') is not null"))).scalar_one()
        )
    uniones = _UNIONES_DE_MURO_SQL.format(escala=_ESCALA_SQL) if _UNIONES_DISPONIBLES else "0"
    # Los vanos de un área (D-635) descuentan de su área; un vano sobre un muro no entra aquí (el muro tiene grosor).
    area_vanos = (
        "coalesce((select sum(v.ancho_m * v.alto_m * v.piezas) from vano v where v.trazo_id = t.id), 0)"
        if _VANOS_DISPONIBLES
        else "0"
    )
    descuento = _DESCUENTO_DE_VANOS_SQL.format(caras=caras) if _VANOS_DISPONIBLES else "0"
    global _CONVERSION_DISPONIBLE
    if not _CONVERSION_DISPONIBLE:
        _CONVERSION_DISPONIBLE = await _hay_conversion(sesion)
    # Un enlace con conversión lleva factor 1 y su valor YA es la cantidad final (la calcula la base, una sola vez).
    con_conversion = (
        "when e.conversion is not null then (app.cantidad_conversion(t.id, e.conversion)->>'valor')::numeric"
        if _CONVERSION_DISPONIBLE
        else ""
    )
    return f"""
    case
      {con_conversion}
      else case e.medida
      when 'area'      then case
                              when t.grosor_m is not null
                                then greatest(
                                       ST_Length({_GEOMETRIA_SQL}) * {_ESCALA_SQL} * {_PENDIENTE_SQL} - ({uniones}),
                                       0) * t.grosor_m
                              else greatest(ST_Area({_GEOMETRIA_SQL}) * power({_ESCALA_SQL}, 2) - ({area_vanos}), 0)
                            end
      when 'perimetro'  then ST_Perimeter({_GEOMETRIA_SQL}) * {_ESCALA_SQL}
      when 'longitud'   then greatest(
                              ST_Length({_GEOMETRIA_SQL}) * {_ESCALA_SQL} * {_PENDIENTE_SQL} - {descuento} - ({uniones}),
                              0)
      when 'conteo'     then 1
    end
    end
"""


class RepositorioPlanosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(
        self,
        *,
        obra_id: UUID,
        nombre: str,
        archivo_url: str,
        version: int,
        capas: list[str] | None,
        subido_por: UUID,
    ) -> UUID:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into plano
                        (org_id, obra_id, nombre, archivo_url, version,
                         capas, subido_por)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         :obra_id, :nombre, :archivo_url, :version,
                         cast(:capas as text[]), :subido_por)
                    returning id
                    """
                ),
                {
                    "obra_id": str(obra_id),
                    "nombre": nombre,
                    "archivo_url": archivo_url,
                    "version": version,
                    "capas": capas,
                    "subido_por": str(subido_por),
                },
            )
        ).scalar_one()
        return fila

    async def obtener(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, obra_id, nombre, archivo_url, version, capas,
                           subido_por, created_at, escala_m_por_unidad,
                           escala_referencia, escala_calibrada_en,
                           rotacion_grados, volteo_horizontal, volteo_vertical, nivel_de_obra_id
                      from plano
                     where id = :id
                    """
                ),
                {"id": str(plano_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def obra_visible(self, obra_id: UUID) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text("select exists (select 1 from obra where id = :id)"),
                    {"id": str(obra_id)},
                )
            ).scalar_one()
        )

    async def fijar_escala(
        self,
        plano_id: UUID,
        *,
        escala_m_por_unidad: Decimal,
        referencia: dict[str, Any],
        usuario_id: UUID,
    ) -> None:
        """Calibra (o recalibra) el plano. La geometría de los trazos no se
        toca: la escala se aplica al leer la medida (migración 0069)."""
        await self._sesion.execute(
            text(
                """
                update plano
                   set escala_m_por_unidad  = :escala,
                       escala_referencia    = cast(:referencia as jsonb),
                       escala_calibrada_por = :usuario_id,
                       escala_calibrada_en  = now()
                 where id = :id
                """
            ),
            {
                "id": str(plano_id),
                "escala": escala_m_por_unidad,
                "referencia": json.dumps(referencia),
                "usuario_id": str(usuario_id),
            },
        )

    async def fijar_vista(
        self,
        plano_id: UUID,
        *,
        rotacion_grados: int,
        volteo_horizontal: bool,
        volteo_vertical: bool,
    ) -> None:
        """Cómo se ve el plano (0087). Presentación: no toca geometría ni cantidades."""
        await self._sesion.execute(
            text(
                """
                update plano
                   set rotacion_grados   = :rot,
                       volteo_horizontal = :vh,
                       volteo_vertical   = :vv
                 where id = :id
                """
            ),
            {
                "id": str(plano_id),
                "rot": rotacion_grados,
                "vh": volteo_horizontal,
                "vv": volteo_vertical,
            },
        )

    async def listar_de_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select p.id, p.obra_id, p.nombre, p.archivo_url, p.version,
                           p.capas, p.subido_por, p.created_at,
                           p.escala_m_por_unidad, p.escala_referencia,
                           p.escala_calibrada_en,
                           p.rotacion_grados, p.volteo_horizontal, p.volteo_vertical, p.nivel_de_obra_id,
                           count(t.id) as n_trazos,
                           -- Trazados sobre una versión anterior del plano:
                           -- quedan marcados para revisión, no se recalculan
                           -- solos (MODELO.md §1b, "Si el plano cambia").
                           count(t.id) filter (
                               where t.version_plano < p.version
                           ) as n_trazos_por_revisar
                      from plano p
                      left join trazo t on t.plano_id = p.id and t.hueco_de is null
                     where p.obra_id = :obra_id
                     group by p.id
                     order by p.nombre, p.version desc, p.created_at
                    """
                ),
                {"obra_id": str(obra_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]


async def _altura_base_con_origen(sesion: AsyncSession, trazo_id: UUID) -> tuple[Decimal, str]:
    clave = str(UUID(str(trazo_id)))
    return (await _alturas_base_con_origen(sesion, [clave])).get(clave, (ALTURA_POR_DEFECTO_M, "herramienta"))


async def _alturas_base_con_origen(sesion: AsyncSession, ids: list[str]) -> dict[str, tuple[Decimal, str]]:
    """La altura BASE de un trazo de muro que nace sin la suya, y de dónde sale: la del NIVEL de la obra (``nivel``: entrepiso menos espesor de losa del nivel de
    la hoja, o del nivel que se fijó al muro, para un muro BAJO LOSA; fase 1.1), la del ARTEFACTO (la `altura_m` de la plantilla de muro que eligió el trazo;
    ``artefacto``: la que toma una barda o un pretil, sin losa arriba) o, sin plantilla o sin altura en ella, la de la HERRAMIENTA de trazo (3.00 m;
    ``herramienta``). NO lee el driver `altura_estandar`: el plano no depende de él. Solo lo que nace sin altura la usa: lo guardado conserva la suya (Q1).

    La zona de losa (que gana sobre el nivel) se resuelve aparte, en ``resolver_muro``: aquí solo se decide la base cuando no hay zona."""
    filas = (
        await sesion.execute(
            text(
                """
                select t.id as trazo_id, mp.altura_m, coalesce(t.muro_ubicacion, mp.ubicacion) as ubicacion,
                       nob.tipo, nob.cota_piso_m, nob.altura_entrepiso_m, nob.espesor_losa_m,
                       -- El nivel (altura de piso a techo) que se eligió al trazar: su altura propia o, si no la ajusta, la de su planta (0214).
                       (select coalesce(z.altura_libre_m, d.altura_entrepiso_m - d.espesor_losa_m)
                          from losa_zona z join nivel_de_obra d on d.id = z.nivel_de_obra_id
                         where z.id = t.nivel_piso_techo_id and not z.sin_losa) as altura_del_nivel_elegido
                  from trazo t
                  join plano p on p.id = t.plano_id
                  left join muro_plantilla mp on mp.id = t.muro_plantilla_id
                  left join nivel_de_obra nob on nob.id = case
                       when t.muro_nivel_id is not null
                         then (select d.id from nivel_de_obra d where d.obra_id = p.obra_id and d.nivel_id = t.muro_nivel_id)
                       else p.nivel_de_obra_id end
                 where t.id = any(cast(:ids as uuid[]))
                """
            ),
            {"ids": ids},
        )
    ).mappings().all()
    return {str(f["trazo_id"]): _altura_base_de_fila(f) for f in filas}


def _altura_base_de_fila(fila: Any) -> tuple[Decimal, str]:
    nivel = (
        NivelDeObra(
            tipo=fila["tipo"],
            cota_piso_m=_dec(fila["cota_piso_m"]),
            altura_entrepiso_m=_dec(fila["altura_entrepiso_m"]),
            espesor_losa_m=_dec(fila["espesor_losa_m"]),
        )
        if fila["tipo"] is not None
        else None
    )
    # Alto a mano > losa dibujada encima (se resuelve aparte) > nivel elegido al trazar > cotas de la planta > artefacto > herramienta. Una barda o un pretil no tienen losa arriba.
    elegido = fila["altura_del_nivel_elegido"]
    if elegido is not None and Decimal(str(elegido)) > 0 and fila["ubicacion"] not in UBICACIONES_SIN_LOSA:
        return Decimal(str(elegido)), "nivel"
    del_nivel = altura_de_nivel_para(nivel, fila["ubicacion"])
    if del_nivel is not None:
        return del_nivel, "nivel"
    valor = fila["altura_m"]
    if valor is not None and Decimal(str(valor)) > 0:
        return Decimal(str(valor)), "artefacto"
    return ALTURA_POR_DEFECTO_M, "herramienta"


def _dec(valor: Any) -> Decimal | None:
    return Decimal(str(valor)) if valor is not None else None


def _muro_por_defecto() -> dict[str, Any]:
    return {"altura_m": None, "caras": 2, "cara": None, "partes": None}


class RepositorioTrazosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def leer_muros_de_una_vez(self, trazo_ids: Iterable[Any]) -> None:
        """Con la memoria de lectura abierta, deja leído lo que se pide muro por muro al rehacer las tomas: una consulta por dato para todos los muros. Con la memoria cerrada no hace nada."""
        ids = list(dict.fromkeys(str(UUID(str(t))) for t in trazo_ids))
        for lectura, leer, sin_fila in (
            (self.largo_del_eje, self._largos, Decimal(0)),
            (self.muro_de_trazo, self._muros, _muro_por_defecto()),
            (self.altura_de_la_conversion, self._alturas_de_conversion, None),
            (self.conversion_de_altura, self._conversiones_de_altura, None),
            (self.altura_base_de_trazo, self._alturas_base, ALTURA_POR_DEFECTO_M),
            (self.vanos_de_trazo, self._vanos, []),
        ):
            await recordar_juntas(self._sesion, lectura, ids, leer, sin_fila)

    async def _alturas_base(self, ids: list[str]) -> dict[str, Decimal]:
        return {i: altura for i, (altura, _origen) in (await _alturas_base_con_origen(self._sesion, ids)).items()}

    async def crear(
        self,
        *,
        plano_id: UUID,
        version_plano: int,
        capa: str | None,
        geometria_wkt: str,
        fuente: str,
        autor_id: UUID,
        grosor_m: Decimal | None = None,
        alineacion: str | None = None,
        forma: dict[str, Any] | None = None,
        pendiente_pct: Decimal | None = None,
    ) -> UUID:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into trazo
                        (org_id, plano_id, version_plano, capa, geometria,
                         fuente, autor_id, grosor_m, alineacion, forma, pendiente_pct)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         :plano_id, :version_plano, :capa,
                         -- WKT de captura -> geometría nativa de un solo
                         -- golpe (MODELO.md §1b, Decisión 3 de 3); SRID 0,
                         -- coordenadas de plano, no geográficas.
                         ST_GeomFromText(:geometria_wkt, 0),
                         cast(:fuente as fuente_trazo), :autor_id,
                         :grosor_m, :alineacion, cast(:forma as jsonb), :pendiente_pct)
                    returning id
                    """
                ),
                {
                    "plano_id": str(plano_id),
                    "version_plano": version_plano,
                    "capa": capa,
                    "geometria_wkt": geometria_wkt,
                    "fuente": fuente,
                    "autor_id": str(autor_id),
                    "grosor_m": grosor_m,
                    "alineacion": alineacion,
                    "forma": json.dumps(forma) if forma is not None else None,
                    "pendiente_pct": pendiente_pct,
                },
            )
        ).scalar_one()
        return fila

    async def tipo_de_geometria(self, geometria_wkt: str) -> str:
        """`ST_GeometryType` del WKT (`ST_Polygon`, `ST_LineString`, `ST_Point`...)."""
        return str(
            (
                await self._sesion.execute(
                    text("select ST_GeometryType(ST_GeomFromText(:wkt, 0))"),
                    {"wkt": geometria_wkt},
                )
            ).scalar_one()
        )

    async def motivo_de_hueco_invalido(self, trazo_id: UUID, geometria_wkt: str) -> str | None:
        """Por qué ese WKT no puede ser un hueco del trazo, o `None` si puede: el padre
        tiene que ser un área (y no ser él mismo un hueco) y el hueco tiene que quedar
        completamente dentro de lo que queda del padre."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select ST_GeometryType(t.geometria) as tipo,
                           t.hueco_de is not null as es_hueco,
                           ST_GeometryType(h.g) as tipo_hueco,
                           ST_Within(h.g, app.geometria_efectiva(t.id, t.geometria)) as dentro
                      from trazo t,
                           (select ST_GeomFromText(:wkt, 0) as g) h
                     where t.id = :id
                    """
                ),
                {"id": str(trazo_id), "wkt": geometria_wkt},
            )
        ).mappings().first()
        if fila is None:
            return "El trazo no existe o está fuera de tu alcance."
        if fila["es_hueco"] or fila["tipo"] not in ("ST_Polygon", "ST_MultiPolygon"):
            return "Solo un área (polígono) admite huecos."
        if fila["tipo_hueco"] != "ST_Polygon":
            return "El hueco tiene que ser un polígono."
        if not fila["dentro"]:
            return "El hueco tiene que quedar dentro del área, sin salirse ni cubrir otro hueco."
        return None

    async def eliminar(self, trazo_id: UUID) -> None:
        """Borra el trazo; sus enlaces y sus huecos se van con él (`on delete cascade`)."""
        await self._sesion.execute(text("delete from trazo where id = :id"), {"id": str(trazo_id)})

    async def transformar(
        self,
        trazo_id: UUID,
        *,
        dx: Decimal,
        dy: Decimal,
        grados: Decimal,
        pivote: tuple[Decimal, Decimal] | None,
    ) -> tuple[Decimal, Decimal] | None:
        """Mover o girar un trazo con sus huecos (`hueco_de`). Un largo o un área no cambian al
        mover ni al girar, así que las cantidades de sus enlaces siguen siendo las mismas."""
        id_ = str(trazo_id)
        if grados == 0:
            await self._sesion.execute(
                text(
                    """
                    update trazo set geometria = ST_Translate(geometria, :dx, :dy)
                    where id = :id or hueco_de = :id
                    """
                ),
                {"id": id_, "dx": float(dx), "dy": float(dy)},
            )
            return None
        if pivote is None:
            centro = (
                await self._sesion.execute(
                    text(
                        """
                        select ST_X(c) as x, ST_Y(c) as y
                        from (select ST_Centroid(ST_Envelope(geometria)) as c
                              from trazo where id = :id) t
                        """
                    ),
                    {"id": id_},
                )
            ).mappings().one()
            pivote = (Decimal(str(centro["x"])), Decimal(str(centro["y"])))
        await self._sesion.execute(
            text(
                """
                update trazo set
                    geometria = ST_Rotate(geometria, radians(cast(:g as double precision)), :px, :py),
                    -- el giro de una forma estampada se suma a su rotación, dentro de [-180, 180)
                    forma = case
                        when forma is not null and forma ? 'rotacion_grados'
                        then jsonb_set(
                            forma, '{rotacion_grados}',
                            to_jsonb(round(
                                (mod(mod((forma->>'rotacion_grados')::numeric + cast(:gn as numeric) + 180, 360) + 360, 360) - 180)::numeric,
                                4))
                        )
                        else forma end
                where id = :id or hueco_de = :id
                """
            ),
            {"id": id_, "g": float(grados), "gn": float(grados), "px": float(pivote[0]), "py": float(pivote[1])},
        )
        return pivote

    async def admite_vano(self, trazo_id: UUID) -> bool:
        """Un vano se coloca sobre una línea (un muro) o sobre un área (D-635)."""
        return bool(
            (
                await self._sesion.execute(
                    text(
                        "select ST_GeometryType(geometria) in ('ST_LineString', 'ST_Polygon') from trazo where id = :id"
                    ),
                    {"id": str(trazo_id)},
                )
            ).scalar_one_or_none()
        )

    async def es_linea(self, trazo_id: UUID) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text("select ST_GeometryType(geometria) = 'ST_LineString' from trazo where id = :id"),
                    {"id": str(trazo_id)},
                )
            ).scalar_one_or_none()
        )

    async def crear_vano(
        self,
        *,
        trazo_id: UUID,
        clave: str,
        tipo: str,
        ancho_m: Decimal,
        alto_m: Decimal,
        antepecho_m: Decimal,
        piezas: int,
        posicion_m: Decimal | None,
        autor_id: UUID,
        lado_muro: int = 0,
        elemento_uid: str | None = None,
        version_id: UUID | None = None,
        concepto_id: UUID | None = None,
        jambas: bool | None = None,
    ) -> UUID:
        con_lado = lado_muro != 0 and await _hay_columna(self._sesion, "vano", "lado_muro")
        con_uid = elemento_uid is not None and await _hay_columna(self._sesion, "vano", "elemento_uid")
        con_tipo = (version_id is not None or concepto_id is not None or jambas is not None) and await _hay_columna(self._sesion, "vano", "version_id")
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into vano (org_id, trazo_id, clave, tipo, ancho_m, alto_m, antepecho_m, piezas, posicion_m, autor_id"""
                    + (", lado_muro" if con_lado else "")
                    + (", elemento_uid" if con_uid else "")
                    + (", version_id, concepto_id, jambas" if con_tipo else "")
                    + """)
                    select t.org_id, t.id, :clave, :tipo, :ancho, :alto, :antepecho, :piezas, :posicion, :autor"""
                    + (", :lado" if con_lado else "")
                    + (", :uid" if con_uid else "")
                    + (", cast(:version as uuid), cast(:concepto as uuid), cast(:jambas as boolean)" if con_tipo else "")
                    + """
                      from trazo t where t.id = :trazo
                    returning id
                    """
                ),
                {
                    **({"lado": lado_muro} if con_lado else {}),
                    **({"uid": elemento_uid} if con_uid else {}),
                    **({"version": str(version_id) if version_id else None, "concepto": str(concepto_id) if concepto_id else None, "jambas": jambas} if con_tipo else {}),
                    "trazo": str(trazo_id),
                    "clave": clave,
                    "tipo": tipo,
                    "ancho": ancho_m,
                    "alto": alto_m,
                    "antepecho": antepecho_m,
                    "piezas": piezas,
                    "posicion": posicion_m,
                    "autor": str(autor_id),
                },
            )
        ).scalar_one()
        return UUID(str(fila))

    async def vanos_del_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los vanos de las líneas de un plano, con el punto del plano donde van y hacia dónde corre el muro en ese punto.

        `posicion_m` se mide en metros desde el inicio de la línea (con la escala del plano; sin calibrar, en unidades
        de plano); sin posición, el vano va a la mitad. `ancho_plano` es el ancho del vano en unidades de plano.
        """
        hoja_v = (
            "v.bisagra, v.lado_hoja, v.apertura_grados"
            if await _hay_hoja(self._sesion)
            else "1 as bisagra, 1 as lado_hoja, 90 as apertura_grados"
        )
        lado_v = "v.lado_muro" if await _hay_columna(self._sesion, "vano", "lado_muro") else "0 as lado_muro"
        lado_v += ", v.elemento_uid" if await _hay_columna(self._sesion, "vano", "elemento_uid") else ", null as elemento_uid"
        if await _hay_columna(self._sesion, "vano", "version_id"):
            lado_v += ", vv.como_abre, " + COLUMNAS_DEL_CONCEPTO_DEL_VANO_SQL
            union = UNIR_CONCEPTO_DEL_VANO_SQL
            columnas_concepto = (
                "como_abre, version_id, concepto_propio_id, jambas_propias, con_jambas, concepto_id, concepto_clave, concepto_descripcion, concepto_unidad, concepto_origen, concepto_propuesto, "
                "subcontrato_id, subcontrato_clave, subcontrato_descripcion, subcontrato_unidad, subcontrato_propuesto"
            )
        else:
            union = ""
            columnas_concepto = (
                "null::text as como_abre, null::uuid as version_id, null::uuid as concepto_propio_id, null::boolean as jambas_propias, false as con_jambas, null::uuid as concepto_id, "
                "null::text as concepto_clave, null::text as concepto_descripcion, null::text as concepto_unidad, null::text as concepto_origen, false as concepto_propuesto, "
                "null::uuid as subcontrato_id, null::text as subcontrato_clave, null::text as subcontrato_descripcion, null::text as subcontrato_unidad, false as subcontrato_propuesto"
            )
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    with base as (
                      select v.id, v.trazo_id, v.clave, v.tipo, v.ancho_m, v.alto_m, v.antepecho_m, v.piezas, v.posicion_m, {hoja_v}, {lado_v},
                             -- Sobre un área el vano va en su borde exterior (D-635).
                             case when ST_GeometryType(t.geometria) = 'ST_Polygon' then ST_ExteriorRing(t.geometria)
                                  else t.geometria end as g,
                             coalesce(p.escala_m_por_unidad, 1) as escala,
                             case when ST_GeometryType(t.geometria) = 'ST_Polygon' then ST_Perimeter(t.geometria)
                                  else ST_Length(t.geometria) end as largo,
                             coalesce(t.grosor_m, 0) / coalesce(p.escala_m_por_unidad, 1) as grosor_plano
                        from vano v
                        join trazo t on t.id = v.trazo_id
                        join plano p on p.id = t.plano_id
                        {union}
                       where t.plano_id = :plano and ST_GeometryType(t.geometria) in ('ST_LineString', 'ST_Polygon')
                         and case when ST_GeometryType(t.geometria) = 'ST_Polygon' then ST_Perimeter(t.geometria)
                                  else ST_Length(t.geometria) end > 0
                    ), f as (
                      select *, case when posicion_m is null then 0.5
                                     else least(1.0, greatest(0.0, (posicion_m / escala) / largo)) end as fr
                        from base
                    ), pts as (
                      select *, ST_LineInterpolatePoint(g, fr) as c,
                             ST_LineInterpolatePoint(g, least(1.0, fr + 0.001)) as d,
                             ST_LineInterpolatePoint(g, greatest(0.0, fr - 0.001)) as a
                        from f
                    )
                    select id, trazo_id, clave, tipo, ancho_m, alto_m, antepecho_m, piezas,
                           coalesce(posicion_m, round((fr * largo * escala)::numeric, 3)) as posicion_m, bisagra, lado_hoja, apertura_grados,
                           lado_muro, elemento_uid, grosor_plano, {columnas_concepto},
                           ST_X(c) as x, ST_Y(c) as y,
                           degrees(atan2(ST_Y(d) - ST_Y(a), ST_X(d) - ST_X(a))) as angulo,
                           ancho_m / escala as ancho_plano
                      from pts order by trazo_id, fr
                    """
                ),
                {"plano": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def mover_vano(self, vano_id: UUID, posicion_m: Decimal) -> None:
        await self._sesion.execute(
            text("update vano set posicion_m = :p where id = :id"), {"p": posicion_m, "id": str(vano_id)}
        )

    async def fijar_ancho_vano(self, vano_id: UUID, ancho_m: Decimal, autor_id: UUID) -> dict[str, Any]:
        """Cambia el ancho y hace que la versión siga al ancho: pasa a la del catálogo con esas medidas o crea una nueva.

        Devuelve `{"clave", "version_nueva"}`. Sin el catálogo (0117 pendiente) la clave no cambia.
        """
        return await self.fijar_medidas_vano(vano_id, autor_id, ancho_m=ancho_m)

    async def fijar_medidas_vano(
        self, vano_id: UUID, autor_id: UUID, *, ancho_m: Decimal | None = None, alto_m: Decimal | None = None, antepecho_m: Decimal | None = None
    ) -> dict[str, Any]:
        """Cambia las medidas de UNA pieza (ancho, alto, antepecho) y hace que su tipo siga a sus medidas: pasa al tipo del catálogo con esas medidas o crea uno nuevo (el concepto por pieza
        es uno por tipo y medida: un tipo nuevo nace con el concepto y la matriz de subcontrato del que la pieza deja, y se propone aparte si no los tiene).

        Devuelve `{"clave", "version_nueva"}`. Sin el catálogo (0117 pendiente) la clave no cambia."""
        v = (
            await self._sesion.execute(
                text("select tipo, clave, ancho_m, alto_m, antepecho_m, version_id from vano where id = :id"), {"id": str(vano_id)}
            )
        ).mappings().one()
        ancho_m = ancho_m if ancho_m is not None else v["ancho_m"]
        alto_m = alto_m if alto_m is not None else v["alto_m"]
        antepecho_m = antepecho_m if antepecho_m is not None else v["antepecho_m"]
        await self._sesion.execute(
            text("update vano set ancho_m = :a, alto_m = :h, antepecho_m = :s where id = :id"), {"a": ancho_m, "h": alto_m, "s": antepecho_m, "id": str(vano_id)}
        )
        if not await _hay_tabla(self._sesion, "vano_version"):
            return {"clave": v["clave"], "version_nueva": False}
        if not (await self._sesion.execute(text("select exists (select 1 from vano_version)"))).scalar_one():
            # El catálogo nace perezoso: si nadie lo abrió aún, primero sus versiones de partida.
            from obractrl.adapters.repos.vanos_version_sql import (
                RepositorioVanosVersionSQL,
            )

            await RepositorioVanosVersionSQL(self._sesion).sembrar(autor_id)
        medidas = {"t": v["tipo"], "a": ancho_m, "h": alto_m, "s": antepecho_m}
        existente = (
            await self._sesion.execute(
                text(
                    "select id, clave from vano_version where tipo = :t and ancho_m = :a and alto_m = :h and antepecho_m = :s "
                    "order by lower(clave) limit 1"
                ),
                medidas,
            )
        ).mappings().first()
        nueva = False
        if existente is None:
            from obractrl.adapters.repos.vanos_version_sql import PREFIJO_DEL_TIPO

            prefijo = PREFIJO_DEL_TIPO[v["tipo"]]
            n = int((await self._sesion.execute(text("select count(*) from vano_version where tipo = :t"), {"t": v["tipo"]})).scalar_one()) + 1
            while True:
                clave = f"{prefijo}-{n:02d}"
                en_uso = (
                    await self._sesion.execute(
                        text("select exists (select 1 from vano_version where lower(btrim(clave)) = lower(:c))"), {"c": clave}
                    )
                ).scalar_one()
                if not en_uso:
                    break
                n += 1
            # La versión nueva nace con el concepto y las jambas de la que el vano deja (sigue siendo el mismo tipo de pieza con otro ancho).
            existente = (
                await self._sesion.execute(
                    text(
                        "insert into vano_version (org_id, tipo, clave, ancho_m, alto_m, antepecho_m, autor_id, concepto_id, propuesta_clave, jambas, concepto_subcontrato_id, propuesta_subcontrato_clave, artefacto_raiz_id, como_abre) "
                        "select cast(current_setting('app.org_id') as uuid), :t, :c, :a, :h, :s, :autor, o.concepto_id, o.propuesta_clave, coalesce(o.jambas, false), "
                        "o.concepto_subcontrato_id, o.propuesta_subcontrato_clave, o.artefacto_raiz_id, o.como_abre "
                        "from (select 1) x left join vano_version o on o.id = cast(:origen as uuid) returning id, clave"
                    ),
                    {**medidas, "c": clave, "autor": str(autor_id), "origen": str(v["version_id"]) if v.get("version_id") else None},
                )
            ).mappings().one()
            nueva = True
        await self._sesion.execute(
            text("update vano set clave = :c, version_id = :v where id = :id"), {"c": existente["clave"], "v": str(existente["id"]), "id": str(vano_id)}
        )
        return {"clave": str(existente["clave"]), "version_nueva": nueva}

    async def version_de_vano(self, *, version_id: UUID | None = None, clave: str | None = None, tipo: str | None = None) -> dict[str, Any] | None:
        """El tipo de vano del catálogo (`vano_version`) por id o por clave (y tipo): `{id, clave, tipo, ancho_m, alto_m, antepecho_m, concepto_id, jambas}`."""
        if version_id is None and not clave:
            return None
        if not await _hay_columna(self._sesion, "vano_version", "jambas"):
            return None
        fila = (
            await self._sesion.execute(
                text(
                    "select id, clave, tipo, ancho_m, alto_m, antepecho_m, concepto_id, jambas, concepto_subcontrato_id, propuesta_subcontrato_clave from vano_version where "
                    + ("id = :i" if version_id is not None else "lower(btrim(clave)) = lower(btrim(:c)) and (cast(:t as text) is null or tipo = :t)")
                    + " limit 1"
                ),
                {"i": str(version_id) if version_id else None, "c": clave, "t": tipo},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def obras_con_piezas_del_tipo(self, version_id: UUID) -> list[UUID]:
        """Las obras que tienen un cancel de baño o un domo de este tipo del catálogo (fase 2.6): sus tomas se rehacen si el tipo cambia de concepto."""
        filas = (
            await self._sesion.execute(
                text("select obra_id from cancel_de_bano where version_id = :v union select obra_id from domo where version_id = :v order by 1"), {"v": str(version_id)}
            )
        ).scalars().all()
        return [UUID(str(f)) for f in filas]

    async def trazos_con_vanos_del_tipo(self, version_id: UUID) -> list[UUID]:
        if not await _hay_columna(self._sesion, "vano", "version_id"):
            return []
        filas = (
            (
                await self._sesion.execute(
                    text(
                        "select distinct v.trazo_id from vano v join muro_tramo mt on mt.trazo_id = v.trazo_id where v.version_id = :ver and v.tipo <> 'castillo' order by v.trazo_id"
                    ),
                    {"ver": str(version_id)},
                )
            )
            .scalars()
            .all()
        )
        return [UUID(str(f)) for f in filas]

    async def concepto_existe(self, concepto_id: UUID) -> bool:
        return bool((await self._sesion.execute(text("select exists (select 1 from concepto where id = :i)"), {"i": str(concepto_id)})).scalar_one())

    async def vanos_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        if not await _hay_columna(self._sesion, "vano", "version_id"):
            return []
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select v.id as vano_id, v.trazo_id, v.clave, v.tipo, v.ancho_m, v.alto_m, v.piezas, cc.id as concepto_id, cc.clave as concepto_clave, uc.clave as concepto_unidad,
                           cs.id as subcontrato_id, cs.clave as subcontrato_clave, us.clave as subcontrato_unidad,
                           t.espacio_id, t.espacio_comparte_id, t.espacio_reparto_pct, n.id as nivel_id, coalesce(t.muro_etapa_id, x.etapa_id) as etapa_id
                      from vano v
                      join muro_tramo mt on mt.trazo_id = v.trazo_id
                      join trazo t on t.id = v.trazo_id and t.hueco_de is null and not t.propuesta
                      join plano p on p.id = t.plano_id
                      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
                      {UNIR_CONCEPTO_DEL_VANO_SQL}
                      left join lateral (
                        select coalesce(a.nivel_id, pn.nivel_id) as nivel_id, coalesce(a.etapa_id, pn.etapa_id) as etapa_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.nivel_id, pn.nivel_id, a.etapa_id, pn.etapa_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                      left join nivel n on n.id = coalesce(t.muro_nivel_id, nh.nivel_id, x.nivel_id)
                     where p.obra_id = :o and v.tipo <> 'castillo' and (cc.id is not null or cs.id is not null)
                     order by v.created_at, v.id
                    """  # noqa: S608
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_tipo_del_vano(self, vano_id: UUID, version_id: UUID) -> None:
        await self._sesion.execute(
            text(
                "update vano v set version_id = vv.id, clave = vv.clave, tipo = vv.tipo, ancho_m = vv.ancho_m, alto_m = vv.alto_m, antepecho_m = vv.antepecho_m, "
                "concepto_id = null, jambas = null from vano_version vv where vv.id = :ver and v.id = :id"
            ),
            {"ver": str(version_id), "id": str(vano_id)},
        )

    async def datos_del_vano(self, vano_id: UUID) -> dict[str, Any] | None:
        """`{id, trazo_id, clave, tipo, ancho_m, posicion_m}` del vano, o `None` si no existe o no es visible."""
        fila = (
            await self._sesion.execute(
                text("select id, trazo_id, clave, tipo, ancho_m, posicion_m from vano where id = :id"), {"id": str(vano_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def fijar_concepto_o_jambas_del_vano(self, vano_id: UUID, *, concepto: tuple[UUID | None] | None = None, jambas: tuple[bool | None] | None = None) -> None:
        """Lo propio del vano: `concepto=(id,)` pone su concepto por pieza (`(None,)` vuelve al del tipo); `jambas=(b,)` pone sus jambas (`(None,)` vuelve al tipo). `None` no toca."""
        if concepto is not None:
            await self._sesion.execute(
                text("update vano set concepto_id = cast(:c as uuid) where id = :id"), {"c": str(concepto[0]) if concepto[0] else None, "id": str(vano_id)}
            )
        if jambas is not None:
            await self._sesion.execute(text("update vano set jambas = :j where id = :id"), {"j": jambas[0], "id": str(vano_id)})

    async def fijar_piezas_vano(self, vano_id: UUID, piezas: int) -> None:
        await self._sesion.execute(text("update vano set piezas = :p where id = :id"), {"p": piezas, "id": str(vano_id)})

    async def trazo_del_vano(self, vano_id: UUID) -> UUID | None:
        fila = (
            await self._sesion.execute(
                text("select trazo_id from vano where id = :id"), {"id": str(vano_id)}
            )
        ).scalar_one_or_none()
        return UUID(str(fila)) if fila is not None else None

    async def quitar_vano(self, vano_id: UUID) -> None:
        await self._sesion.execute(text("delete from vano where id = :id"), {"id": str(vano_id)})

    @recordada
    async def altura_base_de_trazo(self, trazo_id: UUID) -> Decimal:
        return (await _altura_base_con_origen(self._sesion, trazo_id))[0]

    async def altura_base_con_origen(self, trazo_id: UUID) -> tuple[Decimal, str]:
        return await _altura_base_con_origen(self._sesion, trazo_id)

    async def versiones_de_la_plantilla(self, plantilla_id: UUID) -> list[dict[str, Any]]:
        """Todas las versiones del artefacto al que pertenece `plantilla_id` (la más nueva primero), con lo que decide si se traza; vacío si no existe o la base no tiene 0133."""
        if not await _hay_columna(self._sesion, "trazo", "muro_plantilla_id"):
            return []
        filas = (
            await self._sesion.execute(
                text(
                    "select v.id, v.raiz_id, v.version, v.vigente, v.nombre, v.validacion, v.clave from muro_plantilla p "
                    "join muro_plantilla v on v.raiz_id = p.raiz_id where p.id = :p order by v.version desc"
                ),
                {"p": str(plantilla_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_plantilla_del_trazo(self, trazo_id: UUID, plantilla_id: UUID) -> None:
        """Deja la plantilla (la versión) elegida en el trazo al nacer, sin tocar su tipo ni su acabado (0133)."""
        if not await _hay_columna(self._sesion, "trazo", "muro_plantilla_id"):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0133 (plantillas de muro) en esta base.")
        hay = (
            await self._sesion.execute(text("select 1 from muro_plantilla where id = :p"), {"p": str(plantilla_id)})
        ).scalar_one_or_none()
        if hay is None:
            raise ErrorDeCuantificacion("La plantilla de muro no existe o está fuera de tu alcance.")
        await self._sesion.execute(
            text("update trazo set muro_plantilla_id = :p where id = :t"), {"p": str(plantilla_id), "t": str(trazo_id)}
        )

    async def fijar_nivel_piso_techo(self, trazo_id: UUID, nivel_id: UUID | None) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text("update trazo set nivel_piso_techo_id = cast(:n as uuid) where id = :t"), {"n": str(nivel_id) if nivel_id else None, "t": str(trazo_id)}
                )
        except DBAPIError as e:
            if "misma planta" in str(e.orig):
                raise ErrorDeCuantificacion("El nivel tiene que ser de la misma planta que la hoja del muro.") from e
            raise

    @recordada
    async def altura_de_la_conversion(self, trazo_id: UUID) -> Decimal | None:
        """La altura con que ya se mide el trazo: el `alt` de la conversión vigente de un enlace en m² o m³ (sin partes). Lo
        guardado conserva esa altura (Q1): el driver no la mueve."""
        clave = str(UUID(str(trazo_id)))
        return (await self._alturas_de_conversion([clave])).get(clave)

    async def _alturas_de_conversion(self, ids: list[str]) -> dict[str, Decimal | None]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select distinct on (e.trazo_id) e.trazo_id,
                           case when coalesce(jsonb_array_length(e.conversion->'partes'), 0) = 0 then (e.conversion->>'alt')::numeric
                                -- Un muro con partes (cuerpo y enrase del desnivel) sube hasta el tope de sus partes: eso es lo que sube un castillo.
                                else (select max((p->>'hasta_m')::numeric) from jsonb_array_elements(e.conversion->'partes') p) end as altura
                      from enlace_cuantificacion e
                     where e.trazo_id = any(cast(:ids as uuid[])) and e.vigente and e.conversion is not null
                       and (nullif(e.conversion->>'alt', '') is not null or coalesce(jsonb_array_length(e.conversion->'partes'), 0) > 0)
                       and e.conversion->>'modo' in ('area', 'vol')
                     order by e.trazo_id, e.created_at, e.id
                    """
                ),
                {"ids": ids},
            )
        ).mappings().all()
        return {str(f["trazo_id"]): Decimal(str(f["altura"])) if f["altura"] is not None else None for f in filas}

    @recordada
    async def conversion_de_altura(self, trazo_id: UUID) -> dict[str, Any] | None:
        clave = str(UUID(str(trazo_id)))
        return (await self._conversiones_de_altura([clave])).get(clave)

    async def _conversiones_de_altura(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select distinct on (e.trazo_id) e.trazo_id, e.conversion
                      from enlace_cuantificacion e
                     where e.trazo_id = any(cast(:ids as uuid[])) and e.vigente and e.conversion is not null and e.conversion->>'modo' in ('area', 'vol')
                     order by e.trazo_id, e.created_at, e.id
                    """
                ),
                {"ids": ids},
            )
        ).mappings().all()
        return {str(f["trazo_id"]): dict(f["conversion"]) if isinstance(f["conversion"], dict) else dict(json.loads(f["conversion"])) for f in filas}

    @recordada
    async def muro_de_trazo(self, trazo_id: UUID) -> dict[str, Any]:
        """Cómo cuenta el muro: altura, caras y partes. Con la migración 0110 pendiente, los valores de defecto."""
        clave = str(UUID(str(trazo_id)))
        return (await self._muros([clave])).get(clave, _muro_por_defecto())

    async def _muros(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        if not await _hay_muro(self._sesion):
            return {}
        filas = (
            await self._sesion.execute(
                text("select id, muro_altura_m, muro_caras, muro_cara, muro_partes from trazo where id = any(cast(:ids as uuid[]))"),
                {"ids": ids},
            )
        ).mappings().all()
        return {
            str(f["id"]): {"altura_m": f["muro_altura_m"], "caras": f["muro_caras"] or 2, "cara": f["muro_cara"], "partes": f["muro_partes"]}
            for f in filas
        }

    async def revestimiento_de_trazo(self, trazo_id: UUID) -> dict[str, Any]:
        """A qué muro y cara pertenece un revestimiento (0125). Sin la migración o sin ligar: todo ``None``."""
        vacio: dict[str, Any] = {"muro_id": None, "cara": None, "plano_id": None}
        fila = (
            await self._sesion.execute(
                text("select plano_id from trazo where id = :id"), {"id": str(trazo_id)}
            )
        ).mappings().one_or_none()
        if fila is None:
            return vacio
        vacio["plano_id"] = fila["plano_id"]
        if not await _hay_columna(self._sesion, "trazo", "revestimiento_de"):
            return vacio
        liga = (
            await self._sesion.execute(
                text("select revestimiento_de, revestimiento_cara from trazo where id = :id"), {"id": str(trazo_id)}
            )
        ).mappings().one()
        return {"muro_id": liga["revestimiento_de"], "cara": liga["revestimiento_cara"], "plano_id": fila["plano_id"]}

    async def ligar_revestimiento(self, *, trazo_id: UUID, muro_id: UUID | None, cara: str | None) -> None:
        if not await _hay_columna(self._sesion, "trazo", "revestimiento_de"):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0125 (revestimiento de un muro) en esta base.")
        await self._sesion.execute(
            text("update trazo set revestimiento_de = cast(:m as uuid), revestimiento_cara = :c where id = :id"),
            {"m": str(muro_id) if muro_id else None, "c": cara, "id": str(trazo_id)},
        )

    async def clasificacion_de_muro(self, trazo_id: UUID) -> dict[str, Any]:
        """Tipo de muro y acabado (0124, F-22), y desde la 0133 su material, ubicación y plantilla. Sin la migración o sin
        clasificar: ``tipo`` ``None`` y ``acabado`` ``None``."""
        vacio: dict[str, Any] = {
            "tipo": None, "acabado": None, "material": None, "ubicacion": None, "plantilla_id": None, "tipo_por_confirmar": False,
        }
        if not await _hay_columna(self._sesion, "trazo", "muro_tipo"):
            return vacio
        con_plantilla = await _hay_columna(self._sesion, "trazo", "muro_plantilla_id")
        extra = (
            "muro_material, muro_ubicacion, muro_plantilla_id, muro_tipo_por_confirmar"
            if con_plantilla
            else "null as muro_material, null as muro_ubicacion, null as muro_plantilla_id, false as muro_tipo_por_confirmar"
        )
        fila = (
            await self._sesion.execute(
                text(f"select muro_tipo, muro_acabado, {extra} from trazo where id = :id"), {"id": str(trazo_id)}
            )
        ).mappings().one_or_none()
        if fila is None:
            return vacio
        return {
            "tipo": fila["muro_tipo"],
            "acabado": fila["muro_acabado"],
            "material": fila["muro_material"],
            "ubicacion": fila["muro_ubicacion"],
            "plantilla_id": fila["muro_plantilla_id"],
            "tipo_por_confirmar": bool(fila["muro_tipo_por_confirmar"]),
        }

    async def clasificar_muro(
        self,
        *,
        trazo_id: UUID,
        tipo: str | None,
        acabado: dict[str, Any] | None,
        material: str | None = None,
        ubicacion: str | None = None,
        plantilla_id: UUID | None = None,
    ) -> None:
        """Guarda la clasificación del muro. Al fijar un tipo (o quitarlo) el muro deja de estar «por confirmar» (0133)."""
        if not await _hay_columna(self._sesion, "trazo", "muro_tipo"):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0124 (tipo de muro y acabado) en esta base.")
        if not await _hay_columna(self._sesion, "trazo", "muro_plantilla_id"):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0133 (plantillas de muro) en esta base.")
        await self._sesion.execute(
            text(
                "update trazo set muro_tipo = :t, muro_acabado = cast(:a as jsonb), muro_material = :m, muro_ubicacion = :u, "
                "muro_plantilla_id = cast(:p as uuid), muro_tipo_por_confirmar = false where id = :id"
            ),
            {
                "t": tipo, "a": json.dumps(acabado) if acabado is not None else None, "m": material, "u": ubicacion,
                "p": str(plantilla_id) if plantilla_id else None, "id": str(trazo_id),
            },
        )

    async def fijar_ubicacion_de_muro(self, trazo_id: UUID, ubicacion: str) -> None:
        """Solo cambia la ubicación (la regla de «personalizada»); el tipo, el material y el acabado quedan como estaban."""
        if await _hay_columna(self._sesion, "trazo", "muro_ubicacion"):
            await self._sesion.execute(
                text("update trazo set muro_ubicacion = :u where id = :id"), {"u": ubicacion, "id": str(trazo_id)}
            )

    async def plantilla_de_muro(self, trazo_id: UUID) -> dict[str, Any] | None:
        """La plantilla (la versión) que eligió el trazo, con lo que decide si admite castillos ubicados (0133); `None` si no
        eligió ninguna o la base aún no tiene la migración."""
        if not await _hay_columna(self._sesion, "trazo", "muro_plantilla_id"):
            return None
        fila = (
            await self._sesion.execute(
                text(
                    "select p.id, p.raiz_id, p.version, p.nombre, p.tipo, p.material, p.ubicacion, p.elementos, p.validacion "
                    "from trazo t join muro_plantilla p on p.id = t.muro_plantilla_id where t.id = :id"
                ),
                {"id": str(trazo_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def fijar_muro(
        self,
        *,
        trazo_id: UUID,
        altura_m: Decimal | None,
        caras: int,
        cara: str | None,
        partes: list[dict[str, Any]] | None,
        factor: Decimal,
    ) -> int:
        """Guarda cómo cuenta el muro y rehace el factor de sus enlaces de largo en m² (los de factor distinto de 1).
        Devuelve cuántos enlaces cambió."""
        if not await _hay_muro(self._sesion):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0110 (muros por caras y partes) en esta base.")
        await self._sesion.execute(
            text(
                "update trazo set muro_altura_m = :h, muro_caras = :c, muro_cara = :cara, "
                "muro_partes = cast(:partes as jsonb) where id = :id"
            ),
            {
                "h": altura_m,
                "c": caras,
                "cara": cara,
                "partes": json.dumps(partes) if partes else None,
                "id": str(trazo_id),
            },
        )
        res = await self._sesion.execute(
            text(
                "update enlace_cuantificacion set factor = :f "
                "where trazo_id = :id and vigente and medida = 'longitud' and factor <> 1"
            ),
            {"f": factor, "id": str(trazo_id)},
        )
        return int(res.rowcount or 0)

    async def uniones_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Qué pasa en cada extremo del muro (0111). Sin la tabla, nada."""
        if not await _hay_tabla(self._sesion, "trazo_union"):
            return []
        filas = (
            await self._sesion.execute(
                text("select extremo, op, con_trazo_id from trazo_union where trazo_id = :t order by extremo"),
                {"t": str(trazo_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def candidatos_de_union(self, trazo_id: UUID, radio_m: Decimal) -> list[dict[str, Any]]:
        """Las otras líneas del mismo plano y versión que quedan a menos de `radio_m` de cada extremo del muro."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with t as (
                      select tr.plano_id, tr.version_plano, tr.geometria,
                             ST_StartPoint(tr.geometria) as ini, ST_EndPoint(tr.geometria) as fin,
                             coalesce(p.escala_m_por_unidad, 1) as esc
                        from trazo tr join plano p on p.id = tr.plano_id
                       where tr.id = :t and ST_GeometryType(tr.geometria) = 'ST_LineString'
                    )
                    select e.extremo, o.id as trazo_id, o.grosor_m,
                           ST_Distance(case e.extremo when 'ini' then t.ini else t.fin end, o.geometria) * t.esc as distancia_m
                      from t
                      cross join (values ('ini'), ('fin')) as e(extremo)
                      join trazo o on o.plano_id = t.plano_id and o.version_plano = t.version_plano and o.id <> :t
                                  and ST_GeometryType(o.geometria) = 'ST_LineString'
                     where ST_Distance(case e.extremo when 'ini' then t.ini else t.fin end, o.geometria) * t.esc <= :r
                     order by e.extremo, distancia_m
                    """
                ),
                {"t": str(trazo_id), "r": radio_m},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_union(self, *, trazo_id: UUID, extremo: str, op: str, con_trazo_id: UUID, autor_id: UUID) -> None:
        if not await _hay_tabla(self._sesion, "trazo_union"):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0111 (uniones de muro) en esta base.")
        await self._sesion.execute(
            text(
                """
                insert into trazo_union (org_id, trazo_id, extremo, op, con_trazo_id, autor_id)
                select t.org_id, t.id, :e, :op, :c, :a from trazo t where t.id = :t
                on conflict (trazo_id, extremo) do update set op = excluded.op, con_trazo_id = excluded.con_trazo_id,
                                                              autor_id = excluded.autor_id
                """
            ),
            {"t": str(trazo_id), "e": extremo, "op": op, "c": str(con_trazo_id), "a": str(autor_id)},
        )

    async def quitar_union(self, *, trazo_id: UUID, extremo: str) -> None:
        if await _hay_tabla(self._sesion, "trazo_union"):
            await self._sesion.execute(
                text("delete from trazo_union where trazo_id = :t and extremo = :e"), {"t": str(trazo_id), "e": extremo}
            )

    async def fusionar(self, *, trazo_id: UUID, con_trazo_id: UUID, tolerancia_m: Decimal) -> str | None:
        """Junta dos líneas que se tocan en un extremo en una sola (la primera conserva su identidad). Devuelve el motivo
        si no se puede; `None` si se fusionaron."""
        s = self._sesion
        fila = (
            await s.execute(
                text(
                    """
                    select a.plano_id = b.plano_id and a.version_plano = b.version_plano as mismo_plano,
                           ST_GeometryType(a.geometria) = 'ST_LineString' and ST_GeometryType(b.geometria) = 'ST_LineString' as lineas,
                           coalesce(a.grosor_m, -1) = coalesce(b.grosor_m, -1)
                             and coalesce(a.alineacion, '') = coalesce(b.alineacion, '') as mismo_cuerpo,
                           ST_LineMerge(ST_Union(a.geometria, b.geometria)) as unida,
                           least(ST_Distance(ST_StartPoint(a.geometria), ST_StartPoint(b.geometria)),
                                 ST_Distance(ST_StartPoint(a.geometria), ST_EndPoint(b.geometria)),
                                 ST_Distance(ST_EndPoint(a.geometria), ST_StartPoint(b.geometria)),
                                 ST_Distance(ST_EndPoint(a.geometria), ST_EndPoint(b.geometria))) * coalesce(p.escala_m_por_unidad, 1) as junta_m
                      from trazo a join trazo b on b.id = :b join plano p on p.id = a.plano_id
                     where a.id = :a
                    """
                ),
                {"a": str(trazo_id), "b": str(con_trazo_id)},
            )
        ).mappings().first()
        if fila is None:
            return "Uno de los muros no existe."
        if not fila["mismo_plano"]:
            return "Los dos muros deben ser del mismo plano y la misma versión."
        if not fila["lineas"]:
            return "Solo se fusionan líneas."
        if not fila["mismo_cuerpo"]:
            return "Los dos muros deben tener el mismo grosor y la misma alineación."
        if fila["junta_m"] is None or Decimal(str(fila["junta_m"])) > tolerancia_m:
            return "Los muros deben encontrarse en un extremo para fusionarse."
        conjuntos = (
            await s.execute(
                text(
                    """
                    select (select coalesce(array_agg(distinct concat(tipo_nodo, coalesce(actividad_id::text, ''), coalesce(prototipo_nodo_id::text, ''), coalesce(matriz_concepto_id::text, ''), medida, factor)), '{}')
                              from enlace_cuantificacion where trazo_id = :a and vigente)
                         = (select coalesce(array_agg(distinct concat(tipo_nodo, coalesce(actividad_id::text, ''), coalesce(prototipo_nodo_id::text, ''), coalesce(matriz_concepto_id::text, ''), medida, factor)), '{}')
                              from enlace_cuantificacion where trazo_id = :b and vigente) as iguales
                    """
                ),
                {"a": str(trazo_id), "b": str(con_trazo_id)},
            )
        ).scalar_one()
        if not conjuntos:
            return "Los dos muros miden cosas distintas: para fusionarlos deben alimentar lo mismo."
        tiene_vanos = (
            await s.execute(text("select to_regclass('public.vano') is not null and exists (select 1 from vano where trazo_id = :b)"), {"b": str(con_trazo_id)})
        ).scalar_one()
        if tiene_vanos:
            return "El muro que se absorbe tiene vanos: quítalos o muévelos antes de fusionar."
        if fila["unida"] is None:
            return "La unión no forma una sola línea."
        res = await s.execute(
            text("update trazo set geometria = ST_LineMerge(ST_Union(geometria, (select geometria from trazo where id = :b))) where id = :a and ST_GeometryType(ST_LineMerge(ST_Union(geometria, (select geometria from trazo where id = :b)))) = 'ST_LineString'"),
            {"a": str(trazo_id), "b": str(con_trazo_id)},
        )
        if not res.rowcount:
            return "La unión no forma una sola línea."
        if await _hay_tabla(s, "trazo_union"):
            await s.execute(text("update trazo_union set con_trazo_id = :a where con_trazo_id = :b and trazo_id <> :a"), {"a": str(trazo_id), "b": str(con_trazo_id)})
            await s.execute(text("delete from trazo_union where trazo_id in (:a, :b) and con_trazo_id in (:a, :b)"), {"a": str(trazo_id), "b": str(con_trazo_id)})
        await s.execute(text("delete from trazo where id = :b"), {"b": str(con_trazo_id)})
        return None

    @recordada
    async def vanos_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        clave = str(UUID(str(trazo_id)))
        return (await self._vanos([clave])).get(clave, [])

    async def _vanos(self, ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        hoja = "v.bisagra, v.lado_hoja, v.apertura_grados" if await _hay_hoja(self._sesion) else "1 as bisagra, 1 as lado_hoja, 90 as apertura_grados"
        hoja += ", v.lado_muro" if await _hay_columna(self._sesion, "vano", "lado_muro") else ", 0 as lado_muro"
        hoja += ", v.elemento_uid" if await _hay_columna(self._sesion, "vano", "elemento_uid") else ", null as elemento_uid"
        con_concepto = await _hay_columna(self._sesion, "vano", "version_id")
        if con_concepto:
            hoja += ", " + COLUMNAS_DEL_CONCEPTO_DEL_VANO_SQL
        union = UNIR_CONCEPTO_DEL_VANO_SQL if con_concepto else ""
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select v.trazo_id as del_trazo, v.id, v.clave, v.tipo, v.ancho_m, v.alto_m, v.antepecho_m, v.piezas, v.posicion_m, v.llega_al_piso, {hoja}
                      from vano v {union} where v.trazo_id = any(cast(:ids as uuid[])) order by v.created_at, v.posicion_m nulls last, v.id
                    """  # noqa: S608
                ),
                {"ids": ids},
            )
        ).mappings().all()
        salida: dict[str, list[dict[str, Any]]] = {}
        for f in filas:
            vano = dict(f)
            salida.setdefault(str(vano.pop("del_trazo")), []).append(vano)
        return salida

    @recordada
    async def largo_del_eje(self, trazo_id: UUID) -> Decimal:
        """El largo del eje de una línea en metros (con la escala calibrada del plano; sin calibrar, en unidades de plano). Es lo
        que miden las posiciones de los vanos a lo largo del muro (`posicion_m`)."""
        clave = str(UUID(str(trazo_id)))
        return (await self._largos([clave])).get(clave, Decimal(0))

    async def _largos(self, ids: list[str]) -> dict[str, Decimal]:
        filas = (
            await self._sesion.execute(
                text(
                    "select t.id, ST_Length(app.geometria_efectiva(t.id, t.geometria)) * coalesce(p.escala_m_por_unidad, 1) as largo "
                    "from trazo t join plano p on p.id = t.plano_id where t.id = any(cast(:ids as uuid[]))"
                ),
                {"ids": ids},
            )
        ).mappings().all()
        return {str(f["id"]): Decimal(str(f["largo"])) for f in filas if f["largo"] is not None}

    async def quitar_instancias_de_plantilla(self, trazo_id: UUID, uids: list[str] | None = None) -> int:
        """Quita los vanos del trazo que son instancias de un elemento de la plantilla (`elemento_uid`); los demás vanos no se tocan. Con
        `uids` solo los de esos usos del elemento (lo que la plantilla coloca: un castillo sembrado a mano de otro K no se toca); sin ellos,
        todos los que traen elemento. Devuelve cuántos quitó."""
        if not await _hay_columna(self._sesion, "vano", "elemento_uid"):
            return 0
        if uids is not None and not uids:
            return 0
        r = await self._sesion.execute(
            text(
                "delete from vano where trazo_id = :t and elemento_uid is not null"
                + (" and elemento_uid = any(cast(:u as text[]))" if uids is not None else "")
            ),
            {"t": str(trazo_id)} | ({"u": uids} if uids is not None else {}),
        )
        return int(getattr(r, "rowcount", 0) or 0)

    async def fijar_hoja(self, vano_id: UUID, *, bisagra: int, lado_hoja: int, apertura_grados: int) -> None:
        if not await _hay_hoja(self._sesion):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0113 (hoja de las puertas) en esta base.")
        await self._sesion.execute(
            text("update vano set bisagra = :b, lado_hoja = :l, apertura_grados = :a where id = :id"),
            {"b": bisagra, "l": lado_hoja, "a": apertura_grados, "id": str(vano_id)},
        )

    async def crear_hueco(
        self, *, trazo_id: UUID, geometria_wkt: str, autor_id: UUID
    ) -> UUID:
        """El hueco es un trazo hijo del área, de la misma versión de plano y sin enlaces."""
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into trazo
                        (org_id, plano_id, version_plano, capa, geometria,
                         fuente, autor_id, hueco_de)
                    select t.org_id, t.plano_id, t.version_plano, t.capa,
                           ST_GeomFromText(:wkt, 0), t.fuente, :autor_id, t.id
                      from trazo t
                     where t.id = :id
                    returning id
                    """
                ),
                {"id": str(trazo_id), "wkt": geometria_wkt, "autor_id": str(autor_id)},
            )
        ).scalar_one()

    async def motivo_de_geometria_invalida(self, geometria_wkt: str) -> str | None:
        """Por qué el WKT no sirve para medir, o `None` si sirve.

        Dos cosas distintas pasan por aquí: un texto que ni siquiera es WKT
        (PostGIS lo rechaza al leerlo) y una geometría bien formada pero
        **inválida**, como un polígono cuyos bordes se cruzan. La segunda es la
        peligrosa: PostGIS la acepta y `ST_Area` devuelve 0 en silencio, así que
        el trazo sumaría cero a la cantidad sin que nadie lo notara.

        El `SAVEPOINT` (`begin_nested`) es lo que permite probar un WKT roto sin
        abortar la transacción de quien llama.
        """
        try:
            async with self._sesion.begin_nested():
                fila = (
                    await self._sesion.execute(
                        text(
                            """
                            select ST_IsValid(g) as valida,
                                   ST_IsValidReason(g) as motivo,
                                   ST_IsEmpty(g) as vacia
                              from (select ST_GeomFromText(:wkt, 0) as g) s
                            """
                        ),
                        {"wkt": geometria_wkt},
                    )
                ).one()
        except DBAPIError:
            return "No es una geometría WKT válida (revisa que tenga los puntos que su forma exige)."
        if fila.vacia:
            return "La geometría está vacía."
        if not fila.valida:
            return f"La geometría es inválida: {fila.motivo}."
        return None

    async def obtener(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, plano_id, version_plano, autor_id,
                           aprobado_por, aprobado_en, hueco_de
                      from trazo
                     where id = :id
                    """
                ),
                {"id": str(trazo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def crear_propuesta(
        self,
        *,
        plano_id: UUID,
        version_plano: int,
        geometria_wkt: str,
        autor_id: UUID,
        origen: str,
        actividad_id: UUID,
        medida: str,
        confianza: Decimal | None,
    ) -> UUID:
        """Un trazo propuesto por una herramienta automática: sin enlaces, no suma nada."""
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into trazo
                        (org_id, plano_id, version_plano, geometria, fuente, autor_id,
                         propuesta, propuesta_origen, propuesta_actividad_id, propuesta_medida,
                         propuesta_confianza)
                    values
                        (cast(current_setting('app.org_id') as uuid), :plano, :version,
                         ST_GeomFromText(:wkt, 0), cast('pdf' as fuente_trazo), :autor,
                         true, :origen, :actividad, :medida, :confianza)
                    returning id
                    """
                ),
                {
                    "plano": str(plano_id),
                    "version": version_plano,
                    "wkt": geometria_wkt,
                    "autor": str(autor_id),
                    "origen": origen,
                    "actividad": str(actividad_id),
                    "medida": medida,
                    "confianza": confianza,
                },
            )
        ).scalar_one()

    async def propuestas(self, plano_id: UUID, trazo_ids: list[UUID]) -> list[dict[str, Any]]:
        """Las propuestas pendientes de esos trazos (los que no lo son no vuelven)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select id, plano_id, propuesta_actividad_id as actividad_id,
                           propuesta_medida as medida, propuesta_origen as origen
                      from trazo
                     where plano_id = :plano and propuesta and id = any(cast(:ids as uuid[]))
                    """
                ),
                {"plano": str(plano_id), "ids": [str(i) for i in trazo_ids]},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def aceptar_propuesta(self, trazo_id: UUID) -> None:
        await self._sesion.execute(text("update trazo set propuesta = false where id = :id"), {"id": str(trazo_id)})

    async def para_traer(self, trazo_id: UUID) -> dict[str, Any] | None:
        """Todo lo que hace falta para dibujar el mismo trazo en otra versión del plano."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.plano_id, t.hueco_de, t.capa, t.fuente::text as fuente,
                           t.grosor_m, t.alineacion, t.forma, t.pendiente_pct,
                           ST_AsText(t.geometria) as geometria_wkt
                      from trazo t
                     where t.id = :id
                    """
                ),
                {"id": str(trazo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def huecos_de(self, trazo_id: UUID) -> list[str]:
        """Los huecos de un trazo, cada uno como WKT."""
        filas = (
            await self._sesion.execute(
                text("select ST_AsText(geometria) from trazo where hueco_de = :id order by created_at, id"),
                {"id": str(trazo_id)},
            )
        ).scalars().all()
        return list(filas)

    async def trasladar(self, geometria_wkt: str, dx: Decimal, dy: Decimal) -> str:
        """El mismo WKT corrido (dx, dy) unidades de plano: el alineado de una versión con otra."""
        return (
            await self._sesion.execute(
                text("select ST_AsText(ST_Translate(ST_GeomFromText(:wkt, 0), :dx, :dy))"),
                {"wkt": geometria_wkt, "dx": float(dx), "dy": float(dy)},
            )
        ).scalar_one()

    async def aprobar(self, *, trazo_id: UUID, aprobador_id: UUID) -> bool:
        # `aprobado_por is null`: la primera aprobación manda y no se pisa.
        resultado = await self._sesion.execute(
            text(
                """
                update trazo
                   set aprobado_por = :aprobador_id, aprobado_en = now()
                 where id = :id and aprobado_por is null
                """
            ),
            {"id": str(trazo_id), "aprobador_id": str(aprobador_id)},
        )
        return resultado.rowcount == 1

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los trazos de un plano con sus enlaces, en dos consultas.

        `ST_AsGeoJSON(geometria, 9, 0)`: sin la propiedad `crs` (opción 0) —
        las coordenadas son **de plano**, SRID 0, no lon/lat (MODELO.md §1b,
        "Coordenadas de plano, no geográficas"); un `crs` inventado haría
        creer a un visor que son geográficas.
        """
        trazos = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.version_plano, t.capa, t.fuente, t.autor_id,
                           t.aprobado_por, t.aprobado_en, t.created_at,
                           t.grosor_m, t.alineacion, t.forma, t.pendiente_pct, t.medicion_id,
                           t.propuesta, t.propuesta_origen, t.propuesta_actividad_id,
                           t.propuesta_medida, t.propuesta_confianza,
                           -- Tipo de muro y acabado (0124), con la misma tolerancia a la base sin migrar.
                           to_jsonb(t)->>'muro_tipo' as muro_tipo, to_jsonb(t)->'muro_acabado' as muro_acabado,
                           -- Material, ubicación y plantilla del muro (0133).
                           to_jsonb(t)->>'muro_material' as muro_material, to_jsonb(t)->>'muro_ubicacion' as muro_ubicacion,
                           to_jsonb(t)->>'muro_plantilla_id' as muro_plantilla_id,
                           -- El muro al que pertenece un revestimiento y su cara (0125).
                           to_jsonb(t)->>'revestimiento_de' as revestimiento_de, to_jsonb(t)->>'revestimiento_cara' as revestimiento_cara,
                           -- El rol de losa de un polígono y el punto de nivel exterior (0137).
                           to_jsonb(t)->>'losa_zona_id' as losa_zona_id, to_jsonb(t)->>'losa_espesor_m' as losa_espesor_m,
                           to_jsonb(t)->>'nivel_exterior_m' as nivel_exterior_m, to_jsonb(t)->>'rotulo' as rotulo,
                           -- El espacio donde cae el trazo y, si el muro es compartido, el otro y el reparto (0143).
                           to_jsonb(t)->>'espacio_id' as espacio_id, to_jsonb(t)->>'espacio_comparte_id' as espacio_comparte_id,
                           to_jsonb(t)->>'espacio_reparto_pct' as espacio_reparto_pct,
                           (select count(*) from trazo h where h.hueco_de = t.id) as n_huecos,
                           (t.version_plano < p.version) as por_revisar,
                           -- La geometría que se dibuja y se mide es la efectiva: con sus huecos.
                           ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson
                      from trazo t
                      join plano p on p.id = t.plano_id
                     where t.plano_id = :plano_id and t.hueco_de is null
                     order by t.created_at, t.id
                    """
                ),
                {"plano_id": str(plano_id)},
            )
        ).mappings().all()

        enlaces = (
            await self._sesion.execute(
                text(
                    f"""
                    select e.id, e.trazo_id, e.tipo_nodo, e.actividad_id,
                           e.prototipo_nodo_id, e.matriz_concepto_id, e.medida, e.factor,
                           e.vigente, {await _medida_valor_sql(self._sesion)} as medida_valor
                      from enlace_cuantificacion e
                      join trazo t on t.id = e.trazo_id
                      join plano p on p.id = t.plano_id
                     where t.plano_id = :plano_id
                     order by e.created_at, e.id
                    """
                ),
                {"plano_id": str(plano_id)},
            )
        ).mappings().all()

        por_trazo: dict[Any, list[dict[str, Any]]] = {}
        for enlace in enlaces:
            por_trazo.setdefault(enlace["trazo_id"], []).append(dict(enlace))

        # Las conexiones de muro (0111): el cuerpo continúa en ese extremo; el plano cierra la esquina.
        conexiones: dict[Any, list[dict[str, Any]]] = {}
        if await _hay_tabla(self._sesion, "trazo_union"):
            for u in (
                await self._sesion.execute(
                    text(
                        """
                        select u.trazo_id, u.extremo, u.con_trazo_id
                          from trazo_union u join trazo t on t.id = u.trazo_id
                         where t.plano_id = :plano_id and u.op = 'conexion'
                         order by u.trazo_id, u.extremo
                        """
                    ),
                    {"plano_id": str(plano_id)},
                )
            ).mappings().all():
                conexiones.setdefault(u["trazo_id"], []).append(
                    {"extremo": u["extremo"], "con_trazo_id": u["con_trazo_id"]}
                )

        # Qué trazos son recorridos de una instalación, en una sola consulta: qué servicio es cada uno lo dice el dominio.
        recorridos = {
            r["trazo_id"]: (r["elemento_clave"], r["servicio_de_agua"])
            for r in (await self._sesion.execute(text(_RECORRIDOS_DEL_PLANO_SQL), {"plano_id": str(plano_id)})).mappings().all()
        }

        return [
            {
                **{k: v for k, v in trazo.items() if k != "geojson"},
                "geometria": json.loads(trazo["geojson"]),
                "enlaces": por_trazo.get(trazo["id"], []),
                "conexiones": conexiones.get(trazo["id"], []),
                "recorrido": recorridos.get(trazo["id"]),
            }
            for trazo in trazos
        ]


class RepositorioEnlacesCuantificacionSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(
        self,
        *,
        trazo_id: UUID,
        actividad_id: UUID | None,
        prototipo_nodo_id: UUID | None,
        medida: str,
        factor: Decimal,
        vigente: bool = True,
        matriz_concepto_id: UUID | None = None,
        asignacion_id: UUID | None = None,
        conversion: dict[str, Any] | None = None,
    ) -> UUID:
        """`tipo_nodo` no se pide: se deriva de cuál de
        `actividad_id`/`prototipo_nodo_id` llegó lleno, igual que
        `desviaciones_sql.RepositorioDesviacionesSQL.crear` deriva
        `tipo_nodo` de `insumo_id`/`concepto_id` — así no puede llegar un
        `tipo_nodo` que contradiga a los ids que sí se escriben."""
        tipo_nodo = "actividad" if actividad_id else "prototipo_nodo"
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into enlace_cuantificacion
                        (org_id, trazo_id, tipo_nodo, actividad_id,
                         prototipo_nodo_id, medida, factor, vigente, matriz_concepto_id,
                         asignacion_id, conversion)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         :trazo_id, cast(:tipo_nodo as tipo_nodo_cuantificacion),
                         cast(:actividad_id as uuid),
                         cast(:prototipo_nodo_id as uuid),
                         cast(:medida as medida_cuantificacion),
                         :factor, :vigente, cast(:matriz_concepto_id as uuid),
                         cast(:asignacion_id as uuid), cast(:conversion as jsonb))
                    returning id
                    """
                    if conversion is not None
                    else """
                    insert into enlace_cuantificacion
                        (org_id, trazo_id, tipo_nodo, actividad_id,
                         prototipo_nodo_id, medida, factor, vigente, matriz_concepto_id,
                         asignacion_id)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         :trazo_id, cast(:tipo_nodo as tipo_nodo_cuantificacion),
                         cast(:actividad_id as uuid),
                         cast(:prototipo_nodo_id as uuid),
                         cast(:medida as medida_cuantificacion),
                         :factor, :vigente, cast(:matriz_concepto_id as uuid),
                         cast(:asignacion_id as uuid))
                    returning id
                    """
                ),
                {
                    **({"conversion": json.dumps(conversion)} if conversion is not None else {}),
                    "trazo_id": str(trazo_id),
                    "tipo_nodo": tipo_nodo,
                    "actividad_id": str(actividad_id) if actividad_id else None,
                    "prototipo_nodo_id": (
                        str(prototipo_nodo_id) if prototipo_nodo_id else None
                    ),
                    "medida": medida,
                    "factor": factor,
                    "vigente": vigente,
                    "matriz_concepto_id": str(matriz_concepto_id) if matriz_concepto_id else None,
                    "asignacion_id": str(asignacion_id) if asignacion_id else None,
                },
            )
        ).scalar_one()
        return fila

    async def obtener(self, enlace_id: UUID) -> dict[str, Any] | None:
        conversion = "conversion" if await _hay_conversion(self._sesion) else "null::jsonb as conversion"
        fila = (
            await self._sesion.execute(
                text(
                    f"""
                    select id, trazo_id, tipo_nodo, actividad_id,
                           prototipo_nodo_id, matriz_concepto_id, medida, factor, vigente,
                           created_at, {conversion}
                      from enlace_cuantificacion
                     where id = :id
                    """
                ),
                {"id": str(enlace_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def altura_base_de_trazo(self, trazo_id: UUID) -> Decimal:
        return (await _altura_base_con_origen(self._sesion, trazo_id))[0]

    async def calcular_conversion(self, trazo_id: UUID, conversion: dict[str, Any]) -> dict[str, Any]:
        """La cantidad de un trazo con una conversión, calculada por la base (`app.cantidad_conversion`, 0114): la
        misma cuenta que se guarda al aplicar, así la vista previa nunca difiere."""
        if not await _hay_conversion(self._sesion):
            raise ErrorDeCuantificacion("Falta aplicar la migración 0114 (conversión del enlace) en esta base.")
        r = (
            await self._sesion.execute(
                text("select app.cantidad_conversion(:t, cast(:c as jsonb))"),
                {"t": str(trazo_id), "c": json.dumps(conversion)},
            )
        ).scalar_one()
        return dict(r if isinstance(r, dict) else json.loads(r))

    async def unidad_del_concepto(self, enlace: dict[str, Any]) -> str | None:
        """La unidad (`m2`, `ml`, `pza`…) del concepto al que cuenta el enlace."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select u.clave
                      from concepto c
                      left join unidad u on u.id = c.unidad_id
                     where c.id = coalesce(
                             cast(:m as uuid),
                             (select concepto_id from actividad where id = cast(:a as uuid)),
                             (select concepto_id from prototipo_nodo where id = cast(:pn as uuid)))
                    """
                ),
                {
                    "a": str(enlace["actividad_id"]) if enlace.get("actividad_id") else None,
                    "pn": str(enlace["prototipo_nodo_id"]) if enlace.get("prototipo_nodo_id") else None,
                    "m": str(enlace["matriz_concepto_id"]) if enlace.get("matriz_concepto_id") else None,
                },
            )
        ).first()
        return str(fila[0]) if fila and fila[0] else None

    async def hermanos_del_mismo_tipo(self, enlace: dict[str, Any]) -> list[dict[str, Any]]:
        """Los otros enlaces vigentes al mismo nodo cuyo trazo es del mismo tipo de geometría (para «aplicar a todos»)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select e.id
                      from enlace_cuantificacion e
                      join trazo t on t.id = e.trazo_id
                      join trazo t0 on t0.id = :t0
                     where e.vigente and e.id <> :e
                       and e.actividad_id is not distinct from cast(:a as uuid)
                       and e.prototipo_nodo_id is not distinct from cast(:pn as uuid)
                       and e.matriz_concepto_id is not distinct from cast(:m as uuid)
                       and ST_GeometryType(t.geometria) = ST_GeometryType(t0.geometria)
                       and (t.grosor_m is null) = (t0.grosor_m is null)
                       and t.plano_id = t0.plano_id
                    """
                ),
                {
                    "e": str(enlace["id"]),
                    "t0": str(enlace["trazo_id"]),
                    "a": str(enlace["actividad_id"]) if enlace.get("actividad_id") else None,
                    "pn": str(enlace["prototipo_nodo_id"]) if enlace.get("prototipo_nodo_id") else None,
                    "m": str(enlace["matriz_concepto_id"]) if enlace.get("matriz_concepto_id") else None,
                },
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def marcar_no_vigente(self, enlace_id: UUID) -> None:
        await self._sesion.execute(
            text("update enlace_cuantificacion set vigente = false where id = :id"),
            {"id": str(enlace_id)},
        )

    async def enlaces_de_nodo(
        self,
        *,
        tipo_nodo: str,
        actividad_id: UUID | None,
        prototipo_nodo_id: UUID | None,
        matriz_concepto_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select e.id, e.vigente, e.factor, e.trazo_id, e.asignacion_id,
                           {await _medida_valor_sql(self._sesion)} as medida_valor
                      from enlace_cuantificacion e
                      join trazo t on t.id = e.trazo_id
                      join plano p on p.id = t.plano_id
                     where e.tipo_nodo = cast(:tipo_nodo as tipo_nodo_cuantificacion)
                       and (
                            (cast(:actividad_id as uuid) is not null
                             and e.actividad_id = cast(:actividad_id as uuid))
                         or (cast(:prototipo_nodo_id as uuid) is not null
                             and e.prototipo_nodo_id = cast(:prototipo_nodo_id as uuid))
                       )
                       -- La actividad entera no suma sus matrices internas, ni al revés.
                       and e.matriz_concepto_id is not distinct from cast(:matriz_concepto_id as uuid)
                       -- Una fuente por trazo (H3): si el trazo es un elemento, manda el elemento y su enlace directo no suma.
                       and t.elemento_parametrico_id is null
                    """
                ),
                {
                    "matriz_concepto_id": str(matriz_concepto_id) if matriz_concepto_id else None,
                    "tipo_nodo": tipo_nodo,
                    "actividad_id": str(actividad_id) if actividad_id else None,
                    "prototipo_nodo_id": (
                        str(prototipo_nodo_id) if prototipo_nodo_id else None
                    ),
                },
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def nodos_vigentes_de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los nodos distintos a los que enlazan, vigentes, los trazos de un
        plano: lo que hay que recalcular cuando cambia su escala."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select distinct e.tipo_nodo, e.actividad_id, e.prototipo_nodo_id,
                                    e.matriz_concepto_id
                      from enlace_cuantificacion e
                      join trazo t on t.id = e.trazo_id
                     where t.plano_id = :plano_id and e.vigente
                     order by e.tipo_nodo, e.actividad_id, e.prototipo_nodo_id,
                              e.matriz_concepto_id
                    """
                ),
                {"plano_id": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def vigentes_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Los enlaces vigentes de un trazo, uno por uno (a diferencia de los nodos distintos)."""
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select e.id, e.tipo_nodo, e.actividad_id, e.prototipo_nodo_id,
                           e.matriz_concepto_id, e.medida, e.factor,
                           {await _medida_valor_sql(self._sesion)} as medida_valor
                      from enlace_cuantificacion e
                      join trazo t on t.id = e.trazo_id
                      join plano p on p.id = t.plano_id
                     where e.trazo_id = :trazo_id and e.vigente
                     order by e.created_at, e.id
                    """
                ),
                {"trazo_id": str(trazo_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def nodos_vigentes_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Los nodos distintos a los que enlaza, vigentes, un trazo: lo que hay que
        recalcular cuando cambia lo que ese trazo mide (le abren un hueco)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select distinct e.tipo_nodo, e.actividad_id, e.prototipo_nodo_id,
                                    e.matriz_concepto_id
                      from enlace_cuantificacion e
                     where e.trazo_id = :trazo_id and e.vigente
                     order by e.tipo_nodo, e.actividad_id, e.prototipo_nodo_id,
                              e.matriz_concepto_id
                    """
                ),
                {"trazo_id": str(trazo_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def de_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select e.id, e.tipo_nodo, e.actividad_id,
                           e.prototipo_nodo_id, e.matriz_concepto_id, e.medida, e.factor, e.vigente,
                           {await _medida_valor_sql(self._sesion)} as medida_valor,
                           (t.elemento_parametrico_id is not null) as de_elemento,
                           (t.version_plano < p.version) as por_revisar,
                           coalesce(a.descripcion, pn.nombre) as descripcion,
                           coalesce(a.cant_base, pn.cantidad) as cant_base
                      from enlace_cuantificacion e
                      join trazo t on t.id = e.trazo_id
                      join plano p on p.id = t.plano_id
                      left join actividad a on a.id = e.actividad_id
                      left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                     where p.obra_id = :obra_id
                     order by e.created_at, e.id
                    """
                ),
                {"obra_id": str(obra_id)},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]


class RepositorioNotasPlanoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(
        self,
        *,
        plano_id: UUID,
        version_plano: int,
        ubicacion_wkt: str,
        autor_id: UUID,
        texto: str,
        actividad_id: UUID | None,
        tipo: str = "nota",
        destino_wkt: str | None = None,
    ) -> UUID:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into nota_plano
                        (org_id, plano_id, version_plano, ubicacion,
                         autor_id, texto, actividad_id, tipo, destino)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         :plano_id, :version_plano,
                         ST_GeomFromText(:ubicacion_wkt, 0),
                         :autor_id, :texto, cast(:actividad_id as uuid), :tipo,
                         case when cast(:destino_wkt as text) is null then null
                              else ST_GeomFromText(:destino_wkt, 0) end)
                    returning id
                    """
                ),
                {
                    "plano_id": str(plano_id),
                    "version_plano": version_plano,
                    "ubicacion_wkt": ubicacion_wkt,
                    "autor_id": str(autor_id),
                    "texto": texto,
                    "actividad_id": str(actividad_id) if actividad_id else None,
                    "tipo": tipo,
                    "destino_wkt": destino_wkt,
                },
            )
        ).scalar_one()
        return fila

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las notas de un plano, la ubicación como GeoJSON de plano (SRID 0,
        sin `crs`: mismo criterio que los trazos)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select n.id, n.version_plano, n.autor_id, n.texto,
                           n.actividad_id, n.created_at, n.tipo,
                           (n.version_plano < p.version) as por_revisar,
                           ST_AsGeoJSON(n.ubicacion, 9, 0) as geojson,
                           ST_AsGeoJSON(n.destino, 9, 0) as geojson_destino
                      from nota_plano n
                      join plano p on p.id = n.plano_id
                     where n.plano_id = :plano_id
                     order by n.created_at, n.id
                    """
                ),
                {"plano_id": str(plano_id)},
            )
        ).mappings().all()
        return [
            {
                **{k: v for k, v in fila.items() if k not in ("geojson", "geojson_destino")},
                "ubicacion": json.loads(fila["geojson"]),
                "destino": json.loads(fila["geojson_destino"]) if fila["geojson_destino"] else None,
            }
            for fila in filas
        ]


class RepositorioMatricesSQL:
    """Las matrices internas de una actividad y su cantidad medida (migración 0085, D-583)."""

    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def fijar_cantidad(
        self, *, actividad_id: UUID, concepto_id: UUID, cantidad: Decimal | None, origen: str = "trazos"
    ) -> None:
        if cantidad is None:
            await self._sesion.execute(
                text("delete from actividad_matriz where actividad_id = :a and concepto_id = :c"),
                {"a": str(actividad_id), "c": str(concepto_id)},
            )
            return
        con_origen = await _hay_columna(self._sesion, "actividad_matriz", "origen")
        await self._sesion.execute(
            text(
                f"""
                insert into actividad_matriz (org_id, obra_id, actividad_id, concepto_id, cantidad_medida{", origen" if con_origen else ""})
                select a.org_id, a.obra_id, a.id, cast(:concepto as uuid), :cantidad{", :origen" if con_origen else ""}
                  from actividad a where a.id = :actividad
                on conflict (actividad_id, concepto_id) do update
                   set cantidad_medida = excluded.cantidad_medida, actualizada_en = now(){", origen = excluded.origen" if con_origen else ""}
                """
            ),
            {"actividad": str(actividad_id), "concepto": str(concepto_id), "cantidad": cantidad, **({"origen": origen} if con_origen else {})},
        )

    async def aplicar_aportes(self, obra_id: UUID, aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> list[UUID]:
        """Escribe, en cada matriz de la obra que un elemento, una zona o un espacio alimenta, la cantidad que le aportan (D-639). ES la escritura única de los aportes
        a las partidas (fase 0.4). **Qué** se escribe lo decide el dominio (`planear_escritura`, el mismo plan con que se explica lo que se queda fuera); aquí solo se ejecuta.

        Las que venían de un elemento y ya no lo tienen se borran. Devuelve las actividades cuya cantidad sale de una de esas matrices (la que cuenta, D-636): hay que
        recalcularlas.
        """
        if not await _hay_columna(self._sesion, "actividad_matriz", "origen"):
            return []
        planes = (await self.planear_aportes(obra_id, aportes, partidas_de_espacio)).actividades
        if not planes:
            return []
        escrito, con_matriz_que_cuenta = await self._lo_escrito(obra_id)

        # Lo que el plan deja en cada (actividad, matriz): `None` es sin fila. Lo de origen `elemento` que el plan no conserva también se queda sin fila.
        queda: dict[tuple[UUID, UUID], Decimal | None] = {
            (e.actividad_id, e.concepto_id): e.cantidad for plan in planes for e in plan.escrituras
        }
        en_el_plan = {plan.actividad_id for plan in planes}
        for llave, (_, origen) in escrito.items():
            if llave[0] in en_el_plan and origen == "elemento":
                queda.setdefault(llave, None)

        borrar = [llave for llave, cantidad in queda.items() if cantidad is None and llave in escrito]
        poner = [
            (llave, cantidad)
            for llave, cantidad in queda.items()
            if cantidad is not None and escrito.get(llave) != (cantidad.quantize(ESCALA_DE_CANTIDAD_MEDIDA, rounding=ROUND_HALF_UP), "elemento")
        ]
        if borrar:
            await self._sesion.execute(
                text(
                    "delete from actividad_matriz m using unnest(cast(:actividades as uuid[]), cast(:conceptos as uuid[])) as n(actividad_id, concepto_id) "
                    "where m.actividad_id = n.actividad_id and m.concepto_id = n.concepto_id"
                ),
                {"actividades": [str(a) for a, _ in borrar], "conceptos": [str(c) for _, c in borrar]},
            )
        if poner:
            await self._sesion.execute(
                text(
                    """
                    insert into actividad_matriz (org_id, obra_id, actividad_id, concepto_id, cantidad_medida, origen)
                    select a.org_id, a.obra_id, a.id, n.concepto_id, n.cantidad, 'elemento'
                      from unnest(cast(:actividades as uuid[]), cast(:conceptos as uuid[]), cast(:cantidades as numeric[])) as n(actividad_id, concepto_id, cantidad)
                      join actividad a on a.id = n.actividad_id
                    on conflict (actividad_id, concepto_id) do update
                       set cantidad_medida = excluded.cantidad_medida, actualizada_en = now(), origen = excluded.origen
                    """
                ),
                {
                    "actividades": [str(a) for (a, _), _ in poner],
                    "conceptos": [str(c) for (_, c), _ in poner],
                    "cantidades": [cantidad for _, cantidad in poner],
                },
            )
        return [plan.actividad_id for plan in planes if plan.actividad_id in con_matriz_que_cuenta]

    async def _lo_escrito(self, obra_id: UUID) -> tuple[dict[tuple[UUID, UUID], tuple[Decimal, str]], set[UUID]]:
        """Lo que la obra ya tiene, en una consulta: `{(actividad, matriz): (cantidad, origen)}` y las actividades con matriz que cuenta (D-636)."""
        cuenta = "a.matriz_cuenta_id" if await _hay_columna(self._sesion, "actividad", "matriz_cuenta_id") else "cast(null as uuid)"
        filas = (
            await self._sesion.execute(
                text(
                    f"select a.id as actividad_id, {cuenta} as cuenta_id, m.concepto_id, m.cantidad_medida, m.origen "
                    "from actividad a left join actividad_matriz m on m.actividad_id = a.id "
                    f"where a.obra_id = :o and a.concepto_id is not null and (m.id is not null or {cuenta} is not null)"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        escrito = {
            (UUID(str(f["actividad_id"])), UUID(str(f["concepto_id"]))): (f["cantidad_medida"], f["origen"])
            for f in filas
            if f["concepto_id"] is not None
        }
        return escrito, {UUID(str(f["actividad_id"])) for f in filas if f["cuenta_id"] is not None}

    async def planear_aportes(self, obra_id: UUID, aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> PlanDeEscritura:
        """El plan de escritura de los aportes en la obra: solo lee."""
        return planear_escritura(aportes, partidas_de_espacio, await self.destinos_de_la_obra(obra_id), await self._lo_medido(obra_id))

    async def destinos_de_la_obra(self, obra_id: UUID) -> list[ActividadDestino]:
        """Las actividades de la obra con concepto, con sus matrices internas y unidades (dos consultas para toda la obra, no una por actividad)."""
        actividades = (
            await self._sesion.execute(
                text(
                    "select a.id, a.prototipo_nodo_id, a.nivel_id, a.concepto_id, u.clave as unidad, "
                    "coalesce(n.descripcion, a.descripcion, c.clave, '') as etiqueta, coalesce(a.descripcion, c.clave, '') as etiqueta_en_nivel, n.orden "
                    "from actividad a left join nivel n on n.id = a.nivel_id left join concepto c on c.id = a.concepto_id "
                    "left join unidad u on u.id = c.unidad_id where a.obra_id = :o and a.concepto_id is not null order by a.id"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        if not actividades:
            return []
        # El árbol de matrices es del concepto, no de la actividad: se recorre una vez por concepto distinto (mismas guardas que `arbol_de_actividad`).
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive arbol as (
                        select e.concepto_id as raiz, e.concepto_hijo_id as concepto_id, 1 as nivel,
                               array[e.concepto_id, e.concepto_hijo_id] as ruta, e.orden
                          from explosion e
                         where e.concepto_id = any(cast(:raices as uuid[])) and e.tipo_hijo = 'concepto'
                           and (e.cpu_id is null or exists (select 1 from cpu k where k.id = e.cpu_id and k.vigente))
                        union all
                        select ar.raiz, e.concepto_hijo_id, ar.nivel + 1, ar.ruta || e.concepto_hijo_id, e.orden
                          from arbol ar
                          join explosion e on e.concepto_id = ar.concepto_id
                         where e.tipo_hijo = 'concepto' and ar.nivel < 8 and not e.concepto_hijo_id = any(ar.ruta)
                           and (e.cpu_id is null or exists (select 1 from cpu k where k.id = e.cpu_id and k.vigente))
                    )
                    select ar.raiz, ar.concepto_id, u.clave as unidad
                      from arbol ar
                      join concepto c on c.id = ar.concepto_id
                      left join unidad u on u.id = c.unidad_id
                     order by ar.raiz, ar.ruta, ar.orden
                    """
                ),
                {"raices": list({str(a["concepto_id"]) for a in actividades})},
            )
        ).all()
        matrices: dict[UUID, dict[UUID, MatrizDestino]] = {}
        for raiz, concepto_id, unidad in filas:
            hijo = UUID(str(concepto_id))
            matrices.setdefault(UUID(str(raiz)), {})[hijo] = MatrizDestino(hijo, unidad)
        return [
            ActividadDestino(
                actividad_id=UUID(str(a["id"])),
                nodo_id=UUID(str(a["prototipo_nodo_id"])) if a["prototipo_nodo_id"] is not None else None,
                nivel_id=UUID(str(a["nivel_id"])) if a["nivel_id"] is not None else None,
                concepto_id=UUID(str(a["concepto_id"])),
                unidad_del_concepto=a["unidad"],
                matrices=tuple(matrices.get(UUID(str(a["concepto_id"])), {}).values()),
                etiqueta=str(a["etiqueta"]),
                etiqueta_en_nivel=str(a["etiqueta_en_nivel"]),
                orden=a["orden"],
            )
            for a in actividades
        ]

    async def avisos_de_aportes(self, obra_id: UUID, aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> list[AvisoDeToma]:
        """Los aportes que `aplicar_aportes` NO escribe por ambiguos (sin nivel, espacio ni partida ubicable —una partida sin actividades no lo es— y con varias actividades candidatas), como avisos."""
        destinos = await self.destinos_de_la_obra(obra_id)
        con_actividad = {d.nodo_id for d in destinos if d.nodo_id is not None}
        reparto = repartir_aportes(aportes, partidas_de_espacio, con_actividad)
        candidatas, por_nivel = candidatas_de_la_obra(reparto, destinos)
        return avisos_de_tomas_ambiguas(aportes, partidas_de_espacio, candidatas, con_actividad, por_nivel)

    async def _lo_medido(self, obra_id: UUID) -> LoMedido:
        """R1: las actividades y matrices de la obra que ya miden con enlaces vigentes (una consulta para toda la obra)."""
        filas = (
            await self._sesion.execute(
                text(
                    "select distinct e.actividad_id, e.matriz_concepto_id from enlace_cuantificacion e "
                    "join actividad a on a.id = e.actividad_id join trazo t on t.id = e.trazo_id "
                    "where a.obra_id = :o and e.vigente and t.elemento_parametrico_id is null"  # H3: un trazo que es elemento no mide por su enlace
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return lo_medido(filas)

    async def de_si_misma(self, actividad_id: UUID) -> Decimal | None:
        """Lo que el concepto de la actividad toma de un elemento colocado (D-639), si lo toma."""
        if not await _hay_columna(self._sesion, "actividad_matriz", "origen"):
            return None
        fila = (
            await self._sesion.execute(
                text(
                    "select m.cantidad_medida from actividad a join actividad_matriz m "
                    "on m.actividad_id = a.id and m.concepto_id = a.concepto_id and m.origen = 'elemento' where a.id = :a"
                ),
                {"a": str(actividad_id)},
            )
        ).scalar_one_or_none()
        return Decimal(str(fila)) if fila is not None else None

    async def tomas_propias(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las actividades de la obra cuyo concepto toma de un elemento: `{actividad_id, cantidad, descripcion, cant_base}`."""
        if not await _hay_columna(self._sesion, "actividad_matriz", "origen"):
            return []
        filas = (
            await self._sesion.execute(
                text(
                    "select a.id as actividad_id, m.cantidad_medida as cantidad, "
                    "coalesce(a.descripcion, c.descripcion, '') as descripcion, a.cant_base "
                    "from actividad a join actividad_matriz m on m.actividad_id = a.id and m.concepto_id = a.concepto_id "
                    "and m.origen = 'elemento' left join concepto c on c.id = a.concepto_id where a.obra_id = :o"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def la_que_cuenta(self, actividad_id: UUID) -> dict[str, Any] | None:
        """La matriz que da la cantidad de la actividad (0118): `{concepto_id, cantidad}`; `None` si no hay o falta 0118."""
        if not await _hay_columna(self._sesion, "actividad", "matriz_cuenta_id"):
            return None
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select a.matriz_cuenta_id as concepto_id, m.cantidad_medida as cantidad
                      from actividad a
                      left join actividad_matriz m on m.actividad_id = a.id and m.concepto_id = a.matriz_cuenta_id
                     where a.id = :a and a.matriz_cuenta_id is not null
                    """
                ),
                {"a": str(actividad_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def fijar_la_que_cuenta(self, actividad_id: UUID, concepto_id: UUID | None) -> None:
        await self._sesion.execute(
            text("update actividad set matriz_cuenta_id = :c where id = :a"),
            {"a": str(actividad_id), "c": str(concepto_id) if concepto_id else None},
        )

    async def unidades(self, actividad_id: UUID, concepto_id: UUID) -> tuple[str | None, str | None]:
        """La unidad de la matriz y la del concepto de la actividad."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select (select u.clave from concepto c join unidad u on u.id = c.unidad_id where c.id = :m) as de_la_matriz,
                           (select u.clave from actividad a join concepto c on c.id = a.concepto_id
                              join unidad u on u.id = c.unidad_id where a.id = :a) as del_concepto
                    """
                ),
                {"a": str(actividad_id), "m": str(concepto_id)},
            )
        ).mappings().one()
        return fila["de_la_matriz"], fila["del_concepto"]

    async def arbol_de_actividad(self, actividad_id: UUID) -> dict[str, Any] | None:
        act = (
            await self._sesion.execute(
                text(
                    """
                    select a.id, a.concepto_id, a.cant_base, a.precio_unitario, c.clave as concepto_clave,
                           coalesce(a.descripcion, c.descripcion, '') as descripcion,
                           cast(to_jsonb(a)->>'matriz_cuenta_id' as uuid) as matriz_cuenta_id
                      from actividad a left join concepto c on c.id = a.concepto_id
                     where a.id = :id
                    """
                ),
                {"id": str(actividad_id)},
            )
        ).mappings().first()
        if act is None:
            return None
        matrices: list[dict[str, Any]] = []
        origen_sql = "m.origen" if await _hay_columna(self._sesion, "actividad_matriz", "origen") else "'trazos'"
        if act["concepto_id"] is not None:
            filas = (
                await self._sesion.execute(
                    text(
                        f"""
                        with recursive arbol as (
                            select e.concepto_hijo_id as concepto_id, e.concepto_id as padre_id,
                                   1 as nivel, e.cantidad::numeric as unitaria, e.cantidad::numeric as acumulada,
                                   array[e.concepto_id, e.concepto_hijo_id] as ruta, e.orden, e.formula
                              from explosion e
                             where e.concepto_id = :raiz and e.tipo_hijo = 'concepto'
                               and (e.cpu_id is null
                                    or exists (select 1 from cpu k where k.id = e.cpu_id and k.vigente))
                            union all
                            select e.concepto_hijo_id, e.concepto_id, ar.nivel + 1, e.cantidad::numeric,
                                   ar.acumulada * e.cantidad, ar.ruta || e.concepto_hijo_id, e.orden, e.formula
                              from arbol ar
                              join explosion e on e.concepto_id = ar.concepto_id
                             where e.tipo_hijo = 'concepto' and ar.nivel < 8
                               and not e.concepto_hijo_id = any(ar.ruta)
                               and (e.cpu_id is null
                                    or exists (select 1 from cpu k where k.id = e.cpu_id and k.vigente))
                        )
                        select ar.concepto_id, ar.padre_id, ar.nivel, ar.unitaria, ar.acumulada,
                               ar.ruta, ar.formula, c.clave, c.descripcion, u.clave as unidad,
                               coalesce((select k.precio_unitario from cpu k
                                          where k.concepto_id = ar.concepto_id and k.vigente
                                          order by k.version desc limit 1), 0) as precio_unitario,
                               m.cantidad_medida, {origen_sql} as cantidad_origen
                          from arbol ar
                          join concepto c on c.id = ar.concepto_id
                          left join unidad u on u.id = c.unidad_id
                          left join actividad_matriz m
                                 on m.actividad_id = :actividad and m.concepto_id = ar.concepto_id
                         order by ar.ruta, ar.orden
                        """
                    ),
                    {"raiz": str(act["concepto_id"]), "actividad": str(actividad_id)},
                )
            ).mappings().all()
            matrices = [dict(f) for f in filas]
        return {**dict(act), "matrices": matrices}


_CERO = "'00000000-0000-0000-0000-000000000000'::uuid"


class RepositorioMedicionesSQL:
    """`medicion` y `medicion_asignacion` (migración 0088)."""

    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(
        self, *, plano_id: UUID, nombre: str, tipo: str, parent_id: UUID | None, autor_id: UUID
    ) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into medicion (org_id, plano_id, parent_id, nombre, tipo, autor_id, orden)
                    values (cast(current_setting('app.org_id') as uuid), :plano, :parent, :nombre, :tipo,
                            :autor,
                            coalesce((select max(orden) + 1 from medicion
                                       where plano_id = :plano
                                         and parent_id is not distinct from cast(:parent as uuid)), 0))
                    returning id
                    """
                ),
                {
                    "plano": str(plano_id),
                    "parent": str(parent_id) if parent_id else None,
                    "nombre": nombre,
                    "tipo": tipo,
                    "autor": str(autor_id),
                },
            )
        ).scalar_one()

    async def obtener(self, medicion_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, plano_id, parent_id, nombre, tipo, elemento_id from medicion where id = :id"),
                {"id": str(medicion_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def existe_hermana(
        self, *, plano_id: UUID, parent_id: UUID | None, nombre: str, excepto: UUID | None = None
    ) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        """
                        select exists (
                          select 1 from medicion
                           where plano_id = :plano
                             and parent_id is not distinct from cast(:parent as uuid)
                             and lower(btrim(nombre)) = lower(btrim(:nombre))
                             and (cast(:excepto as uuid) is null or id <> cast(:excepto as uuid)))
                        """
                    ),
                    {
                        "plano": str(plano_id),
                        "parent": str(parent_id) if parent_id else None,
                        "nombre": nombre,
                        "excepto": str(excepto) if excepto else None,
                    },
                )
            ).scalar_one()
        )

    async def renombrar(self, medicion_id: UUID, nombre: str) -> None:
        await self._sesion.execute(
            text("update medicion set nombre = :nombre where id = :id"),
            {"id": str(medicion_id), "nombre": nombre},
        )

    async def eliminar(self, medicion_id: UUID) -> None:
        await self._sesion.execute(text("delete from medicion where id = :id"), {"id": str(medicion_id)})

    async def dependencias(self, medicion_id: UUID) -> dict[str, int]:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select (select count(*) from medicion where parent_id = :id) as hijas,
                           (select count(*) from medicion_asignacion where medicion_id = :id) as asignaciones
                    """
                ),
                {"id": str(medicion_id)},
            )
        ).mappings().one()
        return {"hijas": int(fila["hijas"]), "asignaciones": int(fila["asignaciones"])}

    async def con_ancestros(self, medicion_id: UUID) -> list[UUID]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive arriba as (
                      select id, parent_id, 0 as dist from medicion where id = :id
                      union all
                      select m.id, m.parent_id, a.dist + 1
                        from medicion m join arriba a on m.id = a.parent_id
                       where a.dist < 20)
                    select id from arriba order by dist
                    """
                ),
                {"id": str(medicion_id)},
            )
        ).scalars().all()
        return list(filas)

    async def con_descendientes(self, medicion_id: UUID) -> list[UUID]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive abajo as (
                      select id, 0 as dist from medicion where id = :id
                      union all
                      select m.id, a.dist + 1 from medicion m join abajo a on m.parent_id = a.id
                       where a.dist < 20)
                    select id from abajo order by dist
                    """
                ),
                {"id": str(medicion_id)},
            )
        ).scalars().all()
        return list(filas)

    async def info_de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select t.plano_id, ST_GeometryType(t.geometria) as geometria,
                           (t.forma is not null) as tiene_forma, t.medicion_id, t.hueco_de
                      from trazo t where t.id = :id
                    """
                ),
                {"id": str(trazo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def poner_trazo(self, trazo_id: UUID, medicion_id: UUID | None) -> None:
        await self._sesion.execute(
            text("update trazo set medicion_id = cast(:m as uuid) where id = :id"),
            {"id": str(trazo_id), "m": str(medicion_id) if medicion_id else None},
        )

    async def trazos_de(self, medicion_ids: list[UUID]) -> list[UUID]:
        filas = (
            await self._sesion.execute(
                text("select id from trazo where medicion_id = any(:ids) and hueco_de is null order by created_at, id"),
                {"ids": list(medicion_ids)},
            )
        ).scalars().all()
        return list(filas)

    async def asignaciones_de(self, medicion_ids: list[UUID]) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select id, medicion_id, actividad_id, matriz_concepto_id, medida::text as medida, factor, usa_peso
                      from medicion_asignacion where medicion_id = any(:ids) order by created_at, id
                    """
                ),
                {"ids": list(medicion_ids)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def crear_asignacion(
        self,
        *,
        medicion_id: UUID,
        actividad_id: UUID,
        matriz_concepto_id: UUID | None,
        medida: str,
        factor: Decimal,
        autor_id: UUID,
        usa_peso: bool = False,
    ) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into medicion_asignacion
                        (org_id, medicion_id, actividad_id, matriz_concepto_id, medida, factor, autor_id, usa_peso)
                    values (cast(current_setting('app.org_id') as uuid), :medicion, :actividad,
                            cast(:matriz as uuid), cast(:medida as medida_cuantificacion), :factor, :autor, :usa_peso)
                    returning id
                    """
                ),
                {
                    "medicion": str(medicion_id),
                    "actividad": str(actividad_id),
                    "matriz": str(matriz_concepto_id) if matriz_concepto_id else None,
                    "medida": medida,
                    "factor": factor,
                    "autor": str(autor_id),
                    "usa_peso": usa_peso,
                },
            )
        ).scalar_one()

    async def obtener_asignacion(self, asignacion_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select id, medicion_id, actividad_id, matriz_concepto_id, medida::text as medida, factor, usa_peso
                      from medicion_asignacion where id = :id
                    """
                ),
                {"id": str(asignacion_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def eliminar_asignacion(self, asignacion_id: UUID) -> None:
        await self._sesion.execute(
            text("delete from medicion_asignacion where id = :id"), {"id": str(asignacion_id)}
        )

    async def poner_elemento(self, medicion_id: UUID, elemento_id: UUID | None) -> None:
        await self._sesion.execute(
            text("update medicion set elemento_id = cast(:e as uuid) where id = :id"),
            {"id": str(medicion_id), "e": str(elemento_id) if elemento_id else None},
        )

    async def unidad_de_actividad(self, actividad_id: UUID) -> str | None:
        return (
            await self._sesion.execute(
                text(
                    """
                    select u.clave from actividad a
                      left join concepto c on c.id = a.concepto_id
                      left join unidad u on u.id = c.unidad_id
                     where a.id = :id
                    """
                ),
                {"id": str(actividad_id)},
            )
        ).scalar_one_or_none()

    async def asignaciones_con_peso(self, elemento_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select a.id, a.medicion_id, a.actividad_id, a.matriz_concepto_id,
                           a.medida::text as medida, a.factor, u.clave as unidad
                      from medicion_asignacion a
                      join medicion m on m.id = a.medicion_id
                      join actividad act on act.id = a.actividad_id
                      left join concepto c on c.id = act.concepto_id
                      left join unidad u on u.id = c.unidad_id
                     where m.elemento_id = :e and a.usa_peso
                     order by a.created_at, a.id
                    """
                ),
                {"e": str(elemento_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_factor_asignacion(self, asignacion_id: UUID, factor: Decimal) -> None:
        await self._sesion.execute(
            text("update medicion_asignacion set factor = :f where id = :id"),
            {"id": str(asignacion_id), "f": factor},
        )

    async def enlaces_de_asignacion(self, asignacion_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select id, trazo_id from enlace_cuantificacion where asignacion_id = :id and vigente"),
                {"id": str(asignacion_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def asignacion_equivalente(
        self,
        *,
        medicion_ids: list[UUID],
        actividad_id: UUID,
        matriz_concepto_id: UUID | None,
        medida: str,
    ) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        f"""
                        select exists (
                          select 1 from medicion_asignacion
                           where medicion_id = any(:ids) and actividad_id = :actividad
                             and coalesce(matriz_concepto_id, {_CERO}) = coalesce(cast(:matriz as uuid), {_CERO})
                             and medida = cast(:medida as medida_cuantificacion))
                        """
                    ),
                    {
                        "ids": list(medicion_ids),
                        "actividad": str(actividad_id),
                        "matriz": str(matriz_concepto_id) if matriz_concepto_id else None,
                        "medida": medida,
                    },
                )
            ).scalar_one()
        )

    async def enlace_vigente_equivalente(
        self,
        *,
        trazo_id: UUID,
        actividad_id: UUID,
        matriz_concepto_id: UUID | None,
        medida: str,
    ) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        f"""
                        select exists (
                          select 1 from enlace_cuantificacion
                           where trazo_id = :trazo and vigente and actividad_id = :actividad
                             and coalesce(matriz_concepto_id, {_CERO}) = coalesce(cast(:matriz as uuid), {_CERO})
                             and medida = cast(:medida as medida_cuantificacion))
                        """
                    ),
                    {
                        "trazo": str(trazo_id),
                        "actividad": str(actividad_id),
                        "matriz": str(matriz_concepto_id) if matriz_concepto_id else None,
                        "medida": medida,
                    },
                )
            ).scalar_one()
        )

    async def actividad_de_la_obra(self, actividad_id: UUID, plano_id: UUID) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        """
                        select exists (select 1 from actividad a join plano p on p.obra_id = a.obra_id
                                        where a.id = :actividad and p.id = :plano)
                        """
                    ),
                    {"actividad": str(actividad_id), "plano": str(plano_id)},
                )
            ).scalar_one()
        )

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive sub as (
                      select m.id as raiz, m.id from medicion m where m.plano_id = :plano
                      union all
                      select s.raiz, h.id from sub s join medicion h on h.parent_id = s.id
                    )
                    select m.id, m.parent_id, m.nombre, m.tipo, m.orden,
                           e.id as elemento_id, e.nombre as elemento_nombre, e.peso_kg as elemento_peso_kg,
                           count(t.id) as n_trazos,
                           coalesce(sum(
                             case m.tipo
                               when 'area' then ST_Area(app.geometria_efectiva(t.id, t.geometria))
                                                * power(coalesce(p.escala_m_por_unidad, 1), 2)
                               when 'lineal' then ST_Length(app.geometria_efectiva(t.id, t.geometria))
                                                  * coalesce(p.escala_m_por_unidad, 1)
                                                  * sqrt(1 + power(coalesce(t.pendiente_pct, 0) / 100.0, 2))
                               else 1
                             end), 0) as valor
                      from medicion m
                      join plano p on p.id = m.plano_id
                      left join elemento e on e.id = m.elemento_id
                      left join sub s on s.raiz = m.id
                      left join trazo t on t.medicion_id = s.id and t.hueco_de is null
                     where m.plano_id = :plano
                     group by m.id, p.escala_m_por_unidad, e.id
                     order by m.orden, m.created_at, m.id
                    """
                ),
                {"plano": str(plano_id)},
            )
        ).mappings().all()
        asignaciones = (
            await self._sesion.execute(
                text(
                    """
                    select a.id, a.medicion_id, a.actividad_id, a.matriz_concepto_id,
                           a.medida::text as medida, a.factor, a.usa_peso,
                           coalesce(c.clave, '') as concepto_clave,
                           coalesce(act.descripcion, c.descripcion, '') as descripcion,
                           mc.clave as matriz_clave
                      from medicion_asignacion a
                      join medicion m on m.id = a.medicion_id
                      join actividad act on act.id = a.actividad_id
                      left join concepto c on c.id = act.concepto_id
                      left join concepto mc on mc.id = a.matriz_concepto_id
                     where m.plano_id = :plano
                     order by a.created_at, a.id
                    """
                ),
                {"plano": str(plano_id)},
            )
        ).mappings().all()
        por_medicion: dict[Any, list[dict[str, Any]]] = {}
        for a in asignaciones:
            por_medicion.setdefault(a["medicion_id"], []).append(dict(a))
        return [{**dict(f), "asignaciones": por_medicion.get(f["id"], [])} for f in filas]


class RepositorioElementosSQL:
    """`elemento` (migración 0089): elementos de obra con peso, catálogo de la organización."""

    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(self, *, nombre: str, tipo: str, peso_kg: Decimal, autor_id: UUID) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into elemento (org_id, nombre, tipo, peso_kg, autor_id)
                    values (cast(current_setting('app.org_id') as uuid), :nombre, :tipo, :peso, :autor)
                    returning id
                    """
                ),
                {"nombre": nombre, "tipo": tipo, "peso": peso_kg, "autor": str(autor_id)},
            )
        ).scalar_one()

    async def obtener(self, elemento_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, nombre, tipo, peso_kg from elemento where id = :id"), {"id": str(elemento_id)}
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None

    async def listar(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select e.id, e.nombre, e.tipo, e.peso_kg,
                           (select count(*) from medicion m where m.elemento_id = e.id) as n_mediciones
                      from elemento e order by lower(e.nombre), e.id
                    """
                )
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def existe_nombre(self, nombre: str, excepto: UUID | None = None) -> bool:
        return bool(
            (
                await self._sesion.execute(
                    text(
                        """
                        select exists (select 1 from elemento
                                        where lower(btrim(nombre)) = lower(btrim(:n))
                                          and (cast(:x as uuid) is null or id <> cast(:x as uuid)))
                        """
                    ),
                    {"n": nombre, "x": str(excepto) if excepto else None},
                )
            ).scalar_one()
        )

    async def actualizar(self, elemento_id: UUID, *, nombre: str | None, peso_kg: Decimal | None) -> None:
        await self._sesion.execute(
            text(
                """
                update elemento set nombre = coalesce(:nombre, nombre), peso_kg = coalesce(:peso, peso_kg)
                 where id = :id
                """
            ),
            {"id": str(elemento_id), "nombre": nombre, "peso": peso_kg},
        )

    async def eliminar(self, elemento_id: UUID) -> None:
        await self._sesion.execute(text("delete from elemento where id = :id"), {"id": str(elemento_id)})

    async def uso(self, elemento_id: UUID) -> dict[str, int]:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select (select count(*) from medicion where elemento_id = :id) as mediciones,
                           (select count(*) from medicion_asignacion a join medicion m on m.id = a.medicion_id
                             where m.elemento_id = :id and a.usa_peso) as asignaciones_con_peso
                    """
                ),
                {"id": str(elemento_id)},
            )
        ).mappings().one()
        return {"mediciones": int(fila["mediciones"]), "asignaciones_con_peso": int(fila["asignaciones_con_peso"])}


class RepositorioEnlacesDeHojaSQL:
    """`plano_enlace` (migración 0091): zonas de una hoja que llevan a otra hoja de la obra."""

    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(
        self,
        *,
        plano_id: UUID,
        destino_plano_id: UUID,
        etiqueta: str,
        x: float,
        y: float,
        ancho: float,
        alto: float,
        autor_id: UUID,
    ) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into plano_enlace
                        (org_id, plano_id, destino_plano_id, etiqueta, x, y, ancho, alto, autor_id)
                    values (cast(current_setting('app.org_id') as uuid),
                            :plano, :destino, :etiqueta, :x, :y, :ancho, :alto, :autor)
                    returning id
                    """
                ),
                {
                    "plano": str(plano_id),
                    "destino": str(destino_plano_id),
                    "etiqueta": etiqueta,
                    "x": x,
                    "y": y,
                    "ancho": ancho,
                    "alto": alto,
                    "autor": str(autor_id),
                },
            )
        ).scalar_one()

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select e.id, e.plano_id, e.destino_plano_id, e.etiqueta, e.x, e.y, e.ancho, e.alto,
                           d.nombre as destino_nombre, d.version as destino_version
                      from plano_enlace e
                      join plano d on d.id = e.destino_plano_id
                     where e.plano_id = :plano
                     order by e.created_at, e.id
                    """
                ),
                {"plano": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def eliminar(self, enlace_id: UUID) -> bool:
        resultado = await self._sesion.execute(
            text("delete from plano_enlace where id = :id"), {"id": str(enlace_id)}
        )
        return bool(resultado.rowcount)
