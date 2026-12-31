"""Los acabados de un tipo de espacio como partidas (decisión del usuario del 2026-12-13; D-659 §7; migración 0188).

Hasta aquí los acabados del tipo de espacio (piso, plafón, acabado de muro, azulejo) eran texto que describe el cuarto. Ahora cada uno puede apuntar a un CONCEPTO del
catálogo (`piso_concepto_id`…) y entonces **genera una cantidad por el espacio**. Este módulo dice QUÉ cantidad es cada una; nada se escribe aquí: la escritura es de la función
de aportes (`aportes.py`) y la SQL no calcula. Funciones puras, sin base de datos.

Qué cantidad genera cada acabado (a paño: lo que se ve, D-659 §7):

- **Piso**: el área del espacio menos las áreas de sus subzonas (`area_de_piso_base`, fase 2.4: cada metro cuadrado se cuenta en un solo acabado). Cada subzona con concepto
  aporta su área al suyo; una subzona SIN concepto no cuenta en ningún piso y avisa (ni se cobra con el del tipo, que no es su acabado).
- **Plafón**: el área del espacio. Las subzonas del piso no lo afectan.
- **Muro (cara interior)**: por cada cara de muro de la red que el contorno a paño del espacio tiene enfrente, largo de lo que tiene enfrente × altura del tramo − sus vanos. Cuenta
  aunque el muro quede ligado a otro cuarto (un muro de una pieza que pasa por varios), y cada lado se mide por separado. Un muro compartido entre dos espacios lleva una cara
  en cada uno, cada una con el acabado de su tipo. Un vano resta en las dos caras (es un hueco de lado a lado), y de cada una solo la parte de su ancho que cae en ella.
- **Azulejo**: lo mismo, pero solo hasta `azulejo_altura_m`; los vanos restan solo lo que cae por debajo de esa altura. Con azulejo capturado, el muro se mide desde ahí hacia arriba
  (la franja del azulejo no se pinta). El azulejo solo recorta al muro si su concepto está elegido: sin él, el muro cubre toda la altura.

**Una medida ambigua no cuenta y avisa**: sin concepto el acabado queda informativo (no es un aviso: así es hoy), pero con concepto que no se mide en m², sin m² del espacio, o con
alguna cara de muro que no se puede medir, la línea no cuenta y dice por qué. Si el concepto no está en el árbol de la obra en ese espacio, tampoco cuenta (lo resuelve quien llama,
que es quien conoce las partidas).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.geometria_plana import Punto
from obractrl.domain.cuantificacion.subzonas_de_espacio import area_de_piso_base

__all__ = [
    "Acabado",
    "CaraDeMuro",
    "LineaDeAcabado",
    "Vano",
    "cantidades_de_cara",
    "es_m2",
    "intervalos_por_lado",
    "largo_de_cara_m",
    "largo_de_intervalos",
    "lineas_de_acabado",
    "vanos_frente_a",
]

_MILI = Decimal("0.001")
_CERO = Decimal(0)
_TOLERANCIA_M = 0.02
"""Una arista del contorno a paño que cae a esto (en metros) de la cara de un tramo es esa cara."""
_PARALELA = 0.01
"""Seno máximo del ángulo entre una arista del contorno y el eje del tramo para tomarla como cara de él (≈ 0.6°)."""


class Acabado(StrEnum):
    PISO = "piso"
    PLAFON = "plafon"
    MURO = "muro"
    AZULEJO = "azulejo"


ROTULO = {Acabado.PISO: "Piso", Acabado.PLAFON: "Plafón", Acabado.MURO: "Muro (cara interior)", Acabado.AZULEJO: "Azulejo"}


def es_m2(unidad: str | None) -> bool:
    """Si la unidad del concepto es de superficie (`m²`): la única en que se mide un acabado."""
    return (unidad or "").strip().lower().replace("²", "2") in ("m2", "m 2", "mt2", "mts2")


def _q(v: Decimal) -> Decimal:
    return v.quantize(_MILI, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Vano:
    """Un hueco del tramo que resta de las dos caras: su ancho, su alto, su antepecho (desde el piso), sus piezas y dónde va su centro (desde el inicio del muro)."""

    ancho_m: Decimal
    alto_m: Decimal
    antepecho_m: Decimal = _CERO
    piezas: int = 1
    posicion_m: Decimal | None = None
    """``None`` = a la mitad del muro."""


@dataclass(frozen=True)
class CaraDeMuro:
    """Una cara de tramo que da a un espacio, ya medida: `largo_m` a paño y `altura_m` del tramo. Si no se pudo medir, `error` dice por qué (y la cara no cuenta)."""

    trazo_id: UUID
    largo_m: Decimal | None
    altura_m: Decimal | None
    vanos: tuple[Vano, ...] = ()
    error: str | None = None
    con_capas: bool = False
    """Los acabados por capas del muro (0224) ya miden esta cara: el acabado `muro` del tipo de espacio no la cuenta."""


AVISO_CON_CAPAS = "las caras cuyo muro tiene acabados por capas no cuentan aquí: las miden sus capas."


def _intervalos_de_cara(
    anillos: Iterable[Sequence[Punto]], a: Punto, b: Punto, distancias: Sequence[float], escala: float, *, tolerancia_m: float = _TOLERANCIA_M, solo_lado: str | None = None
) -> list[tuple[float, float]]:
    """Por dónde da un espacio a la cara de un tramo (de `a` a `b`, en unidades de plano), en metros sobre su eje desde `a`: lo que las aristas de su contorno a paño (`anillos`: el exterior y los
    huecos) cubren del largo del tramo cuando corren paralelas al eje y a una de las `distancias` (unidades de plano: lo que el cuerpo del muro se extiende de su eje hacia ese lado).
    El primer anillo es el contorno exterior y los demás son huecos.
    Cada arista cuenta lo que se proyecta sobre el tramo, de nodo a nodo: en una esquina entrante del cuarto la cara llega hasta el inglete; en una continuación de línea recta
    el contorno se parte justo en el nodo, así que dos tramos seguidos no se repiten."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo_u = math.hypot(dx, dy)
    if largo_u == 0 or not distancias or escala <= 0:
        return []
    ux, uy = dx / largo_u, dy / largo_u
    largo_m = largo_u * escala
    tol = tolerancia_m / escala
    salida: list[tuple[float, float]] = []
    for k, anillo in enumerate(anillos):
        n = len(anillo)
        # Hacia dónde gira el anillo (su área con signo), cambiado en los huecos: dice de qué lado de cada arista queda el cuarto.
        giro = sum(anillo[i][0] * anillo[(i + 1) % n][1] - anillo[(i + 1) % n][0] * anillo[i][1] for i in range(n))
        if k:
            giro = -giro
        for i in range(n):
            p, q = anillo[i], anillo[(i + 1) % n]
            ex, ey = q[0] - p[0], q[1] - p[1]
            largo_e = math.hypot(ex, ey)
            if largo_e == 0 or abs((ux * ey - uy * ex) / largo_e) > _PARALELA:
                continue
            # Distancia (sin signo) de la arista al eje y su proyección sobre el tramo.
            d = abs((p[0] - a[0]) * -uy + (p[1] - a[1]) * ux)
            # Con `solo_lado`, solo las aristas que miran a ese lado (`izq` es la izquierda del sentido de `a` a `b` con la Y hacia abajo). Lo dice hacia dónde queda el
            # cuarto y no la distancia al eje: en un muro delgado las dos caras caen dentro de la tolerancia.
            if solo_lado is not None and solo_lado != ("izq" if giro * (ex * ux + ey * uy) < 0 else "der"):
                continue
            if not any(abs(d - alvo) <= tol for alvo in distancias):
                continue
            s0 = ((p[0] - a[0]) * ux + (p[1] - a[1]) * uy) * escala
            s1 = ((q[0] - a[0]) * ux + (q[1] - a[1]) * uy) * escala
            lo, hi = max(0.0, min(s0, s1)), min(largo_m, max(s0, s1))
            if hi > lo:
                salida.append((lo, hi))
    return sorted(salida)


