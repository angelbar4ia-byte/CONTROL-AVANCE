"""Zonas de losa (Fase 1: geometría y cotas; los conceptos de la losa son la fase 2, ``matriz_de_losa``): de qué losa cuelga un muro, qué altura toma y qué cara es
interior o exterior.

Hay desniveles entre plantas (entrepisos de 3.00 y de 4.20 m en la misma planta) y el plano no viene dividido en ellos. Las zonas
las define Control de obra con el **artefacto de la losa**, reciclando los polígonos del plano: un polígono con rol de «losa» de
una **zona** (nombre, cota del piso terminado, altura libre hasta el nivel bajo de la losa y espesor). Una zona puede tener varias
losas y una losa puede traer un espesor estructural propio (subzona). Las cotas son relativas al piso terminado de la planta baja
(= 0, editable). El relleno de pendientes es otro elemento y no se modela aquí (fase 3). Los conceptos, trabes, nervaduras, concreto y cimbra de la losa los calcula `matriz_de_losa` (fase 2).

Reglas (``reglas_de_ubicacion`` del mockup y aclaraciones del usuario del 2026-11-16):

1. **Altura del muro** (por tramo): la altura explícita del trazo > la altura libre de la losa bajo la que cae > la altura
   base del artefacto o de la herramienta (no el driver). Un muro sin zona se comporta exactamente como hasta hoy.
2. **Partir**: un muro que cruza el límite entre zonas se parte en **tramos** (a lo largo), cada uno con su altura y sus partes de
   altura (la estructura de partes con cara A/B de la 4A: ``muro_ubicacion``).
3. **Enrase**: en el límite entre una zona baja (3.00) y una alta (4.20) cada cara lleva su altura; el cuerpo llega a la losa baja y el
   **enrase** sube de ahí a la losa alta. La losa más baja que el muro solo **sugiere** (regla 4 del mockup): lo que devuelve este
   módulo es una resolución para mostrar, nunca algo aplicado; aplicarlo es una acción aparte de la persona.
4. **Cara interior o exterior** (A = izquierda del sentido de dibujo, B = derecha; Y hacia abajo como en el plano): se comparan las
   losas de cada lado. Con losa de un solo lado, el otro es exterior; con losa a los dos lados, ambas son interiores y el enrase
   decide el resto. Un **punto de nivel exterior** cercano al lado sin losa lo confirma como exterior y fija el suelo de esa cara.

Funciones puras, sin base de datos. Las coordenadas llegan ya en **metros** (quien llama aplica la escala del plano).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from typing import Any

from obractrl.domain.cuantificacion.losa_inclinada import (
    LosaCuatroAguas,
    LosaInclinada,
    altura_minima_declarada_m,
    validar_inclinacion,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "ALTURA_LIBRE_MAXIMA_M",
    "RADIO_DE_PUNTO_DE_NIVEL_M",
    "ErrorDeZonaDeLosa",
    "LadoDeMuro",
    "LosaEnPlano",
    "PuntoDeNivelExterior",
    "ResolucionDeMuro",
    "TramoDeMuro",
    "ZonaDeLosa",
    "descontar_vacios",
    "elegir_altura",
    "exigir_cotas_de_la_zona",
    "exigir_zona_con_losa",
    "resolver_muro",
    "tramos_para_conversion",
    "uso_de_losa_del_nivel",
    "validar_zona",
]

Punto = tuple[float, float]
Anillo = tuple[Punto, ...]
Poligono = tuple[Anillo, ...]
"""Un polígono: el primer anillo es el exterior y los demás son huecos (el hueco de una escalera, p. ej.)."""

ALTURA_LIBRE_MAXIMA_M = Decimal("30")
ESPESOR_MAXIMO_M = Decimal("3")
RADIO_DE_PUNTO_DE_NIVEL_M = 5.0
"""Un punto de nivel exterior vale para el lado sin losa de un muro si está a esta distancia o menos (m)."""
SEPARACION_MINIMA_M = 0.08
"""Cuánto se separa del eje del muro el punto con el que se mira de qué losa cuelga cada lado (más la mitad del grosor)."""
_MILIMETRO = Decimal("0.001")
_EPS = 1e-9


class ErrorDeZonaDeLosa(ErrorDeCuantificacion):
    """Un dato de una zona de losa o de un punto de nivel que no vale."""


@dataclass(frozen=True)
class ZonaDeLosa:
    id: str
    nombre: str
    altura_libre_m: Decimal
    espesor_m: Decimal | None
    """``None`` = el nivel trae su altura pero aún no su espesor: da su altura, y lo que necesita el espesor (cota de arriba, enrase) queda como falta."""
    cota_piso_m: Decimal = Decimal(0)
    nivel: str | None = None
    arranca_en: tuple[str, ...] | None = None
    """Los niveles (zonas) sobre cuya losa arranca esta zona (0214); ``None`` o vacío = no se sabe."""

    @property
    def cota_inferior_m(self) -> Decimal:
        """Cota del nivel bajo de la losa (piso terminado + altura libre), relativa al piso terminado de PB = 0."""
        return self.cota_piso_m + self.altura_libre_m

    @property
    def cota_superior_m(self) -> Decimal | None:
        return self.cota_inferior_m + self.espesor_m if self.espesor_m is not None else None


@dataclass(frozen=True)
class LosaEnPlano:
    """Un polígono del plano con rol de losa de una zona. ``espesor_m`` solo si es una subzona con espesor estructural propio."""

    id: str
    zona_id: str
    poligonos: tuple[Poligono, ...]
    espesor_m: Decimal | None = None


@dataclass(frozen=True)
class PuntoDeNivelExterior:
    id: str
    x: float
    y: float
    cota_m: Decimal
    rotulo: str | None = None


@dataclass(frozen=True)
class LadoDeMuro:
    """Lo que hay a un lado de un tramo de muro: de qué losa cuelga o por qué es exterior."""

    lado: str
    cara: str | None
    origen: str
    zona_id: str | None = None
    zona: str | None = None
    losa_id: str | None = None
    espesor_m: Decimal | None = None
    cota_inferior_m: Decimal | None = None
    cota_superior_m: Decimal | None = None
    altura_m: Decimal | None = None
    punto_de_nivel_id: str | None = None
    nivel_exterior_m: Decimal | None = None
    rotulo_del_punto: str | None = None


@dataclass(frozen=True)
class TramoDeMuro:
    desde_m: Decimal
    hasta_m: Decimal
    longitud_m: Decimal
    lado_a: LadoDeMuro
    lado_b: LadoDeMuro
    altura_m: Decimal
    origen_de_altura: str
    enrase: dict[str, Decimal] | None
    partes: tuple[dict[str, Any], ...]
    sugerencias: tuple[dict[str, Any], ...]
    altura_fin_m: Decimal | None = None
    """Bajo una losa inclinada (fase 1.2c): la altura al final del tramo; ``altura_m`` es la del inicio y el muro es un trapecio. ``None`` = altura pareja (un rectángulo)."""
    base_m: Decimal | None = None
    """La cota (piso terminado de PB = 0) desde donde se mide la altura del tramo: el piso de la losa que lo cubre; ``None`` si ninguna lo cubre."""

    @property
    def altura_media_m(self) -> Decimal:
        """La altura media del tramo: la pareja, o la mitad de la suma de las dos del trapecio."""
        if self.altura_fin_m is None:
            return self.altura_m
        return ((self.altura_m + self.altura_fin_m) / 2).quantize(_MILIMETRO, ROUND_HALF_UP)

    @property
    def area_m2(self) -> Decimal:
        """El área real del tramo, una cara y sin descontar vanos: largo × altura media (un trapecio bajo una losa inclinada)."""
        if self.altura_fin_m is None:
            return self.longitud_m * self.altura_m
        return self.longitud_m * (self.altura_m + self.altura_fin_m) / 2


@dataclass(frozen=True)
class ResolucionDeMuro:
    tramos: tuple[TramoDeMuro, ...]
    parte_el_muro: bool
    con_zona: bool
    advertencias: tuple[str, ...] = field(default_factory=tuple)
    aplicada: bool = False
    """Siempre falso: la resolución solo muestra lo que se sugiere; no cambia ningún muro."""


# ── Validación de una zona ─────────────────────────────────────────────────────────────────────────────


def _decimal(valor: Any, que: str) -> Decimal:
    try:
        d = Decimal(str(valor))
    except Exception as e:  # noqa: BLE001 - cualquier valor no numérico es el mismo error para quien captura
        raise ErrorDeZonaDeLosa(f"{que}: «{valor}» no es un número.") from e
    if not d.is_finite():
        raise ErrorDeZonaDeLosa(f"{que}: «{valor}» no es un número.")
    return d


def validar_zona(
    *,
    nombre: str,
    altura_libre_m: Any = None,
    espesor_m: Any = None,
    cota_piso_m: Any = None,
    tipo_de_losa: str | None = None,
    uso_de_losa: str | None = None,
    sin_losa: bool = False,
    inclinacion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Revisa y normaliza los datos de una zona (cotas en m, relativas al piso terminado de PB = 0). La zona es subdivisión de un nivel de obra y **hereda** sus cotas:
    cada una de las tres (``cota_piso_m``, ``altura_libre_m``, ``espesor_m``) es un **ajuste** y ``None`` quiere decir «la del nivel» (fase 1.2). ``tipo_de_losa``
    (maciza o nervada) y ``uso_de_losa`` (entrepiso, azotea o cimentación) son de la matriz de la losa (fase 2); sin ellos la zona conserva los suyos (al crearla, los del
    nivel: maciza y entrepiso, azotea o cimentación según su tipo). ``sin_losa`` marca la zona como un **vacío** del nivel (doble altura, cubo de escalera): no es losa
    (ver ``descontar_vacios``). ``inclinacion`` (fase 1.2c, ``losa_inclinada``): una losa inclinada trae sus alturas en la inclinación y la altura libre que guarda la zona es la más
    baja de ellas (se reemplaza); ``None`` = losa plana, como siempre. Un vacío no se inclina."""
    limpio = (nombre or "").strip()
    if not 1 <= len(limpio) <= 60:
        raise ErrorDeZonaDeLosa("El nombre de la zona va de 1 a 60 caracteres.")
    altura = _decimal(altura_libre_m, "La altura libre") if altura_libre_m is not None else None
    if altura is not None and not 0 < altura <= ALTURA_LIBRE_MAXIMA_M:
        raise ErrorDeZonaDeLosa(
            f"La altura libre (del piso terminado al nivel bajo de la losa) va de más de 0 a {ALTURA_LIBRE_MAXIMA_M} m."
        )
    espesor = _decimal(espesor_m, "El espesor de la losa") if espesor_m is not None else None
    if espesor is not None and not 0 < espesor <= ESPESOR_MAXIMO_M:
        raise ErrorDeZonaDeLosa(
            f"El espesor de la losa va de más de 0 a {ESPESOR_MAXIMO_M} m."
        )
    cota = _decimal(cota_piso_m, "La cota del piso") if cota_piso_m is not None else None
    if cota is not None and not -30 <= cota <= 100:
        raise ErrorDeZonaDeLosa(
            "La cota del piso terminado va de -30 a 100 m (relativa al piso terminado de PB = 0)."
        )
    if tipo_de_losa is not None and tipo_de_losa not in ("maciza", "nervada"):
        raise ErrorDeZonaDeLosa("El tipo de losa es «maciza» o «nervada».")
    if uso_de_losa is not None and uso_de_losa not in ("entrepiso", "azotea", "cimentacion"):
        raise ErrorDeZonaDeLosa("El uso de la losa es «entrepiso», «azotea» o «cimentacion».")
    inclinada = validar_inclinacion(inclinacion)
    if inclinada is not None:
        if sin_losa:
            raise ErrorDeZonaDeLosa("Un vacío (zona sin losa) no se inclina: no es losa.")
        altura = altura_minima_declarada_m(inclinada)
    return {
        "nombre": limpio,
        "sin_losa": bool(sin_losa),
        "inclinacion": inclinada,
        "tipo_de_losa": tipo_de_losa,
        "uso_de_losa": uso_de_losa,
        "cota_piso_m": cota.quantize(_MILIMETRO, ROUND_HALF_UP) if cota is not None else None,
        "altura_libre_m": altura.quantize(_MILIMETRO, ROUND_HALF_UP) if altura is not None else None,
        "espesor_m": espesor.quantize(_MILIMETRO, ROUND_HALF_UP) if espesor is not None else None,
    }


