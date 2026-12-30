"""Alineación declarada de dos hojas del mismo nivel (ruteo de recorridos entre hojas; opción B del informe previo, decisión del usuario del 2026-12-14).

Cada hoja tiene sus propias coordenadas (SRID 0, sin origen común): el recorrido de una instalación que se traza en la hoja de instalaciones (A) no puede leer los muros de la hoja de
arquitectura (B) sin saber **cómo se superponen**. Esa relación NO se infiere: la **declara y confirma el usuario** marcando dos puntos homólogos (la misma esquina o el mismo eje en las dos
hojas): `A1 ↔ B1` y `A2 ↔ B2`. De ahí sale una **semejanza** (traslación + giro + escala uniforme, sin espejo) que lleva un punto de B a las coordenadas de A:

    z_A = a · z_B + t        con z = x + iy,   a = (A2 − A1) / (B2 − B1),   t = A1 − a · B1,   escala = |a|,   giro = arg(a)

Con exactamente dos pares la semejanza pasa por los cuatro puntos: su «residuo» geométrico es siempre cero y no dice nada. Lo que SÍ se puede comprobar es la **coherencia con las escalas
calibradas** (`plano.escala_m_por_unidad`) de las dos hojas: los dos puntos están a `dA` metros en A y a `dB` metros en B; si las dos calibraciones y los cuatro clics son buenos, `dA ≈ dB`. De ahí:

- `residuo_m = |dA − dB| / 2`: cuánto se desplaza cada punto (en metros) si se obliga a la semejanza a conservar las escalas calibradas (rotación + traslación de mínimos cuadrados con escala fija).
- `discrepancia_de_escala = |dA − dB| / ((dA + dB) / 2)`: cuánto se aparta la escala implícita del ajuste de la que dicen las calibraciones (relativa).

Una alineación solo se confirma si **las dos** están dentro de tolerancia (constantes de abajo, justificadas) y si los puntos no son degenerados.

Este módulo es solo geometría: funciones puras, sin base de datos ni FastAPI. No escribe cantidades; el ruteo lo hace `ruteo_por_muros` y las cantidades `aportes.py`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.cuantificacion.ruteo_por_muros import (
    Punto,
    RutaPorMuros,
    pie_en_la_red,
    ruta_a_la_linea,
    ruta_por_muros,
)

__all__ = [
    "DISTANCIA_MAXIMA_AL_MURO_M",
    "DISTANCIA_MINIMA_M",
    "TEXTO_DE_INVALIDEZ",
    "TOLERANCIA_DE_ESCALA",
    "TOLERANCIA_DE_RESIDUO_M",
    "AjusteDeHojas",
    "ErrorDeAlineacion",
    "EvaluacionDeAlineacion",
    "RutaAlineada",
    "Semejanza",
    "ajustar",
    "evaluar",
    "hoja_base_sugerida",
    "motivo_de_invalidez",
    "ruta_a_la_linea_por_alineacion",
    "ruta_por_alineacion",
    "transformar_red",
]

TOLERANCIA_DE_ESCALA = 0.02
"""La escala implícita del ajuste puede apartarse hasta un 2 % de la que dicen las calibraciones. Cada calibración (dos clics sobre una cota de ≥ 5 m) ya trae ~0.5–1 % de error propio y la
alineación suma dos calibraciones y cuatro clics: 2 % es el piso de lo que una persona atenta alcanza sin esfuerzo, y es también el error máximo con el que la longitud de un recorrido por los
muros de la hoja base puede cambiar (la escala del ajuste multiplica todo el trazado). Más allá no es ruido de clic: es un punto mal marcado o una calibración mala."""

TOLERANCIA_DE_RESIDUO_M = 0.15
"""Y ningún punto puede quedar a más de 15 cm (el grosor de un muro de block de 15) de donde lo pondrían las escalas calibradas: más que eso, el muro de la hoja base caería en otro muro al
llevarlo a la hoja de instalaciones y el pie del recorrido se pegaría al muro equivocado. Con un 2 % de escala esto equivale a puntos a ≤ 15 m uno del otro; con puntos más lejanos manda este tope."""

DISTANCIA_MINIMA_M = 1.0
"""Los dos puntos de cada hoja deben estar al menos a 1 m uno del otro: con una base más corta el giro se calcula con un ángulo diminuto y un clic de 2 px lo tuerce varios grados. Se recomienda
marcar esquinas opuestas del edificio; el mínimo solo evita lo absurdo (puntos casi iguales)."""

DISTANCIA_MAXIMA_AL_MURO_M = 3.0
"""Al rutear con la alineación, el pie de la salida (y el del origen) en los muros de la hoja base no puede quedar a más de 3 m del punto: una salida a más de 3 m de cualquier muro alineado
casi seguro es una alineación equivocada (p. ej. dos pares cambiados entre sí, que giran la hoja 180° sin cambiar ninguna distancia) y no se inventa una ruta con ella."""

_EPS = 1e-9


class ErrorDeAlineacion(ErrorDeCuantificacion):
    """La alineación no se puede calcular o confirmar con esos datos."""


@dataclass(frozen=True, slots=True)
class Semejanza:
    """Lleva un punto de la hoja base (B) a las coordenadas de la hoja de instalaciones (A): giro `giro_rad` (de +x hacia +y), escala uniforme `escala` y traslación `(tx, ty)`."""

    escala: float
    giro_rad: float
    tx: float
    ty: float

    def aplicar(self, p: Punto) -> Punto:
        c, s = math.cos(self.giro_rad) * self.escala, math.sin(self.giro_rad) * self.escala
        return (c * p[0] - s * p[1] + self.tx, s * p[0] + c * p[1] + self.ty)

    @property
    def giro_grados(self) -> float:
        return math.degrees(self.giro_rad)


@dataclass(frozen=True, slots=True)
class AjusteDeHojas:
    """La semejanza y cómo cuadra con las escalas calibradas (ver el docstring del módulo)."""

    semejanza: Semejanza
    distancia_hoja_m: float
    distancia_base_m: float
    residuo_m: float
    discrepancia_de_escala: float


@dataclass(frozen=True, slots=True)
class EvaluacionDeAlineacion:
    """El ajuste (si se pudo calcular) y los motivos por los que NO se puede confirmar; `aceptable` es que haya ajuste y ningún motivo."""

    ajuste: AjusteDeHojas | None
    rechazos: tuple[str, ...]

    @property
    def aceptable(self) -> bool:
        return self.ajuste is not None and not self.rechazos


def _finito(p: Punto) -> bool:
    return math.isfinite(p[0]) and math.isfinite(p[1])


def _escala_valida(e: Decimal | float | None) -> float | None:
    if e is None:
        return None
    v = float(e)
    return v if math.isfinite(v) and v > 0 else None


def ajustar(
    hoja_1: Punto, hoja_2: Punto, base_1: Punto, base_2: Punto, *, escala_hoja_m_por_unidad: Decimal | float | None, escala_base_m_por_unidad: Decimal | float | None
) -> AjusteDeHojas:
    """La semejanza B → A por dos pares homólogos (`hoja_i ↔ base_i`) y su coherencia con las escalas calibradas. Lanza `ErrorDeAlineacion` si no hay semejanza posible:
    coordenadas no finitas, puntos coincidentes o casi (menos de `DISTANCIA_MINIMA_M`) en alguna hoja, o alguna hoja sin escala calibrada (sin ella no se puede comprobar nada).
    NO decide si el ajuste es aceptable: eso lo hace `evaluar`."""
    if not all(_finito(p) for p in (hoja_1, hoja_2, base_1, base_2)):
        raise ErrorDeAlineacion("Las coordenadas de los puntos no son números válidos.")
    e_hoja, e_base = _escala_valida(escala_hoja_m_por_unidad), _escala_valida(escala_base_m_por_unidad)
    if e_hoja is None or e_base is None:
        raise ErrorDeAlineacion("Las dos hojas deben tener la escala calibrada para alinearlas (sin ella no se puede comprobar el ajuste).")
    da, db = complex(hoja_2[0] - hoja_1[0], hoja_2[1] - hoja_1[1]), complex(base_2[0] - base_1[0], base_2[1] - base_1[1])
    largo_a, largo_b = abs(da) * e_hoja, abs(db) * e_base
    if abs(da) <= _EPS or abs(db) <= _EPS:
        raise ErrorDeAlineacion("Los dos puntos de una hoja coinciden: marca dos puntos distintos.")
    if largo_a < DISTANCIA_MINIMA_M or largo_b < DISTANCIA_MINIMA_M:
        raise ErrorDeAlineacion(
            f"Los dos puntos están muy juntos (hoja de instalaciones {largo_a:.2f} m, hoja base {largo_b:.2f} m; mínimo {DISTANCIA_MINIMA_M:g} m): "
            "con una base tan corta el giro sale demasiado incierto. Marca esquinas o ejes lejanos entre sí."
        )
    a = da / db
    t = complex(*hoja_1) - a * complex(*base_1)
    semejanza = Semejanza(escala=abs(a), giro_rad=math.atan2(a.imag, a.real), tx=t.real, ty=t.imag)
    media = (largo_a + largo_b) / 2
    return AjusteDeHojas(
        semejanza=semejanza,
        distancia_hoja_m=largo_a,
        distancia_base_m=largo_b,
        residuo_m=abs(largo_a - largo_b) / 2,
        discrepancia_de_escala=abs(largo_a - largo_b) / media,
    )


def evaluar(
    hoja_1: Punto, hoja_2: Punto, base_1: Punto, base_2: Punto, *, escala_hoja_m_por_unidad: Decimal | float | None, escala_base_m_por_unidad: Decimal | float | None
) -> EvaluacionDeAlineacion:
    """`ajustar` más las tolerancias: nunca lanza; si no se pudo calcular, `ajuste` es `None` y `rechazos` dice por qué; si se calculó pero no cuadra, trae el ajuste y los motivos."""
    try:
        ajuste = ajustar(hoja_1, hoja_2, base_1, base_2, escala_hoja_m_por_unidad=escala_hoja_m_por_unidad, escala_base_m_por_unidad=escala_base_m_por_unidad)
    except ErrorDeAlineacion as e:
        return EvaluacionDeAlineacion(None, (str(e),))
    rechazos: list[str] = []
    if ajuste.discrepancia_de_escala > TOLERANCIA_DE_ESCALA:
        rechazos.append(
            f"La escala del ajuste no es coherente con las escalas calibradas: los dos puntos están a {ajuste.distancia_hoja_m:.2f} m en la hoja de instalaciones y a "
            f"{ajuste.distancia_base_m:.2f} m en la hoja base ({ajuste.discrepancia_de_escala * 100:.1f} % de diferencia; tolerancia {TOLERANCIA_DE_ESCALA * 100:g} %). "
            "Revisa los puntos o la calibración de alguna de las dos hojas."
        )
    if ajuste.residuo_m > TOLERANCIA_DE_RESIDUO_M:
        rechazos.append(f"El error de ajuste es de {ajuste.residuo_m * 100:.0f} cm por punto (tolerancia {TOLERANCIA_DE_RESIDUO_M * 100:g} cm): los puntos no se corresponden.")
    return EvaluacionDeAlineacion(ajuste, tuple(rechazos))


def motivo_de_invalidez(
    *,
    version_hoja: int,
    version_hoja_actual: int,
    version_base: int,
    version_base_actual: int,
    escala_hoja: Decimal | None,
    escala_hoja_actual: Decimal | None,
    escala_base: Decimal | None,
    escala_base_actual: Decimal | None,
    mismo_nivel: bool,
) -> str | None:
    """Por qué una alineación confirmada ya no vale (`None` si sigue vigente): cambió la versión o la escala de cualquiera de las dos hojas, o ya no son del mismo nivel.
    Se invalida sola: no hace falta que nadie la borre, y mientras tanto no se usa."""
    if version_hoja != version_hoja_actual:
        return "version_de_la_hoja"
    if version_base != version_base_actual:
        return "version_de_la_hoja_base"
    if escala_hoja != escala_hoja_actual:
        return "escala_de_la_hoja"
    if escala_base != escala_base_actual:
        return "escala_de_la_hoja_base"
    if not mismo_nivel:
        return "nivel"
    return None


TEXTO_DE_INVALIDEZ = {
    "version_de_la_hoja": "cambió la versión de la hoja de instalaciones",
    "version_de_la_hoja_base": "cambió la versión de la hoja base",
    "escala_de_la_hoja": "cambió la escala de la hoja de instalaciones",
    "escala_de_la_hoja_base": "cambió la escala de la hoja base",
    "nivel": "las dos hojas ya no son del mismo nivel",
}


def hoja_base_sugerida(candidatas: Sequence[tuple[str, str]]) -> str | None:
    """La hoja base que se propone entre las candidatas `(id, nombre)` (las demás hojas del mismo nivel y la misma obra): la de ARQUITECTURA, que se reconoce por su nombre (las hojas no
    guardan disciplina). Si exactamente una se llama «arquitectura/arquitectónica…» es esa; si ninguna y solo hay una candidata, esa; si hay duda (varias de arquitectura, o varias sin
    nombre que lo diga) no se propone ninguna y la persona elige. Es solo una sugerencia: la alineación siempre la confirma el usuario con su hoja base a la vista."""
    arq = [i for i, nombre in candidatas if "arquitect" in nombre.casefold()]
    if len(arq) == 1:
        return arq[0]
    if not arq and len(candidatas) == 1:
        return candidatas[0][0]
    return None


def transformar_red(nodos: Mapping[str, Punto], semejanza: Semejanza) -> dict[str, Punto]:
    """Los nodos de la red de la hoja base ya en las coordenadas de la hoja de instalaciones (los tramos no cambian: siguen uniendo los mismos nodos)."""
    return {k: semejanza.aplicar(p) for k, p in nodos.items()}


@dataclass(frozen=True, slots=True)
class RutaAlineada:
    """El resultado de rutear por la hoja base alineada: la `ruta` o, si no hay, la `causa` (`sin_muros`, `lejos_de_los_muros`, `sin_camino`) y, en `lejos_de_los_muros`, a cuántos metros cayó el pie."""

    ruta: RutaPorMuros | None
    causa: str
    distancia_al_muro_m: float | None = None


def ruta_por_alineacion(
    desde: Punto,
    hasta: Punto,
    nodos_base: Mapping[str, Punto],
    tramos_base: Sequence[tuple[str, str, str]],
    semejanza: Semejanza,
    *,
    escala_hoja_m_por_unidad: Decimal | float,
) -> RutaAlineada:
    """Rutea de `desde` a `hasta` (coordenadas de la hoja de instalaciones) por los muros de la hoja base llevados a esa hoja con `semejanza`: el mismo Dijkstra de `ruteo_por_muros`.

    `tramos_base` es `[(id, nodo_ini, nodo_fin)]` de la hoja base. Sin tramos → `sin_muros`; si el pie de la salida o del origen cae a más de `DISTANCIA_MAXIMA_AL_MURO_M` del punto
    (la alineación casi seguro está mal) → `lejos_de_los_muros`; sin camino entre los dos pies (red incompleta) → `sin_camino`."""
    if not tramos_base:
        return RutaAlineada(None, "sin_muros")
    nodos = transformar_red(nodos_base, semejanza)
    escala = float(escala_hoja_m_por_unidad)
    lejos = 0.0
    for p in (desde, hasta):
        pie = pie_en_la_red(p, nodos, tramos_base)
        if pie is None:
            return RutaAlineada(None, "sin_muros")
        lejos = max(lejos, math.hypot(pie[2][0] - p[0], pie[2][1] - p[1]) * escala)
    if lejos > DISTANCIA_MAXIMA_AL_MURO_M:
        return RutaAlineada(None, "lejos_de_los_muros", lejos)
    ruta = ruta_por_muros(desde, hasta, nodos, tramos_base)
    if ruta is None:
        return RutaAlineada(None, "sin_camino")
    return RutaAlineada(ruta, "")


def ruta_a_la_linea_por_alineacion(
    desde: Punto,
    lineas: Sequence[Sequence[Punto]],
    nodos_base: Mapping[str, Punto],
    tramos_base: Sequence[tuple[str, str, str]],
    semejanza: Semejanza,
    *,
    escala_hoja_m_por_unidad: Decimal | float,
) -> RutaAlineada:
    """Como `ruta_por_alineacion`, pero hasta una línea principal (I2), que ya está en las coordenadas de la hoja de instalaciones. Lo único que se compara contra
    los muros para saber si la alineación está mal es la salida."""
    if not tramos_base:
        return RutaAlineada(None, "sin_muros")
    nodos = transformar_red(nodos_base, semejanza)
    pie = pie_en_la_red(desde, nodos, tramos_base)
    if pie is None:
        return RutaAlineada(None, "sin_muros")
    lejos = math.hypot(pie[2][0] - desde[0], pie[2][1] - desde[1]) * float(escala_hoja_m_por_unidad)
    if lejos > DISTANCIA_MAXIMA_AL_MURO_M:
        return RutaAlineada(None, "lejos_de_los_muros", lejos)
    ruta = ruta_a_la_linea(desde, lineas, nodos, tramos_base)
    if ruta is None:
        return RutaAlineada(None, "sin_camino")
    return RutaAlineada(ruta, "")