def largo_de_intervalos(intervalos: Sequence[tuple[float, float]]) -> Decimal:
    """Los metros que suman unos intervalos de cara."""
    return _q(Decimal(str(round(sum(hi - lo for lo, hi in intervalos), 6))))


def largo_de_cara_m(
    anillos: Iterable[Sequence[Punto]], a: Punto, b: Punto, distancias: Sequence[float], escala: float, *, tolerancia_m: float = _TOLERANCIA_M, solo_lado: str | None = None
) -> Decimal:
    """Los metros de cara a paño de un tramo que dan a un espacio (ver `_intervalos_de_cara`)."""
    return largo_de_intervalos(_intervalos_de_cara(anillos, a, b, distancias, escala, tolerancia_m=tolerancia_m, solo_lado=solo_lado))


def intervalos_por_lado(
    anillos: Sequence[Sequence[Punto]], a: Punto, b: Punto, *, grosor_m: float, alineacion: str, escala: float
) -> dict[str, list[tuple[float, float]]]:
    """Lo que un espacio tiene enfrente de cada lado (`izq`, `der`) de un muro trazado de `a` a `b`. El primer anillo es su contorno exterior y los demás son huecos. Lo que el cuerpo se extiende del eje hacia cada lado lo dice su alineación."""
    if escala <= 0:
        return {"izq": [], "der": []}
    g = grosor_m / escala
    izq, der = {"izquierda": (g, 0.0), "derecha": (0.0, g)}.get(alineacion, (g / 2.0, g / 2.0))
    return {lado: _intervalos_de_cara(anillos, a, b, [distancia], escala, solo_lado=lado) for lado, distancia in (("izq", izq), ("der", der))}


