"""Los ejes de una hoja para sus láminas constructivas (0241): cuáles propone el sistema a partir de los muros trazados, con qué letra o número
se ven según cómo esté girada la hoja y qué ejes guardados valen.

Un eje vive en coordenadas del plano: ``sentido`` ``x`` es la línea ``x = posicion``; ``y``, la línea ``y = posicion``. Como se ve (girada o en
espejo) los verticales llevan letra de izquierda a derecha, sin I, Ñ ni O, y los horizontales número de arriba abajo. Un muro en diagonal no
genera eje: se cuenta para decirlo. Nada de esto entra en una cantidad.

Función pura, sin base de datos.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "Eje",
    "ErrorDeEjes",
    "MuroParaEjes",
    "VistaDeHoja",
    "ejes_propuestos",
    "nombrar_como_se_ve",
    "ordenar_como_se_ven",
    "validar_ejes",
]

TOLERANCIA_DE_ESCUADRA_GRADOS = 2.0
"""Hasta cuántos grados fuera de la escuadra un muro todavía cuenta como horizontal o vertical."""
JUNTAR_M = 0.20
"""Muros alineados a menos de esto comparten eje."""
LARGO_DE_EJE_M = 2.0
"""Lo que tienen que sumar los muros alineados de una línea interior para llevar eje."""
LARGO_DE_FACHADA_M = 0.5
"""En fachada basta un muro de este largo."""
ROTULO_MAXIMO = 4
_LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # sin I, Ñ ni O: se confunden con el uno y el cero


class ErrorDeEjes(ErrorDeCuantificacion):
    """Unos ejes que no se pueden guardar."""


@dataclass(frozen=True, slots=True)
class MuroParaEjes:
    """Un muro trazado: los puntos de su eje de trazo en unidades de plano, su grosor en las mismas unidades, de qué lado queda el cuerpo
    (``centro``, ``izquierda`` o ``derecha``, mirando en el sentido del trazo) y si es de fachada."""

    puntos: tuple[tuple[float, float], ...]
    grosor: float = 0.0
    alineacion: str = "centro"
    fachada: bool = False


@dataclass(frozen=True, slots=True)
class VistaDeHoja:
    rotacion_grados: int = 0
    volteo_horizontal: bool = False
    volteo_vertical: bool = False

    def aplicar(self, x: float, y: float) -> tuple[float, float]:
        """Plano → como se ve: primero el espejo y después el giro (lo mismo que hace el visor)."""
        r = math.radians(self.rotacion_grados)
        cos, sen = round(math.cos(r)), round(math.sin(r))
        x = -x if self.volteo_horizontal else x
        y = -y if self.volteo_vertical else y
        return (x * cos - y * sen, x * sen + y * cos)


@dataclass(frozen=True, slots=True)
class Eje:
    sentido: str
    """``x`` o ``y``: qué coordenada del plano es constante."""
    posicion: float
    rotulo: str = ""


def _letra(i: int) -> str:
    """A, B, … Z, AA, AB, …"""
    n = len(_LETRAS)
    return _LETRAS[i] if i < n else _letra(i // n - 1) + _LETRAS[i % n]


def _como_se_ve(e: Eje, vista: VistaDeHoja) -> tuple[bool, float]:
    """``(es vertical en pantalla, su posición en pantalla)`` de un eje."""
    a = vista.aplicar(e.posicion, 0.0) if e.sentido == "x" else vista.aplicar(0.0, e.posicion)
    b = vista.aplicar(e.posicion, 1.0) if e.sentido == "x" else vista.aplicar(1.0, e.posicion)
    vertical = abs(b[0] - a[0]) < abs(b[1] - a[1])
    return vertical, a[0] if vertical else a[1]


def ordenar_como_se_ven(ejes: Sequence[Eje], vista: VistaDeHoja) -> list[tuple[Eje, bool]]:
    """Primero los verticales en pantalla, de izquierda a derecha, y después los horizontales, de arriba abajo: ``(eje, es_vertical)``."""
    vistos = [(e, *_como_se_ve(e, vista)) for e in ejes]
    return [(e, vertical) for e, vertical, _ in sorted(vistos, key=lambda v: (not v[1], v[2]))]


def nombrar_como_se_ve(ejes: Sequence[Eje], vista: VistaDeHoja) -> list[Eje]:
    """Pone letras a los que se ven verticales y números a los que se ven horizontales, en el orden en que se ven."""
    salida: list[Eje] = []
    letras = numeros = 0
    for e, vertical in ordenar_como_se_ven(ejes, vista):
        if vertical:
            salida.append(replace(e, rotulo=_letra(letras)))
            letras += 1
        else:
            numeros += 1
            salida.append(replace(e, rotulo=str(numeros)))
    return salida


def _cuerpo(a: tuple[float, float], b: tuple[float, float], grosor: float, alineacion: str) -> float:
    """Cuánto se corre el centro del muro hacia la izquierda del trazo (con la ``y`` del plano hacia abajo)."""
    if alineacion == "izquierda":
        return grosor / 2.0
    if alineacion == "derecha":
        return -grosor / 2.0
    return 0.0


def ejes_propuestos(muros: Sequence[MuroParaEjes], m_por_unidad: float, vista: VistaDeHoja | None = None) -> tuple[list[Eje], int]:
    """``(ejes propuestos y nombrados, cuántos muros en diagonal quedaron sin eje)``.

    Lleva eje la línea de muros alineados que sea de las orillas, la de fachada de al menos 0.50 m o la que sume 2.00 m. El eje pasa por el
    centro del cuerpo del muro más largo de la línea."""
    if not m_por_unidad > 0:
        raise ErrorDeEjes("Calibra la hoja primero.")
    tramos: dict[str, list[tuple[float, float, bool]]] = {"x": [], "y": []}
    diagonales = 0
    limite = math.tan(math.radians(TOLERANCIA_DE_ESCUADRA_GRADOS))
    for muro in muros:
        en_diagonal = False
        for a, b in pairwise(muro.puntos):
            dx, dy = b[0] - a[0], b[1] - a[1]
            largo = math.hypot(dx, dy)
            if largo <= 0:
                continue
            corre = _cuerpo(a, b, muro.grosor, muro.alineacion)
            # La normal izquierda del tramo con la y hacia abajo: (dy, -dx) / largo.
            nx, ny = dy / largo, -dx / largo
            if abs(dy) <= abs(dx) * limite:
                tramos["y"].append(((a[1] + b[1]) / 2 + ny * corre, abs(dx) * m_por_unidad, muro.fachada))
            elif abs(dx) <= abs(dy) * limite:
                tramos["x"].append(((a[0] + b[0]) / 2 + nx * corre, abs(dy) * m_por_unidad, muro.fachada))
            else:
                en_diagonal = True
        diagonales += en_diagonal

    ejes: list[Eje] = []
    for sentido, lista in tramos.items():
        grupos: list[list[tuple[float, float, bool]]] = []
        for tramo in sorted(lista):
            # Contra el primero del grupo, no contra el último: así una escalerita de muros no se vuelve un solo eje ancho.
            if grupos and (tramo[0] - grupos[-1][0][0]) * m_por_unidad <= JUNTAR_M + 1e-9:
                grupos[-1].append(tramo)
            else:
                grupos.append([tramo])
        for i, grupo in enumerate(grupos):
            orilla = i in (0, len(grupos) - 1)
            largo = sum(t[1] for t in grupo)
            fachada = sum(t[1] for t in grupo if t[2])
            if orilla or largo >= LARGO_DE_EJE_M - 1e-9 or fachada >= LARGO_DE_FACHADA_M - 1e-9:
                ejes.append(Eje(sentido, round(max(grupo, key=lambda t: t[1])[0], 6)))
    return nombrar_como_se_ve(ejes, vista or VistaDeHoja()), diagonales


def validar_ejes(ejes: Sequence[Eje]) -> list[Eje]:
    """Los ejes listos para guardar: sentido conocido, posición finita y un rótulo corto que no se repita."""
    salida: list[Eje] = []
    vistos: set[str] = set()
    for e in ejes:
        rotulo = e.rotulo.strip()
        if e.sentido not in ("x", "y"):
            raise ErrorDeEjes("Cada eje es vertical u horizontal.")
        if not rotulo or len(rotulo) > ROTULO_MAXIMO:
            raise ErrorDeEjes(f"Cada eje lleva una letra o un número de hasta {ROTULO_MAXIMO} caracteres.")
        if rotulo.casefold() in vistos:
            raise ErrorDeEjes(f"Hay dos ejes «{rotulo}».")
        if not math.isfinite(e.posicion) or abs(e.posicion) >= 1e9:
            raise ErrorDeEjes(f"El eje «{rotulo}» no tiene una posición válida.")
        vistos.add(rotulo.casefold())
        salida.append(Eje(e.sentido, round(e.posicion, 6), rotulo))
    return salida