def uso_de_losa_del_nivel(tipo_de_nivel: str | None) -> str:
    """El uso de losa con que nace una zona de un nivel: la cimentación y la azotea tienen el suyo; una planta es entrepiso."""
    return tipo_de_nivel if tipo_de_nivel in ("cimentacion", "azotea") else "entrepiso"


def elegir_altura(
    *,
    explicita_m: Decimal | None,
    de_zona_m: Decimal | None,
    base_m: Decimal,
    origen_de_base: str = "herramienta",
) -> tuple[Decimal, str]:
    """Regla 1: la altura explícita del trazo, si no la de la zona de losa (la losa marca la altura de piso a techo: la doble altura es una zona más alta), si no la altura base del artefacto (la plantilla de muro elegida) y, sin plantilla, la de la herramienta de trazo (3.00 m). NO se lee el driver
    ``altura_estandar``. Devuelve la altura y de dónde salió: ``trazo``, ``zona``, ``artefacto`` o ``herramienta`` (y ``nivel``, que llega como base)."""
    if explicita_m is not None:
        return explicita_m, "trazo"
    if de_zona_m is not None:
        return de_zona_m, "zona"
    return base_m, origen_de_base


def descontar_vacios(area_bruta_m2: float, area_en_vacios_m2: float) -> tuple[float, float]:
    """El área NETA de un polígono de losa y lo que se le descontó: ``area_en_vacios_m2`` es lo que de ese polígono cae dentro de las zonas **sin losa** (vacíos) del mismo
    nivel y de la misma hoja (la unión de ellos: dos vacíos que se traslapan no descuentan dos veces). Un vacío nunca descuenta más que el polígono (no hay área negativa) ni
    un valor negativo. Sin vacíos que lo toquen, la losa cuenta exactamente lo de siempre. Como el concreto y la cimbra son lineales en el área, el descuento de área descuenta
    también su volumen. Devuelve ``(area_neta_m2, area_descontada_m2)``."""
    bruta = max(float(area_bruta_m2), 0.0)
    descontada = min(max(float(area_en_vacios_m2), 0.0), bruta)
    if descontada < _EPS:
        return bruta, 0.0
    return bruta - descontada, descontada


