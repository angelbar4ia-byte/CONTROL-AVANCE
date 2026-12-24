"""Los muebles de instalación completos (I1): qué salida es cada elemento, qué tubo y cable traen (para lo que resta su recorrido) y dónde queda cada pieza
de un juego dentro de un cuarto. Aquí solo hay reglas."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from obractrl.domain.cuantificacion import instalacion_electrica as ele
from obractrl.domain.cuantificacion import instalacion_gas as gas
from obractrl.domain.cuantificacion import instalacion_hidrosanitaria as hid

__all__ = ["Acomodo", "SalidaDeElemento", "acomodar", "salida_del_concepto", "tubos_de_la_salida"]


@dataclass(frozen=True, slots=True)
class SalidaDeElemento:
    """La salida de hoy que un concepto es: su elemento, su aparato y, si ese aparato tiene variantes, cuál."""

    elemento_clave: str
    aparato: str
    variante: str | None = None


@lru_cache(maxsize=1)
def _salidas() -> dict[str, SalidaDeElemento]:
    salidas: dict[str, SalidaDeElemento] = {}
    for aparato, a in ele.APARATOS.items():
        for clave, _ in a["variantes"]:
            salidas.setdefault(clave, SalidaDeElemento("SAL-ELE", aparato, clave))
    for aparato, a in hid.APARATOS["hidraulica"].items():
        salidas.setdefault(str(a["salida"]), SalidaDeElemento("SAL-HID", aparato))
    for aparato, a in hid.APARATOS["sanitaria"].items():
        for clave, _ in a["variantes"]:
            salidas.setdefault(clave, SalidaDeElemento("SAL-SAN", aparato, clave))
    for aparato, a in gas.APARATOS["gas"].items():
        for clave, _ in a["variantes"]:
            salidas.setdefault(clave, SalidaDeElemento("SAL-GAS", aparato, clave))
    return salidas


def salida_del_concepto(clave: str) -> SalidaDeElemento | None:
    """La salida que ese concepto es hoy, o ``None``: una ranura, una placa o un mueble no traen recorrido."""
    return _salidas().get(clave.upper())


def tubos_de_la_salida(salida: SalidaDeElemento, otros_conceptos: Iterable[str] = ()) -> list[dict[str, Any]]:
    """El ducto o tubo que trae la salida y, en la eléctrica, el cable de los otros conceptos del mismo mueble (cableado, placa, luminaria): lo que la salida
    de hoy traería junta."""
    if salida.elemento_clave == "SAL-ELE":
        tubos = ele.tubo_de_salida(salida.aparato, variante=salida.variante, con_cableado=False, con_mecanismo=False)
        for clave in otros_conceptos:
            tubos += ele.cable_del_concepto(clave.upper())
        return tubos
    if salida.elemento_clave == "SAL-GAS":
        return gas.tubo_de_salida("SAL-GAS", aparato=salida.aparato, variante=salida.variante)
    return hid.tubo_de_salida(salida.elemento_clave, aparato=salida.aparato, variante=salida.variante)


# -- Un juego dentro de su cuarto ------------------------------------------------------------------------------------------------------------------

SEPARACION_M = 0.35
"""Lo más cerca que quedan dos piezas."""
MARGEN_M = 0.15
"""Lo más cerca que queda una pieza del límite del cuarto."""
_PASO_M = 0.15
_CANDIDATOS_MAXIMOS = 20000

Punto = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Acomodo:
    puntos: tuple[Punto, ...]
    apretado: bool = False
    """Verdadero: no cupieron separadas y alguna quedó encima de otra."""
    giro_grados: float = 0
    """Cuánto se giró el juego entero para caber (0, 90, 180 o 270): cada símbolo gira con él."""


def _dentro(p: Punto, poligono: Sequence[Punto], margen: float) -> bool:
    x, y = p
    dentro = False
    for (ax, ay), (bx, by) in zip(poligono, [*poligono[1:], poligono[0]], strict=True):
        largo2 = (bx - ax) ** 2 + (by - ay) ** 2
        if largo2:
            t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / largo2))
            if math.dist(p, (ax + t * (bx - ax), ay + t * (by - ay))) < margen - 1e-9:
                return False
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            dentro = not dentro
    return dentro


def _libre(p: Punto, otros: Sequence[Punto], separacion: float) -> bool:
    return all(math.dist(p, o) >= separacion - 1e-9 for o in otros)


def _rigido(objetivos: Sequence[Punto], poligono: Sequence[Punto], ocupados: Sequence[Punto], margen: float, separacion: float) -> tuple[list[Punto], float] | None:
    """El acomodo tal cual, corrido lo necesario para caber en el cuarto; si no cabe, girado. ``None``: no cabe de ninguna forma."""
    xs, ys = [p[0] for p in poligono], [p[1] for p in poligono]
    cx = sum(p[0] for p in objetivos) / len(objetivos)
    cy = sum(p[1] for p in objetivos) / len(objetivos)

    def corrimiento(valores: list[float], minimo: float, maximo: float) -> float:
        bajo, alto = minimo - min(valores), maximo - max(valores)
        if bajo > alto:
            return (bajo + alto) / 2
        return min(max(0.0, bajo), alto)

    for giro, (seno, coseno) in zip((0, 90, 180, 270), ((0, 1), (1, 0), (0, -1), (-1, 0)), strict=True):
        girados = [(cx + (x - cx) * coseno - (y - cy) * seno, cy + (x - cx) * seno + (y - cy) * coseno) for x, y in objetivos]
        dx = corrimiento([p[0] for p in girados], min(xs) + margen, max(xs) - margen)
        dy = corrimiento([p[1] for p in girados], min(ys) + margen, max(ys) - margen)
        movidos = [(x + dx, y + dy) for x, y in girados]
        if all(_dentro(p, poligono, margen) and _libre(p, ocupados, separacion) and _libre(p, movidos[:n], separacion) for n, p in enumerate(movidos)):
            return movidos, giro
    return None


def acomodar(
    clic: Punto, desplazamientos_m: Sequence[Punto], *, escala_m_por_unidad: float, cuarto: Sequence[Punto] | None = None, ocupados: Sequence[Punto] = (),
) -> Acomodo:
    """Dónde queda cada pieza, en coordenadas del plano. El centro del juego cae en el clic y el acomodo se conserva mientras quepa en el cuarto; si no,
    cada pieza va al lugar libre más cercano al suyo. ``cuarto``: su contorno (sin repetir el primer vértice); sin él, alrededor del clic."""
    if not desplazamientos_m:
        return Acomodo(())
    cx = sum(p[0] for p in desplazamientos_m) / len(desplazamientos_m)
    cy = sum(p[1] for p in desplazamientos_m) / len(desplazamientos_m)
    e = escala_m_por_unidad
    objetivos = [(clic[0] + (x - cx) / e, clic[1] + (y - cy) / e) for x, y in desplazamientos_m]
    if cuarto is None or len(cuarto) < 3:
        return Acomodo(tuple(objetivos))
    margen, separacion = MARGEN_M / e, SEPARACION_M / e
    rigido = _rigido(objetivos, cuarto, ocupados, margen, separacion)
    if rigido is not None:
        return Acomodo(tuple(rigido[0]), giro_grados=rigido[1])
    xs, ys = [p[0] for p in cuarto], [p[1] for p in cuarto]
    paso = max(_PASO_M / e, math.sqrt((max(xs) - min(xs)) * (max(ys) - min(ys)) / _CANDIDATOS_MAXIMOS))
    candidatos = [
        p
        for i in range(int((max(xs) - min(xs)) / paso) + 1)
        for j in range(int((max(ys) - min(ys)) / paso) + 1)
        if _dentro(p := (min(xs) + i * paso, min(ys) + j * paso), cuarto, 0.0)
    ]
    holgados = [p for p in candidatos if _dentro(p, cuarto, margen)]
    puestos: list[Punto] = []
    apretado = False
    for objetivo in objetivos:
        libre = next((p for p in sorted(holgados, key=lambda p: math.dist(p, objetivo)) if _libre(p, [*puestos, *ocupados], separacion)), None)
        if libre is None:
            apretado = True
            libre = max(holgados or candidatos or [objetivo], key=lambda p: min((math.dist(p, o) for o in [*puestos, *ocupados]), default=0.0))
        puestos.append(libre)
    return Acomodo(tuple(puestos), apretado)
