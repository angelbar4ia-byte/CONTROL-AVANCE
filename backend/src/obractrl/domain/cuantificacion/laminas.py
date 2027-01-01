"""Lo que dice cada lámina constructiva de una hoja: sus tablas, sus cuartos y sus textos.

Aquí no se mide nada: las cantidades llegan ya medidas con las mismas funciones con que el Cuantificador las escribe (`area_de_muro`, las instancias
de cada artefacto, los castillos de la red) y solo se agrupan en renglones. Lo que falta se dice; no se inventa ni se muestra como cero. Ninguna
lámina lleva precios.

Función pura, sin base de datos.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.geometria_plana import punto_en_anillo

__all__ = [
    "VANO_A_CUARTO_SIN_CONFIRMAR",
    "VANO_A_HUECO_SIN_ESPACIO",
    "CastilloDeLamina",
    "ElementoDeLamina",
    "FilaDeMuro",
    "FilaDePieza",
    "FilaDeVano",
    "MuroDeLamina",
    "PiezaDeLamina",
    "VanoDeLamina",
    "avisos_de_la_hoja",
    "como_se_dice_donde",
    "donde_va_el_vano",
    "donde_van_los_castillos",
    "elemento_de_lamina",
    "filas_de_muros",
    "filas_de_piezas",
    "filas_de_vanos",
    "lado_exterior",
    "lados_del_rectangulo",
    "lados_del_vano",
    "nivel_como_se_dice",
    "sin_capturar",
]

_SEIS = Decimal("0.000001")
NOMBRE_DEL_VANO = {
    "puerta": "Puerta", "ventana": "Ventana", "ventanal": "Ventanal", "cancel": "Cancel", "cancel_acceso": "Cancel de acceso", "arco": "Arco",
    "paso": "Paso sin puerta",
}
_ORDEN_DEL_VANO = {tipo: i for i, tipo in enumerate(NOMBRE_DEL_VANO)}


# ── Muros ────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class MuroDeLamina:
    """Un muro de la hoja con artefacto, ya medido. ``orden`` es su número en la hoja."""

    trazo_id: str
    orden: int
    artefacto_id: str
    artefacto: str
    material: str | None
    grosor_m: Decimal | None
    altura_m: Decimal | None
    m2: Decimal | None


@dataclass(frozen=True, slots=True)
class FilaDeMuro:
    clave: str
    artefacto: str
    material: str | None
    grosor_m: Decimal | None
    altura_m: Decimal | None
    m2: Decimal | None
    trazo_ids: tuple[str, ...]


def filas_de_muros(muros: Sequence[MuroDeLamina]) -> list[FilaDeMuro]:
    """Un renglón ``M-n`` por artefacto, grosor y altura, en el orden en que se trazó el primero de cada uno. Los m² de un renglón son la suma de sus
    muros; si alguno no se puede medir, el renglón no dice cantidad."""
    grupos: dict[tuple[Any, ...], list[MuroDeLamina]] = {}
    for m in sorted(muros, key=lambda m: (m.orden, m.trazo_id)):
        grupos.setdefault((m.artefacto_id, m.grosor_m, m.altura_m), []).append(m)
    salida = []
    for i, grupo in enumerate(grupos.values(), start=1):
        primero = grupo[0]
        medidos = [m.m2.quantize(_SEIS) for m in grupo if m.m2 is not None]
        salida.append(
            FilaDeMuro(
                clave=f"M-{i}", artefacto=primero.artefacto, material=primero.material, grosor_m=primero.grosor_m, altura_m=primero.altura_m,
                m2=sum(medidos, Decimal(0)) if len(medidos) == len(grupo) else None, trazo_ids=tuple(m.trazo_id for m in grupo),
            )
        )
    return salida


# ── Castillos y cadenas ──────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ElementoDeLamina:
    """Lo que la biblioteca de elementos dice de un castillo o una cadena: su sección y su armado."""

    clave: str
    nombre: str | None = None
    ancho_m: Decimal | None = None
    alto_m: Decimal | None = None
    """Las dos medidas de la sección, como se dibuja."""
    seccion: str | None = None
    armado: str | None = None
    varillas: int | None = None
    """Cuántas varillas se dibujan en la sección; vacío con armex (no se inventan)."""


def _cm(metros: float) -> str:
    """Centímetros con un decimal como mucho: «15.4», «20»."""
    return f"{round(metros * 100, 1):g}"


def _decimal(valor: float) -> Decimal:
    return Decimal(str(round(valor, 4)))


def elemento_de_lamina(
    clave: str, nombre: str | None, tipo: str, parametros: Mapping[str, Any] | None, *, armex: str | None = None
) -> ElementoDeLamina:
    """La sección y el armado de un elemento. ``parametros``: los suyos ya completados (`normalizar_parametros`); vacío si el elemento no está en el
    catálogo o no se puede leer. ``armex``: la descripción del armex con que se arma, si se arma con armex."""
    if not parametros or tipo not in ("castillo", "lineal"):
        return ElementoDeLamina(clave=clave, nombre=nombre)
    p = parametros
    ancho, alto = (p["ancho"], p["largo"]) if tipo == "castillo" else (p["ancho"], p["alto"])
    varillas: int | None = None
    if armex is not None:
        armado = armex
    elif tipo == "castillo":
        varillas = int(p["n_var"])
        armado = f"{varillas} varillas del {p['no_var']}, estribos del {p['no_est']} a cada {_cm(p['sep'])} cm"
    else:
        varillas = int(p["n_sup"]) + int(p["n_inf"])
        armado = (
            f"{p['n_sup']} varillas del {p['no_sup']} arriba y {p['n_inf']} del {p['no_inf']} abajo, "
            f"estribos del {p['no_est']} a cada {_cm(p['sep'])} cm"
        )
    return ElementoDeLamina(
        clave=clave, nombre=nombre, ancho_m=_decimal(ancho), alto_m=_decimal(alto), seccion=f"{_cm(ancho)} × {_cm(alto)} cm", armado=armado,
        varillas=varillas,
    )


@dataclass(frozen=True, slots=True)
class PiezaDeLamina:
    """Castillos o metros de cadena de un mismo elemento en un mismo lugar. ``z_m``: a qué altura del piso va una cadena."""

    clave: str
    clase: str
    """``castillo`` o ``cadena``."""
    donde: str
    piezas: Decimal = Decimal(0)
    metros: Decimal | None = None
    z_m: Decimal | None = None
    posicion: str | None = None
    estimado: bool = False


@dataclass(frozen=True, slots=True)
class FilaDePieza:
    clave: str
    clase: str
    elemento: ElementoDeLamina
    donde: tuple[str, ...]
    piezas: Decimal | None
    metros: Decimal | None
    z_m: Decimal | None
    posicion: str | None
    estimado: bool
    hay_sin_cruce: bool = False  # alguna de sus piezas no cae en un cruce de ejes: `donde` no las cuenta a todas


@dataclass(frozen=True, slots=True)
class CastilloDeLamina:
    """Un castillo que se dibuja en planta: su centro y sus lados, en unidades de plano."""

    clave: str
    x: float
    y: float
    ancho: float
    alto: float
    angulo: float = 0.0


def _natural(texto: str) -> list[tuple[int, int, str]]:
    """«PU-5» antes que «PU-12», sin distinguir mayúsculas."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold()) for t in re.findall(r"\d+|\D+", texto)]