def vanos_frente_a(vanos: Sequence[Vano], intervalos: Sequence[tuple[float, float]], largo_muro_m: float) -> tuple[Vano, ...]:
    """Los vanos de un muro recortados a la parte de su ancho (`ancho × piezas`, centrado en su posición) que cae en los `intervalos` de una cara. Los que no caen se quitan."""
    salida: list[Vano] = []
    for v in vanos:
        centro = float(v.posicion_m) if v.posicion_m is not None else largo_muro_m / 2
        medio = float(v.ancho_m) * v.piezas / 2
        dentro = sum(max(0.0, min(hi, centro + medio) - max(lo, centro - medio)) for lo, hi in intervalos)
        ancho = _q(Decimal(str(round(dentro, 6))))
        if ancho > 0:
            salida.append(replace(v, ancho_m=ancho, piezas=1))
    return tuple(salida)


def _abierto(v: Vano, altura_m: Decimal, tope_m: Decimal) -> Decimal:
    """Lo que el vano abre del muro, en m², por debajo de `tope_m` (≤ altura del muro): ancho × la parte de su alto que cae entre el antepecho y el tope × piezas."""
    arriba = min(v.antepecho_m + v.alto_m, altura_m, tope_m)
    return v.ancho_m * max(_CERO, arriba - v.antepecho_m) * Decimal(v.piezas)