def exigir_cotas_de_la_zona(zona: dict[str, Any], que: str) -> None:
    """Un vacío (zona sin losa) puede no traer altura libre ni espesor (no los exige: no es losa). Lo que se mide contra la losa de la zona (``que``: escaleras, rellenos)
    sí los necesita: se dice con el nombre de la zona en lugar de fallar al calcular."""
    nombre = zona.get("nombre")
    if zona.get("altura_libre_m") is None and zona.get("espesor_m") is None:
        raise ErrorDeZonaDeLosa(f"La zona «{nombre}» no tiene altura libre ni espesor (es un vacío sin cotas): no lleva {que}. Ponle sus cotas o usa una zona con losa.")
    if zona.get("altura_libre_m") is None:
        raise ErrorDeZonaDeLosa(f"La zona «{nombre}» no tiene altura de piso a techo (sin ella no tiene techo): no lleva {que}. Ponle su altura o usa un nivel con losa.")
    if zona.get("espesor_m") is None:
        raise ErrorDeZonaDeLosa(f"La zona «{nombre}» no tiene el espesor de su losa: falta para llevar {que}. Ponle su espesor.")


def exigir_zona_con_losa(zona: dict[str, Any], que: str) -> None:
    """Una zona marcada «sin losa» es un vacío: no lleva ``que`` (elementos de losa, matriz de conceptos de losa). Se dice con el nombre de la zona."""
    if zona.get("sin_losa"):
        raise ErrorDeZonaDeLosa(f"La zona «{zona.get('nombre')}» está marcada sin losa (un vacío del nivel): no lleva {que}.")


