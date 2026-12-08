"""Los castillos de la red de muros (fase 2.2 del reordenamiento del Cuantificador, modelo D-659 §6, §11, §12 y §15).

Un **castillo** ya no es una fila de vano ni una estimación de la plantilla: es una fila propia colgada de la red. Cuelga **de un nodo** (el extremo libre, la esquina, la T, el
cruce) o **de un tramo a una distancia** de su nodo inicial. Quien cuantifica lo mueve, lo agrega o lo quita uno por uno; los demás los coloca el sistema **por reglas**,
que se ajustan según el estructural:

- `extremos`, `esquinas`, `tes` y `cruces`: un castillo en cada nodo de ese tipo (un nodo de paso, donde el mismo muro sigue en línea recta, no lleva; las uniones en Y o de
  cinco tramos o más siguen la regla de los cruces).
- `separacion_max_m`: a lo largo de cada tramo, entre dos castillos consecutivos (o entre un castillo y el extremo del tramo) no hay más de esta distancia; si la hay, se agregan
  los que hagan falta, a partes iguales. Sin valor, la regla está apagada.
- `jambas` (apagada por defecto): un castillo a cada lado de cada vano del tramo (con la regla de la hoja) o solo de los vanos que las piden (su tipo de vano o ellos mismos, fase 2.3).
  La separación máxima no pone castillos dentro de un vano: lo trata como un hueco.

**El resultado es determinista**: la misma red, las mismas reglas y los mismos castillos guardados dan siempre lo mismo. Cada castillo que pone una regla trae una **clave**
(`nodo:<id>`, `jamba:<vano>:<lado>`, `sep:<tramo>:<n>`) que lo identifica entre un cálculo y el siguiente: así **lo manual sobrevive al recalcular**:

- el que la regla puso y nadie tocó se rehace (si cambió la red, se mueve, aparece o desaparece);
- el que se **movió** (`movido`) se queda donde lo dejaron;
- el que se **quitó** (`suprimido`) no vuelve a aparecer (queda anotado, para poder restaurarlo);
- el **manual** (`origen = 'manual'`) nunca lo toca una regla.

**Un castillo resta su ancho del largo del muro** (la mampostería no lo incluye; el castillo se paga aparte con su concepto). Para que ese descuento conviva con el recorte de la
red (`red_de_muros`: el muro que llega recorta medio grosor del que pasa) sin restar dos veces, **cada castillo se carga a UN solo tramo** (`tramo_de_cargo`): el suyo si cuelga de un
tramo; si cuelga de un nodo, el tramo de la línea que pasa por él (la que se mide completa hasta el eje del nodo; a igual línea, el trazado primero), o el único que llega a un
extremo libre. Los tramos que llegan ya recortaron la intersección y no vuelven a restar el castillo.

Funciones puras, sin base de datos, sin PostGIS, sin FastAPI.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from enum import StrEnum
from itertools import pairwise

from obractrl.domain.cuantificacion.red_de_muros import (
    ErrorDeRedDeMuros,
    RedDeMuros,
    TipoDeNodo,
    Tramo,
)

__all__ = [
    "ELEMENTO_POR_DEFECTO",
    "ORIGEN_MANUAL",
    "ORIGEN_REGLA",
    "CastilloDeRegla",
    "CastilloGuardado",
    "ErrorDeCastillo",
    "PuntoDeCorte",
    "Reconciliacion",
    "ReglaDeCastillo",
    "ReglasDeCastillos",
    "VanoParaJamba",
    "apoyos_de_tramo",
    "partir_logicos",
    "punto_de_corte",
    "reconciliar",
    "repartir_al_partir",
    "tramo_de_cargo",
]

ORIGEN_REGLA = "regla"
ORIGEN_MANUAL = "manual"
ELEMENTO_POR_DEFECTO = "K-1"
"""El castillo con que las reglas colocan si la hoja no dice otro (la clave del elemento en la biblioteca)."""
SEPARACION_MINIMA_M = Decimal("0.30")
"""La separación máxima no baja de esto: con menos, los castillos se encimarían."""
_MILI = Decimal("0.001")
_EPS = Decimal("0.0005")


class ErrorDeCastillo(ErrorDeRedDeMuros):
    """Un castillo o una regla que la red no admite."""


class ReglaDeCastillo(StrEnum):
    EXTREMO = "extremo"
    ESQUINA = "esquina"
    TE = "te"
    CRUCE = "cruce"
    UNION = "union"
    SEPARACION = "separacion"
    JAMBA = "jamba"


@dataclass(frozen=True, slots=True)
class ReglasDeCastillos:
    """Las reglas de colocación de una hoja (ajustables según el estructural)."""

    extremos: bool = True
    esquinas: bool = True
    tes: bool = True
    cruces: bool = True
    jambas: bool = False
    separacion_max_m: Decimal | None = None
    elemento_ref: str = ELEMENTO_POR_DEFECTO

    def validar(self) -> None:
        if self.separacion_max_m is not None and self.separacion_max_m < SEPARACION_MINIMA_M:
            raise ErrorDeCastillo(f"La separación máxima entre castillos es de al menos {SEPARACION_MINIMA_M:g} m.")
        if not self.elemento_ref.strip():
            raise ErrorDeCastillo("Las reglas colocan un castillo de la biblioteca: falta su clave.")

    def del_nodo(self, tipo: TipoDeNodo) -> ReglaDeCastillo | None:
        """La regla que pone un castillo en un nodo de este tipo, si está activa."""
        if tipo is TipoDeNodo.EXTREMO:
            return ReglaDeCastillo.EXTREMO if self.extremos else None
        if tipo is TipoDeNodo.ESQUINA:
            return ReglaDeCastillo.ESQUINA if self.esquinas else None
        if tipo is TipoDeNodo.TE:
            return ReglaDeCastillo.TE if self.tes else None
        if tipo is TipoDeNodo.CRUCE:
            return ReglaDeCastillo.CRUCE if self.cruces else None
        if tipo is TipoDeNodo.UNION:
            return ReglaDeCastillo.UNION if self.cruces else None
        return None  # un nodo de paso (el mismo muro, partido) no lleva castillo por regla


@dataclass(frozen=True, slots=True)
class CastilloGuardado:
    """Un castillo tal como está guardado."""

    id: str
    ancho_m: Decimal
    origen: str
    clave: str | None = None
    suprimido: bool = False
    movido: bool = False
    nodo_id: str | None = None
    tramo_id: str | None = None
    distancia_m: Decimal | None = None
    regla: str | None = None


@dataclass(frozen=True, slots=True)
class CastilloDeRegla:
    """Lo que una regla coloca: dónde (en un nodo, o a una distancia de un tramo) y con qué clave."""

    clave: str
    regla: ReglaDeCastillo
    nodo_id: str | None = None
    tramo_id: str | None = None
    distancia_m: Decimal | None = None
    vano_id: str | None = None
    lado: int | None = None


@dataclass(frozen=True, slots=True)
class VanoParaJamba:
    """Un vano de un tramo (su centro a `posicion_m` desde el nodo inicial): el punto de enganche de las jambas (fase 2.3). `con_jambas` es si ESE vano las lleva (por su tipo o por
    él mismo); además, la regla `jambas` de la hoja las pone en todos. Todo vano es, también, un hueco donde la regla de separación no pone castillos."""

    id: str
    tramo_id: str
    posicion_m: Decimal
    ancho_m: Decimal
    con_jambas: bool = False


@dataclass
class Reconciliacion:
    """Qué hacer con lo guardado para que quede como dicen las reglas, sin tocar lo manual."""

    crear: list[CastilloDeRegla] = field(default_factory=list)
    mover: list[tuple[str, CastilloDeRegla]] = field(default_factory=list)
    """(id guardado, dónde lo pone ahora la regla): castillos de regla que nadie tocó y cuya red cambió."""
    borrar: list[str] = field(default_factory=list)
    """Castillos de regla sin tocar cuya regla ya no los pone, o anotados como quitados cuya regla ya no existe."""
    recortar: list[tuple[str, Decimal]] = field(default_factory=list)
    """(id, distancia) castillos sobre un tramo que se acortó: quedan en su extremo."""
    reclasificar: list[tuple[str, str]] = field(default_factory=list)
    """(id, regla) castillos de regla cuyo nodo cambió de tipo (un extremo que se volvió esquina): conservan su clave y su estado, solo cambia qué regla los pone."""


def _q(valor: Decimal) -> Decimal:
    return valor.quantize(_MILI, ROUND_HALF_UP)


def _donde(c: CastilloDeRegla) -> tuple[str | None, str | None, Decimal | None]:
    return (c.nodo_id, c.tramo_id, c.distancia_m)


def _donde_guardado(c: CastilloGuardado) -> tuple[str | None, str | None, Decimal | None]:
    return (c.nodo_id, c.tramo_id, c.distancia_m)


def tramo_de_cargo(red: RedDeMuros, *, nodo_id: str | None = None, tramo_id: str | None = None) -> str | None:
    """El tramo al que se carga un castillo (el que pierde su ancho de su largo): el suyo si cuelga de un tramo; si cuelga de un nodo, el de la línea que pasa por él (a
    igual línea, el trazado primero) o el único que llega. `None` si el nodo o el tramo ya no existen."""
    if tramo_id is not None:
        return tramo_id if tramo_id in red.tramos else None
    if nodo_id is None or nodo_id not in red.nodos:
        return None
    tramos = red.tramos_en(nodo_id)
    if not tramos:
        return None
    if len(tramos) == 1:
        return tramos[0].id
    return min(red.linea_que_pasa(nodo_id), key=lambda t: (t.orden, t.id)).id


def apoyos_de_tramo(red: RedDeMuros, tramo_id: str, castillos: Iterable[CastilloGuardado], escala: float) -> list[tuple[Decimal, Decimal]]:
    """Los castillos que apoyan la cadena CE2 de un tramo (`cadenas_del_muro.apoyos_de_castillos`): `(centro_m, ancho_m)` de los que cuelgan del tramo (a su distancia) y de
    los de sus dos nodos (en 0 y en el largo del tramo), sin los quitados. Ordenados por posición."""
    tramo = red.tramos.get(tramo_id)
    if tramo is None:
        return []
    largo = _largo(red, tramo, escala)
    apoyos: set[tuple[Decimal, Decimal]] = set()
    for c in castillos:
        if c.suprimido:
            continue
        if c.tramo_id == tramo_id and c.distancia_m is not None:
            apoyos.add((c.distancia_m, c.ancho_m))
        elif c.nodo_id == tramo.nodo_ini:
            apoyos.add((Decimal(0), c.ancho_m))
        elif c.nodo_id == tramo.nodo_fin:
            apoyos.add((largo, c.ancho_m))
    return sorted(apoyos)


def _largo(red: RedDeMuros, tramo: Tramo, escala: float) -> Decimal:
    return _q(Decimal(str(red.largo_m(tramo, escala))))


def reconciliar(
    red: RedDeMuros,
    reglas: ReglasDeCastillos,
    guardados: Sequence[CastilloGuardado],
    *,
    escala: float,
    ancho_m: Decimal,
    vanos: Sequence[VanoParaJamba] = (),
) -> Reconciliacion:
    """Lo que hay que hacer con los castillos guardados de una hoja para que cumplan las reglas. `ancho_m` es lo que mide a lo largo del muro el castillo de las reglas."""
    reglas.validar()
    por_clave = {c.clave: c for c in guardados if c.clave}
    deseados: dict[str, CastilloDeRegla] = {}
    # 1 · Nodos.
    for nodo_id in sorted(red.nodos):
        regla = reglas.del_nodo(red.tipo_de_nodo(nodo_id)) if red.grado(nodo_id) else None
        if regla is not None:
            clave = f"nodo:{nodo_id}"
            deseados[clave] = CastilloDeRegla(clave, regla, nodo_id=nodo_id)
    # 2 · Jambas (fase 2.3): a cada lado del vano que las pide (o de todos, con la regla de la hoja), sin salirse del tramo, sin encimarse con el castillo de un extremo ni con otro vano.
    huecos: dict[str, list[tuple[Decimal, Decimal]]] = {}
    for v in vanos:
        huecos.setdefault(v.tramo_id, []).append((v.posicion_m - v.ancho_m / 2, v.posicion_m + v.ancho_m / 2))
    for v in sorted(vanos, key=lambda v: v.id):
        if not (reglas.jambas or v.con_jambas):
            continue
        tramo = red.tramos.get(v.tramo_id)
        if tramo is None:
            continue
        largo = _largo(red, tramo, escala)
        for lado in (-1, 1):
            d = _q(v.posicion_m + lado * (v.ancho_m / 2 + ancho_m / 2))
            if d - ancho_m / 2 < -_EPS or d + ancho_m / 2 > largo + _EPS:
                continue
            encima = any(
                f"nodo:{n}" in deseados and abs(d - donde) < ancho_m - _EPS
                for n, donde in ((tramo.nodo_ini, Decimal(0)), (tramo.nodo_fin, largo))
            )
            en_otro_vano = any(a + _EPS < d + ancho_m / 2 and d - ancho_m / 2 < b - _EPS for a, b in huecos.get(v.tramo_id, ()))
            if encima or en_otro_vano:
                continue
            clave = f"jamba:{v.id}:{lado}"
            deseados[clave] = CastilloDeRegla(clave, ReglaDeCastillo.JAMBA, tramo_id=tramo.id, distancia_m=d, vano_id=v.id, lado=lado)

    def efectivo(clave: str, regla: CastilloDeRegla) -> tuple[bool, tuple[str | None, str | None, Decimal | None]]:
        """(cuenta, dónde): lo guardado manda si se movió; si se quitó, no cuenta; si no hay nada guardado o está sin tocar, manda la regla."""
        g = por_clave.get(clave)
        if g is None or (not g.movido and not g.suprimido):
            return True, _donde(regla)
        if g.suprimido:
            return False, _donde(regla)
        return True, _donde_guardado(g)

    # 3 · Separación máxima, tramo por tramo: los anclajes son los extremos del tramo y todo castillo que ya cuelga de él (jambas, movidos, manuales); los que la propia regla
    # genera no son anclajes (así quitar o mover uno no cambia a los demás).
    anclajes: dict[str, set[Decimal]] = {t.id: {Decimal(0), _largo(red, t, escala)} for t in red.tramos.values()}
    for clave, regla in deseados.items():
        cuenta, (_, tramo_id, d) = efectivo(clave, regla)
        if cuenta and tramo_id in anclajes and d is not None:
            anclajes[tramo_id].add(d)
    for g in guardados:
        es_ancla = g.origen == ORIGEN_MANUAL or (g.movido and g.clave not in deseados)
        if g.tramo_id in anclajes and g.distancia_m is not None and not g.suprimido and es_ancla and not (g.clave or "").startswith("sep:"):
            anclajes[g.tramo_id].add(g.distancia_m)
    if reglas.separacion_max_m is not None:
        sep = reglas.separacion_max_m
        for tramo in sorted(red.tramos.values(), key=lambda t: (t.orden, t.id)):
            vacios = huecos.get(tramo.id, [])
            puntos = sorted(anclajes[tramo.id])
            n = 0
            for a, b in pairwise(puntos):
                hueco = b - a
                if hueco <= sep:
                    continue
                faltan = int((hueco / sep).to_integral_value(ROUND_CEILING)) - 1
                for j in range(1, faltan + 1):
                    n += 1
                    donde = _q(a + hueco * j / (faltan + 1))
                    # Un castillo de separación no cae dentro de un vano (el vano manda: ahí no hay muro); el número `n` se conserva para no mover la clave de los demás.
                    if any(va + _EPS < donde + ancho_m / 2 and donde - ancho_m / 2 < vb - _EPS for va, vb in vacios):
                        continue
                    clave = f"sep:{tramo.id}:{n}"
                    deseados[clave] = CastilloDeRegla(clave, ReglaDeCastillo.SEPARACION, tramo_id=tramo.id, distancia_m=donde)

    resultado = Reconciliacion()
    for clave in sorted(deseados):
        regla = deseados[clave]
        g = por_clave.get(clave)
        if g is None:
            resultado.crear.append(regla)
        elif g.regla is not None and g.regla != regla.regla.value:
            resultado.reclasificar.append((g.id, regla.regla.value))
        if g is not None and not g.movido and not g.suprimido and _donde_guardado(g) != _donde(regla):
            resultado.mover.append((g.id, regla))
    for g in guardados:
        if g.origen == ORIGEN_REGLA and g.clave not in deseados and not g.movido:
            resultado.borrar.append(g.id)
    # Un castillo manual o movido sobre un tramo que se acortó no se sale de él.
    for g in guardados:
        if g.tramo_id in red.tramos and g.distancia_m is not None and not g.suprimido and g.id not in resultado.borrar:
            largo = _largo(red, red.tramos[g.tramo_id], escala)
            if g.distancia_m > largo + _EPS and (g.origen == ORIGEN_MANUAL or g.movido):
                resultado.recortar.append((g.id, largo))
    return resultado


# ── Partir un tramo ─────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class PuntoDeCorte:
    x: float
    y: float
    largo_m: float
    distancia_m: Decimal


def punto_de_corte(red: RedDeMuros, tramo_id: str, distancia_m: Decimal, escala: float, *, minimo_m: float) -> PuntoDeCorte:
    """El punto del plano donde cae un corte a `distancia_m` del nodo inicial del tramo. Cada mitad mide al menos `minimo_m` (el largo mínimo de un tramo)."""
    tramo = red.tramos.get(tramo_id)
    if tramo is None:
        raise ErrorDeCastillo("Ese tramo no está en la red de la hoja.")
    largo = red.largo_m(tramo, escala)
    d = float(distancia_m)
    if not math.isfinite(d) or d < minimo_m - 1e-9 or d > largo - minimo_m + 1e-9:
        raise ErrorDeCastillo(f"El corte cae a {d:g} m de un tramo de {largo:g} m: cada mitad debe medir al menos {minimo_m * 100:g} cm.")
    a, b = red.nodos[tramo.nodo_ini], red.nodos[tramo.nodo_fin]
    f = d / largo
    return PuntoDeCorte(a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f, largo, _q(distancia_m))


def repartir_al_partir(castillos: Iterable[CastilloGuardado], corte_m: Decimal) -> tuple[list[tuple[str, Decimal]], list[tuple[str, Decimal]], list[str]]:
    """De los castillos que cuelgan del tramo que se parte: `(quedan, pasan, quitar)`. Los que están antes del corte se quedan en el primer tramo con la misma distancia; los que
    están desde el corte pasan al segundo con la distancia desde el corte; los quitados por la regla de separación (`suprimido`) se borran: su clave ya no significa nada."""
    quedan: list[tuple[str, Decimal]] = []
    pasan: list[tuple[str, Decimal]] = []
    quitar: list[str] = []
    for c in castillos:
        if c.suprimido:
            quitar.append(c.id)
        elif c.distancia_m is None:
            continue
        elif c.distancia_m < corte_m:
            quedan.append((c.id, c.distancia_m))
        else:
            pasan.append((c.id, _q(c.distancia_m - corte_m)))
    return quedan, pasan, quitar


def partir_logicos(tramos: Sequence[Mapping[str, object]], corte_m: Decimal) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Parte los tramos lógicos de un enlace (`conversion.tramos`, por zona de losa: `desde_m`, `hasta_m`, `alt` o `partes`, `alt_fin`) en el corte: los de antes, y los de después
    medidos desde el corte. Un tramo lógico que cruza el corte se corta; si es inclinado (`alt_fin`), la altura en el corte se interpola."""
    antes: list[dict[str, object]] = []
    despues: list[dict[str, object]] = []
    corte = float(corte_m)
    for t in tramos:
        desde, hasta = float(t["desde_m"]), float(t["hasta_m"])  # type: ignore[arg-type]
        alt_ini = t.get("alt")
        alt_fin = t.get("alt_fin")
        if desde < corte:
            fila = dict(t)
            fila["hasta_m"] = min(hasta, corte)
            if alt_fin not in (None, "") and alt_ini not in (None, "") and hasta > corte:
                fila["alt_fin"] = float(alt_ini) + (float(alt_fin) - float(alt_ini)) * (corte - desde) / (hasta - desde)  # type: ignore[arg-type]
            antes.append(fila)
        if hasta > corte:
            fila = dict(t)
            fila["desde_m"] = max(desde, corte) - corte
            fila["hasta_m"] = hasta - corte
            if alt_fin not in (None, "") and alt_ini not in (None, "") and desde < corte:
                fila["alt"] = float(alt_ini) + (float(alt_fin) - float(alt_ini)) * (corte - desde) / (hasta - desde)  # type: ignore[arg-type]
            despues.append(fila)
    return antes, despues
