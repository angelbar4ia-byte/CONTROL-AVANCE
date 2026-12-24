"""El análisis de los precios unitarios, para imprimirlo: los de una hoja o el de una versión del catálogo global."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.calcular_cpu import componentes_por_clave
from obractrl.application.casos_uso.catalogo_global import (
    ConVersiones,
    VersionNoEncontrada,
)
from obractrl.application.casos_uso.hojas_de_presupuesto import (
    HojaNoEncontrada,
    como_lo_lee_el_cliente,
    hoy,
    renglon_de_dominio,
    sobrecosto_de,
)
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.application.puertos.repositorios import RepositorioConceptos
from obractrl.application.puertos.versiones_de_concepto import RepositorioCatalogoGlobal
from obractrl.domain.catalogos.version_global import ErrorDeVersion, RenglonDeMatriz
from obractrl.domain.presupuesto.analisis import (
    Analisis,
    analizar,
    analizar_auxiliares,
    cambio_de_costo,
    con_costo,
)
from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    TipoRenglon,
    calcular_hoja,
    precio_valido,
)
from obractrl.domain.presupuesto.sobrecosto import DesgloseDeVenta, desglosar
from obractrl.domain.shared.diccionario import TipoHijoExplosion

__all__ = ["AnalisisDePrecios", "AnalizarPrecios", "PrecioAnalizado", "SinAnalisis"]


@dataclass(frozen=True, slots=True)
class PrecioAnalizado:
    clave: str | None
    descripcion: str
    unidad: str | None
    analisis: Analisis
    numeros: tuple[str, ...] = ()
    """Los renglones de la hoja que lo llevan."""
    concepto: str | None = None
    """La clave del catálogo, si el cliente le puso otra."""
    venta: Decimal | None = None
    desglose: DesgloseDeVenta | None = None
    """Del costo directo a la venta. Nulo: se pidió a costo directo."""
    otros_costos: tuple[Decimal, ...] = ()
    """De un auxiliar: con cuáles entró en estos precios, si ya no es el de hoy."""


@dataclass(frozen=True, slots=True)
class SinAnalisis:
    clave: str | None
    descripcion: str
    motivo: str
    numeros: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AnalisisDePrecios:
    organizacion: str | None
    nombre: str
    """El del archivo."""
    datos: tuple[tuple[str, str], ...]
    """Lo que va en el encabezado."""
    precios: tuple[PrecioAnalizado, ...]
    auxiliares: tuple[PrecioAnalizado, ...]
    """Los que llevan esos precios, a su costo de hoy."""
    sin_analisis: tuple[SinAnalisis, ...]
    catalogo: Mapping[tuple[str, str], Mapping[str, Any]]
    """Descripción y unidad de lo que llevan las matrices, por tipo y clave."""


class AnalizarPrecios(ConVersiones):
    def __init__(self, *, hojas: RepositorioHojas, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos) -> None:
        super().__init__(versiones=versiones, conceptos=conceptos)
        self._hojas = hojas

    async def de_hoja(self, hoja_id: UUID, *, hasta_la_venta: bool, renglon_id: UUID | None = None) -> AnalisisDePrecios:
        """Una tarjeta por precio, aunque vaya en varias partidas. Con `renglon_id`, solo la suya."""
        hoja = await self._hojas.obtener(hoja_id)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        filas = {f["id"]: f for f in await self._hojas.renglones(hoja_id)}
        calculados, _ = calcular_hoja([renglon_de_dominio(f) for f in filas.values()])
        grupos: dict[tuple[Any, ...], tuple[dict[str, Any], list[str]]] = {}
        for c in calculados:
            f = filas[c.id]
            if f["tipo"] == TipoRenglon.CONCEPTO and renglon_id in (None, c.id):
                v = como_lo_lee_el_cliente(f)
                llave = (f["version_id"], f["precio_unitario"], v["clave"], v["descripcion"], v["unidad"])
                grupos.setdefault(llave, ({**v, "concepto": f["clave"]}, []))[1].append(c.numero)
        if renglon_id is not None and not grupos:
            raise HojaNoEncontrada("Ese renglón no es un concepto de esta hoja.")

        matrices, auxiliares = await self._matrices(
            await self._versiones.matrices_de(sorted({f["version_id"] for f, _ in grupos.values() if f["version_id"] is not None}))
        )
        sobrecosto = sobrecosto_de(hoja) if hasta_la_venta else None
        precios: list[PrecioAnalizado] = []
        sin_analisis: list[SinAnalisis] = []
        for f, numeros in grupos.values():
            costo, matriz = f["precio_unitario"], matrices.get(f["version_id"])
            if costo is None or matriz is None:
                sin_analisis.append(SinAnalisis(f["clave"], f["descripcion"], "Sin precio" if costo is None else "Precio sin matriz", tuple(numeros)))
                continue
            venta = sobrecosto.precio(costo) if sobrecosto else None
            precios.append(
                PrecioAnalizado(
                    clave=f["clave"], descripcion=f["descripcion"], unidad=f["unidad"], analisis=analizar(matriz, costo), numeros=tuple(numeros),
                    concepto=f["concepto"] if f["concepto"] != f["clave"] else None, venta=venta,
                    desglose=desglosar(sobrecosto, costo=costo, venta=venta) if sobrecosto and venta is not None else None,
                )
            )
        if not precios:
            if renglon_id is not None:
                raise ErrorDeHoja(f"{sin_analisis[0].motivo}: no hay análisis que imprimir.")
            raise ErrorDeHoja("Ninguno de sus conceptos tiene precio con matriz: no hay análisis que imprimir.")
        return await self._documento(
            organizacion=hoja["organizacion"], nombre="-".join([hoja["folio"], "analisis", *(precios[0].numeros if renglon_id else ())]),
            datos=(*((("Cliente", hoja["cliente"]),) if hoja["cliente"] else ()), ("Proyecto", hoja["nombre"]), ("Presupuesto", hoja["folio"])),
            precios=precios, sin_analisis=sin_analisis, matrices=matrices, auxiliares=auxiliares,
        )

    async def de_version(self, version_id: UUID) -> AnalisisDePrecios:
        concepto_id = await self._versiones.concepto_de(version_id)
        if concepto_id is None:
            raise VersionNoEncontrada(f"No existe la versión {version_id} o está fuera de tu alcance.")
        concepto = await self._concepto(concepto_id)
        version = next(v for v in await self._versiones.versiones(concepto_id) if v["id"] == version_id)
        precio = precio_valido(version["pu"])
        matrices, auxiliares = await self._matrices({version_id: version["matriz"]})
        if precio is None or version_id not in matrices:
            raise ErrorDeVersion(f"{'Sin precio' if precio is None else 'Precio sin matriz'}: no hay análisis que imprimir.")
        return await self._documento(
            organizacion=concepto["organizacion"], nombre=f"{concepto['clave']}-v{version['version']}-analisis",
            # Una hoja impresa no se entera si después se autoriza o se retira.
            datos=(("Versión", f"{version['version']}, {str(version['estado']).replace('_', ' ')}"),),
            precios=[PrecioAnalizado(concepto["clave"], concepto["descripcion"], concepto["unidad"], analizar(matrices[version_id], precio))],
            sin_analisis=[], matrices=matrices, auxiliares=auxiliares,
        )

    async def _matrices(
        self, guardadas: Mapping[UUID, Sequence[dict[str, Any]] | None]
    ) -> tuple[dict[UUID, list[RenglonDeMatriz]], dict[str, Analisis | str]]:
        """La de cada versión que tiene, y el análisis de los auxiliares que llevan."""
        directos = [r for m in guardadas.values() for r in m or []]
        claves = await self._claves(directos)
        matrices = {v: self._renglones(list(m), claves) for v, m in guardadas.items() if m}
        hijos = sorted({str(r["concepto_hijo_id"]) for r in directos if r["concepto_hijo_id"]})
        composiciones, costos = componentes_por_clave(await self._conceptos.composicion_recursiva_de([UUID(x) for x in hijos]) if hijos else [])
        auxiliares = analizar_auxiliares(matrices.values(), composiciones, costos)
        return {v: con_costo(m, auxiliares) for v, m in matrices.items()}, auxiliares

    async def _documento(
        self, *, organizacion: str | None, nombre: str, datos: tuple[tuple[str, str], ...], precios: list[PrecioAnalizado],
        sin_analisis: list[SinAnalisis], matrices: Mapping[UUID, list[RenglonDeMatriz]], auxiliares: Mapping[str, Analisis | str],
    ) -> AnalisisDePrecios:
        directos = [r for m in matrices.values() for r in m]
        todos = [*directos, *(x.renglon for a in auxiliares.values() if isinstance(a, Analisis) for g in a.grupos for x in g.lineas)]
        catalogo = await self._versiones.hijos(_claves_de(todos, TipoHijoExplosion.INSUMO), _claves_de(todos, TipoHijoExplosion.CONCEPTO))
        tarjetas: list[PrecioAnalizado] = []
        for clave, a in sorted(auxiliares.items()):
            suyo = catalogo.get((str(TipoHijoExplosion.CONCEPTO), clave), {})
            if isinstance(a, str):
                sin_analisis = [*sin_analisis, SinAnalisis(clave, suyo.get("descripcion") or "", a)]
                continue
            costos = {r.costo for r in directos if r.tipo_hijo is TipoHijoExplosion.CONCEPTO and r.clave == clave and r.costo is not None}
            tarjetas.append(
                PrecioAnalizado(
                    clave, suyo.get("descripcion") or "", suyo.get("unidad"), a, otros_costos=tuple(sorted(c for c in costos if cambio_de_costo(c, a.costo)))
                )
            )
        return AnalisisDePrecios(
            organizacion=organizacion, nombre=nombre, datos=(*datos, ("Fecha", f"{hoy():%d/%m/%Y}")), precios=tuple(precios),
            auxiliares=tuple(tarjetas), sin_analisis=tuple(sin_analisis), catalogo=catalogo,
        )


def _claves_de(renglones: Iterable[RenglonDeMatriz], tipo: TipoHijoExplosion) -> list[str]:
    return sorted({r.clave for r in renglones if r.tipo_hijo is tipo})