def cantidades_de_cara(
    largo_m: Decimal, altura_m: Decimal, vanos: Sequence[Vano], *, azulejo_altura_m: Decimal | None = None
) -> tuple[Decimal, Decimal]:
    """`(muro, azulejo)` en m² de UNA cara. Sin `azulejo_altura_m` (o sin concepto de azulejo, que lo decide quien llama) el azulejo es 0 y el muro cubre toda la altura:
    largo × altura − vanos. Con él, el azulejo es largo × min(altura del azulejo, altura del muro) − lo que los vanos abren por debajo de esa altura, y el muro es el resto."""
    bruto = largo_m * altura_m
    neta = max(_CERO, bruto - sum((_abierto(v, altura_m, altura_m) for v in vanos), start=_CERO))
    if azulejo_altura_m is None or azulejo_altura_m <= 0:
        return _q(neta), _CERO
    ha = min(azulejo_altura_m, altura_m)
    azulejo = max(_CERO, largo_m * ha - sum((_abierto(v, altura_m, ha) for v in vanos), start=_CERO))
    azulejo = min(azulejo, neta)
    return _q(max(_CERO, neta - azulejo)), _q(azulejo)


@dataclass(frozen=True)
class LineaDeAcabado:
    """Lo que un acabado de un espacio (o de una subzona de su piso) quiere sumar a su concepto. `estado` es `cuenta` si hay cantidad que escribir; si no, dice por qué no
    (`unidad_invalida`, `sin_medida`, `sin_cantidad`, `sin_concepto`) y trae un `aviso` en español. Quien llama le agrega el `falta_partida` cuando el árbol de la obra no trae el concepto."""

    espacio_id: UUID
    acabado: Acabado
    origen_id: UUID
    """El espacio, o la subzona si la línea es del piso de una subzona."""
    rotulo: str
    concepto_id: UUID | None
    concepto_clave: str | None
    cantidad: Decimal
    estado: str
    aviso: str | None = None
    unidad: str = "m²"


def _linea(
    espacio_id: UUID, acabado: Acabado, origen_id: UUID, rotulo: str, concepto: Mapping[str, Any], cantidad: Decimal | None, *, aviso_sin_medida: str | None = None
) -> LineaDeAcabado:
    concepto_id = UUID(str(concepto["id"]))
    clave = concepto.get("clave")
    base = {"espacio_id": espacio_id, "acabado": acabado, "origen_id": origen_id, "rotulo": rotulo, "concepto_id": concepto_id, "concepto_clave": clave}
    if not es_m2(concepto.get("unidad")):
        return LineaDeAcabado(
            **base, cantidad=_CERO, estado="unidad_invalida",
            aviso=f"{rotulo}: el concepto {clave} se mide en {concepto.get('unidad') or 'una unidad sin definir'}, no en m²: no cuenta. Elige un concepto en m².",
        )
    if cantidad is None:
        return LineaDeAcabado(**base, cantidad=_CERO, estado="sin_medida", aviso=aviso_sin_medida or f"{rotulo}: sin medida: no cuenta.")
    if cantidad <= 0:
        return LineaDeAcabado(**base, cantidad=_CERO, estado="sin_cantidad", aviso=None)
    return LineaDeAcabado(**base, cantidad=_q(cantidad), estado="cuenta")


