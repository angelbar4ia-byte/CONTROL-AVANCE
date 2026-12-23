"""La red de muros por nodos (fase 2.1 del reordenamiento del Cuantificador, modelo D-659 §6, §11 y §13).

Un **tramo** es un muro de DOS vértices (un nodo al inicio y otro al final) y los **nodos son compartidos**: mover un nodo ajusta todos los
tramos que llegan a él, y las uniones (esquina en L, T, cruce) **salen del nodo**, ya no se capturan una por una. Este módulo es la red como
función pura: sin base de datos, sin PostGIS, sin FastAPI.

**Cómo se mide un nodo (decisión del usuario, 2026-12-07)**: los muros se miden **a ejes, de nodo a nodo**. Donde se encuentran varios muros, el volumen de
la intersección se cuenta UNA sola vez: el muro que **pasa** se mide completo hasta el eje del nodo y los que **llegan** recortan **medio grosor del que pasa**
de su extremo (así la intersección ya contada por el que pasa no se vuelve a contar).

**Quién pasa y quién llega** (determinista, para que la misma red dé siempre los mismos números):

1. En el nodo, los tramos que **continúan en línea recta** (sus direcciones de salida forman 180° ± `TOLERANCIA_COLINEAL_GRADOS`) son UN solo muro que lo cruza
   (una «línea pasante»); cada tramo que no tiene su continuación es una línea de por sí. Si hay más de una pareja posible, se unen primero las que más se acercan a
   180° y, a igual ángulo, las trazadas antes.
2. De todas las líneas del nodo **pasa la de mayor grosor** (el de una pareja es el mayor de sus dos tramos) y, **a igual grosor, la trazada primero** (el menor
   `orden` de sus tramos; `orden` es el número de trazo, creciente y sin repetirse).
3. Los tramos de la línea que pasa **no recortan nada**. Cada tramo de las demás líneas recorta, en su extremo de ese nodo, **la mitad del grosor de la línea que pasa**.

Consecuencias: un muro partido en dos tramos en línea recta (nodo de paso) mide lo mismo que uno entero; en una **esquina en L** pasa el más grueso (o el primero
trazado) y el otro llega; en una **T** pasa el muro que sigue de largo y el que llega recorta medio grosor de él; en un **cruce** pasa la línea más gruesa y las cuatro
ramas de la otra recortan medio grosor de ella (el centro del cruce queda contado una vez). Un nodo con un solo tramo (un extremo libre) no recorta.

La medición vive en la base de datos (`app.cantidad_conversion` lee `muro_tramo.recorte_ini_m` y `recorte_fin_m`); aquí se decide cuánto vale cada recorte.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "LARGO_MINIMO_M",
    "TOLERANCIA_COLINEAL_GRADOS",
    "TOLERANCIA_DE_ENGANCHE_M",
    "ErrorDeRedDeMuros",
    "Nodo",
    "RedDeMuros",
    "Salida",
    "TipoDeNodo",
    "Tramo",
    "es_extremo",
]

TOLERANCIA_COLINEAL_GRADOS = 5.0
"""Dos tramos que salen de un nodo en direcciones de 180° ± esto son un solo muro que pasa (la continuación uno del otro)."""
TOLERANCIA_DE_ENGANCHE_M = 0.05
"""Un punto a menos de esto de un nodo existente ES ese nodo: no nace otro encima (5 cm)."""
LARGO_MINIMO_M = 0.05
"""Un tramo mide al menos esto, de nodo a nodo."""


class ErrorDeRedDeMuros(ErrorDeCuantificacion):
    """Un tramo o un movimiento que la red no admite."""


class TipoDeNodo(StrEnum):
    EXTREMO = "extremo"
    """Un solo tramo llega: el muro termina libre."""
    PASO = "paso"
    """Dos tramos en línea recta: el mismo muro partido."""
    ESQUINA = "esquina"
    """Dos tramos en ángulo (L)."""
    TE = "te"
    """Tres tramos, dos de ellos en línea recta (T)."""
    CRUCE = "cruce"
    """Cuatro tramos en dos líneas rectas (+)."""
    UNION = "union"
    """Tres tramos sin pareja en línea recta (Y) o cinco o más: se mide con la misma regla."""


@dataclass(frozen=True, slots=True)
class Nodo:
    id: str
    x: float
    y: float
    """Coordenadas de plano (las del trazo), no metros."""


@dataclass(frozen=True, slots=True)
class Tramo:
    id: str
    """El id del trazo: es estable y es de lo que cuelgan los vanos, los enlaces y, en las fases siguientes, los castillos."""
    nodo_ini: str
    nodo_fin: str
    grosor_m: Decimal
    orden: int
    """El número de trazo (creciente): desempata quién pasa cuando el grosor es igual."""


def es_extremo(tramo: Tramo, nodo_id: str) -> str:
    """`'ini'` o `'fin'`: por cuál de sus dos extremos el tramo toca el nodo."""
    if tramo.nodo_ini == nodo_id:
        return "ini"
    if tramo.nodo_fin == nodo_id:
        return "fin"
    raise ErrorDeRedDeMuros(f"El tramo {tramo.id} no toca el nodo {nodo_id}.")


@dataclass(frozen=True, slots=True)
class Salida:
    """Un tramo visto desde un nodo: hacia dónde sale (ángulo en grados) y qué grosor trae."""

    tramo: Tramo
    angulo: float


def _diferencia(a: float, b: float) -> float:
    """Diferencia de ángulos en grados, de 0 a 180."""
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


@dataclass(frozen=True)
class RedDeMuros:
    """Los nodos y tramos de UNA hoja (y una versión de plano). Inmutable: mover un nodo o agregar un tramo devuelve otra red."""

    nodos: Mapping[str, Nodo] = field(default_factory=dict)
    tramos: Mapping[str, Tramo] = field(default_factory=dict)

    # ── Consulta ────────────────────────────────────────────────────────────────────────────────────────

    def tramos_en(self, nodo_id: str) -> list[Tramo]:
        """Los tramos que tocan el nodo, en el orden en que se trazaron."""
        return sorted((t for t in self.tramos.values() if nodo_id in (t.nodo_ini, t.nodo_fin)), key=lambda t: (t.orden, t.id))

    def grado(self, nodo_id: str) -> int:
        return len(self.tramos_en(nodo_id))

    def nodo_cercano(self, x: float, y: float, tolerancia: float) -> Nodo | None:
        """El nodo más cercano a `(x, y)` que esté a `tolerancia` (unidades de plano) o menos; a igual distancia, el de id menor."""
        mejor: tuple[float, str, Nodo] | None = None
        for n in self.nodos.values():
            d = math.hypot(n.x - x, n.y - y)
            if d <= tolerancia and (mejor is None or (d, n.id) < mejor[:2]):
                mejor = (d, n.id, n)
        return mejor[2] if mejor else None

    def _salidas(self, nodo_id: str) -> list[Salida]:
        centro = self.nodos[nodo_id]
        salidas: list[Salida] = []
        for t in self.tramos_en(nodo_id):
            otro = self.nodos[t.nodo_fin if t.nodo_ini == nodo_id else t.nodo_ini]
            salidas.append(Salida(t, math.degrees(math.atan2(otro.y - centro.y, otro.x - centro.x))))
        return salidas

    def _lineas(self, nodo_id: str) -> list[list[Tramo]]:
        """Las líneas que cruzan el nodo: parejas de tramos en línea recta y tramos sueltos. Cada línea trae sus tramos en el orden en que se trazaron."""
        salidas = self._salidas(nodo_id)
        parejas: list[tuple[float, int, int]] = []
        for i in range(len(salidas)):
            for j in range(i + 1, len(salidas)):
                falta = 180.0 - _diferencia(salidas[i].angulo, salidas[j].angulo)
                if falta <= TOLERANCIA_COLINEAL_GRADOS + 1e-9:
                    parejas.append((falta, i, j))
        # Se unen primero las que más se acercan a 180° y, a igual ángulo, las trazadas antes (los índices siguen el orden de trazo).
        parejas.sort()
        usados: set[int] = set()
        lineas: list[list[Tramo]] = []
        for _, i, j in parejas:
            if i in usados or j in usados:
                continue
            usados.update((i, j))
            lineas.append([salidas[i].tramo, salidas[j].tramo])
        lineas.extend([s.tramo] for k, s in enumerate(salidas) if k not in usados)
        return lineas

    def lineas_rectas(self, nodo_id: str) -> list[tuple[Tramo, Tramo]]:
        """Las parejas de tramos que siguen en línea recta por el nodo (la T tiene una, el cruce dos, el nodo de paso una)."""
        return [(linea[0], linea[1]) for linea in self._lineas(nodo_id) if len(linea) == 2]

    def tipo_de_nodo(self, nodo_id: str) -> TipoDeNodo:
        n = self.grado(nodo_id)
        if n <= 1:
            return TipoDeNodo.EXTREMO
        lineas = self._lineas(nodo_id)
        rectas = sum(1 for linea in lineas if len(linea) == 2)
        if n == 2:
            return TipoDeNodo.PASO if rectas == 1 else TipoDeNodo.ESQUINA
        if n == 3 and rectas == 1:
            return TipoDeNodo.TE
        if n == 4 and rectas == 2:
            return TipoDeNodo.CRUCE
        return TipoDeNodo.UNION

    def linea_que_pasa(self, nodo_id: str) -> list[Tramo]:
        """Los tramos de la línea que pasa por el nodo (ver el docstring del módulo): la de mayor grosor y, a igual grosor, la trazada primero. Vacía si el nodo no tiene tramos."""
        lineas = self._lineas(nodo_id)
        if not lineas:
            return []
        return min(lineas, key=lambda linea: (-max(t.grosor_m for t in linea), min(t.orden for t in linea), min(t.id for t in linea)))

    # ── Recortes ────────────────────────────────────────────────────────────────────────────────────────

    def recortes_en_nodo(self, nodo_id: str) -> dict[str, Decimal]:
        """Lo que recorta cada tramo del nodo en su extremo (m): 0 para los que pasan y medio grosor de la línea que pasa para los que llegan."""
        tramos = self.tramos_en(nodo_id)
        if len(tramos) <= 1:
            return {t.id: Decimal(0) for t in tramos}
        pasa = self.linea_que_pasa(nodo_id)
        medio = max(t.grosor_m for t in pasa) / 2
        ids_que_pasan = {t.id for t in pasa}
        return {t.id: (Decimal(0) if t.id in ids_que_pasan else medio) for t in tramos}

    def recortes(self, nodos: Iterable[str] | None = None) -> dict[str, tuple[Decimal, Decimal]]:
        """`{tramo_id: (recorte_ini_m, recorte_fin_m)}` de los tramos que tocan los nodos dados (todos, si no se dan)."""
        ids = list(nodos) if nodos is not None else list(self.nodos)
        por_tramo: dict[str, dict[str, Decimal]] = {}
        for nodo_id in ids:
            if nodo_id not in self.nodos:
                continue
            for tramo_id, recorte in self.recortes_en_nodo(nodo_id).items():
                por_tramo.setdefault(tramo_id, {})[nodo_id] = recorte
        resultado: dict[str, tuple[Decimal, Decimal]] = {}
        for tramo_id, por_nodo in por_tramo.items():
            t = self.tramos[tramo_id]
            resultado[tramo_id] = (por_nodo.get(t.nodo_ini, Decimal(0)), por_nodo.get(t.nodo_fin, Decimal(0)))
        return resultado

    # ── Cambios (devuelven otra red) ────────────────────────────────────────────────────────────────────

    def largo_m(self, tramo: Tramo, escala: float) -> float:
        a, b = self.nodos[tramo.nodo_ini], self.nodos[tramo.nodo_fin]
        return math.hypot(b.x - a.x, b.y - a.y) * escala

    def con_nodo(self, nodo: Nodo) -> RedDeMuros:
        return replace(self, nodos={**self.nodos, nodo.id: nodo})

    def con_tramo(self, tramo: Tramo, escala: float) -> RedDeMuros:
        """Agrega un tramo. No admite un tramo de un nodo a sí mismo, de menos del largo mínimo, ni uno repetido entre los mismos dos nodos."""
        if tramo.nodo_ini == tramo.nodo_fin:
            raise ErrorDeRedDeMuros("Un tramo va de un nodo a otro distinto.")
        for n in (tramo.nodo_ini, tramo.nodo_fin):
            if n not in self.nodos:
                raise ErrorDeRedDeMuros(f"El nodo {n} no existe en esta hoja.")
        if tramo.grosor_m <= 0:
            raise ErrorDeRedDeMuros("El grosor del tramo debe ser mayor que cero.")
        if self.largo_m(tramo, escala) < LARGO_MINIMO_M:
            raise ErrorDeRedDeMuros(f"Un tramo mide al menos {LARGO_MINIMO_M * 100:g} cm de nodo a nodo.")
        extremos = {tramo.nodo_ini, tramo.nodo_fin}
        if any({t.nodo_ini, t.nodo_fin} == extremos for t in self.tramos.values() if t.id != tramo.id):
            raise ErrorDeRedDeMuros("Ya hay un tramo entre esos dos nodos: un segundo se contaría dos veces.")
        return replace(self, tramos={**self.tramos, tramo.id: tramo})

    def sin_tramo(self, tramo_id: str) -> RedDeMuros:
        """Quita un tramo y los nodos que se quedan sin tramos."""
        if tramo_id not in self.tramos:
            return self
        tramos = {k: t for k, t in self.tramos.items() if k != tramo_id}
        usados = {n for t in tramos.values() for n in (t.nodo_ini, t.nodo_fin)}
        return RedDeMuros(nodos={k: n for k, n in self.nodos.items() if k in usados}, tramos=tramos)

    def mover_nodo(self, nodo_id: str, x: float, y: float, escala: float) -> RedDeMuros:
        """Mueve un nodo: todos los tramos que llegan a él se ajustan (sus extremos son el nodo). Falla si algún tramo quedaría de menos del largo mínimo,
        si el nodo caería sobre otro (se unirían dos nodos distintos: se hace con «unir nodos»), o si dos tramos quedarían entre los mismos dos nodos."""
        if nodo_id not in self.nodos:
            raise ErrorDeRedDeMuros(f"El nodo {nodo_id} no existe en esta hoja.")
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ErrorDeRedDeMuros("El nodo se mueve a un punto del plano.")
        movida = replace(self, nodos={**self.nodos, nodo_id: Nodo(nodo_id, x, y)})
        for t in movida.tramos_en(nodo_id):
            if movida.largo_m(t, escala) < LARGO_MINIMO_M:
                raise ErrorDeRedDeMuros(f"Ese movimiento deja un tramo de menos de {LARGO_MINIMO_M * 100:g} cm de nodo a nodo.")
        tolerancia = TOLERANCIA_DE_ENGANCHE_M / escala if escala > 0 else 0.0
        otro = next((n for n in movida.nodos.values() if n.id != nodo_id and math.hypot(n.x - x, n.y - y) <= tolerancia), None)
        if otro is not None:
            raise ErrorDeRedDeMuros("Ese punto cae sobre otro nodo: usa «unir nodos» para juntarlos.")
        return movida

    def unir_nodos(self, conservado: str, absorbido: str, escala: float) -> RedDeMuros:
        """Junta dos nodos en uno: el `conservado` se queda donde está y los tramos del `absorbido` pasan a él."""
        if conservado == absorbido:
            raise ErrorDeRedDeMuros("Elige dos nodos distintos.")
        for n in (conservado, absorbido):
            if n not in self.nodos:
                raise ErrorDeRedDeMuros(f"El nodo {n} no existe en esta hoja.")
        tramos: dict[str, Tramo] = {}
        for k, t in self.tramos.items():
            ini = conservado if t.nodo_ini == absorbido else t.nodo_ini
            fin = conservado if t.nodo_fin == absorbido else t.nodo_fin
            tramos[k] = replace(t, nodo_ini=ini, nodo_fin=fin)
        unida = RedDeMuros(nodos={k: n for k, n in self.nodos.items() if k != absorbido}, tramos={})
        for t in sorted(tramos.values(), key=lambda t: (t.orden, t.id)):
            unida = unida.con_tramo(t, escala)
        return unida

    def mover_nodos(self, nuevos: Sequence[Nodo], escala: float) -> RedDeMuros:
        """Mueve varios nodos a la vez (un movimiento o giro de un grupo de tramos): todos o ninguno."""
        red = self
        for n in nuevos:
            red = red.mover_nodo(n.id, n.x, n.y, escala)
        return red
