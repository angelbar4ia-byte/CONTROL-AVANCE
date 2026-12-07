"""Losa inclinada (fase 1.2c, D-659 §10): la geometría de una losa con pendiente y sus funciones, para que los muros de abajo, el área real, el concreto y la cimbra
calculen igual sea cual sea la forma en que se capturó.

**La losa marca la altura de piso a techo y los muros de abajo la toman.** Una losa plana tiene una altura libre; una inclinada tiene una altura que cambia de un punto a
otro: ``h(x, y)`` es la altura libre del piso terminado al nivel bajo de la losa en el punto (x, y) del plano. Se captura de tres formas (``modo``) y las tres se traducen a
**una sola representación**, el *perfil* de la losa:

* ``bordes``: altura en el borde de arranque y altura en el borde opuesto (el bajo y el alto; el arranque se elige con la dirección). La pendiente sale de la distancia
  entre los dos bordes (lo que mide la losa en esa dirección).
* ``pendiente``: altura en el borde de arranque, pendiente en % y la dirección hacia donde sube.
* ``aguas``: dos aguas o varias caídas: altura en los bordes (alero de arranque y alero opuesto) y en una o varias **cumbreras**, líneas paralelas entre sí y
  perpendiculares a la dirección de caída. Una sola cumbrera sin posición queda a la mitad (dos aguas simétricas).

El **perfil** es una poligonal ``h(s)`` sobre la coordenada ``s = x·ux + y·uy`` (la distancia medida hacia donde sube la losa, ``u`` = el vector de la dirección): sus
tramos son los **faldones**, cada uno un plano con su pendiente. Es la misma estructura en los tres modos, así que dos capturas de la misma losa dan lo mismo.

* Altura en un punto: ``altura_en``. A lo largo de un muro: ``alturas_en_tramo`` (se parte donde el muro cruza una cumbrera o un quiebre: cada pedazo es un trapecio).
* Área real de la losa: por faldón, ``área en planta × √(1 + m²)`` (= área en planta ÷ cos del ángulo, con ``m`` la pendiente del faldón); ``area_real``. Los vacíos
  (zonas sin losa) y los huecos se restan **sobre el área real**: la parte que cae en un vacío se mide con la pendiente del faldón donde cae.
* El concreto (área real × espesor) y la cimbra (área real) los calcula ``matriz_de_losa`` con esa área.

La dirección ``direccion_grados`` es el rumbo hacia donde SUBE la losa, en los ejes del plano (Y hacia abajo en pantalla): 0 = hacia la derecha, 90 = hacia abajo,
180 = hacia la izquierda, 270 = hacia arriba. Una losa plana no trae inclinación (``None``) y todo calcula exactamente como antes.

Funciones puras, sin base de datos; las coordenadas llegan en metros. Los tres modos de arriba tienen cumbreras paralelas (varias caídas hacia el mismo lado o a dos aguas).

**Cuatro aguas (fase 1.2d, ``cuatro_aguas``).** La cubierta con faldones en esquina: la altura libre en el perímetro (el alero, uniforme) y una pendiente por faldón (o la altura de la
cumbrera, de la que sale la pendiente). Cada lado del contorno es un plano que sube hacia adentro con su pendiente y la losa es la envolvente inferior de esos planos,
``h(p) = alero + min_k(m_k · d_k(p))`` con ``d_k`` la distancia horizontal al lado ``k``: las **limatesas** nacen en las esquinas y se encuentran en la **cumbrera**, más corta que
la losa. Un rectángulo da la cubierta clásica (dos faldones trapezoidales y dos testeros triangulares); un cuadrado, una pirámide. Vale para un contorno CONVEXO de un solo
polígono; una L o una T necesita limahoyas y se rechaza con un mensaje claro. Bajo un testero el muro de alero es constante (alero uniforme).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from typing import Any

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "ALTURA_MAXIMA_M",
    "MODOS_DE_INCLINACION",
    "PENDIENTE_MAXIMA_PCT",
    "AreaDeLosa",
    "ErrorDeLosaInclinada",
    "Faldon",
    "LosaCuatroAguas",
    "LosaInclinada",
    "PedazoDeMuro",
    "altura_minima_declarada_m",
    "alturas_en_tramo",
    "area_de_muro_m2",
    "area_real",
    "extension_en_direccion",
    "resolver_inclinacion",
    "validar_inclinacion",
]

MODOS_DE_INCLINACION = ("bordes", "pendiente", "aguas", "cuatro_aguas")
ALTURA_MAXIMA_M = Decimal("30")
PENDIENTE_MAXIMA_PCT = Decimal("200")
_MILIMETRO = Decimal("0.001")
_EPS = 1e-9

Punto = tuple[float, float]
Anillo = tuple[Punto, ...]
Poligono = tuple[Anillo, ...]


class ErrorDeLosaInclinada(ErrorDeCuantificacion):
    """Un dato de la inclinación de una losa que no vale."""


@dataclass(frozen=True)
class Faldon:
    """Un plano de la losa: entre las coordenadas ``desde_s`` y ``hasta_s`` (en la dirección en que sube), con su altura libre en cada una."""

    desde_s: float
    hasta_s: float
    altura_desde_m: float
    altura_hasta_m: float

    @property
    def pendiente(self) -> float:
        """Metros que sube por metro horizontal (negativa si baja en la dirección de ``u``)."""
        return (self.altura_hasta_m - self.altura_desde_m) / (self.hasta_s - self.desde_s)

    @property
    def pendiente_pct(self) -> float:
        return self.pendiente * 100

    @property
    def angulo_grados(self) -> float:
        return math.degrees(math.atan(abs(self.pendiente)))

    @property
    def factor_de_area(self) -> float:
        """Área real ÷ área en planta de este faldón: ``1 / cos(ángulo)`` = ``√(1 + m²)``."""
        return math.sqrt(1 + self.pendiente**2)


@dataclass(frozen=True)
class LosaInclinada:
    """La losa inclinada ya resuelta contra su geometría: el vector ``u`` de la dirección en que sube y el perfil ``(s, altura libre)`` de borde a borde."""

    ux: float
    uy: float
    perfil: tuple[tuple[float, float], ...]

    def s_de(self, x: float, y: float) -> float:
        return x * self.ux + y * self.uy

    @property
    def faldones(self) -> tuple[Faldon, ...]:
        return tuple(Faldon(a[0], b[0], a[1], b[1]) for a, b in pairwise(self.perfil))

    @property
    def altura_minima_m(self) -> float:
        return min(h for _, h in self.perfil)

    @property
    def altura_maxima_m(self) -> float:
        return max(h for _, h in self.perfil)

    def altura_en(self, x: float, y: float) -> float:
        """La altura libre (m) de la losa en el punto (x, y); fuera de los bordes vale la del borde."""
        return self._altura_en_s(self.s_de(x, y))

    def _altura_en_s(self, s: float) -> float:
        if s <= self.perfil[0][0]:
            return self.perfil[0][1]
        for (s0, h0), (s1, h1) in pairwise(self.perfil):
            if s <= s1:
                return h0 + (h1 - h0) * (s - s0) / (s1 - s0)
        return self.perfil[-1][1]

    def quiebres_s(self) -> tuple[float, ...]:
        """Las coordenadas ``s`` interiores donde cambia la pendiente (las cumbreras y quiebres): donde un muro cambia de trapecio."""
        return tuple(s for s, _ in self.perfil[1:-1])

    def cortes_en_tramo(self, a: Punto, b: Punto) -> list[float]:
        """Los ``t`` (0 a 1, exclusivos) donde el segmento a→b cruza una cumbrera o un quiebre: ahí el muro cambia de trapecio."""
        sa, sb = self.s_de(*a), self.s_de(*b)
        if abs(sb - sa) <= _EPS:
            return []
        return [t for t in ((s - sa) / (sb - sa) for s in self.quiebres_s()) if _EPS < t < 1 - _EPS]

    def resumen_de_faldones(self) -> list[dict[str, Any]]:
        """Los faldones para mostrar: de dónde a dónde (m desde el borde de arranque), su altura libre en cada extremo, su pendiente y su ángulo."""
        origen = self.perfil[0][0]
        return [
            {
                "desde_m": f.desde_s - origen, "hasta_m": f.hasta_s - origen, "altura_desde_m": f.altura_desde_m, "altura_hasta_m": f.altura_hasta_m,
                "pendiente_pct": f.pendiente_pct, "angulo_grados": f.angulo_grados, "factor_de_area": f.factor_de_area,
            }
            for f in self.faldones
        ]


@dataclass(frozen=True)
class PedazoDeMuro:
    """Un pedazo de un muro bajo la losa, dentro de un faldón: de ``t0`` a ``t1`` (0 a 1 sobre el segmento) con su altura libre en cada extremo."""

    t0: float
    t1: float
    altura_ini_m: float
    altura_fin_m: float


@dataclass(frozen=True)
class AreaDeLosa:
    """El área de una losa inclinada (m²): en planta y real, neta de vacíos, y lo que se descontó (real)."""

    area_en_planta_m2: float
    area_real_m2: float
    area_descontada_m2: float
    por_faldon: tuple[dict[str, float], ...]


# ── Validación y normalización de lo capturado ─────────────────────────────────────────────────────────


def _decimal(valor: Any, que: str) -> Decimal:
    try:
        d = Decimal(str(valor))
    except Exception as e:  # noqa: BLE001 - cualquier valor no numérico es el mismo error para quien captura
        raise ErrorDeLosaInclinada(f"{que}: «{valor}» no es un número.") from e
    if not d.is_finite():
        raise ErrorDeLosaInclinada(f"{que}: «{valor}» no es un número.")
    return d


def _altura(valor: Any, que: str) -> Decimal:
    d = _decimal(valor, que)
    if not 0 < d <= ALTURA_MAXIMA_M:
        raise ErrorDeLosaInclinada(f"{que} va de más de 0 a {ALTURA_MAXIMA_M} m.")
    return d.quantize(_MILIMETRO, ROUND_HALF_UP)


def validar_inclinacion(datos: dict[str, Any] | None) -> dict[str, Any] | None:
    """Revisa y normaliza lo que se capturó de la inclinación (``None`` = losa plana). Devuelve el diccionario que se guarda: ``modo``, ``direccion_grados``,
    ``altura_arranque_m`` y, según el modo, ``altura_opuesta_m`` (bordes y aguas), ``pendiente_pct`` (pendiente) y ``cumbreras`` (aguas: cada una con ``altura_m`` y,
    si no va a la mitad, ``posicion_m`` desde el borde de arranque). Las cotas en m (altura libre del piso terminado al nivel bajo de la losa)."""
    if datos is None:
        return None
    if not isinstance(datos, dict):
        raise ErrorDeLosaInclinada("La inclinación de la losa viene mal formada.")
    modo = datos.get("modo")
    if modo not in MODOS_DE_INCLINACION:
        raise ErrorDeLosaInclinada("La inclinación se captura por «bordes», por «pendiente», por «aguas» o por «cuatro_aguas».")
    if modo == "cuatro_aguas":
        return _validar_cuatro_aguas(datos)
    grados = _decimal(datos.get("direccion_grados"), "La dirección")
    if not 0 <= grados < 360:
        raise ErrorDeLosaInclinada("La dirección va de 0 a menos de 360 grados (0 = hacia la derecha, 90 = hacia abajo).")
    limpio: dict[str, Any] = {
        "modo": modo,
        "direccion_grados": float(grados.quantize(Decimal("0.01"), ROUND_HALF_UP)),
        "altura_arranque_m": float(_altura(datos.get("altura_arranque_m"), "La altura en el borde de arranque")),
    }
    if modo == "bordes":
        limpio["altura_opuesta_m"] = float(_altura(datos.get("altura_opuesta_m"), "La altura en el borde opuesto"))
        if limpio["altura_opuesta_m"] == limpio["altura_arranque_m"]:
            raise ErrorDeLosaInclinada("Las alturas de los dos bordes son iguales: la losa no está inclinada (déjala plana).")
    elif modo == "pendiente":
        pct = _decimal(datos.get("pendiente_pct"), "La pendiente")
        if not 0 < pct <= PENDIENTE_MAXIMA_PCT:
            raise ErrorDeLosaInclinada(f"La pendiente va de más de 0 a {PENDIENTE_MAXIMA_PCT} % (hacia donde sube la losa).")
        limpio["pendiente_pct"] = float(pct.quantize(Decimal("0.01"), ROUND_HALF_UP))
    else:
        limpio["altura_opuesta_m"] = float(
            _altura(datos["altura_opuesta_m"], "La altura en el borde opuesto")
            if datos.get("altura_opuesta_m") is not None
            else Decimal(str(limpio["altura_arranque_m"]))
        )
        crudas = datos.get("cumbreras") or []
        if not isinstance(crudas, list) or not 1 <= len(crudas) <= 10:
            raise ErrorDeLosaInclinada("Una losa a dos aguas lleva de 1 a 10 cumbreras.")
        cumbreras = []
        for c in crudas:
            if not isinstance(c, dict):
                raise ErrorDeLosaInclinada("Una cumbrera viene mal formada.")
            cumbrera: dict[str, float] = {"altura_m": float(_altura(c.get("altura_m"), "La altura de la cumbrera"))}
            if c.get("posicion_m") is not None:
                pos = _decimal(c["posicion_m"], "La posición de la cumbrera")
                if pos <= 0:
                    raise ErrorDeLosaInclinada("La posición de la cumbrera se mide desde el borde de arranque y es mayor que 0.")
                cumbrera["posicion_m"] = float(pos.quantize(_MILIMETRO, ROUND_HALF_UP))
            cumbreras.append(cumbrera)
        if len(cumbreras) > 1 and any("posicion_m" not in c for c in cumbreras):
            raise ErrorDeLosaInclinada("Con varias cumbreras, cada una trae su posición desde el borde de arranque.")
        limpio["cumbreras"] = cumbreras
    return limpio


def _validar_cuatro_aguas(datos: dict[str, Any]) -> dict[str, Any]:
    """Cuatro aguas: ``altura_alero_m`` (altura libre en todo el perímetro) y UNA de: ``pendiente_pct`` (la misma en todos los faldones), ``altura_cumbrera_m`` (de ahí sale la
    pendiente) o ``pendientes_pct`` (una por lado del contorno, en el orden del polígono, uniendo los lados que siguen la misma recta)."""
    limpio: dict[str, Any] = {"modo": "cuatro_aguas", "altura_alero_m": float(_altura(datos.get("altura_alero_m"), "La altura del alero"))}
    dadas = [k for k in ("pendiente_pct", "altura_cumbrera_m", "pendientes_pct") if datos.get(k) not in (None, [])]
    if len(dadas) != 1:
        raise ErrorDeLosaInclinada("Una losa a cuatro aguas se captura con la pendiente de los faldones, con la altura de la cumbrera o con una pendiente por lado (una sola de las tres).")

    def pendiente(valor: Any) -> float:
        pct = _decimal(valor, "La pendiente")
        if not 0 < pct <= PENDIENTE_MAXIMA_PCT:
            raise ErrorDeLosaInclinada(f"La pendiente va de más de 0 a {PENDIENTE_MAXIMA_PCT} %.")
        return float(pct.quantize(Decimal("0.01"), ROUND_HALF_UP))

    if dadas[0] == "pendiente_pct":
        limpio["pendiente_pct"] = pendiente(datos["pendiente_pct"])
    elif dadas[0] == "altura_cumbrera_m":
        cumbrera = float(_altura(datos["altura_cumbrera_m"], "La altura de la cumbrera"))
        if cumbrera <= limpio["altura_alero_m"]:
            raise ErrorDeLosaInclinada("La cumbrera tiene que estar más alta que el alero.")
        limpio["altura_cumbrera_m"] = cumbrera
    else:
        lista = datos["pendientes_pct"]
        if not isinstance(lista, list) or not 3 <= len(lista) <= 30:
            raise ErrorDeLosaInclinada("Las pendientes por lado son una lista con una pendiente por lado del contorno (de 3 a 30).")
        limpio["pendientes_pct"] = [pendiente(v) for v in lista]
    return limpio


def altura_minima_declarada_m(inclinacion: dict[str, Any]) -> Decimal:
    """La altura libre más baja de una inclinación ya validada: la del borde bajo (con pendiente, el arranque; con bordes y aguas, la menor de las capturadas). Es la
    altura libre que se guarda en la zona, para lo que la mide plana (escaleras, rellenos, la cota del nivel bajo de la losa)."""
    if inclinacion.get("modo") == "cuatro_aguas":
        return Decimal(str(inclinacion["altura_alero_m"])).quantize(_MILIMETRO, ROUND_HALF_UP)
    alturas = [inclinacion["altura_arranque_m"]]
    if inclinacion.get("altura_opuesta_m") is not None:
        alturas.append(inclinacion["altura_opuesta_m"])
    alturas.extend(c["altura_m"] for c in inclinacion.get("cumbreras") or [])
    return Decimal(str(min(alturas))).quantize(_MILIMETRO, ROUND_HALF_UP)


# ── Resolución contra la geometría ─────────────────────────────────────────────────────────────────────


def extension_en_direccion(poligonos: Sequence[Poligono], direccion_grados: float) -> tuple[float, float]:
    """``(s_min, s_max)``: lo que ocupan los polígonos medido en la dirección en que sube la losa (de su borde de arranque a su borde opuesto)."""
    r = math.radians(direccion_grados)
    ux, uy = math.cos(r), math.sin(r)
    s = [x * ux + y * uy for poligono in poligonos if poligono for x, y in poligono[0]]
    if not s:
        raise ErrorDeLosaInclinada("La losa no tiene polígonos: dibuja el área de la losa en el plano antes de inclinarla.")
    return min(s), max(s)


def resolver_inclinacion(datos: dict[str, Any], poligonos: Sequence[Poligono]) -> LosaInclinada | LosaCuatroAguas:
    """Traduce lo capturado (cualquiera de los tres modos) a la losa inclinada: el vector de la dirección y el perfil de borde a borde, medido sobre los polígonos
    de la losa (todos los de la zona, para que sean un solo plano). Levanta ``ErrorDeLosaInclinada`` si no hay polígonos, si no hay distancia entre los bordes o si una
    cumbrera cae fuera de la losa."""
    d = validar_inclinacion(datos)
    assert d is not None
    if d["modo"] == "cuatro_aguas":
        return _resolver_cuatro_aguas(d, poligonos)
    s_min, s_max = extension_en_direccion(poligonos, d["direccion_grados"])
    largo = s_max - s_min
    if largo < 1e-6:
        raise ErrorDeLosaInclinada("La losa no tiene extensión en la dirección en que sube: cambia la dirección.")
    r = math.radians(d["direccion_grados"])
    h0 = d["altura_arranque_m"]
    if d["modo"] == "bordes":
        perfil = [(s_min, h0), (s_max, d["altura_opuesta_m"])]
    elif d["modo"] == "pendiente":
        perfil = [(s_min, h0), (s_max, h0 + d["pendiente_pct"] / 100 * largo)]
    else:
        cumbreras = d["cumbreras"]
        puntos: list[tuple[float, float]] = []
        for c in cumbreras:
            pos = c.get("posicion_m", largo / 2)
            if not _EPS < pos < largo - _EPS:
                raise ErrorDeLosaInclinada(
                    f"Una cumbrera a {pos:g} m del borde de arranque cae fuera de la losa (mide {largo:.3f} m en esa dirección)."
                )
            puntos.append((s_min + pos, c["altura_m"]))
        puntos.sort()
        if any(b[0] - a[0] < 1e-6 for a, b in pairwise(puntos)):
            raise ErrorDeLosaInclinada("Dos cumbreras caen en el mismo lugar.")
        perfil = [(s_min, h0), *puntos, (s_max, d["altura_opuesta_m"])]
    if max(h for _, h in perfil) > float(ALTURA_MAXIMA_M):
        raise ErrorDeLosaInclinada(f"La altura de la losa llega a más de {ALTURA_MAXIMA_M} m con esa pendiente.")
    return LosaInclinada(ux=math.cos(r), uy=math.sin(r), perfil=tuple(perfil))


# ── Muros: la altura a lo largo de un tramo ────────────────────────────────────────────────────────────


def alturas_en_tramo(inc: LosaInclinada | LosaCuatroAguas, a: Punto, b: Punto) -> list[PedazoDeMuro]:
    """Parte el segmento a→b donde cruza una cumbrera o un quiebre y da, de cada pedazo, la altura libre en sus extremos: cada pedazo es un trapecio
    (la altura es lineal dentro de un faldón). Un segmento dentro de un solo faldón da un solo pedazo."""
    cortes = sorted({0.0, 1.0, *inc.cortes_en_tramo(a, b)})
    pedazos = []
    for t0, t1 in pairwise(cortes):
        p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
        p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
        pedazos.append(PedazoDeMuro(t0, t1, inc.altura_en(*p0), inc.altura_en(*p1)))
    return pedazos


def area_de_muro_m2(largo_m: float, altura_ini_m: float, altura_fin_m: float) -> float:
    """El área real de un muro (una cara) en trapecio: largo × altura media. Con las dos alturas iguales, largo × altura (un rectángulo, como hasta hoy)."""
    return largo_m * (altura_ini_m + altura_fin_m) / 2


# ── Área real de la losa ───────────────────────────────────────────────────────────────────────────────


def _firmada(anillo: Sequence[Punto]) -> float:
    n = len(anillo)
    if n < 3:
        return 0.0
    suma = 0.0
    for i in range(n):
        x1, y1 = anillo[i]
        x2, y2 = anillo[(i + 1) % n]
        suma += x1 * y2 - x2 * y1
    return suma / 2


def _recortar(anillo: Sequence[Punto], ux: float, uy: float, c: float, conservar_mayor: bool) -> list[Punto]:
    """Sutherland-Hodgman contra la recta ``x·ux + y·uy = c``. Con un polígono cóncavo deja aristas que se encuentran sobre la recta, que no suman área: el área sale bien."""
    def dentro(p: Punto) -> bool:
        v = p[0] * ux + p[1] * uy - c
        return v >= 0 if conservar_mayor else v <= 0

    salida: list[Punto] = []
    n = len(anillo)
    for i in range(n):
        p, q = anillo[i], anillo[(i + 1) % n]
        dp, dq = dentro(p), dentro(q)
        if dp:
            salida.append(p)
        if dp != dq:
            vp, vq = p[0] * ux + p[1] * uy - c, q[0] * ux + q[1] * uy - c
            t = vp / (vp - vq)
            salida.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return salida


def _area_en_banda(poligonos: Sequence[Poligono], ux: float, uy: float, desde: float | None, hasta: float | None) -> float:
    """El área en planta de los polígonos (con sus huecos restados) que cae entre ``s = desde`` y ``s = hasta`` (``None`` = sin límite)."""
    total = 0.0
    for poligono in poligonos:
        for i, anillo in enumerate(poligono):
            pedazo: list[Punto] = list(anillo)
            if desde is not None:
                pedazo = _recortar(pedazo, ux, uy, desde, True)
            if hasta is not None and pedazo:
                pedazo = _recortar(pedazo, ux, uy, hasta, False)
            a = abs(_firmada(pedazo))
            total += a if i == 0 else -a
    return max(total, 0.0)


def area_real(inc: LosaInclinada | LosaCuatroAguas, poligonos: Sequence[Poligono], vacios: Sequence[Poligono] = ()) -> AreaDeLosa:
    """El área de una losa inclinada: por faldón, el área en planta × ``√(1 + m²)``. ``vacios`` es la parte de los polígonos que cae en las zonas sin losa del nivel
    (ya como polígonos): se resta del área REAL, faldón por faldón, así que un vacío en la parte más empinada descuenta más metros reales."""
    if isinstance(inc, LosaCuatroAguas):
        return inc.area_real(poligonos, vacios)
    faldones = inc.faldones
    en_planta = 0.0
    real = 0.0
    descontada = 0.0
    por_faldon: list[dict[str, float]] = []
    ultimo = len(faldones) - 1
    for i, f in enumerate(faldones):
        # El primer faldón llega hasta el infinito por abajo y el último por arriba: lo que cae fuera de los bordes cuenta con el faldón del borde.
        desde = None if i == 0 else f.desde_s
        hasta = None if i == ultimo else f.hasta_s
        bruta = _area_en_banda(poligonos, inc.ux, inc.uy, desde, hasta)
        vacia = min(_area_en_banda(vacios, inc.ux, inc.uy, desde, hasta), bruta) if vacios else 0.0
        neta = bruta - vacia
        en_planta += neta
        real += neta * f.factor_de_area
        descontada += vacia * f.factor_de_area
        por_faldon.append(
            {
                "pendiente_pct": f.pendiente_pct,
                "angulo_grados": f.angulo_grados,
                "area_en_planta_m2": neta,
                "area_real_m2": neta * f.factor_de_area,
            }
        )
    return AreaDeLosa(en_planta, real, descontada, tuple(por_faldon))


# ── Cuatro aguas (fase 1.2d): faldones en esquina, limatesas y cumbrera ─────────────────────────────────

_EPS_GEOM = 1e-9


@dataclass(frozen=True)
class LadoDeCubierta:
    """Un lado del contorno de la cubierta: el plano que sube hacia adentro desde él. ``(px, py)`` es su vértice inicial, ``(nx, ny)`` su normal unitaria hacia adentro y
    ``pendiente`` los metros que sube por metro horizontal."""

    px: float
    py: float
    nx: float
    ny: float
    pendiente: float

    def distancia(self, x: float, y: float) -> float:
        """Distancia horizontal (con signo, positiva hacia adentro) del punto a la recta del lado."""
        return (x - self.px) * self.nx + (y - self.py) * self.ny

    @property
    def coeficientes(self) -> tuple[float, float, float]:
        """El plano sobre el alero: ``h = a·x + b·y + c`` (m sobre el alero)."""
        a, b = self.pendiente * self.nx, self.pendiente * self.ny
        return a, b, -(a * self.px + b * self.py)


@dataclass(frozen=True)
class FaldonDeEsquina:
    """Un faldón de la cubierta a cuatro aguas: el pedazo del contorno donde manda el plano de un lado."""

    lado: int
    pendiente: float
    region: tuple[Punto, ...]
    area_en_planta_m2: float
    altura_desde_m: float
    altura_hasta_m: float

    @property
    def pendiente_pct(self) -> float:
        return self.pendiente * 100

    @property
    def angulo_grados(self) -> float:
        return math.degrees(math.atan(self.pendiente))

    @property
    def factor_de_area(self) -> float:
        return math.sqrt(1 + self.pendiente**2)

    @property
    def forma(self) -> str:
        """``triangular`` (un testero que termina en punta) o ``trapezoidal`` (un faldón largo que termina en la cumbrera)."""
        return "triangular" if len(self.region) <= 3 else "trapezoidal"


def _sin_repetidos(puntos: Sequence[Punto]) -> list[Punto]:
    limpio: list[Punto] = []
    for p in puntos:
        if not limpio or math.hypot(p[0] - limpio[-1][0], p[1] - limpio[-1][1]) > 1e-7:
            limpio.append(p)
    if len(limpio) > 1 and math.hypot(limpio[0][0] - limpio[-1][0], limpio[0][1] - limpio[-1][1]) <= 1e-7:
        limpio.pop()
    return limpio


def _sin_colineales(puntos: Sequence[Punto]) -> list[Punto]:
    """Quita los vértices que no cambian de dirección (siguen la misma recta): no son una esquina."""
    n = len(puntos)
    salida = []
    for i in range(n):
        a, b, c = puntos[i - 1], puntos[i], puntos[(i + 1) % n]
        cruz = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        escala = math.hypot(b[0] - a[0], b[1] - a[1]) * math.hypot(c[0] - b[0], c[1] - b[1])
        if abs(cruz) > 1e-9 * max(escala, 1e-12) or (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0:
            salida.append(b)
    return salida


def _maximo_de_minimos(planos: Sequence[tuple[float, float, float]]) -> tuple[float, list[Punto]]:
    """El máximo de ``min_k(a_k·x + b_k·y + c_k)`` (la altura de la cumbrera sobre el alero) y los puntos donde se alcanza (los extremos de la cumbrera). El máximo de una función
    cóncava lineal por tramos cae en un vértice: la intersección de tres planos."""
    mejor = -math.inf
    puntos: list[tuple[float, Punto]] = []
    n = len(planos)
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                (ai, bi, ci), (aj, bj, cj), (ak, bk, ck) = planos[i], planos[j], planos[k]
                a11, a12, r1 = ai - aj, bi - bj, cj - ci
                a21, a22, r2 = ai - ak, bi - bk, ck - ci
                det = a11 * a22 - a12 * a21
                if abs(det) < 1e-12:
                    continue
                x, y = (r1 * a22 - a12 * r2) / det, (a11 * r2 - r1 * a21) / det
                t = ai * x + bi * y + ci
                if any(a * x + b * y + c < t - 1e-9 * (1 + abs(t)) for a, b, c in planos):
                    continue
                puntos.append((t, (x, y)))
                mejor = max(mejor, t)
    if not puntos:
        raise ErrorDeLosaInclinada("No se pudo resolver la cubierta a cuatro aguas con ese contorno.")
    return mejor, _sin_repetidos([p for t, p in puntos if t >= mejor - 1e-7 * (1 + abs(mejor))])


def _semiplano_de(lado_k: LadoDeCubierta, lado_j: LadoDeCubierta) -> tuple[float, float, float]:
    """``(ux, uy, c)`` de la recta donde el plano ``k`` iguala al ``j``; del lado ``v = ux·x + uy·y - c <= 0`` manda el ``k`` (es el más bajo)."""
    ak, bk, ck = lado_k.coeficientes
    aj, bj, cj = lado_j.coeficientes
    return ak - aj, bk - bj, cj - ck


@dataclass(frozen=True)
class LosaCuatroAguas:
    """La cubierta a cuatro aguas ya resuelta: la altura libre del alero (uniforme en el perímetro), los planos de cada lado del contorno y la cumbrera.

    Tiene las mismas funciones que ``LosaInclinada`` para que los muros, el área y la matriz de la losa la usen igual: ``altura_en``, ``cortes_en_tramo``, ``area_real`` y
    ``resumen_de_faldones``."""

    alero_m: float
    contorno: tuple[Punto, ...]
    lados: tuple[LadoDeCubierta, ...]
    cumbrera_m: float
    extremos_de_cumbrera: tuple[Punto, ...]

    @property
    def altura_minima_m(self) -> float:
        return self.alero_m

    @property
    def altura_maxima_m(self) -> float:
        return self.cumbrera_m

    @property
    def largo_de_cumbrera_m(self) -> float:
        """Lo que mide la cumbrera (0 en una pirámide, donde las cuatro limatesas se juntan en un punto)."""
        e = self.extremos_de_cumbrera
        return max((math.hypot(p[0] - q[0], p[1] - q[1]) for p in e for q in e), default=0.0)

    def altura_en(self, x: float, y: float) -> float:
        """La altura libre (m) de la losa en el punto (x, y): el alero más el plano más bajo; fuera del contorno vale la del alero."""
        return self.alero_m + max(0.0, min(lado.pendiente * lado.distancia(x, y) for lado in self.lados))

    def cortes_en_tramo(self, a: Punto, b: Punto) -> list[float]:
        """Los ``t`` (0 a 1, exclusivos) donde el segmento a→b pasa de un faldón a otro (cruza una limatesa o la cumbrera): ahí el muro cambia de trapecio. Es el recorrido
        de la envolvente inferior de los planos a lo largo del segmento."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        valores = [lado.pendiente * lado.distancia(*a) for lado in self.lados]
        pendientes = [lado.pendiente * (lado.nx * dx + lado.ny * dy) for lado in self.lados]
        t = 0.0
        actual = min(range(len(valores)), key=lambda i: (round(valores[i], 9), pendientes[i]))
        cortes: list[float] = []
        for _ in range(len(valores) + 2):
            siguiente, t_sig = None, math.inf
            for k in range(len(valores)):
                if pendientes[k] < pendientes[actual] - 1e-12:
                    tk = (valores[actual] - valores[k]) / (pendientes[k] - pendientes[actual])  # la recta k alcanza a la actual (fracción del segmento)
                    if tk >= t - 1e-12 and tk < t_sig:
                        siguiente, t_sig = k, tk
            if siguiente is None or t_sig >= 1 - _EPS:
                break
            if t_sig > _EPS:
                cortes.append(t_sig)
            actual, t = siguiente, max(t, t_sig)
        return cortes

    def _semiplanos(self, k: int) -> list[tuple[float, float, float]]:
        todos = [_semiplano_de(self.lados[k], lado) for j, lado in enumerate(self.lados) if j != k]
        return [s for s in todos if math.hypot(s[0], s[1]) > 1e-12]

    @property
    def faldones(self) -> tuple[FaldonDeEsquina, ...]:
        salida = []
        for k, lado in enumerate(self.lados):
            region: list[Punto] = list(self.contorno)
            for ux, uy, c in self._semiplanos(k):
                region = _recortar(region, ux, uy, c, False) if region else region
            region = _sin_colineales(_sin_repetidos(region)) if region else []
            area = abs(_firmada(region))
            if area < 1e-9:
                continue
            alturas = [self.altura_en(*p) for p in region]
            salida.append(FaldonDeEsquina(k, lado.pendiente, tuple(region), area, self.alero_m, max(alturas)))
        return tuple(salida)

    def resumen_de_faldones(self) -> list[dict[str, Any]]:
        """Los faldones para mostrar: de dónde a dónde (m horizontales del alero a su punto más alto), su altura en cada extremo, su pendiente, su forma y su área."""
        resumen = []
        for f in self.faldones:
            corrido = (f.altura_hasta_m - f.altura_desde_m) / f.pendiente if f.pendiente > 0 else 0.0
            resumen.append(
                {
                    "desde_m": 0.0, "hasta_m": corrido, "altura_desde_m": f.altura_desde_m, "altura_hasta_m": f.altura_hasta_m,
                    "pendiente_pct": f.pendiente_pct, "angulo_grados": f.angulo_grados, "factor_de_area": f.factor_de_area,
                    "lado": f.lado, "forma": f.forma, "area_en_planta_m2": f.area_en_planta_m2,
                }
            )
        return resumen

    def area_real(self, poligonos: Sequence[Poligono], vacios: Sequence[Poligono] = ()) -> AreaDeLosa:
        """El área de una losa a cuatro aguas: por faldón, el área en planta × ``√(1 + m²)`` con los vacíos y los huecos restados sobre el área REAL."""
        en_planta = real = descontada = 0.0
        por_faldon: list[dict[str, float]] = []
        for k, lado in enumerate(self.lados):
            semiplanos = self._semiplanos(k)
            bruta = _area_en_region(poligonos, semiplanos)
            if bruta < 1e-12:
                continue
            vacia = min(_area_en_region(vacios, semiplanos), bruta) if vacios else 0.0
            neta = bruta - vacia
            factor = math.sqrt(1 + lado.pendiente**2)
            en_planta += neta
            real += neta * factor
            descontada += vacia * factor
            por_faldon.append(
                {
                    "lado": float(k), "pendiente_pct": lado.pendiente * 100, "angulo_grados": math.degrees(math.atan(lado.pendiente)),
                    "area_en_planta_m2": neta, "area_real_m2": neta * factor,
                }
            )
        return AreaDeLosa(en_planta, real, descontada, tuple(por_faldon))