def lineas_de_acabado(
    *, espacio_id: UUID, nombre: str, tipo: Mapping[str, Any], area_m2: Decimal | None, subzonas: Sequence[Mapping[str, Any]], caras: Sequence[CaraDeMuro]
) -> list[LineaDeAcabado]:
    """Las líneas de acabado de UN espacio, a partir de su tipo ya efectivo en la obra (catálogo con el ajuste de la obra encima).

    `tipo` trae, por acabado, el concepto elegido (`piso`, `plafon`, `muro`, `azulejo`: cada uno `{id, clave, unidad}` o `None`) y `azulejo_altura_m`. `subzonas` son
    `{id, nombre, area_m2, concepto: {id, clave, unidad} | None}`. `caras` son las caras de tramo que dan al espacio, ya medidas. Un acabado sin concepto no genera línea."""
    salida: list[LineaDeAcabado] = []
    piso, plafon, muro, azulejo = (tipo.get(a.value) for a in (Acabado.PISO, Acabado.PLAFON, Acabado.MURO, Acabado.AZULEJO))
    sin_m2 = f"{nombre}: el espacio no tiene m² (confirma su recinto, dibújalo o teclea sus m²): no cuenta."

    # ── Piso: el área menos TODAS las subzonas (fase 2.4); cada subzona con concepto cuenta con el suyo ──
    for s in subzonas:
        if not s.get("concepto"):
            salida.append(
                LineaDeAcabado(
                    espacio_id=espacio_id, acabado=Acabado.PISO, origen_id=UUID(str(s["id"])), rotulo=f"Piso · {s['nombre']}", concepto_id=None, concepto_clave=None,
                    cantidad=_CERO, estado="sin_concepto",
                    aviso=f"La subzona «{s['nombre']}» de {nombre} no tiene concepto: sus m² no cuentan en ningún piso hasta que elijas uno.",
                )
            )
    if piso is not None:
        base = area_de_piso_base(area_m2, [Decimal(str(s["area_m2"])) for s in subzonas])
        salida.append(_linea(espacio_id, Acabado.PISO, espacio_id, "Piso", piso, base, aviso_sin_medida=sin_m2))
    for s in subzonas:
        if s.get("concepto"):
            salida.append(_linea(espacio_id, Acabado.PISO, UUID(str(s["id"])), f"Piso · {s['nombre']}", s["concepto"], Decimal(str(s["area_m2"]))))

    # ── Plafón: el área del espacio ──
    if plafon is not None:
        salida.append(_linea(espacio_id, Acabado.PLAFON, espacio_id, "Plafón", plafon, area_m2, aviso_sin_medida=sin_m2))

    # ── Muro y azulejo: por cara de tramo que da al espacio ──
    if muro is not None or azulejo is not None:
        fallas = [c.error for c in caras if c.error]
        alto_azulejo = tipo.get("azulejo_altura_m")
        con_azulejo = azulejo is not None and alto_azulejo is not None and es_m2(azulejo.get("unidad"))
        medidas: tuple[Decimal, Decimal] | None = None
        if caras and not fallas:
            muro_m2, azulejo_m2 = _CERO, _CERO
            for c in caras:
                assert c.largo_m is not None and c.altura_m is not None
                m, z = cantidades_de_cara(c.largo_m, c.altura_m, c.vanos, azulejo_altura_m=Decimal(str(alto_azulejo)) if con_azulejo else None)
                if not c.con_capas:
                    muro_m2 += m
                azulejo_m2 += z
            medidas = (muro_m2, azulejo_m2)
        if not caras:
            sin = f"{nombre}: ningún muro de la red da a este espacio (su contorno no sigue a la red de muros): sin muros que medir, no cuenta."
        else:
            sin = f"{nombre}: " + "; ".join(sorted(set(fallas))) + ": el acabado de muro no cuenta hasta que se pueda medir cada cara."
        if muro is not None:
            linea = _linea(espacio_id, Acabado.MURO, espacio_id, ROTULO[Acabado.MURO], muro, None if medidas is None else medidas[0], aviso_sin_medida=sin)
            if linea.estado in ("cuenta", "sin_cantidad") and any(c.con_capas for c in caras):
                linea = replace(linea, aviso=f"{ROTULO[Acabado.MURO]} de {nombre}: {AVISO_CON_CAPAS}")
            salida.append(linea)
        if azulejo is not None:
            if alto_azulejo is None:
                salida.append(
                    LineaDeAcabado(
                        espacio_id=espacio_id, acabado=Acabado.AZULEJO, origen_id=espacio_id, rotulo=ROTULO[Acabado.AZULEJO], concepto_id=UUID(str(azulejo["id"])),
                        concepto_clave=azulejo.get("clave"), cantidad=_CERO, estado="sin_medida",
                        aviso=f"{nombre}: el tipo tiene concepto de azulejo pero no la altura del azulejo: no cuenta.",
                    )
                )
            else:
                salida.append(_linea(espacio_id, Acabado.AZULEJO, espacio_id, ROTULO[Acabado.AZULEJO], azulejo, None if medidas is None else medidas[1], aviso_sin_medida=sin))
    return salida
