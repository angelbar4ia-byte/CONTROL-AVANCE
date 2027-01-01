"""La eléctrica por circuitos: qué salidas van juntas, de qué caja cuelga cada una, por dónde va su arco y cómo se reparte el exceso (reglas aprobadas por el usuario el 2027-01-01).

El poliducto va por la losa de una caja a la siguiente, en arco, y al centro de carga solo llega una manguera por circuito. Todo aquí es función del plano y de lo que se cambió a mano,
no de la historia: dos casas iguales dan los mismos metros aunque se hayan capturado en otro orden. Funciones puras: sin base de datos, sin precios y sin escribir nada.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any

__all__ = [
    "CLASES",
    "FLECHA",
    "PUNTOS_DEL_ARCO",
    "RECTO_BAJO_M",
    "REGLAS",
    "Caja",
    "Circuito",
    "Origen",
    "Plan",
    "Regla",
    "arco",
    "clase_de",
    "elegir_lado",
    "largo_del_arco",
    "lleva_recorrido_por_muros",
    "planear",
    "puntos_fuera",
    "repartir_exceso",
]

Punto = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Regla:
    """Lo que trae un circuito de una clase: su pastilla, su cable, cuántas salidas admite y por dónde va."""

    nombre: str
    polos: int
    amperes: int
    calibre: str | None
    tierra: str | None
    limite: int
    va_por: str
    watts_por_salida: int | None


REGLAS: dict[str, Regla] = {
    "alumbrado": Regla("Alumbrado", 1, 15, "14", None, 25, "techo", 60),
    "contactos": Regla("Contactos", 1, 20, "12", "14", 10, "piso", 180),
    "cocina": Regla("Cocina", 1, 20, "12", "14", 10, "piso", 180),
    "fuerza": Regla("Fuerza", 1, 30, "10", "14", 1, "piso", None),
    # El calibre del mini split es una pregunta abierta al electricista del usuario: va sin cable.
    "mini_split": Regla("Mini split", 2, 15, None, None, 1, "techo", None),
}

CLASES = tuple(REGLAS)
"""En este orden se numeran la primera vez y al volver a armar."""

_FOCOS = ("centro", "arbotante", "spot_plafon", "spot_escalera")
_COLGANTES = ("apagador", "timbre", "zumbador")
_SIN_RECORRIDO = ("tv", "tv_aerea", "voz_y_datos", "centro_de_carga")
_POR_MUROS = ("acometida", "paneles_solares")


def clase_de(
    aparato: str, tipo: str | None = None, *, en_cocina: bool = False, tubos: Sequence[Mapping[str, Any]] | None = None, con_contacto_aparte: bool = False
) -> str | None:
    """La clase de circuito de una salida, o `None` si no lleva circuito.

    ``tubos`` es lo que trae el elemento de un mueble: ahí `tipo` es un rótulo elegido y no dice nada, así que se decide por el cable. ``con_contacto_aparte``: el mueble trae su contacto en
    otro elemento, y el cable que le tocó a este apagador es el de aquel."""
    if aparato in _FOCOS:
        return "alumbrado"
    if tubos is None:
        es_contacto = aparato == "contacto" or (aparato == "apagador" and tipo == "apagador_contacto")
        fuerza = aparato == "contacto" and tipo == "fuerza"
    else:
        metros: dict[str, float] = {}
        for t in tubos:
            if t["material"] == "cable":
                metros[t["diametro"]] = metros.get(t["diametro"], 0.0) + float(t["metros"])
        es_contacto = aparato == "contacto" or (aparato == "apagador" and "12" in metros and not con_contacto_aparte)
        fuerza = aparato == "contacto" and bool(metros) and max(metros, key=lambda c: metros[c]) == "10"
    if es_contacto:
        return "fuerza" if fuerza else ("cocina" if en_cocina else "contactos")
    if aparato in _COLGANTES:
        return "alumbrado"
    return "mini_split" if aparato == "mini_split" else None


def lleva_recorrido_por_muros(aparato: str) -> bool:
    """Acometida y paneles solares no van en circuito, pero conservan su recorrido por los muros al centro de carga."""
    return aparato in _POR_MUROS


def sin_circuito(aparato: str) -> str:
    """Por qué una salida sin circuito no lo lleva, como se le dice a la gente de obra."""
    if aparato in _POR_MUROS:
        return "No va en circuito: su manguera corre por los muros hasta el centro de carga."
    if aparato == "centro_de_carga":
        return "Es el centro de carga: ahí llegan los circuitos."
    return "TV y datos no llevan circuito: su manguera es la que ya trae la salida."


def es_foco(aparato: str) -> bool:
    return aparato in _FOCOS


# ── El arco ───────────────────────────────────────────────────────────────────────────────────────────────

FLECHA = 0.10
"""La flecha es el 10 % de la cuerda."""
RECTO_BAJO_M = 0.60
"""Más cerca que esto va derecho."""
PUNTOS_DEL_ARCO = 13


def _derecho(cuerda: float, escala_m_por_unidad: float | None) -> bool:
    # Sin escala no hay metros: siempre es arco.
    return escala_m_por_unidad is not None and cuerda * escala_m_por_unidad < RECTO_BAJO_M - 1e-9


def _radio(cuerda: float) -> tuple[float, float]:
    s = FLECHA * cuerda
    return (cuerda * cuerda / 4 + s * s) / (2 * s), s


def largo_del_arco(a: Punto, b: Punto, escala_m_por_unidad: float | None) -> float:
    """El largo de la cuerda o del arco de `a` a `b`, en metros (en unidades de plano si no hay escala)."""
    c = math.dist(a, b)
    metros = c * (escala_m_por_unidad or 1.0)
    if c == 0 or _derecho(c, escala_m_por_unidad):
        return metros
    r, _ = _radio(c)
    return metros * (2 * r / c) * math.asin(c / (2 * r))


def arco(a: Punto, b: Punto, lado: int, escala_m_por_unidad: float | None) -> list[Punto]:
    """La polilínea de `a` (la salida) a `b` (la caja de la que cuelga): 13 puntos hacia el `lado` (1 o -1), o 2 si va derecho. Vacía si los puntos coinciden."""
    c = math.dist(a, b)
    if c <= 1e-9:
        return []
    if _derecho(c, escala_m_por_unidad):
        return [a, b]
    r, s = _radio(c)
    u = ((b[0] - a[0]) / c, (b[1] - a[1]) / c)
    n = (-u[1] * lado, u[0] * lado)
    medio = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    centro = (medio[0] - n[0] * (r - s), medio[1] - n[1] * (r - s))
    theta = math.asin(c / (2 * r))
    puntos: list[Punto] = []
    for i in range(PUNTOS_DEL_ARCO):
        t = -theta + 2 * theta * i / (PUNTOS_DEL_ARCO - 1)
        puntos.append((centro[0] + u[0] * r * math.sin(t) + n[0] * r * math.cos(t), centro[1] + u[1] * r * math.sin(t) + n[1] * r * math.cos(t)))
    puntos[0], puntos[-1] = a, b
    return puntos


# ── De qué lado va ─────────────────────────────────────────────────────────────────────────────────────────

_TOLERANCIA_DE_LOSA_M = 0.08
_CERCA_DE_OTRA_SALIDA_M = 0.30


def _a_segmento(p: Punto, a: Punto, b: Punto) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo2 = dx * dx + dy * dy
    t = 0.0 if largo2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _en_la_losa(p: Punto, losa: Sequence[Punto], tolerancia: float) -> bool:
    x, y = p
    dentro = False
    for a, b in zip(losa, [*losa[1:], losa[0]], strict=True):
        if _a_segmento(p, a, b) <= tolerancia:
            return True
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            dentro = not dentro
    return dentro


def puntos_fuera(puntos: Sequence[Punto], losas: Sequence[Sequence[Punto]], escala_m_por_unidad: float | None) -> int:
    """Cuántos puntos de la línea quedan fuera de todas las losas dibujadas. Sin losas no hay de dónde salirse."""
    if not losas:
        return 0
    tolerancia = _TOLERANCIA_DE_LOSA_M / escala_m_por_unidad if escala_m_por_unidad else 1e-9
    return sum(1 for p in puntos if not any(_en_la_losa(p, losa, tolerancia) for losa in losas))


def _caja_de(puntos: Sequence[Punto]) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
    return min(xs), min(ys), max(xs), max(ys)


def _cruza(p: Punto, q: Punto, a: Punto, b: Punto) -> bool:
    """Se cortan, contando una sola vez el cruce que cae en un vértice. El extremo final de cada tramo no cuenta: llegar a la misma caja no es cruzarse."""
    d = (q[0] - p[0]) * (b[1] - a[1]) - (q[1] - p[1]) * (b[0] - a[0])
    if abs(d) < 1e-12:
        return False
    t = ((a[0] - p[0]) * (b[1] - a[1]) - (a[1] - p[1]) * (b[0] - a[0])) / d
    u = ((a[0] - p[0]) * (q[1] - p[1]) - (a[1] - p[1]) * (q[0] - p[0])) / d
    return -1e-9 <= t < 1 - 1e-9 and -1e-9 <= u < 1 - 1e-9


def _puntaje(
    linea: Sequence[Punto], salidas: Sequence[Punto], puestos: Sequence[Sequence[Punto]], losas: Sequence[Sequence[Punto]], escala: float | None
) -> int:
    puntaje = 5 * puntos_fuera(linea, losas, escala)
    x0, y0, x1, y1 = _caja_de(linea)
    if escala:
        cerca = _CERCA_DE_OTRA_SALIDA_M / escala
        for s in salidas:
            if s[0] < x0 - cerca or s[0] > x1 + cerca or s[1] < y0 - cerca or s[1] > y1 + cerca:
                continue
            if math.dist(s, linea[0]) <= 1e-9 or math.dist(s, linea[-1]) <= 1e-9:
                continue
            if min(_a_segmento(s, a, b) for a, b in pairwise(linea)) < cerca:
                puntaje += 3
    for otra in puestos:
        ox0, oy0, ox1, oy1 = _caja_de(otra)
        if ox0 > x1 or ox1 < x0 or oy0 > y1 or oy1 < y0:
            continue
        puntaje += sum(1 for p, q in pairwise(linea) for a, b in pairwise(otra) if _cruza(p, q, a, b))
    return puntaje


def elegir_lado(
    a: Punto, b: Punto, *, escala_m_por_unidad: float | None, losas: Sequence[Sequence[Punto]] = (), salidas: Sequence[Punto] = (),
    puestos: Sequence[Sequence[Punto]] = (),
) -> list[Punto]:
    """El arco por el lado que menos estorba: +5 por punto fuera de la losa, +3 si pasa a menos de 0.30 m de otra salida, +1 por cruce; en empate, el primero. No cambia ningún metro."""
    primero = arco(a, b, 1, escala_m_por_unidad)
    if len(primero) <= 2:
        return primero
    segundo = arco(a, b, -1, escala_m_por_unidad)
    if _puntaje(segundo, salidas, puestos, losas, escala_m_por_unidad) < _puntaje(primero, salidas, puestos, losas, escala_m_por_unidad):
        return segundo
    return primero


# ── Los circuitos ──────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Caja:
    """Una salida de la hoja que puede ir en un circuito. `foco`: cuenta para el límite del alumbrado y de ella cuelgan los apagadores de su cuarto."""

    id: str
    x: float
    y: float
    clase: str
    foco: bool = False
    espacio: str | None = None


@dataclass(frozen=True, slots=True)
class Origen:
    """Un centro de carga marcado en la hoja."""

    id: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Circuito:
    """Un circuito guardado o por guardar. `id` es `None` si todavía no existe; `salidas` va en el orden del árbol."""

    id: str | None
    numero: int
    clase: str
    salidas: tuple[str, ...]
    polos: int
    amperes: int
    calibre: str | None
    tierra: str | None
    a_mano: bool = False


@dataclass(frozen=True, slots=True)
class Plan:
    """Cómo queda la hoja: sus circuitos, de qué cuelga cada salida (`id` de otra salida o de un origen) y los guardados que sobran."""

    circuitos: tuple[Circuito, ...]
    cuelga: dict[str, str]
    sobran: tuple[str, ...]

    def de_la_salida(self, salida_id: str) -> Circuito | None:
        return next((c for c in self.circuitos if salida_id in c.salidas), None)


def _circuito_nuevo(clase: str, salidas: Sequence[str] = ()) -> Circuito:
    r = REGLAS[clase]
    return Circuito(None, 0, clase, tuple(salidas), r.polos, r.amperes, r.calibre, r.tierra)


class _Plano:
    """Las medidas entre puntos de la hoja, con los desempates (largo, x, y, id)."""

    def __init__(self, escala: float | None) -> None:
        self.escala = escala

    def largo(self, a: Caja | Origen, b: Caja | Origen) -> float:
        return largo_del_arco((a.x, a.y), (b.x, b.y), self.escala)

    def clave(self, desde: Caja | Origen, otro: Caja | Origen) -> tuple[float, float, float, str]:
        return (round(self.largo(desde, otro), 6), otro.x, otro.y, otro.id)

    def mas_cercano(self, desde: Caja | Origen, candidatos: Sequence[Any]) -> Any:
        return min(candidatos, key=lambda c: self.clave(desde, c))

    def arbol(self, origenes: Sequence[Origen], cajas: Sequence[Caja]) -> tuple[dict[str, str], dict[str, str], list[str]]:
        """Árbol mínimo (Prim) desde todos los orígenes a la vez: ``(padre de cada salida, origen por el que llegó, salidas en profundidad)``."""
        origen_de = {o.id: o.id for o in origenes}
        padre: dict[str, str] = {}
        nodos: dict[str, Caja | Origen] = {o.id: o for o in origenes}
        mejor = {c.id: min(self.clave(c, o) for o in origenes) for c in cajas}
        fuera = {c.id: c for c in cajas}
        hijos: dict[str, list[str]] = {}
        while fuera:
            elegido = min(fuera.values(), key=lambda c: (mejor[c.id][0], c.x, c.y, c.id))
            desde = mejor[elegido.id][3]
            padre[elegido.id] = desde
            origen_de[elegido.id] = origen_de[desde]
            nodos[elegido.id] = elegido
            hijos.setdefault(desde, []).append(elegido.id)
            del fuera[elegido.id]
            for c in fuera.values():
                clave = self.clave(c, elegido)
                if clave < mejor[c.id]:
                    mejor[c.id] = clave
        orden: list[str] = []
        pila = [o.id for o in sorted(origenes, key=lambda o: (o.x, o.y, o.id), reverse=True)]
        while pila:
            actual = pila.pop()
            if actual in padre:
                orden.append(actual)
            pila.extend(sorted(hijos.get(actual, []), key=lambda h: self.clave(nodos[actual], nodos[h]), reverse=True))
        return padre, origen_de, orden

    def foco_de(self, colgante: Caja, focos: Sequence[Caja]) -> Caja:
        """El foco más cercano de su mismo espacio; si en su espacio no hay, el más cercano."""
        suyos = [f for f in focos if colgante.espacio is not None and f.espacio == colgante.espacio]
        foco: Caja = self.mas_cercano(colgante, suyos or focos)
        return foco

    def arbol_del_circuito(self, origen: Origen, cajas: Sequence[Caja]) -> tuple[dict[str, str], list[str]]:
        """El árbol de un circuito desde su origen. Los apagadores, timbres y zumbadores cuelgan de un foco del circuito; sin focos entran al árbol como las demás."""
        focos = [c for c in cajas if c.foco]
        colgantes = [c for c in cajas if focos and c.clase == "alumbrado" and not c.foco]
        ids = {c.id for c in colgantes}
        padre, _, orden = self.arbol([origen], [c for c in cajas if c.id not in ids])
        for c in sorted(colgantes, key=lambda c: (c.x, c.y, c.id)):
            foco = self.foco_de(c, focos)
            padre[c.id] = foco.id
            orden.insert(orden.index(foco.id) + 1, c.id)
        return padre, orden

    def origen_del_circuito(self, origenes: Sequence[Origen], cajas: Sequence[Caja]) -> Origen:
        return min(origenes, key=lambda o: (min(round(self.largo(o, c), 6) for c in cajas), o.x, o.y, o.id))


def _en_tramos(ids: Sequence[str], limite: int) -> list[list[str]]:
    """``k = techo(n / límite)`` tramos seguidos de tamaño parejo."""
    k = max(1, math.ceil(len(ids) / limite))
    base, sobran = divmod(len(ids), k)
    tramos, i = [], 0
    for n in range(k):
        largo = base + (1 if n < sobran else 0)
        tramos.append(list(ids[i : i + largo]))
        i += largo
    return tramos


def _repartir_clase(plano: _Plano, clase: str, cajas: Sequence[Caja], origenes: Sequence[Origen]) -> list[tuple[Origen, list[Caja]]]:
    """Los circuitos automáticos de una clase: ``(origen, sus salidas)``, en el orden del árbol."""
    limite = REGLAS[clase].limite
    por_id = {c.id: c for c in cajas}
    origen = {o.id: o for o in origenes}
    focos = [c for c in cajas if c.foco]
    colgantes = [c for c in cajas if clase == "alumbrado" and focos and not c.foco]
    ids = {c.id for c in colgantes}
    principales = [c for c in cajas if c.id not in ids]
    _, origen_de, orden = plano.arbol(origenes, principales)
    if limite == 1:
        # Cada uno solo: sale del centro de carga que le queda más cerca.
        return [(plano.mas_cercano(por_id[i], origenes), [por_id[i]]) for i in orden]
    su_foco = {c.id: plano.foco_de(c, focos).id for c in colgantes}
    resultado: list[tuple[Origen, list[Caja]]] = []
    for o in sorted(origenes, key=lambda o: (o.x, o.y, o.id)):
        suyos = [i for i in orden if origen_de[i] == o.id]
        if not suyos:
            continue
        # El límite del alumbrado es de focos: sin ninguno, todo lo demás va junto.
        for tramo in _en_tramos(suyos, limite if clase != "alumbrado" or focos else len(suyos)):
            en_el_tramo = set(tramo)
            resultado.append((origen[o.id], [por_id[i] for i in tramo] + [c for c in colgantes if su_foco[c.id] in en_el_tramo]))
    return resultado


def _numero_libre(usados: set[int]) -> int:
    n = 1
    while n in usados:
        n += 1
    return n


def planear(
    cajas: Sequence[Caja], origenes: Sequence[Origen], guardados: Sequence[Circuito] = (), *, escala_m_por_unidad: float | None,
    ocupados: Sequence[int] = (), de_nuevo: bool = False,
) -> Plan:
    """Cómo debe quedar la hoja.

    ``guardados``: sus circuitos de hoy. ``ocupados``: los números de los circuitos de las otras hojas de la obra. ``de_nuevo`` («Volver a armar»): olvida lo hecho a mano y renumera.

    Una clase con algún circuito `a_mano` conserva sus circuitos: las salidas nuevas entran al que tenga lugar y la salida más cercana, y las que ya no están solo salen. Las demás clases se
    arman solas desde el plano; cada circuito toma el número del guardado de su clase con el que comparte más salidas."""
    plano = _Plano(escala_m_por_unidad)
    por_id = {c.id: c for c in cajas}
    previos = [] if de_nuevo else sorted(guardados, key=lambda c: c.numero)
    a_mano = {c.clase for c in previos if c.a_mano}

    # ── lo hecho a mano ──
    conservados: list[Circuito] = []
    sobran = [c.id for c in guardados if de_nuevo and c.id is not None]
    tomadas: set[str] = set()
    for g in previos:
        if g.clase not in a_mano:
            continue
        # El mini split va solo: el que deja de serlo (o pasa a serlo) sale de donde estaba.
        miembros = tuple(s for s in g.salidas if s in por_id and (por_id[s].clase == "mini_split") == (g.clase == "mini_split"))
        tomadas.update(miembros)
        conservados.append(replace(g, salidas=miembros))
    for nueva in sorted((c for c in cajas if c.id not in tomadas and c.clase in a_mano), key=lambda c: (not c.foco, c.x, c.y, c.id)):
        i = _donde_entra(plano, nueva, conservados, por_id)
        if i is None:
            conservados.append(_circuito_nuevo(nueva.clase, (nueva.id,)))
        else:
            conservados[i] = replace(conservados[i], salidas=(*conservados[i].salidas, nueva.id))
        tomadas.add(nueva.id)
    for c in [c for c in conservados if not c.salidas and not c.a_mano]:
        conservados.remove(c)
        if c.id is not None:
            sobran.append(c.id)

    # ── lo automático ──
    nuevos: list[tuple[Origen, list[Caja], str]] = []
    for clase in CLASES:
        suyas = [c for c in cajas if c.clase == clase and c.id not in tomadas]
        if clase not in a_mano and suyas and origenes:
            nuevos.extend((o, miembros, clase) for o, miembros in _repartir_clase(plano, clase, suyas, origenes))

    cuelga: dict[str, str] = {}
    armados: list[Circuito] = []
    for o, las_suyas, clase in nuevos:
        padre, orden = plano.arbol_del_circuito(o, las_suyas)
        cuelga.update(padre)
        armados.append(_circuito_nuevo(clase, orden))

    libres = [g for g in previos if g.clase not in a_mano]
    parecidos = sorted(
        ((len(set(g.salidas) & set(c.salidas)), g.numero, i, j) for i, c in enumerate(armados) for j, g in enumerate(libres) if g.clase == c.clase),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    de_quien: dict[int, int] = {}
    for comunes, _, i, j in parecidos:
        if comunes and i not in de_quien and j not in de_quien.values():
            de_quien[i] = j
    usados = {*ocupados, *(c.numero for c in conservados if c.numero), *(libres[j].numero for j in de_quien.values())}
    for i, c in enumerate(armados):
        if i in de_quien:
            previo = libres[de_quien[i]]
            armados[i] = replace(c, id=previo.id, numero=previo.numero)
        else:
            numero = _numero_libre(usados)
            usados.add(numero)
            armados[i] = replace(c, numero=numero)
    sobran += [g.id for j, g in enumerate(libres) if j not in de_quien.values() and g.id is not None]

    for i, c in enumerate(conservados):
        if c.salidas and origenes:
            suyas_del_circuito = [por_id[s] for s in c.salidas]
            padre, orden = plano.arbol_del_circuito(plano.origen_del_circuito(origenes, suyas_del_circuito), suyas_del_circuito)
            cuelga.update(padre)
            conservados[i] = replace(c, salidas=tuple(orden))
    for i, c in enumerate(conservados):
        if not c.numero:
            numero = _numero_libre(usados)
            usados.add(numero)
            conservados[i] = replace(c, numero=numero)
    return Plan(tuple(sorted([*conservados, *armados], key=lambda c: c.numero)), cuelga, tuple(sobran))


def _donde_entra(plano: _Plano, caja: Caja, circuitos: Sequence[Circuito], por_id: Mapping[str, Caja]) -> int | None:
    """El circuito a mano donde entra una salida nueva: de su clase, con lugar y con la salida más cercana (empate, el número menor). `None`: hace falta uno nuevo."""
    de_su_clase = [(i, c) for i, c in enumerate(circuitos) if c.clase == caja.clase]
    if caja.clase == "alumbrado" and not caja.foco:
        # El apagador no cuenta para el límite: va con su foco.
        focos = {por_id[s].id: i for i, c in de_su_clase for s in c.salidas if por_id[s].foco}
        if focos:
            return focos[plano.foco_de(caja, [por_id[f] for f in focos]).id]
    con_lugar: list[tuple[float, int, int]] = []
    for i, c in de_su_clase:
        cuentan = sum(1 for s in c.salidas if caja.clase != "alumbrado" or por_id[s].foco)
        if (caja.clase == "alumbrado" and not caja.foco) or cuentan < REGLAS[caja.clase].limite:
            cerca = min((round(plano.largo(caja, por_id[s]), 6) for s in c.salidas), default=math.inf)
            con_lugar.append((cerca, c.numero or 10**6, i))
    return min(con_lugar)[2] if con_lugar else None


# ── El exceso ─────────────────────────────────────────────────────────────────────────────────────────────


def repartir_exceso(renglones: Sequence[tuple[float, float]]) -> list[float]:
    """Lo que paga cada recorrido de un circuito, de un mismo material. ``renglones``: ``(medido, lo que traen sus salidas)``.

    Lo que a una salida le sobra lo aprovechan las demás de su manguera: ``T = máx(0, Σ medido − Σ lo que traen)`` y cada uno paga en proporción a lo que se pasa. La suma es `T`; no se
    redondea aquí."""
    total = max(0.0, sum(m for m, _ in renglones) - sum(t for _, t in renglones))
    pasados = [max(0.0, m - t) for m, t in renglones]
    suma = sum(pasados)
    return [p * total / suma if suma > 0 else 0.0 for p in pasados]