def _area_en_region(poligonos: Sequence[Poligono], semiplanos: Sequence[tuple[float, float, float]]) -> float:
    """El área en planta de los polígonos (con sus huecos restados) que cae del lado bajo de todos los semiplanos (``v <= 0``): la región de un faldón."""
    total = 0.0
    for poligono in poligonos:
        for i, anillo in enumerate(poligono):
            pedazo: list[Punto] = list(anillo)
            for ux, uy, c in semiplanos:
                if not pedazo:
                    break
                pedazo = _recortar(pedazo, ux, uy, c, False)
            a = abs(_firmada(pedazo))
            total += a if i == 0 else -a
    return max(total, 0.0)


def _resolver_cuatro_aguas(d: dict[str, Any], poligonos: Sequence[Poligono]) -> LosaCuatroAguas:
    """Traduce lo capturado a la cubierta: los planos de cada lado del contorno, la pendiente de cada uno y la cumbrera. Levanta ``ErrorDeLosaInclinada`` si la zona no tiene
    polígonos, si tiene más de uno, si el contorno no es convexo (una L o una T lleva limahoyas: no se calculan) o si las pendientes por lado no cuadran con el contorno."""
    polis = [p for p in poligonos if p]
    if not polis:
        raise ErrorDeLosaInclinada("La losa no tiene polígonos: dibuja el área de la losa en el plano antes de inclinarla.")
    if len(polis) > 1:
        raise ErrorDeLosaInclinada(
            "Una losa a cuatro aguas es un solo contorno y la zona tiene varios polígonos: cada cubierta va en su propia zona (o captúrala a dos aguas)."
        )
    contorno = _sin_colineales(_sin_repetidos(polis[0][0]))
    n = len(contorno)
    area_firmada = _firmada(contorno)
    if n < 3 or abs(area_firmada) < 1e-6:
        raise ErrorDeLosaInclinada("El contorno de la losa no encierra un área: no se puede armar la cubierta a cuatro aguas.")
    signo = 1.0 if area_firmada > 0 else -1.0
    for i in range(n):
        a, b, c = contorno[i - 1], contorno[i], contorno[(i + 1) % n]
        cruz = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if cruz * signo < -1e-9 * math.hypot(b[0] - a[0], b[1] - a[1]) * math.hypot(c[0] - b[0], c[1] - b[1]):
            raise ErrorDeLosaInclinada(
                "La cubierta a cuatro aguas necesita un contorno convexo (rectángulo, trapecio, polígono sin entrantes). Una losa en L o en T lleva limahoyas, que todavía no se calculan: "
                "captúrala a dos aguas o separa cada ala en su propia zona."
            )
    normales = []
    for i in range(n):
        p, q = contorno[i], contorno[(i + 1) % n]
        largo = math.hypot(q[0] - p[0], q[1] - p[1])
        normales.append((-(q[1] - p[1]) / largo * signo, (q[0] - p[0]) / largo * signo))
    if "pendientes_pct" in d:
        if len(d["pendientes_pct"]) != n:
            raise ErrorDeLosaInclinada(f"Trajiste {len(d['pendientes_pct'])} pendientes y el contorno de la losa tiene {n} lados (los vértices que siguen la misma recta cuentan como un lado).")
        pendientes = [p / 100 for p in d["pendientes_pct"]]
    else:
        if "pendiente_pct" in d:
            pendientes = [d["pendiente_pct"] / 100] * n
        else:
            unitarios = [LadoDeCubierta(contorno[i][0], contorno[i][1], normales[i][0], normales[i][1], 1.0).coeficientes for i in range(n)]
            radio, _ = _maximo_de_minimos(unitarios)
            pendientes = [(d["altura_cumbrera_m"] - d["altura_alero_m"]) / radio] * n
    lados = tuple(LadoDeCubierta(contorno[i][0], contorno[i][1], normales[i][0], normales[i][1], pendientes[i]) for i in range(n))
    sobre_el_alero, extremos = _maximo_de_minimos([lado.coeficientes for lado in lados])
    cumbrera = d["altura_alero_m"] + sobre_el_alero
    if cumbrera > float(ALTURA_MAXIMA_M):
        raise ErrorDeLosaInclinada(f"La altura de la losa llega a más de {ALTURA_MAXIMA_M} m con esa pendiente.")
    return LosaCuatroAguas(d["altura_alero_m"], tuple(contorno), lados, cumbrera, tuple(extremos))