# ── Geometría plana ────────────────────────────────────────────────────────────────────────────────────


def _en_anillo(p: Punto, anillo: Anillo) -> bool:
    x, y = p
    dentro = False
    n = len(anillo)
    j = n - 1
    for i in range(n):
        xi, yi = anillo[i]
        xj, yj = anillo[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            dentro = not dentro
        j = i
    return dentro


def _en_poligono(p: Punto, poligono: Poligono) -> bool:
    if not poligono or not _en_anillo(p, poligono[0]):
        return False
    return not any(_en_anillo(p, hueco) for hueco in poligono[1:])


def _cruces(a: Punto, b: Punto, poligonos: Sequence[Poligono]) -> list[float]:
    """Los parámetros t (0 a 1) donde el segmento a→b cruza un borde de algún polígono."""
    ts: list[float] = []
    rx, ry = b[0] - a[0], b[1] - a[1]
    for poligono in poligonos:
        for anillo in poligono:
            n = len(anillo)
            for i in range(n):
                p, q = anillo[i], anillo[(i + 1) % n]
                sx, sy = q[0] - p[0], q[1] - p[1]
                den = rx * sy - ry * sx
                if abs(den) < _EPS:
                    continue  # paralelos (o sobre el mismo borde): el lado se mira con los puntos de muestra, no con el cruce
                t = ((p[0] - a[0]) * sy - (p[1] - a[1]) * sx) / den
                u = ((p[0] - a[0]) * ry - (p[1] - a[1]) * rx) / den
                if _EPS < t < 1 - _EPS and -_EPS <= u <= 1 + _EPS:
                    ts.append(t)
    return ts


def _mm(valor: float) -> Decimal:
    return Decimal(str(round(valor, 6))).quantize(_MILIMETRO, ROUND_HALF_UP)


# ── Qué hay a cada lado ────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Cubierta:
    losa: LosaEnPlano
    zona: ZonaDeLosa
    espesor_m: Decimal | None


def _cubierta_en(
    p: Punto, losas: Sequence[LosaEnPlano], zonas: dict[str, ZonaDeLosa], avisos: set[str]
) -> _Cubierta | None:
    """La losa bajo la que cae un punto. Con losas encimadas de zonas distintas gana la de nivel bajo más bajo (la que está más
    cerca del piso) y se avisa."""
    halladas = [
        _Cubierta(
            losa=lo,
            zona=zonas[lo.zona_id],
            espesor_m=lo.espesor_m
            if lo.espesor_m is not None
            else zonas[lo.zona_id].espesor_m,
        )
        for lo in losas
        if lo.zona_id in zonas and any(_en_poligono(p, poli) for poli in lo.poligonos)
    ]
    if not halladas:
        return None
    halladas.sort(
        key=lambda c: (c.zona.cota_inferior_m, c.zona.nombre.lower(), c.losa.id)
    )
    if len({c.zona.id for c in halladas}) > 1:
        nombres = ", ".join(sorted({c.zona.nombre for c in halladas}))
        avisos.add(
            f"Hay losas de zonas distintas encimadas ({nombres}): se tomó la de nivel más bajo."
        )
    return halladas[0]


def _punto_cercano(
    p: Punto, puntos: Sequence[PuntoDeNivelExterior]
) -> PuntoDeNivelExterior | None:
    mejor: tuple[float, str, PuntoDeNivelExterior] | None = None
    for q in puntos:
        d = math.hypot(q.x - p[0], q.y - p[1])
        if d <= RADIO_DE_PUNTO_DE_NIVEL_M and (
            mejor is None or (d, q.id) < (mejor[0], mejor[1])
        ):
            mejor = (d, q.id, q)
    return mejor[2] if mejor else None


def _lados(
    lado_a: _Cubierta | None,
    lado_b: _Cubierta | None,
    muestra_a: Punto,
    muestra_b: Punto,
    puntos: Sequence[PuntoDeNivelExterior],
) -> tuple[LadoDeMuro, LadoDeMuro]:
    """Regla 4: cara interior o exterior de cada lado y la altura de cada cara."""

    def con_losa(nombre: str, c: _Cubierta) -> LadoDeMuro:
        return LadoDeMuro(
            lado=nombre,
            cara="interior",
            origen="losa",
            zona_id=c.zona.id,
            zona=c.zona.nombre,
            losa_id=c.losa.id,
            espesor_m=c.espesor_m,
            cota_inferior_m=c.zona.cota_inferior_m,
            cota_superior_m=c.zona.cota_inferior_m + c.espesor_m if c.espesor_m is not None else None,
            altura_m=c.zona.altura_libre_m,
        )

    def sin_losa(nombre: str, muestra: Punto, otra: _Cubierta | None) -> LadoDeMuro:
        punto = _punto_cercano(muestra, puntos)
        if otra is None and punto is None:
            return LadoDeMuro(lado=nombre, cara=None, origen="sin_zona")
        if punto is not None:
            altura = (
                (otra.zona.cota_inferior_m - punto.cota_m) if otra is not None else None
            )
            return LadoDeMuro(
                lado=nombre,
                cara="exterior",
                origen="punto_de_nivel",
                punto_de_nivel_id=punto.id,
                nivel_exterior_m=punto.cota_m,
                rotulo_del_punto=punto.rotulo,
                altura_m=altura.quantize(_MILIMETRO)
                if altura is not None and altura > 0
                else (otra.zona.altura_libre_m if otra else None),
            )
        assert otra is not None
        return LadoDeMuro(
            lado=nombre,
            cara="exterior",
            origen="sin_losa",
            altura_m=otra.zona.altura_libre_m,
        )

    a = con_losa("A", lado_a) if lado_a is not None else sin_losa("A", muestra_a, lado_b)
    b = con_losa("B", lado_b) if lado_b is not None else sin_losa("B", muestra_b, lado_a)
    return a, b


def _tramo(
    desde: float,
    hasta: float,
    a: LadoDeMuro,
    b: LadoDeMuro,
    *,
    altura_explicita_m: Decimal | None,
    altura_base_m: Decimal,
    origen_de_base: str,
    cotas_de_piso: dict[str, Decimal],
    p0: Punto | None = None,
    p1: Punto | None = None,
    inclinaciones: Mapping[str, LosaInclinada | LosaCuatroAguas] | None = None,
    avisos: set[str] | None = None,
    arranques: Mapping[str, tuple[str, ...]] | None = None,
) -> TramoDeMuro:
    cubiertos = [x for x in (a, b) if x.origen == "losa"]
    enrase: dict[str, Decimal] | None = None
    partes: list[dict[str, Any]] = []
    sugerencias: list[dict[str, Any]] = []
    altura_fin: Decimal | None = None
    base_del_tramo: Decimal | None = None
    inclinadas = [x for x in cubiertos if inclinaciones and (x.zona_id or "") in inclinaciones and p0 is not None and p1 is not None]
    if inclinadas and p0 is not None and p1 is not None and inclinaciones is not None:
        # Losa inclinada (fase 1.2c): la altura cambia a lo largo del tramo; el muro es un trapecio (de la altura al inicio a la del final). Con un trazo con su altura manda la
        # del trazo (pareja), como siempre. El enrase entre zonas distintas no se calcula bajo una losa inclinada: se toma la más alta de cada extremo.
        def cota_en(x: LadoDeMuro, p: Punto) -> Decimal:
            zid = x.zona_id or ""
            if zid in inclinaciones:
                return cotas_de_piso[zid] + Decimal(str(round(inclinaciones[zid].altura_en(*p), 6)))
            return x.cota_inferior_m or Decimal(0)

        base = min(cotas_de_piso[x.zona_id or ""] for x in cubiertos)
        base_del_tramo = base
        al_inicio = max(cota_en(x, p0) for x in cubiertos) - base
        al_final = max(cota_en(x, p1) for x in cubiertos) - base
        altura, origen = elegir_altura(
            explicita_m=altura_explicita_m, de_zona_m=al_inicio, base_m=altura_base_m, origen_de_base=origen_de_base
        )
        if origen == "zona":
            fin = al_final.quantize(_MILIMETRO, ROUND_HALF_UP)
            altura_fin = fin if fin != altura.quantize(_MILIMETRO, ROUND_HALF_UP) else None
            if len(cubiertos) == 2 and avisos is not None and cubiertos[0].zona_id != cubiertos[1].zona_id:
                avisos.add("Bajo una losa inclinada el enrase entre zonas distintas no se calcula: se toma la altura más alta de cada extremo del tramo.")
    elif not cubiertos:
        altura, origen = elegir_altura(
            explicita_m=altura_explicita_m, de_zona_m=None, base_m=altura_base_m, origen_de_base=origen_de_base
        )
    else:
        pisos = [cotas_de_piso[x.zona_id or ""] for x in cubiertos]
        # Un muro entre dos niveles que arrancan en losas distintas se mide desde el piso MÁS ALTO: lo de abajo ya lo midió el muro de la planta inferior, que sube hasta la losa
        # alta. Si arrancan en la misma losa, o no se sabe, la base es el piso más bajo, como siempre.
        base = max(pisos) if _arrancan_en_losas_distintas(cubiertos, arranques) else min(pisos)
        base_del_tramo = base
        inferiores = sorted(
            x.cota_inferior_m for x in cubiertos if x.cota_inferior_m is not None
        )
        de_zona = inferiores[-1] - base
        altura, origen = elegir_altura(
            explicita_m=altura_explicita_m,
            de_zona_m=de_zona,
            base_m=altura_base_m,
            origen_de_base=origen_de_base,
        )
        if origen == "zona":
            if inferiores[0] != inferiores[-1] and inferiores[0] - base > 0:
                bajo = inferiores[0] - base
                enrase = {"desde_m": bajo, "hasta_m": altura}
                partes = [
                    {
                        "nombre": "Cuerpo",
                        "desde_m": Decimal(0),
                        "hasta_m": bajo,
                        "suma": True,
                        "rol": "cuerpo",
                        "cara_a": a.cara,
                        "cara_b": b.cara,
                    },
                    {
                        "nombre": "Enrase",
                        "desde_m": bajo,
                        "hasta_m": altura,
                        "suma": True,
                        "rol": "enrase",
                        "cara_a": None,
                        "cara_b": None,
                    },
                ]
                # Altura POR CARA (decisión del usuario, zonas de losa 1.1): el muro se traza una vez, a la altura mayor, y la losa
                # baja lo corta. La cara del lado de la losa alta es interior de 0 a la altura mayor; la del lado de la losa baja es
                # interior hasta su losa y EXTERIOR del enrase hacia arriba. Es una sugerencia: solo se aplica al confirmar.
                alta = inferiores[-1]
                cara_enrase_a = "interior" if a.cota_inferior_m == alta else "exterior"
                cara_enrase_b = "interior" if b.cota_inferior_m == alta else "exterior"
                partes[1]["cara_a"], partes[1]["cara_b"] = cara_enrase_a, cara_enrase_b
                sugerencias = [{"indice": 1, "nombre": "Enrase", "cara_a": cara_enrase_a, "cara_b": cara_enrase_b}]
            else:
                partes = [
                    {
                        "nombre": "Cuerpo",
                        "desde_m": Decimal(0),
                        "hasta_m": altura,
                        "suma": True,
                        "rol": "cuerpo",
                        "cara_a": a.cara,
                        "cara_b": b.cara,
                    }
                ]
    return TramoDeMuro(
        desde_m=_mm(desde),
        hasta_m=_mm(hasta),
        longitud_m=_mm(hasta - desde),
        lado_a=a,
        lado_b=b,
        altura_m=altura.quantize(_MILIMETRO, ROUND_HALF_UP),
        origen_de_altura=origen,
        enrase=enrase,
        partes=tuple(partes),
        sugerencias=tuple(sugerencias),
        altura_fin_m=altura_fin,
        base_m=base_del_tramo,
    )


def _arrancan_en_losas_distintas(cubiertos: Sequence[LadoDeMuro], arranques: Mapping[str, tuple[str, ...]] | None) -> bool:
    """Los dos lados cuelgan de niveles distintos y se sabe sobre qué losa arranca cada uno y no es la misma."""
    if not arranques or len(cubiertos) != 2 or cubiertos[0].zona_id == cubiertos[1].zona_id:
        return False
    a, b = arranques.get(cubiertos[0].zona_id or ""), arranques.get(cubiertos[1].zona_id or "")
    return bool(a) and bool(b) and set(a or ()) != set(b or ())


def _firma(t: TramoDeMuro) -> tuple[Any, ...]:
    def lado(x: LadoDeMuro) -> tuple[Any, ...]:
        return (x.zona_id, x.cara, x.origen, x.punto_de_nivel_id)

    return (lado(t.lado_a), lado(t.lado_b), t.altura_m, t.origen_de_altura, t.altura_fin_m)


def resolver_muro(
    linea: Sequence[Punto],
    *,
    zonas: Sequence[ZonaDeLosa],
    losas: Sequence[LosaEnPlano],
    puntos_de_nivel: Sequence[PuntoDeNivelExterior] = (),
    altura_explicita_m: Decimal | None = None,
    altura_base_m: Decimal,
    origen_de_base: str = "herramienta",
    grosor_m: float | None = None,
    inclinaciones: Mapping[str, LosaInclinada | LosaCuatroAguas] | None = None,
) -> ResolucionDeMuro:
    """Parte el muro (una polilínea en metros) en tramos por los límites de las losas y resuelve cada uno: de qué zona cuelga cada
    lado, su cara interior o exterior, su altura (y de dónde salió), el enrase y las partes de altura.

    ``inclinaciones`` (id de zona → losa inclinada resuelta, fase 1.2c): bajo una losa inclinada el muro se parte además donde cruza una cumbrera o un quiebre y cada
    tramo trae su altura al inicio (``altura_m``) y al final (``altura_fin_m``): un trapecio, o un pentágono bajo dos aguas (dos trapecios). Sin inclinaciones todo
    es como siempre.

    Sin ninguna zona alcanzada, devuelve un solo tramo ``origen_de_altura`` ``trazo``, ``artefacto`` o ``herramienta`` sin caras: el muro se comporta
    como hasta hoy. No cambia nada: ``aplicada`` es siempre falso.
    """
    if len(linea) < 2:
        raise ErrorDeZonaDeLosa("El muro necesita al menos dos puntos.")
    por_id = {z.id: z for z in zonas}
    separacion = max(SEPARACION_MINIMA_M, (grosor_m or 0.0) / 2 + 0.05)
    cotas_de_piso = {z.id: z.cota_piso_m for z in zonas}
    poligonos = [poli for lo in losas if lo.zona_id in por_id for poli in lo.poligonos]
    avisos: set[str] = set()

    sin_firma: list[tuple[float, float, TramoDeMuro]] = []
    recorrido = 0.0
    for i in range(len(linea) - 1):
        a, b = linea[i], linea[i + 1]
        largo = math.hypot(b[0] - a[0], b[1] - a[1])
        if largo < _EPS:
            continue
        extra: list[float] = []
        for inc in (inclinaciones or {}).values():
            extra.extend(inc.cortes_en_tramo(a, b))
        ts = sorted({0.0, 1.0, *_cruces(a, b, poligonos), *extra})
        ux, uy = (b[0] - a[0]) / largo, (b[1] - a[1]) / largo
        izq = (
            uy,
            -ux,
        )  # normal izquierda con Y hacia abajo: la cara A (como `normalIzquierda` del visor)
        for t0, t1 in pairwise(ts):
            if (t1 - t0) * largo < 1e-6:
                continue
            tm = (t0 + t1) / 2
            m = (a[0] + (b[0] - a[0]) * tm, a[1] + (b[1] - a[1]) * tm)
            muestra_a = (m[0] + izq[0] * separacion, m[1] + izq[1] * separacion)
            muestra_b = (m[0] - izq[0] * separacion, m[1] - izq[1] * separacion)
            cub_a = _cubierta_en(muestra_a, losas, por_id, avisos)
            cub_b = _cubierta_en(muestra_b, losas, por_id, avisos)
            lado_a, lado_b = _lados(cub_a, cub_b, muestra_a, muestra_b, puntos_de_nivel)
            desde, hasta = recorrido + t0 * largo, recorrido + t1 * largo
            sin_firma.append(
                (
                    desde,
                    hasta,
                    _tramo(
                        desde,
                        hasta,
                        lado_a,
                        lado_b,
                        altura_explicita_m=altura_explicita_m,
                        altura_base_m=altura_base_m,
                        origen_de_base=origen_de_base,
                        cotas_de_piso=cotas_de_piso,
                        p0=(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                        p1=(a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1),
                        inclinaciones=inclinaciones,
                        avisos=avisos,
                        arranques={z.id: z.arranca_en for z in zonas if z.arranca_en},
                    ),
                )
            )
        recorrido += largo
    if not sin_firma:
        raise ErrorDeZonaDeLosa("El muro no tiene largo.")

    # Los tramos contiguos que cuelgan de lo mismo son uno solo (un vértice no parte el muro).
    unidos: list[tuple[float, float, TramoDeMuro]] = []
    for desde, hasta, t in sin_firma:
        if unidos and t.altura_fin_m is None and _firma(unidos[-1][2]) == _firma(t):
            d0, _, previo = unidos[-1]
            unidos[-1] = (
                d0,
                hasta,
                replace(
                    previo,
                    desde_m=_mm(d0),
                    hasta_m=_mm(hasta),
                    longitud_m=_mm(hasta - d0),
                ),
            )
        else:
            unidos.append((desde, hasta, t))
    tramos = tuple(t for _, _, t in unidos)

    con_zona = any(t.lado_a.origen == "losa" or t.lado_b.origen == "losa" for t in tramos)
    # Se parte solo si lo que cambia a lo largo es lo que se mide: la altura o sus partes (no basta con cambiar de zona).
    parte = (
        len(
            {
                (t.altura_m, t.altura_fin_m, tuple((p["desde_m"], p["hasta_m"]) for p in t.partes))
                for t in tramos
            }
        )
        > 1
    )
    advertencias = sorted(avisos)
    if altura_explicita_m is not None and con_zona:
        advertencias.append(
            "El muro trae su altura: manda sobre la de la zona de losa (la zona solo informa las caras)."
        )
    return ResolucionDeMuro(
        tramos=tramos,
        parte_el_muro=parte,
        con_zona=con_zona,
        advertencias=tuple(advertencias),
    )


def tramos_para_conversion(resolucion: ResolucionDeMuro) -> list[dict[str, Any]]:
    """Los tramos lógicos con los que cuenta un muro que cruza zonas (``conversion.tramos``, 0138): sobre el eje, contiguos desde 0,
    cada uno con su altura única o sus partes de altura. Los contiguos que miden lo mismo se unen. Distancias en metros (floats)."""
    salida: list[dict[str, Any]] = []
    for t in resolucion.tramos:
        partes = [
            {
                "nombre": p["nombre"], "desde_m": float(p["desde_m"]), "hasta_m": float(p["hasta_m"]), "suma": bool(p["suma"]),
                "rol": p["rol"], "cara_a": p["cara_a"], "cara_b": p["cara_b"],
            }
            for p in t.partes
        ]
        tramo: dict[str, Any] = {"desde_m": float(t.desde_m), "hasta_m": float(t.hasta_m)}
        if len(partes) > 1:
            tramo["partes"] = partes
        else:
            tramo["alt"] = float(t.altura_m)
            if t.altura_fin_m is not None:
                tramo["alt_fin"] = float(t.altura_fin_m)
        if salida and {k: v for k, v in salida[-1].items() if k not in ("desde_m", "hasta_m")} == {
            k: v for k, v in tramo.items() if k not in ("desde_m", "hasta_m")
        }:
            salida[-1]["hasta_m"] = tramo["hasta_m"]
        else:
            salida.append(tramo)
    return salida