def _en_orden(donde: str) -> list[tuple[int, int, str]]:
    """«A-2» antes de «A-10»: los números se comparan como números."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.findall(r"\d+|\D+", donde)]


def donde_van_los_castillos(filas: Sequence[FilaDePieza], castillos: Sequence[CastilloDeLamina]) -> tuple[list[FilaDePieza], str | None]:
    """El «dónde va» de los castillos colocados y la clave que la planta omite: la que más se repite. Con un solo tipo son todos los marcados; con
    varios, los demás llevan su clave en la planta y aquí sus cruces de ejes. Lo estimado (no está en la planta) conserva la clave de su muro."""
    cuantos = Counter(c.clave for c in castillos)
    if not cuantos:
        return list(filas), None
    sin_clave = min(cuantos, key=lambda c: (-cuantos[c], c))
    salida = []
    for f in filas:
        if f.clase == "castillo" and not f.estimado:
            if len(cuantos) == 1:
                donde: tuple[str, ...] = ("Todos los marcados",)
            elif f.clave == sin_clave:
                donde = ("Los marcados sin clave",)
            else:
                donde = f.donde or ("Marcados en la planta",)
                if f.donde and f.hay_sin_cruce:
                    donde = (*donde[:-1], f"{donde[-1]} y los demás con su clave")
            f = replace(f, donde=donde)
        salida.append(f)
    return salida, sin_clave


def filas_de_piezas(piezas: Sequence[PiezaDeLamina], elementos: Mapping[str, ElementoDeLamina]) -> list[FilaDePieza]:
    """Primero los castillos y después las cadenas; un renglón por clave (y, en las cadenas, por altura). Lo estimado por un artefacto va aparte de lo
    colocado en el plano: es otra cuenta."""
    grupos: dict[tuple[Any, ...], list[PiezaDeLamina]] = {}
    for p in piezas:
        grupos.setdefault((p.clase != "castillo", p.clave, p.z_m if p.clase == "cadena" else None, p.posicion, p.estimado), []).append(p)
    salida = []
    for llave in sorted(grupos, key=lambda k: (k[0], _natural(k[1]), k[1], k[2] or Decimal(0), k[3] or "", k[4])):
        grupo = grupos[llave]
        primero = grupo[0]
        donde = tuple(sorted({p.donde for p in grupo if p.donde}, key=_en_orden))
        castillo = primero.clase == "castillo"
        salida.append(
            FilaDePieza(
                clave=primero.clave, clase=primero.clase, elemento=elementos.get(primero.clave) or ElementoDeLamina(clave=primero.clave), donde=donde,
                piezas=sum((p.piezas for p in grupo), Decimal(0)) if castillo else None,
                metros=None if castillo else sum((p.metros or Decimal(0) for p in grupo), Decimal(0)).quantize(_SEIS),
                z_m=primero.z_m, posicion=primero.posicion, estimado=primero.estimado, hay_sin_cruce=any(not p.donde for p in grupo),
            )
        )
    return salida


# ── Vanos ────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class VanoDeLamina:
    id: str
    clave: str
    tipo: str
    ancho_m: Decimal
    alto_m: Decimal
    antepecho_m: Decimal
    piezas: int
    nombre_del_tipo: str | None = None
    como_abre: str | None = None
    donde: str = ""  # los cuartos a cada lado (`donde_va_el_vano`); vacío: no se sabe
    exterior: str | None = None  # el lado del muro que da al exterior (`lado_exterior`)


@dataclass(frozen=True, slots=True)
class FilaDeVano:
    clave: str
    tipo: str
    que_es: str
    ancho_m: Decimal
    alto_m: Decimal
    antepecho_m: Decimal
    piezas: int
    vano_ids: tuple[str, ...]
    como_abre: str | None = None
    donde: tuple[str, ...] = ()
    area_m2: Decimal = Decimal(0)  # ancho × alto × piezas
    vano_de_frente: str = ""  # la pieza que se dibuja de frente
    exterior: str | None = None  # de qué lado de su muro queda el exterior en esa pieza


def filas_de_vanos(vanos: Sequence[VanoDeLamina]) -> list[FilaDeVano]:
    """Un renglón por clave, medidas y cómo abre (dos vanos de la misma clave que no se fabrican igual son dos renglones), puertas primero."""
    grupos: dict[tuple[Any, ...], list[VanoDeLamina]] = {}
    for v in vanos:
        grupos.setdefault((v.tipo, v.clave, v.ancho_m, v.alto_m, v.antepecho_m, v.como_abre or ""), []).append(v)
    salida = []
    for llave in sorted(grupos, key=lambda k: (_ORDEN_DEL_VANO.get(k[0], 9), k[0], _natural(k[1]), k[1], k[2], k[3], k[4], k[5])):
        grupo = grupos[llave]
        v = grupo[0]
        # De frente va una de fachada, si la hay: se fabrica vista desde afuera.
        de_frente = next((x for x in grupo if x.exterior), v)
        piezas = sum(x.piezas for x in grupo)
        salida.append(
            FilaDeVano(
                clave=v.clave, tipo=v.tipo, que_es=NOMBRE_DEL_VANO.get(v.tipo) or v.nombre_del_tipo or v.tipo.replace("_", " ").capitalize(),
                ancho_m=v.ancho_m, alto_m=v.alto_m, antepecho_m=v.antepecho_m, piezas=piezas, vano_ids=tuple(x.id for x in grupo),
                como_abre=v.como_abre, donde=tuple(sorted({x.donde for x in grupo if x.donde}, key=_en_orden)), area_m2=(v.ancho_m * v.alto_m * piezas).quantize(_SEIS),
                vano_de_frente=de_frente.id, exterior=de_frente.exterior,
            )
        )
    return salida


VANO_A_CUARTO_SIN_CONFIRMAR = "un cuarto sin confirmar"
VANO_A_HUECO_SIN_ESPACIO = "un hueco sin espacio"


def lados_del_vano(
    x: float, y: float, angulo: float, distancia: float, cuartos: Sequence[tuple[Sequence[tuple[float, float]], str]]
) -> tuple[str | None, str | None]:
    """Qué hay a la derecha y a la izquierda del muro (según corre su línea): el punto a ``distancia`` a cada lado, contra los contornos
    ``(contorno a paño, cómo se llama)``. ``None``: ese lado no cae en ninguno."""
    r = math.radians(angulo)
    derecha, izquierda = (
        next((nombre for contorno, nombre in cuartos if punto_en_anillo(x - s * math.sin(r) * distancia, y + s * math.cos(r) * distancia, contorno)), None)
        for s in (1, -1)
    )
    return derecha, izquierda


def como_se_dice_donde(lados: tuple[str | None, str | None]) -> str:
    """El lado sin cuarto da al exterior. Con los dos fuera (o sin ningún contorno) no se sabe y no se dice nada."""
    dentro = sorted({n for n in lados if n}, key=lambda n: (n.startswith("un "), _en_orden(n)))
    if not dentro:
        return ""
    if None in lados:
        return f"{dentro[0]}, al exterior"
    return " / ".join(dentro)


def lado_exterior(lados: tuple[str | None, str | None]) -> str | None:
    """``"derecha"`` o ``"izquierda"``: el lado sin cuarto cuando el otro sí lo tiene. Vacío: no da al exterior o no se sabe."""
    derecha, izquierda = lados
    if (derecha is None) == (izquierda is None):
        return None
    return "derecha" if derecha is None else "izquierda"


def donde_va_el_vano(x: float, y: float, angulo: float, distancia: float, cuartos: Sequence[tuple[Sequence[tuple[float, float]], str]]) -> str:
    """Entre qué cuartos queda."""
    return como_se_dice_donde(lados_del_vano(x, y, angulo, distancia, cuartos))


# ── Cuartos, nivel y textos ──────────────────────────────────────────────────────────────────────────


def lados_del_rectangulo(contorno: Sequence[Sequence[float]]) -> tuple[float, float] | None:
    """``(ancho, largo)`` de un cuarto si su contorno es un rectángulo (dos grados de tolerancia); con otra forma, `None`: se dice solo su área.
    El ancho es el lado que corre en ``x`` del plano."""
    puntos = [(float(p[0]), float(p[1])) for p in contorno]
    if len(puntos) > 1 and math.dist(puntos[0], puntos[-1]) < 1e-9:
        puntos.pop()
    # Los puntos que quedan a media pared (donde llega otro muro) no son esquinas.
    esquinas = []
    for i, p in enumerate(puntos):
        a, b = puntos[i - 1], puntos[(i + 1) % len(puntos)]
        u, v = (p[0] - a[0], p[1] - a[1]), (b[0] - p[0], b[1] - p[1])
        if math.hypot(*u) < 1e-9:
            continue
        if abs(u[0] * v[1] - u[1] * v[0]) > 0.035 * math.hypot(*u) * math.hypot(*v):
            esquinas.append(p)
    if len(esquinas) != 4:
        return None
    lados = [(esquinas[(i + 1) % 4][0] - p[0], esquinas[(i + 1) % 4][1] - p[1]) for i, p in enumerate(esquinas)]
    for i, u in enumerate(lados):
        v = lados[(i + 1) % 4]
        if abs(u[0] * v[0] + u[1] * v[1]) > 0.035 * math.hypot(*u) * math.hypot(*v):
            return None
    primero, segundo = (lados[0], lados[1]) if abs(lados[0][0]) >= abs(lados[0][1]) else (lados[1], lados[0])
    return (math.hypot(*primero), math.hypot(*segundo))


def nivel_como_se_dice(nombre: str | None, cota_m: Decimal | None) -> str | None:
    """«Planta baja · N.P.T. ±0.00»; sin cota, solo el nombre; sin nivel, `None`."""
    if not nombre:
        return None
    if cota_m is None:
        return nombre
    cota = "±0.00" if cota_m == 0 else f"{cota_m:+.2f}"
    return f"{nombre} · N.P.T. {cota}"


def _cuantos(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def avisos_de_la_hoja(*, cuartos_por_confirmar: int, artefactos_sin_validar: int, trazos_por_revisar: int, muros_en_diagonal: int) -> list[str]:
    """Lo que hay que saber antes de usar la lámina, en la ventana y en la hoja."""
    avisos = []
    if cuartos_por_confirmar:
        avisos.append(_cuantos(cuartos_por_confirmar, "cuarto sin confirmar: va sin nombre.", "cuartos sin confirmar: van sin nombre."))
    if artefactos_sin_validar:
        avisos.append(_cuantos(artefactos_sin_validar, "artefacto sin validar.", "artefactos sin validar."))
    if trazos_por_revisar:
        avisos.append(_cuantos(trazos_por_revisar, "trazo por revisar", "trazos por revisar") + " contra la versión nueva de la hoja.")
    if muros_en_diagonal:
        avisos.append(_cuantos(muros_en_diagonal, "muro en diagonal", "muros en diagonal") + ": sin eje.")
    return avisos


def sin_capturar(
    *, muros_sin_artefacto: int, muros_sin_altura: int, castillos_sin_altura: int, prototipo: bool, nivel: bool, cota: bool, norte: bool, cuartos: bool,
    secciones_sin_datos: Sequence[str] = (),
) -> list[str]:
    """Los datos que la lámina no puede decir porque nadie los ha capturado, con las palabras de la obra."""
    faltan = []
    if muros_sin_artefacto:
        faltan.append("artefacto de " + _cuantos(muros_sin_artefacto, "muro", "muros"))
    if muros_sin_altura:
        faltan.append("altura de " + _cuantos(muros_sin_altura, "muro", "muros"))
    if castillos_sin_altura:
        faltan.append("altura de " + _cuantos(castillos_sin_altura, "castillo", "castillos"))
    faltan.extend(f"sección de {c}" for c in secciones_sin_datos)
    if not cuartos:
        faltan.append("cuartos")
    if not prototipo:
        faltan.append("prototipo")
    if not nivel:
        faltan.append("nivel de la hoja")
    elif not cota:
        faltan.append("cota del piso terminado")
    if not norte:
        faltan.append("norte")
    return faltan
