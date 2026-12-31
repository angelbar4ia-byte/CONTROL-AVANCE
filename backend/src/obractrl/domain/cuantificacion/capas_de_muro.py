"""Qué mide cada capa de acabado en un muro (0224, A1e): a qué da cada pedazo de cara, sus bandas de altura, lo que se le quita y su partida.

**Las caras.** Cada lado de un muro (``a``: a la izquierda del sentido de dibujo; ``b``: a la derecha) corre a paño por los intervalos que da la red
(`recintos.caras_a_pano`, en metros sobre el eje) y sube desde la base del muro hasta su altura. Ese rectángulo (un trapecio bajo una losa
inclinada) se parte en **pedazos** según a qué da: de piso a techo de la losa de ese lado es interior de su nivel; encima, del nivel que arranca
en ella y contiene esa altura; si no hay, fachada. Un lado sin losa es fachada (salvo que haya un vacío dibujado).

**El canto de la losa se aplana donde se ve.** El de la losa que cierra el muro se ve desde fuera (un lado sin losa) y desde el lado cuyo techo queda
más bajo que esa losa: esa cara sube hasta su cara superior. Con techos iguales la losa sigue de largo. En un vacío dibujado también se ve el de la
losa de abajo sobre la que arranca el muro. Donde hay losa de los dos lados del canto (pegado al muro, donde arranca el nivel de arriba) no lleva
acabado.

**La banda** de cada concepto se mide desde el piso de su nivel por dentro y desde la calle por fuera. A cada pedazo se le quita la **unión** de
los huecos que lo tocan; el azulejo y los revestimientos solo se quitan a las capas que no siguen debajo de ellos.

Las distancias van en metros y las cotas sobre el piso terminado de PB. Funciones puras, sin base de datos.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from itertools import pairwise
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.capas_de_acabado import LADOS_DE_MURO
from obractrl.domain.cuantificacion.muro_ubicacion import caras_de_ubicacion
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Lugar,
    Partida,
    partida_entre,
)

__all__ = [
    "Hueco",
    "LadoDelTramo",
    "NivelDeCara",
    "Pedazo",
    "TramoDelMuro",
    "area_de_la_banda",
    "capas_que_aplican",
    "cara_en_la_base",
    "caras_del_hueco",
    "caras_del_hueco_por_lado",
    "caras_por_ubicacion",
    "intervalos_frente_a",
    "partida_de_capa",
    "pedazos_del_muro",
]

_TOCA_M = 0.05
"""Lo menos que un vano tiene que entrar en una cara, a lo largo y a lo alto, para que se diga que da a ella. Las losas se dibujan a mano: que asome unos
centímetros de la suya no lo cambia de cara."""
_EPS = 1e-6
_AL_TECHO_M = 0.02
"""Un muro cuya altura queda a esto del techo de una losa llega a ella."""
_LEJOS = 1e6


@dataclass(frozen=True)
class NivelDeCara:
    """Lo que de un nivel (una losa) decide a qué da una cara."""

    id: str
    planta_id: str
    piso_m: float
    techo_m: float | None
    """``None`` = sin techo (la azotea)."""
    cara_superior_m: float | None
    arranca_en: tuple[str, ...] = ()


@dataclass(frozen=True)
class LadoDelTramo:
    """Lo que hay a un lado de un tramo del muro: la losa que lo cubre o un vacío dibujado."""

    nivel_id: str | None = None
    vacio: bool = False
    piso_de_abajo_m: float | None = None
    """Con vacío: el piso de la planta de abajo, desde donde se mide su banda."""
    suelo_m: float = 0.0
    """La calle de ese lado: la cota del punto de nivel exterior o 0.00."""
    suelo_propio: bool = False
    """``suelo_m`` es el del punto de nivel exterior de ESTE lado (si no, es el del otro lado o 0.00)."""
    canto_m: float = 0.0
    """El espesor de la losa que cubre este lado: lo que la cara de fuera del otro lado sube de más."""
    techo_m: float | None = None


@dataclass(frozen=True)
class TramoDelMuro:
    desde_m: float
    hasta_m: float
    base_m: float
    alto_m: float
    """La altura sobre la base; al inicio del tramo si ``alto_fin_m`` no es nulo."""
    a: LadoDelTramo
    b: LadoDelTramo
    alto_fin_m: float | None = None


@dataclass(frozen=True)
class Pedazo:
    """Un pedazo de una cara: de ``s0`` a ``s1`` sobre el eje, desde ``z0`` hasta una altura que va de ``tope0`` a ``tope1``."""

    lado: str
    cara: str
    planta_id: str | None
    piso_m: float
    """Desde donde se miden las bandas: el piso de su nivel o la calle."""
    s0: float
    s1: float
    z0: float
    tope0: float
    tope1: float
    base_m: float
    """La base del muro en ese tramo."""
    nivel_id: str | None = None

    def tope(self, s: float) -> float:
        if self.s1 - self.s0 < _EPS:
            return self.tope0
        return self.tope0 + (self.tope1 - self.tope0) * (s - self.s0) / (self.s1 - self.s0)


@dataclass(frozen=True)
class Hueco:
    """Un rectángulo de la cara que no lleva capa. ``solo_encima`` es azulejo o revestimiento: solo se quita a las capas que no siguen debajo."""

    s0: float
    s1: float
    z0: float
    z1: float
    lado: str | None = None
    """``None`` = las dos caras (una puerta o una ventana)."""
    solo_encima: bool = False


def caras_por_ubicacion(ubicacion: str, partes: Sequence[Mapping[str, Any]] = ()) -> dict[str, str]:
    """La cara (``interior`` o ``fachada``) de cada lado de un muro cuando no hay losas dibujadas que lo digan: la que fija la ubicación del
    artefacto. Las partes con caras propias mandan sobre la ubicación. Un pretil lleva la cara A hacia la azotea (lista interior) y la B hacia
    fuera; una barda, las dos de fachada; sin nada que lo diga (personalizada sin caras), las dos interiores."""
    base: tuple[str, str]
    if ubicacion == "pretil":
        base = ("interior", "exterior")
    else:
        base = caras_de_ubicacion(ubicacion) or ("interior", "interior")
    salida: dict[str, str] = {}
    for lado, por_defecto in zip(LADOS_DE_MURO, base, strict=True):
        propia = next((p.get(f"cara_{lado}") for p in partes if p.get("rol") in (None, "cuerpo") and p.get(f"cara_{lado}")), None)
        valor = propia if propia and ubicacion != "pretil" else por_defecto
        salida[lado] = "fachada" if valor == "exterior" else "interior"
    return salida


def intervalos_frente_a(
    anillos: Sequence[Sequence[tuple[float, float]]], a: tuple[float, float], b: tuple[float, float], desplazamiento: float, *, tolerancia: float = 0.02
) -> list[tuple[float, float]]:
    """Por dónde da un cuarto a la cara de un muro: los intervalos sobre el eje (desde ``a``) que cubren las aristas de su contorno a paño
    (``anillos``) que corren sobre esa cara. ``desplazamiento`` es la distancia de la cara al eje, positiva a la izquierda del sentido de ``a`` a
    ``b`` (con la Y hacia abajo), negativa a la derecha. Todo en las mismas unidades."""
    largo = math.hypot(b[0] - a[0], b[1] - a[1])
    if largo <= _EPS:
        return []
    ux, uy = (b[0] - a[0]) / largo, (b[1] - a[1]) / largo
    salida: list[tuple[float, float]] = []
    for anillo in anillos:
        for i, p in enumerate(anillo):
            q = anillo[(i + 1) % len(anillo)]
            h = [(x[0] - a[0]) * uy - (x[1] - a[1]) * ux for x in (p, q)]
            if any(abs(v - desplazamiento) > tolerancia for v in h):
                continue
            s0, s1 = sorted((x[0] - a[0]) * ux + (x[1] - a[1]) * uy for x in (p, q))
            if s1 - s0 > tolerancia:
                salida.append((s0, s1))
    return sorted(salida)


def _nivel_que_sigue(nivel: NivelDeCara, desde: float, niveles: Mapping[str, NivelDeCara]) -> NivelDeCara | None:
    """El nivel que arranca en la losa de ``nivel`` y contiene la altura ``desde`` (la cara superior de esa losa)."""
    candidatos = [
        m for m in niveles.values() if nivel.id in m.arranca_en and m.techo_m is not None and m.piso_m <= desde + _AL_TECHO_M and m.techo_m > desde + _EPS
    ]
    return min(candidatos, key=lambda m: (-m.piso_m, m.id), default=None)


def _del_lado(
    lado: str,
    tramo: TramoDelMuro,
    s0: float,
    s1: float,
    tope0: float,
    tope1: float,
    niveles: Mapping[str, NivelDeCara],
    planta_hoja: str | None,
) -> list[Pedazo]:
    propio, otro = (tramo.a, tramo.b) if lado == "a" else (tramo.b, tramo.a)
    base = tramo.base_m
    inclinado = tramo.alto_fin_m is not None
    comun = partial(Pedazo, lado=lado, s0=s0, s1=s1, base_m=base)
    abajo = propio.piso_de_abajo_m if propio.piso_de_abajo_m is not None else base
    if propio.vacio and niveles.get(propio.nivel_id or "") is not None:
        # El vacío cae sobre una losa conocida: solo el primer pedazo se mide desde el piso de abajo; de su techo arriba, como sin vacío.
        sin_vacio = replace(tramo, a=replace(tramo.a, vacio=False), b=replace(tramo.b, vacio=False))
        pedazos = _del_lado(lado, sin_vacio, s0, s1, tope0, tope1, niveles, planta_hoja)
        # En un vacío también se ve el canto de la losa de abajo: si el muro arranca sobre ella, la cara baja hasta el techo del nivel que la tiene.
        sobre = niveles.get(propio.nivel_id or "")
        assert sobre is not None
        z0 = next(
            (
                n.techo_m
                for n in (niveles.get(i) for i in sobre.arranca_en)
                if n is not None and n.techo_m is not None and n.cara_superior_m is not None and abs(n.cara_superior_m - base) <= _AL_TECHO_M
            ),
            base,
        )
        return [replace(p, piso_m=abajo, planta_id=planta_hoja, z0=z0) if i == 0 else p for i, p in enumerate(pedazos)]
    if propio.vacio:
        piso = abajo
        return [comun(cara="interior", planta_id=planta_hoja, piso_m=piso, z0=base, tope0=tope0, tope1=tope1)]
    nivel = niveles.get(propio.nivel_id or "")
    llega = otro.techo_m is not None and (inclinado or abs(max(tope0, tope1) - otro.techo_m) <= _AL_TECHO_M)
    if nivel is None:
        # La cara de fuera sube con el canto de la losa que el muro alcanza.
        canto = otro.canto_m if llega else 0.0
        # En la planta más baja (sin niveles de otra planta debajo), un lado con su propio punto de nivel arranca en él, esté más abajo o más
        # arriba del piso (como «Fachada por bandas», D-656); sin punto propio, en la base del muro.
        z0 = propio.suelo_m if propio.suelo_propio and abs(abajo - base) <= _AL_TECHO_M else base
        return [comun(cara="fachada", planta_id=planta_hoja, piso_m=propio.suelo_m, z0=z0, tope0=tope0 + canto, tope1=tope1 + canto)]
    if inclinado:
        return [comun(cara="interior", planta_id=nivel.planta_id, piso_m=nivel.piso_m, z0=base, tope0=tope0, tope1=tope1, nivel_id=nivel.id)]
    salida: list[Pedazo] = []
    tope = tope0
    if llega and nivel.techo_m is not None and otro.techo_m is not None and nivel.techo_m < otro.techo_m - _AL_TECHO_M:
        tope += otro.canto_m  # desde este lado, más bajo, se ve el canto de la losa que cierra el muro: se aplana
    z = base
    actual: NivelDeCara | None = nivel
    vistos: set[str] = set()
    while z < tope - _EPS:
        if actual is None:
            salida.append(comun(cara="fachada", planta_id=planta_hoja, piso_m=propio.suelo_m, z0=z, tope0=tope, tope1=tope))
            break
        vistos.add(actual.id)
        hasta = tope if actual.techo_m is None else min(tope, actual.techo_m)
        if hasta > z + _EPS:
            salida.append(
                comun(cara="interior", planta_id=actual.planta_id, piso_m=actual.piso_m, z0=z, tope0=hasta, tope1=hasta, nivel_id=actual.id)
            )
            z = hasta
        if z >= tope - _EPS or actual.techo_m is None:
            break
        losa = actual.cara_superior_m if actual.cara_superior_m is not None else actual.techo_m
        sigue = _nivel_que_sigue(actual, max(losa, z), niveles)
        if sigue is not None and sigue.id in vistos:
            sigue = None
        z = min(tope, max(z, losa, sigue.piso_m if sigue is not None else losa))  # el canto de la losa pegado al muro no lleva acabado
        actual = sigue
    return salida


def pedazos_del_muro(
    tramos: Sequence[TramoDelMuro],
    intervalos: Mapping[str, Sequence[tuple[float, float]]],
    niveles: Mapping[str, NivelDeCara],
    *,
    planta_hoja: str | None = None,
    por_ubicacion: Mapping[str, str] | None = None,
    cara_a_mano: Mapping[str, str | None] | None = None,
) -> list[Pedazo]:
    """Los pedazos de las dos caras. ``intervalos`` dice por dónde corre cada cara sobre el eje; el primer y el último tramo se alargan hasta donde
    llegue la cara (por fuera de una esquina pasa del eje). ``por_ubicacion`` (hoja sin losas, o un pretil) fija la cara de cada lado sin mirar
    losas. ``cara_a_mano`` manda sobre todo: el lado entero es de esa cara."""
    salida: list[Pedazo] = []
    n = len(tramos)
    for lado in LADOS_DE_MURO:
        for x0, x1 in intervalos.get(lado, ()):
            for i, t in enumerate(tramos):
                desde = -_LEJOS if i == 0 else t.desde_m
                hasta = _LEJOS if i == n - 1 else t.hasta_m
                s0, s1 = max(x0, desde), min(x1, hasta)
                if s1 - s0 <= _EPS:
                    continue
                largo = t.hasta_m - t.desde_m
                pendiente = (t.alto_fin_m - t.alto_m) / largo if t.alto_fin_m is not None and largo > _EPS else 0.0
                tope0 = t.base_m + t.alto_m + pendiente * (s0 - t.desde_m)
                tope1 = t.base_m + t.alto_m + pendiente * (s1 - t.desde_m)
                if por_ubicacion is not None:
                    cara = por_ubicacion[lado]
                    propio = t.a if lado == "a" else t.b
                    nivel = niveles.get(propio.nivel_id or "")
                    piso = (nivel.piso_m if nivel else t.base_m) if cara == "interior" else propio.suelo_m
                    pedazos = [
                        Pedazo(
                            lado=lado, cara=cara, planta_id=nivel.planta_id if nivel else planta_hoja, piso_m=piso, s0=s0, s1=s1, z0=t.base_m,
                            tope0=tope0, tope1=tope1, base_m=t.base_m, nivel_id=nivel.id if nivel else None,
                        )
                    ]
                else:
                    pedazos = _del_lado(lado, t, s0, s1, tope0, tope1, niveles, planta_hoja)
                mano = (cara_a_mano or {}).get(lado)
                if mano is not None:
                    pedazos = [_con_la_cara(p, mano, t, niveles, planta_hoja) for p in pedazos]
                salida.extend(pedazos)
    return salida


def _con_la_cara(p: Pedazo, cara: str, t: TramoDelMuro, niveles: Mapping[str, NivelDeCara], planta_hoja: str | None) -> Pedazo:
    """El pedazo con la cara que se puso a mano: cambia la lista y desde dónde se mide su banda."""
    if cara == p.cara:
        return p
    propio = t.a if p.lado == "a" else t.b
    if cara == "fachada":
        return replace(p, cara=cara, piso_m=propio.suelo_m, planta_id=planta_hoja, nivel_id=None)
    nivel = niveles.get(propio.nivel_id or "")
    return replace(p, cara=cara, piso_m=nivel.piso_m if nivel else p.base_m, planta_id=nivel.planta_id if nivel else planta_hoja, nivel_id=nivel.id if nivel else None)


def cara_en_la_base(pedazos: Sequence[Pedazo], lado: str) -> str | None:
    """La cara que un lado tiene en su base: la que ocupa más largo al pie del muro."""
    largos: dict[str, float] = {}
    for p in pedazos:
        if p.lado == lado and p.z0 <= max(p.base_m, p.piso_m) + _EPS:  # con el terreno arriba, la cara empieza en la calle
            largos[p.cara] = largos.get(p.cara, 0.0) + p.s1 - p.s0
    return max(sorted(largos), key=lambda c: largos[c], default=None)


def caras_del_hueco(pedazos: Sequence[Pedazo], s0: float, s1: float, z0: float, z1: float) -> frozenset[str]:
    """A qué da una puerta o ventana (A3): las caras de los pedazos del muro que su rectángulo toca, de los dos lados. Si no toca ninguno (queda arriba del
    muro), las de su tramo a cualquier altura y, si tampoco, las del muro."""
    en_largo = [p for p in pedazos if min(s1, p.s1) - max(s0, p.s0) > _TOCA_M]
    tocadas = {
        p.cara for p in en_largo if min(z1, max(p.tope(max(s0, p.s0)), p.tope(min(s1, p.s1)))) - max(z0, p.z0) > _TOCA_M
    }
    return frozenset(tocadas or {p.cara for p in en_largo} or {p.cara for p in pedazos})


def caras_del_hueco_por_lado(pedazos: Sequence[Pedazo], s0: float, s1: float, z0: float, z1: float) -> dict[str, str | None]:
    """A qué da una puerta o ventana de cada lado del muro (``a``: la izquierda de su línea; ``b``: la derecha), para dibujar su marco y su vuelo. Mira los
    mismos pedazos que :func:`caras_del_hueco`; si de un lado toca las dos caras gana la de más superficie, y con empate (o sin pedazos) no se dice ninguna."""
    salida: dict[str, str | None] = {}
    for lado in LADOS_DE_MURO:
        del_lado = [p for p in pedazos if p.lado == lado]
        en_largo = [p for p in del_lado if min(s1, p.s1) - max(s0, p.s0) > _TOCA_M]
        superficie: dict[str, float] = {}
        for p in en_largo:
            a, b = max(s0, p.s0), min(s1, p.s1)
            if min(z1, max(p.tope(a), p.tope(b))) - max(z0, p.z0) > _TOCA_M:
                alto = max(0.0, min(z1, p.tope((a + b) / 2)) - max(z0, p.z0))
                superficie[p.cara] = superficie.get(p.cara, 0.0) + (b - a) * alto
        if not superficie:  # el hueco queda arriba del muro: las de su tramo a cualquier altura y, si tampoco, las del lado
            for p in en_largo or del_lado:
                largo = min(s1, p.s1) - max(s0, p.s0) if en_largo else p.s1 - p.s0
                superficie[p.cara] = superficie.get(p.cara, 0.0) + largo
        orden = sorted(superficie.items(), key=lambda x: -x[1])
        empate = len(orden) > 1 and orden[0][1] - orden[1][1] <= _EPS
        salida[lado] = None if not orden or empate else orden[0][0]
    return salida


def capas_que_aplican(
    artefacto: Mapping[str, Any] | None, ajuste: Mapping[str, Any] | None, *, cara: str, cara_base: str | None
) -> tuple[list[dict[str, Any]], bool]:
    """``(capas, puestas a mano)`` de un pedazo de cara. La lista puesta a mano vale para la cara para la que se eligió: con la cara fijada a mano,
    todo el lado es de esa cara; sin ella, solo los pedazos de la cara que el lado tiene en su base (los otros siguen con las del artefacto). Si el
    lado dejó de dar a esa cara, la lista no aplica."""
    mano = ajuste or {}
    if mano.get("capas") is not None:
        fijada = mano.get("cara")
        vigente = fijada or cara_base
        # Con la cara fijada a mano la lista vale para todo el lado; sin ella, solo mientras el lado siga dando a la cara para la que se eligió.
        if cara == vigente and (fijada is not None or (mano.get("para") or vigente) == vigente):
            return list(mano["capas"]), True
    return list((artefacto or {}).get(cara) or []), False


# ── Lo que mide ────────────────────────────────────────────────────────────────────────────────────────────


def _restar(lo: float, hi: float, quitar: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    libres: list[tuple[float, float]] = []
    z = lo
    for u, v in sorted(quitar):
        if u > z:
            libres.append((z, min(u, hi)))
        z = max(z, v)
        if z >= hi:
            break
    if z < hi:
        libres.append((z, hi))
    return [(u, v) for u, v in libres if v - u > _EPS]


def area_de_la_banda(p: Pedazo, huecos: Sequence[Hueco], *, desde_m: float = 0.0, hasta_m: float | None = None, sigue_debajo: bool = False) -> float:
    """Los m² de un pedazo dentro de la banda ``desde_m``–``hasta_m`` (sobre su piso), sin la unión de sus huecos. Bajo una losa inclinada la banda se
    integra a lo largo, no con la altura media."""
    lo = p.z0 if desde_m <= 0 else max(p.z0, p.piso_m + desde_m)  # la banda de abajo llega hasta el pie del muro
    hi = max(p.tope0, p.tope1) if hasta_m is None else p.piso_m + hasta_m
    if hi - lo <= _EPS:
        return 0.0
    aplican = [h for h in huecos if h.lado in (None, p.lado) and not (h.solo_encima and sigue_debajo) and h.s1 > p.s0 + _EPS and h.s0 < p.s1 - _EPS]
    cortes = {p.s0, p.s1}
    for h in aplican:
        cortes.update(s for s in (h.s0, h.s1) if p.s0 < s < p.s1)
    if abs(p.tope1 - p.tope0) > _EPS:
        for z in (lo, hi, *(h.z0 for h in aplican), *(h.z1 for h in aplican)):
            f = (z - p.tope0) / (p.tope1 - p.tope0)
            if 0 < f < 1:
                cortes.add(p.s0 + f * (p.s1 - p.s0))
    area = 0.0
    for a, b in pairwise(sorted(cortes)):
        if b - a <= _EPS:
            continue
        medio = (a + b) / 2
        quitar = [(h.z0, h.z1) for h in aplican if h.s0 < medio < h.s1]
        for u, v in _restar(lo, hi, quitar):
            if min(p.tope(medio), v) - u <= 0:
                continue
            area += (b - a) * ((max(0.0, min(p.tope(a), v) - u) + max(0.0, min(p.tope(b), v) - u)) / 2)
    return area


# ── La partida ─────────────────────────────────────────────────────────────────────────────────────────────


def partida_de_capa(
    partidas: Sequence[Partida],
    concepto_id: UUID,
    *,
    elegida: UUID | None = None,
    espacio_id: UUID | None = None,
    fachada: bool = False,
    nombres_de_planta: Sequence[str] = (),
    nivel_de_planta: UUID | None = None,
) -> tuple[Partida | None, list[Partida]]:
    """``(partida, candidatas)`` de un concepto de capa: la regla de `partida_entre` para una cara de muro. Sin partida y con candidatas, hay que elegirla; sin
    ninguna de las dos, el concepto no está en el árbol."""
    lugar = Lugar(
        espacio_id=espacio_id, cara="fachada" if fachada else "interior", nombres_de_planta=tuple(nombres_de_planta), nivel_de_planta=nivel_de_planta,
    )
    return partida_entre([p for p in partidas if p.concepto_id == concepto_id], lugar, elegida)
