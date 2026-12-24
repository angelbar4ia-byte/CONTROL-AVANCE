"""El análisis de un precio unitario, como se imprime: de qué se compone y cuánto suma.

Lo impreso siempre suma: los importes de un precio van a centavos y los de un auxiliar a cuatro decimales, que es como entra en los
precios. Lo que la matriz no explica va en su propio renglón: un precio capturado a mano o un costo que cambió después de autorizarlo.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from obractrl.domain.catalogos.apu import Componente, ErrorDeAPU, explotar
from obractrl.domain.catalogos.version_global import RenglonDeMatriz
from obractrl.domain.shared.diccionario import CategoriaExplosion, TipoHijoExplosion

__all__ = ["Analisis", "GrupoDeAnalisis", "LineaDeAnalisis", "analizar", "analizar_auxiliares", "cambio_de_costo", "con_costo"]

_CENTAVO = Decimal("0.01")
_CUATRO_DEC = Decimal("0.0001")

_ORDEN = (
    CategoriaExplosion.MATERIAL, CategoriaExplosion.MANO_OBRA, CategoriaExplosion.DESTAJO, CategoriaExplosion.TRABAJO,
    CategoriaExplosion.SUBCONTRATO, CategoriaExplosion.EQUIPO, CategoriaExplosion.FLETE, CategoriaExplosion.AUXILIAR, CategoriaExplosion.MATRIZ,
)
"""Como se lee una tarjeta: primero los insumos y al final lo que lleva su propio análisis."""


@dataclass(frozen=True, slots=True)
class LineaDeAnalisis:
    renglon: RenglonDeMatriz
    importe: Decimal | None
    """Nulo: no tiene costo."""


@dataclass(frozen=True, slots=True)
class GrupoDeAnalisis:
    categoria: CategoriaExplosion
    lineas: tuple[LineaDeAnalisis, ...]
    importe: Decimal | None
    """Nulo: nada de lo suyo tiene costo."""
    pct: Decimal | None
    """Del costo directo."""


@dataclass(frozen=True, slots=True)
class Analisis:
    grupos: tuple[GrupoDeAnalisis, ...]
    costo: Decimal
    """El directo de una unidad."""
    redondeo: Decimal
    """Los centavos entre la suma de lo impreso y el costo."""
    diferencia: Decimal
    """Lo que el precio trae de más o de menos contra su matriz. Cero: sale de ella."""


def analizar(matriz: Sequence[RenglonDeMatriz], precio: Decimal | None = None) -> Analisis:
    """Los componentes directos por categoría. Sin `precio`, el que da la matriz: así se analiza un auxiliar."""
    paso = _CUATRO_DEC if precio is None else _CENTAVO

    def _redondear(valor: Decimal) -> Decimal:
        return valor.quantize(paso, ROUND_HALF_UP)

    exacta = sum((r.cantidad * r.costo for r in matriz if r.costo is not None), Decimal(0))
    costo = _redondear(exacta if precio is None else precio)
    grupos: list[GrupoDeAnalisis] = []
    for categoria in _ORDEN:
        lineas = tuple(
            LineaDeAnalisis(r, None if r.costo is None else _redondear(r.cantidad * r.costo))
            for r in matriz
            if CategoriaExplosion(r.categoria) is categoria
        )
        if lineas:
            importes = [x.importe for x in lineas if x.importe is not None]
            suma = sum(importes, Decimal(0)) if importes else None
            grupos.append(GrupoDeAnalisis(categoria, lineas, suma, (suma / costo * 100).quantize(_CENTAVO, ROUND_HALF_UP) if suma and costo else None))
    resto = costo - sum((g.importe for g in grupos if g.importe is not None), Decimal(0))
    sale_de_su_matriz = abs(costo - exacta) <= _CENTAVO
    return Analisis(tuple(grupos), costo, resto if sale_de_su_matriz else Decimal(0), Decimal(0) if sale_de_su_matriz else resto)


def analizar_auxiliares(
    matrices: Iterable[Sequence[RenglonDeMatriz]], composiciones: Mapping[str, Sequence[Componente]], costos: Mapping[str, Decimal]
) -> dict[str, Analisis | str]:
    """Cada auxiliar o matriz que llevan, también los que van dentro de otros, con sus costos de hoy. Si no se puede analizar, por qué."""
    pendientes = [r.clave for m in matrices for r in m if r.tipo_hijo is TipoHijoExplosion.CONCEPTO]
    hechos: dict[str, Analisis | str] = {}
    while pendientes:
        clave = pendientes.pop()
        if clave in hechos:
            continue
        if not composiciones.get(clave):
            hechos[clave] = "Auxiliar sin matriz"
            continue
        try:
            lineas = explotar(clave, composiciones=composiciones, costos_insumo=costos).lineas
        except ErrorDeAPU:
            hechos[clave] = "Su matriz se contiene a sí misma"
            continue
        directos = [
            RenglonDeMatriz(x.tipo_hijo, x.referencia, str(x.categoria), x.cantidad_unitaria, x.costo_unitario or None) for x in lineas if x.nivel == 1
        ]
        hechos[clave] = analizar(directos)
        pendientes += [r.clave for r in directos if r.tipo_hijo is TipoHijoExplosion.CONCEPTO]
    return hechos


def con_costo(matriz: Sequence[RenglonDeMatriz], auxiliares: Mapping[str, Analisis | str]) -> list[RenglonDeMatriz]:
    """Un auxiliar que se guardó sin costo toma el de su análisis."""

    def _uno(r: RenglonDeMatriz) -> RenglonDeMatriz:
        suyo = auxiliares.get(r.clave) if r.tipo_hijo is TipoHijoExplosion.CONCEPTO and r.costo is None else None
        return replace(r, costo=suyo.costo or None) if isinstance(suyo, Analisis) else r

    return [_uno(r) for r in matriz]


def cambio_de_costo(entro: Decimal, hoy: Decimal) -> bool:
    """Si el auxiliar cuesta hoy otra cosa. Medio centavo o una diezmilésima parte es redondeo de quien lo capturó."""
    return abs(entro - hoy) > max(Decimal("0.005"), hoy * _CUATRO_DEC)
