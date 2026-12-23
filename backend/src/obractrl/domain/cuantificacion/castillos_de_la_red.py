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
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from enum import StrEnum
from itertools import pairwise

from obractrl.domain.cuantificacion.red_de_muros import (
    ErrorDeRedDeMuros,
    Nodo,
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
    "PlanDeTramo",
    "PuntoDeCorte",
    "Reconciliacion",
    "RedEnMemoria",
    "ReglaDeCastillo",
    "ReglasDeCastillos",
    "VanoParaJamba",
    "apoyos_de_tramo",
    "partir_logicos",
    "plan_del_tramo",
    "punto_de_corte",
    "punto_del_castillo",
    "reconciliar",
    "red_en_memoria",
    "repartir_al_partir",
    "separaciones_excedidas",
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
    tipo_a_mano: bool = False
    """Su tipo lo eligió quien cuantifica: lo conserva aunque el artefacto o la hoja ya no pidan un castillo ahí."""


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
    elemento_ref: str | None = None
    """El tipo de castillo que pone la regla aquí (el del artefacto del tramo, o el de la hoja)."""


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
    tipos: dict[str, str] = field(default_factory=dict)
    """clave → el tipo de castillo (clave del elemento) que ponen las reglas ahí: lo que sigue un castillo de regla mientras su tipo no se haya puesto a mano."""


@dataclass(frozen=True, slots=True)
class PlanDeTramo:
    """Qué castillos pide un tramo de la red. Salen del artefacto del muro (su tipo y su separación) y, sin artefacto, de la regla de la hoja (D-661).

    - `pide`: el tramo pide castillos. Un artefacto sin castillos (el tabique) no los pide: ni en sus nodos ni entre ellos.
    - `nodo_ref`: el tipo que pone en los nodos donde llega (extremo, esquina, T, cruce); `None` = ninguno.
    - `inter_ref` y `inter_sep_m`: el tipo y la separación máxima de los que va poniendo a lo largo del tramo; `None` = ninguno.
    - `jamba_ref`: el tipo de las jambas de sus vanos.
    - `con_artefacto`: de dónde salen: del artefacto (verdadero) o de la hoja."""

    pide: bool = True
    nodo_ref: str | None = None
    inter_ref: str | None = None
    inter_sep_m: Decimal | None = None
    jamba_ref: str | None = None
    con_artefacto: bool = False

    @staticmethod
    def de_la_hoja(reglas: ReglasDeCastillos) -> PlanDeTramo:
        sep = reglas.separacion_max_m
        return PlanDeTramo(True, reglas.elemento_ref, reglas.elemento_ref if sep is not None else None, sep, reglas.elemento_ref, False)


def plan_del_tramo(
    elementos: Sequence[Mapping[str, object]] | None, reglas: ReglasDeCastillos, *, separacion_del_driver: Decimal | None = None
) -> tuple[PlanDeTramo, list[str]]:
    """El plan de castillos de un tramo y los avisos que merece. `elementos` son los de la plantilla del muro (`None` = el muro no tiene artefacto).

    | El tramo tiene | Tipo | Separación |
    |---|---|---|
    | Artefacto con castillo por separación | el del artefacto | la del artefacto (`sep_m`; sin ella, el driver de la obra; sin él, la de la hoja) |
    | Artefacto con castillo en extremos | el del artefacto | ninguna intermedia |
    | Artefacto con castillo «por ml» o «total» | el del artefacto | la de la hoja (esas reglas no dicen dónde va cada uno) |
    | Artefacto sin castillos | ninguno | ninguna |
    | Sin artefacto | el de la hoja | la de la hoja |

    Con un castillo para extremos y otro por separación, el primero va en los nodos y el segundo entre ellos. Con dos por separación se coloca el primero y se avisa."""
    if elementos is None:
        return PlanDeTramo.de_la_hoja(reglas), []
    castillos = [e for e in elementos if e.get("clase") == "castillo" and str(e.get("ref") or "").strip()]
    if not castillos:
        return PlanDeTramo(False, None, None, None, None, True), []
    avisos: list[str] = []

    def regla(e: Mapping[str, object]) -> str:
        r = str(e.get("regla") or "")
        return r or ("separacion" if e.get("sep_m") not in (None, "") else "extremos")

    def ref(e: Mapping[str, object]) -> str:
        return str(e["ref"]).strip()

    extremos = [e for e in castillos if regla(e) == "extremos"]
    separados = [e for e in castillos if regla(e) == "separacion"]
    otros = [e for e in castillos if regla(e) in ("por_ml", "total")]
    nodo = (extremos or separados or otros)[0]
    if len(separados) > 1:
        avisos.append(f"El artefacto trae {len(separados)} castillos por separación: se coloca el primero ({ref(separados[0])}).")
    if len(extremos) > 1:
        avisos.append(f"El artefacto trae {len(extremos)} castillos en extremos: se coloca el primero ({ref(extremos[0])}).")
    inter: Mapping[str, object] | None = next(iter(separados or otros), None)
    inter_sep: Decimal | None = None
    if inter is not None:
        if regla(inter) == "separacion" and inter.get("sep_m") not in (None, ""):
            inter_sep = Decimal(str(inter["sep_m"]))
        elif regla(inter) == "separacion" and separacion_del_driver is not None:
            inter_sep = separacion_del_driver
        else:
            inter_sep = reglas.separacion_max_m
        if inter_sep is not None:
            inter_sep = max(inter_sep, SEPARACION_MINIMA_M)
    return (
        PlanDeTramo(True, ref(nodo), ref(inter) if inter is not None and inter_sep is not None else None, inter_sep, ref(nodo), True),
        avisos,
    )


def _q(valor: Decimal) -> Decimal:
    return valor.quantize(_MILI, ROUND_HALF_UP)


def _donde(c: CastilloDeRegla) -> tuple[str | None, str | None, Decimal | None]:
    return (c.nodo_id, c.tramo_id, c.distancia_m)


def _donde_guardado(c: CastilloGuardado) -> tuple[str | None, str | None, Decimal | None]:
    return (c.nodo_id, c.tramo_id, c.distancia_m)


def tramo_de_cargo(
    red: RedDeMuros,
    *,
    nodo_id: str | None = None,
    tramo_id: str | None = None,
    escala: float | None = None,
    ref: str | None = None,
    planes: Mapping[str, PlanDeTramo] | None = None,
    memoria: RedEnMemoria | None = None,
) -> str | None:
    """El tramo al que se carga un castillo (el que pierde su ancho de su largo): el suyo si cuelga de un tramo; si cuelga de un nodo, el de la línea que pasa por él (a
    igual línea, el trazado primero) o el único que llega. `None` si el nodo o el tramo ya no existen.

    Con `escala` (o con la `memoria` ya construida: es lo que conviene en un recálculo), los muros que se tocan cuentan como partidos donde se tocan. Con `ref` y `planes`, lo carga
    un muro que pida ESE tipo de castillo en sus nodos (si hay varios, el que lo cargaría de todos modos): así el rastro de cada artefacto trae solo sus castillos."""
    if tramo_id is not None:
        return tramo_id if tramo_id in red.tramos else None
    if nodo_id is None or (nodo_id not in red.nodos and (memoria is None or nodo_id not in memoria.virtuales)):
        return None
    m = memoria if memoria is not None else (red_en_memoria(red, escala) if escala else RedEnMemoria(red))
    return m.cargo_de_nodo(nodo_id, ref, planes)


def apoyos_de_tramo(
    red: RedDeMuros, tramo_id: str, castillos: Iterable[CastilloGuardado], escala: float, memoria: RedEnMemoria | None = None
) -> list[tuple[Decimal, Decimal]]:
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
    m = memoria if memoria is not None else red_en_memoria(red, escala)
    for nodo_id, d in m.sobre.get(tramo_id, ()):
        # Lo de un nodo que cae sobre el muro, o de un cruce sin nodo (su castillo cuelga de uno de los dos muros y apoya a los dos).
        apoyos.update((d, c.ancho_m) for c in castillos if not c.suprimido and (c.nodo_id == nodo_id or c.clave == f"nodo:{nodo_id}"))
    return sorted(apoyos)


def _largo(red: RedDeMuros, tramo: Tramo, escala: float) -> Decimal:
    return _q(Decimal(str(red.largo_m(tramo, escala))))


@dataclass(frozen=True)
class RedEnMemoria:
    """La red como si los muros que se tocan estuvieran partidos donde se tocan (lo que haría «Partir tramo»), sin tocar nada guardado. Se construye UNA vez por cálculo.

    - Un nodo que cae sobre un tramo ajeno (a no más de medio grosor + 5 cm de su eje) parte ese tramo ahí: la primera parte conserva el id del tramo y las siguientes llevan `id~k`.
    - Dos muros que se cruzan sin nodo se parten en el cruce, en un nodo en memoria (`x:tramo:tramo`). Su castillo cuelga del muro que lo carga, a su distancia.
    - Un nodo pegado a la punta de otro (sus castillos se encimarían) es la misma esquina: se junta con ese nodo (`fusion`)."""

    red: RedDeMuros
    partes: dict[str, tuple[str, Decimal]] = field(default_factory=dict)
    """id de la parte → (id del tramo real, distancia real a la que empieza la parte, en m)."""
    sobre: dict[str, list[tuple[str, Decimal]]] = field(default_factory=dict)
    """tramo real → [(nodo, distancia a lo largo de su eje)] de los nodos (reales o en memoria) que caen sobre él."""
    fusion: dict[str, str] = field(default_factory=dict)
    """nodo real → el nodo con el que es la misma esquina."""
    virtuales: frozenset[str] = frozenset()
    """Los nodos que solo existen en memoria (cruces sin nodo)."""

    @property
    def partida(self) -> bool:
        return bool(self.partes or self.fusion)

    def a_virtual(self, tramo_id: str | None, d: Decimal | None) -> tuple[str | None, Decimal | None]:
        if tramo_id is None or d is None:
            return tramo_id, d
        mejor: tuple[str, Decimal] | None = None
        for vid, (real, desde) in self.partes.items():
            if real == tramo_id and desde <= d + _EPS and (mejor is None or desde > mejor[1]):
                mejor = (vid, desde)
        if mejor is None:
            return tramo_id, d
        return mejor[0], _q(max(Decimal(0), d - mejor[1]))

    def a_real(self, tramo_id: str | None, d: Decimal | None) -> tuple[str | None, Decimal | None]:
        if tramo_id is None or tramo_id not in self.partes:
            return tramo_id, d
        real, desde = self.partes[tramo_id]
        return real, (None if d is None else _q(d + desde))

    def id_real(self, tramo_id: str) -> str:
        return self.partes[tramo_id][0] if tramo_id in self.partes else tramo_id

    def guardado_virtual(self, g: CastilloGuardado) -> CastilloGuardado:
        """Un castillo guardado visto sobre la red en memoria: el de un cruce sin nodo (`nodo:x:…`, sin tocar) vuelve a su nodo en memoria."""
        if g.clave and g.clave.startswith("nodo:x:") and not g.movido:
            return replace(g, nodo_id=g.clave[len("nodo:"):], tramo_id=None, distancia_m=None)
        if g.nodo_id in self.fusion:
            return replace(g, nodo_id=self.fusion[g.nodo_id])
        if g.tramo_id is not None and g.distancia_m is not None:
            t, d = self.a_virtual(g.tramo_id, g.distancia_m)
            return replace(g, tramo_id=t, distancia_m=d)
        return g

    def cargo_de_nodo(self, nodo_id: str, ref: str | None = None, planes: Mapping[str, PlanDeTramo] | None = None) -> str | None:
        """El tramo (real) que carga un castillo en un nodo de la red en memoria."""
        nodo_id = self.fusion.get(nodo_id, nodo_id)
        r = self.red
        if nodo_id not in r.nodos:
            return None
        tramos = r.tramos_en(nodo_id)
        if not tramos:
            return None
        geometrico = tramos[0] if len(tramos) == 1 else min(r.linea_que_pasa(nodo_id), key=lambda t: (t.orden, t.id))
        if ref is not None and planes is not None:
            candidatos = [geometrico, *sorted((t for t in tramos if t.id != geometrico.id), key=lambda t: (t.orden, t.id))]
            for t in candidatos:
                plan = planes.get(self.id_real(t.id))
                if plan is not None and plan.pide and (plan.nodo_ref or "").strip().lower() == ref.strip().lower():
                    return self.id_real(t.id)
        return self.id_real(geometrico.id)

    def donde_real(self, nodo_id: str | None, tramo_id: str | None, d: Decimal | None, ref: str | None, planes: Mapping[str, PlanDeTramo] | None) -> tuple[str | None, str | None, Decimal | None]:
        """Dónde cuelga en la hoja real lo que la regla puso en la red en memoria: un cruce sin nodo cuelga del muro que lo carga, a su distancia."""
        if nodo_id is not None and nodo_id in self.virtuales:
            cargo = self.cargo_de_nodo(nodo_id, ref, planes)
            for nodo, a_lo_largo in self.sobre.get(cargo or "", ()):
                if nodo == nodo_id:
                    return None, cargo, a_lo_largo
        if tramo_id is not None:
            t, dist = self.a_real(tramo_id, d)
            return None, t, dist
        return nodo_id, None, None


_ULTIMA: list[tuple[object, ...]] = []
"""La última red en memoria construida, con lo que la determinó: quien pregunta el cargo de cada castillo de una misma hoja no la rehace (la red es inmutable)."""


def red_en_memoria(
    red: RedDeMuros, escala: float, planes: Mapping[str, PlanDeTramo] | None = None, anchos: Mapping[str, Decimal] | None = None, ancho_m: Decimal = Decimal("0.15")
) -> RedEnMemoria:
    """Construye la red en memoria de una hoja (ver `RedEnMemoria`). `planes` y `anchos` dicen qué ancho tendría el castillo de cada nodo: dos nodos están pegados si sus castillos
    se encimarían (a menos de la mitad de la suma de sus anchos). Con la misma red, escala, planes y anchos devuelve la ya construida."""
    if _ULTIMA:
        r0, e0, p0, a0, w0, memoria = _ULTIMA[0]
        if r0 is red and e0 == escala and p0 is planes and a0 is anchos and w0 == ancho_m:
            return memoria  # type: ignore[return-value]
    memoria = _construir_red_en_memoria(red, escala, planes, anchos, ancho_m)
    _ULTIMA[:] = [(red, escala, planes, anchos, ancho_m, memoria)]
    return memoria


def _construir_red_en_memoria(
    red: RedDeMuros, escala: float, planes: Mapping[str, PlanDeTramo] | None, anchos: Mapping[str, Decimal] | None, ancho_m: Decimal
) -> RedEnMemoria:
    if escala <= 0 or not red.tramos:
        return RedEnMemoria(red)

    def ancho_del_nodo(nodo_id: str) -> Decimal:
        pedidos = [
            anchos[p.nodo_ref]
            for t in red.tramos_en(nodo_id)
            for p in [(planes or {}).get(t.id)]
            if p is not None and p.pide and p.nodo_ref is not None and anchos is not None and p.nodo_ref in anchos
        ]
        return max(pedidos, default=ancho_m)

    fusion: dict[str, str] = {}
    cortes: dict[str, list[tuple[Decimal, str]]] = {}
    nodos = dict(red.nodos)
    tramos_ordenados = sorted(red.tramos.values(), key=lambda t: (t.orden, t.id))

    def eje(t: Tramo) -> tuple[Nodo, Nodo, float, float, float]:
        a, b = red.nodos[t.nodo_ini], red.nodos[t.nodo_fin]
        dx, dy = b.x - a.x, b.y - a.y
        return a, b, dx, dy, math.hypot(dx, dy)

    # 1 · Un nodo que cae sobre un tramo ajeno.
    for nodo_id in sorted(red.nodos):
        n = red.nodos[nodo_id]
        if not red.grado(nodo_id):
            continue
        mejor: tuple[float, int, str, Decimal, Decimal] | None = None
        for t in tramos_ordenados:
            if nodo_id in (t.nodo_ini, t.nodo_fin):
                continue
            a, _b, dx, dy, largo_plano = eje(t)
            if largo_plano == 0:
                continue
            a_lo_largo = ((n.x - a.x) * dx + (n.y - a.y) * dy) / largo_plano * escala
            de_lado = abs((n.x - a.x) * dy - (n.y - a.y) * dx) / largo_plano * escala
            largo = largo_plano * escala
            if not (0 < a_lo_largo < largo) or de_lado > float(t.grosor_m) / 2 + 0.05 + 1e-9:
                continue
            if mejor is None or (de_lado, t.orden, t.id) < mejor[:3]:
                mejor = (de_lado, t.orden, t.id, _q(Decimal(str(a_lo_largo))), _q(Decimal(str(largo))))
        if mejor is None:
            continue
        _, _, tramo_id, a_lo_largo_d, largo_d = mejor
        t = red.tramos[tramo_id]
        punta = t.nodo_ini if a_lo_largo_d <= largo_d - a_lo_largo_d else t.nodo_fin
        distancia_a_la_punta = math.hypot(n.x - red.nodos[punta].x, n.y - red.nodos[punta].y) * escala
        if distancia_a_la_punta < float((ancho_del_nodo(nodo_id) + ancho_del_nodo(punta)) / 2) - 1e-9:
            fusion[nodo_id] = punta
            continue
        cortes.setdefault(tramo_id, []).append((a_lo_largo_d, nodo_id))

    # 2 · Dos muros que se cruzan sin nodo: se parten los dos en el cruce.
    virtuales: set[str] = set()
    margen = 0.1
    for i, t1 in enumerate(tramos_ordenados):
        for t2 in tramos_ordenados[i + 1:]:
            if {t1.nodo_ini, t1.nodo_fin} & {t2.nodo_ini, t2.nodo_fin} or t1.nodo_ini in fusion or t1.nodo_fin in fusion or t2.nodo_ini in fusion or t2.nodo_fin in fusion:
                continue
            a1, _b1, dx1, dy1, l1 = eje(t1)
            a2, _b2, dx2, dy2, l2 = eje(t2)
            if l1 == 0 or l2 == 0:
                continue
            den = dx1 * dy2 - dy1 * dx2
            if abs(den) < 1e-12 * l1 * l2:
                continue
            u = ((a2.x - a1.x) * dy2 - (a2.y - a1.y) * dx2) / den
            v = ((a2.x - a1.x) * dy1 - (a2.y - a1.y) * dx1) / den
            along1, along2 = u * l1 * escala, v * l2 * escala
            if not (margen < along1 < l1 * escala - margen and margen < along2 < l2 * escala - margen):
                continue
            nid = f"x:{t1.id}:{t2.id}"
            nodos[nid] = Nodo(nid, a1.x + u * dx1, a1.y + u * dy1)
            virtuales.add(nid)
            cortes.setdefault(t1.id, []).append((_q(Decimal(str(along1))), nid))
            cortes.setdefault(t2.id, []).append((_q(Decimal(str(along2))), nid))

    if not cortes and not fusion:
        return RedEnMemoria(red)
    tramos: dict[str, Tramo] = {k: t for k, t in red.tramos.items() if k not in cortes}
    partes: dict[str, tuple[str, Decimal]] = {}
    sobre: dict[str, list[tuple[str, Decimal]]] = {}
    for tramo_id, lista in cortes.items():
        t = red.tramos[tramo_id]
        lista.sort()
        sobre[tramo_id] = [(nodo, d) for d, nodo in lista]
        extremos = [t.nodo_ini, *[nodo for _, nodo in lista], t.nodo_fin]
        desdes = [Decimal(0), *[d for d, _ in lista]]
        for k in range(len(extremos) - 1):
            vid = tramo_id if k == 0 else f"{tramo_id}~{k}"
            tramos[vid] = Tramo(vid, extremos[k], extremos[k + 1], t.grosor_m, t.orden)
            partes[vid] = (tramo_id, desdes[k])
    # Un nodo pegado a otro es el mismo nodo: sus tramos pasan al que se conserva.
    for vid, t in list(tramos.items()):
        if t.nodo_ini in fusion or t.nodo_fin in fusion:
            tramos[vid] = replace(t, nodo_ini=fusion.get(t.nodo_ini, t.nodo_ini), nodo_fin=fusion.get(t.nodo_fin, t.nodo_fin))
    for sobrante in fusion:
        nodos.pop(sobrante, None)
    return RedEnMemoria(RedDeMuros(nodos=nodos, tramos=tramos), partes, sobre, fusion, frozenset(virtuales))


def reconciliar(
    red: RedDeMuros,
    reglas: ReglasDeCastillos,
    guardados: Sequence[CastilloGuardado],
    *,
    escala: float,
    ancho_m: Decimal,
    vanos: Sequence[VanoParaJamba] = (),
    planes: Mapping[str, PlanDeTramo] | None = None,
    anchos: Mapping[str, Decimal] | None = None,
    rangos: Mapping[str, tuple[Decimal, Decimal]] | None = None,
    memoria: RedEnMemoria | None = None,
) -> Reconciliacion:
    """Lo que hay que hacer con los castillos guardados de una hoja (ver `_reconciliar`). Los muros que se tocan cuentan como partidos donde se tocan: un muro que termina a la mitad
    de otro, o dos que se cruzan sin nodo, dan lo mismo que partirlos antes, sin partir ni crear nada. Los lugares se calculan sobre la red en memoria y se devuelven sobre los
    tramos reales (el castillo de un cruce sin nodo cuelga del muro que lo carga, con la clave `nodo:x:…`)."""
    m = memoria if memoria is not None else red_en_memoria(red, escala, planes, anchos, ancho_m)
    if not m.partida:
        return _reconciliar(red, reglas, guardados, escala=escala, ancho_m=ancho_m, vanos=vanos, planes=planes, anchos=anchos, rangos=rangos)
    de_la_hoja = PlanDeTramo.de_la_hoja(reglas)
    planes_v = {**(planes or {}), **{vid: (planes or {}).get(real, de_la_hoja) for vid, (real, _) in m.partes.items()}}
    guardados_v = [m.guardado_virtual(g) for g in guardados]
    vanos_v = [replace(v, tramo_id=t or v.tramo_id, posicion_m=d if d is not None else v.posicion_m) for v in vanos for t, d in [m.a_virtual(v.tramo_id, v.posicion_m)]]
    r = _reconciliar(m.red, reglas, guardados_v, escala=escala, ancho_m=ancho_m, vanos=vanos_v, planes=planes_v, anchos=anchos, rangos=rangos)

    def real(c: CastilloDeRegla) -> CastilloDeRegla:
        n, t, d = m.donde_real(c.nodo_id, c.tramo_id, c.distancia_m, c.elemento_ref, planes)
        return replace(c, nodo_id=n, tramo_id=t, distancia_m=d)

    salida = Reconciliacion(
        crear=[real(c) for c in r.crear], mover=[(i, real(c)) for i, c in r.mover], borrar=list(r.borrar), reclasificar=list(r.reclasificar), tipos=dict(r.tipos),
    )
    # Un castillo manual o movido sobre un tramo que se acortó no se sale de él: se mide sobre el tramo real.
    for g in guardados:
        if g.tramo_id is not None and g.tramo_id in red.tramos and g.distancia_m is not None and not g.suprimido and g.id not in salida.borrar:
            largo = _largo(red, red.tramos[g.tramo_id], escala)
            if g.distancia_m > largo + _EPS and (g.origen == ORIGEN_MANUAL or g.movido):
                salida.recortar.append((g.id, largo))
    return salida


def _reconciliar(
    red: RedDeMuros,
    reglas: ReglasDeCastillos,
    guardados: Sequence[CastilloGuardado],
    *,
    escala: float,
    ancho_m: Decimal,
    vanos: Sequence[VanoParaJamba] = (),
    planes: Mapping[str, PlanDeTramo] | None = None,
    anchos: Mapping[str, Decimal] | None = None,
    rangos: Mapping[str, tuple[Decimal, Decimal]] | None = None,
) -> Reconciliacion:
    """Lo que hay que hacer con los castillos guardados de una hoja para que cumplan las reglas. `ancho_m` es lo que mide a lo largo del muro el castillo de las reglas de la hoja.

    `planes` dice, por tramo, qué castillos pide (su artefacto, o la hoja si no tiene) y `anchos` lo que mide cada tipo de castillo (clave del elemento → ancho): cada castillo ocupa el
    ancho de SU tipo. Un tipo que no está en `anchos` (no existe en la biblioteca) no se coloca. Sin `planes`, todos los tramos siguen la hoja (como antes del artefacto)."""
    reglas.validar()
    anchos = dict(anchos) if anchos is not None else {reglas.elemento_ref: ancho_m}
    de_la_hoja = PlanDeTramo.de_la_hoja(reglas)

    def plan_de(tramo_id: str) -> PlanDeTramo:
        return (planes or {}).get(tramo_id, de_la_hoja)

    por_clave = {c.clave: c for c in guardados if c.clave}
    deseados: dict[str, CastilloDeRegla] = {}
    # Un nodo que ya tiene un castillo puesto a mano (u otro que no es el suyo de regla) no recibe otro por regla.
    ocupados = {g.nodo_id for g in guardados if g.nodo_id and not g.suprimido and g.clave != f"nodo:{g.nodo_id}" and not (g.clave or "").startswith("sep:")}
    # 1 · Nodos: la hoja dice en qué tipos de nodo van; el tipo es el del tramo que lo carga y, si ese no pide castillo, el del primer tramo que sí lo pide (en el orden de la red).
    # Un nodo de paso donde CAMBIA lo que se pide es la punta de un muro: lleva castillo si alguno de los dos tramos tiene un artefacto que lo pide.
    for nodo_id in sorted(red.nodos):
        if not red.grado(nodo_id) or nodo_id in ocupados:
            continue
        tipo = red.tipo_de_nodo(nodo_id)
        de_nodo = reglas.del_nodo(tipo)
        if tipo is TipoDeNodo.PASO:
            a_, b_ = (plan_de(t.id) for t in red.tramos_en(nodo_id))
            if _clave_de_plan(a_) != _clave_de_plan(b_) and any(p.con_artefacto and p.pide for p in (a_, b_)):
                de_nodo = ReglaDeCastillo.EXTREMO
        if de_nodo is None:
            continue
        cargo = tramo_de_cargo(red, nodo_id=nodo_id)
        candidatos = ([red.tramos[cargo]] if cargo is not None and cargo in red.tramos else []) + sorted((t for t in red.tramos_en(nodo_id) if t.id != cargo), key=lambda t: (t.orden, t.id))
        # El tipo del nodo no depende de cuál muro se trazó primero: entre los que piden castillo gana el de mayor sección, a igual sección el de más varilla y, a igual varilla, la clave que va después.
        pedidos = {plan_de(t.id).nodo_ref for t in candidatos if plan_de(t.id).pide and plan_de(t.id).nodo_ref in anchos}
        ref = max(pedidos, key=lambda r_: (*(rangos or {}).get(r_ or "", (anchos[r_ or ""], Decimal(0))), r_ or ""), default=None)
        if ref is not None:
            clave = f"nodo:{nodo_id}"
            deseados[clave] = CastilloDeRegla(clave, de_nodo, nodo_id=nodo_id, elemento_ref=ref)
    # 2 · Jambas (fase 2.3): a cada lado del vano que las pide (o de todos, con la regla de la hoja), sin salirse del tramo, sin encimarse con el castillo de un extremo ni con otro vano.
    huecos: dict[str, list[tuple[Decimal, Decimal]]] = {}
    for v in vanos:
        huecos.setdefault(v.tramo_id, []).append((v.posicion_m - v.ancho_m / 2, v.posicion_m + v.ancho_m / 2))
    for v in sorted(vanos, key=lambda v: v.id):
        if not (reglas.jambas or v.con_jambas):
            continue
        tramo = red.tramos.get(v.tramo_id)
        plan = plan_de(v.tramo_id)
        if tramo is None or not plan.pide or plan.jamba_ref not in anchos:
            continue
        ancho = anchos[plan.jamba_ref]
        largo = _largo(red, tramo, escala)
        for lado in (-1, 1):
            d = _q(v.posicion_m + lado * (v.ancho_m / 2 + ancho / 2))
            if d - ancho / 2 < -_EPS or d + ancho / 2 > largo + _EPS:
                continue
            encima = any(
                f"nodo:{n}" in deseados and abs(d - donde) < (ancho + anchos[deseados[f"nodo:{n}"].elemento_ref or reglas.elemento_ref]) / 2 - _EPS
                for n, donde in ((tramo.nodo_ini, Decimal(0)), (tramo.nodo_fin, largo))
            )
            en_otro_vano = any(a + _EPS < d + ancho / 2 and d - ancho / 2 < b - _EPS for a, b in huecos.get(v.tramo_id, ()))
            if encima or en_otro_vano:
                continue
            clave = f"jamba:{v.id}:{lado}"
            deseados[clave] = CastilloDeRegla(clave, ReglaDeCastillo.JAMBA, tramo_id=tramo.id, distancia_m=d, vano_id=v.id, lado=lado, elemento_ref=plan.jamba_ref)

    def efectivo(clave: str, regla: CastilloDeRegla) -> tuple[bool, tuple[str | None, str | None, Decimal | None]]:
        """(cuenta, dónde): lo guardado manda si se movió; si se quitó, no cuenta; si no hay nada guardado o está sin tocar, manda la regla."""
        g = por_clave.get(clave)
        if g is None or (not g.movido and not g.suprimido):
            return True, _donde(regla)
        if g.suprimido:
            return False, _donde(regla)
        return True, _donde_guardado(g)

    # 3 · Separación máxima, sobre el muro recto completo (la corrida): ver `_separados`.
    anclas: list[tuple[str | None, str | None, Decimal | None, Decimal]] = []
    for clave, r_ in deseados.items():
        cuenta, (n_id, t_id, dist_a) = efectivo(clave, r_)
        if cuenta:
            anclas.append((n_id, t_id, dist_a, anchos.get(r_.elemento_ref or reglas.elemento_ref, ancho_m)))
    lugares = _separados(red, plan_de, escala, anclas, huecos, anchos)
    sep_guardados = [g for g in guardados if g.origen == ORIGEN_REGLA and (g.clave or "").startswith("sep:")]
    asignado = _emparejar(red, escala, sep_guardados, lugares)
    emparejados = {g.id for g in asignado.values()}
    resultado = Reconciliacion()
    usadas = {c.clave for c in guardados if c.clave} | set(deseados)
    # Lo que no se emparejó y se encimaría con algo puesto a mano o movido, la regla no lo pone.
    tocados = [
        g for g in guardados
        if not g.suprimido and g.id not in emparejados and (g.origen == ORIGEN_MANUAL or g.movido or g.tipo_a_mano) and not (g.clave or "").startswith(("nodo:", "jamba:"))
    ]
    puntos_tocados = [(_punto(red, g.nodo_id, g.tramo_id, g.distancia_m, escala), g.ancho_m) for g in tocados]
    for i, lugar in enumerate(lugares):
        g = asignado.get(i)
        if g is not None:
            resultado.tipos[g.clave or ""] = lugar.ref
            if not g.movido and _donde_guardado(g) != (lugar.nodo_id, lugar.tramo_id, lugar.distancia_m):
                resultado.mover.append((g.id, CastilloDeRegla(g.clave or "", ReglaDeCastillo.SEPARACION, lugar.nodo_id, lugar.tramo_id, lugar.distancia_m, elemento_ref=lugar.ref)))
            continue
        p = _punto(red, lugar.nodo_id, lugar.tramo_id, lugar.distancia_m, escala)
        if p is not None and any(q is not None and math.hypot(p[0] - q[0], p[1] - q[1]) < float((lugar.ancho + w) / 2 - _EPS) for q, w in puntos_tocados):
            continue
        n = 1
        while f"sep:{lugar.corrida}:{n}" in usadas:
            n += 1
        clave = f"sep:{lugar.corrida}:{n}"
        usadas.add(clave)
        deseados[clave] = CastilloDeRegla(clave, ReglaDeCastillo.SEPARACION, lugar.nodo_id, lugar.tramo_id, lugar.distancia_m, elemento_ref=lugar.ref)
        resultado.tipos[clave] = lugar.ref
    for clave, c in deseados.items():
        if not clave.startswith("sep:"):
            resultado.tipos[clave] = c.elemento_ref or reglas.elemento_ref
    for clave in sorted(deseados):
        regla = deseados[clave]
        g = por_clave.get(clave)
        if g is None:
            resultado.crear.append(regla)
        elif g.regla is not None and g.regla != regla.regla.value:
            resultado.reclasificar.append((g.id, regla.regla.value))
        if g is not None and not clave.startswith("sep:") and not g.movido and not g.suprimido and _donde_guardado(g) != _donde(regla):
            resultado.mover.append((g.id, regla))
    for g in guardados:
        if g.origen != ORIGEN_REGLA or g.movido or g.tipo_a_mano:
            continue
        if (g.clave or "").startswith("sep:"):
            if g.id not in emparejados:
                resultado.borrar.append(g.id)
        elif g.clave not in deseados:
            resultado.borrar.append(g.id)
    # Un castillo manual o movido sobre un tramo que se acortó no se sale de él.
    for g in guardados:
        if g.tramo_id is not None and g.tramo_id in red.tramos and g.distancia_m is not None and not g.suprimido and g.id not in resultado.borrar:
            largo = _largo(red, red.tramos[g.tramo_id], escala)
            if g.distancia_m > largo + _EPS and (g.origen == ORIGEN_MANUAL or g.movido):
                resultado.recortar.append((g.id, largo))
    return resultado


# ── La separación sobre el muro recto completo ───────────────────────────────────────────────────────


def _clave_de_plan(p: PlanDeTramo) -> tuple[object, ...]:
    """Lo que pide un tramo, sin de dónde sale: dos tramos que piden lo mismo son el mismo muro si siguen en línea recta."""
    return (p.pide, p.nodo_ref, p.inter_ref, p.inter_sep_m)


@dataclass(frozen=True, slots=True)
class _Segmento:
    tramo: Tramo
    adelante: bool
    desde: Decimal
    largo: Decimal

    def posicion(self, d: Decimal) -> Decimal:
        return self.desde + (d if self.adelante else self.largo - d)


@dataclass
class _Corrida:
    """Los tramos seguidos en línea recta que piden lo mismo entre nodos: un muro recto. Se le mide a lo largo (`posicion`, desde su primera punta)."""

    segmentos: list[_Segmento]
    plan: PlanDeTramo
    nodos: dict[str, Decimal] = field(default_factory=dict)

    @property
    def largo(self) -> Decimal:
        s = self.segmentos[-1]
        return s.desde + s.largo

    @property
    def id(self) -> str:
        return min(s.tramo.id for s in self.segmentos)

    def posicion(self, nodo_id: str | None, tramo_id: str | None, d: Decimal | None) -> Decimal | None:
        if nodo_id is not None:
            return self.nodos.get(nodo_id)
        for s in self.segmentos:
            if s.tramo.id == tramo_id and d is not None:
                return s.posicion(d)
        return None

    def lugar(self, p: Decimal) -> tuple[str | None, str | None, Decimal | None]:
        """Dónde cuelga un castillo a la posición `p`: del nodo de paso si cae en él, y si no del tramo."""
        for nodo_id, q in self.nodos.items():
            if abs(q - p) <= _EPS:
                return nodo_id, None, None
        for s in self.segmentos:
            if s.desde - _EPS <= p <= s.desde + s.largo + _EPS:
                return None, s.tramo.id, _q(p - s.desde if s.adelante else s.largo - (p - s.desde))
        s = self.segmentos[-1]
        return None, s.tramo.id, _q(s.largo)


def _corridas(red: RedDeMuros, plan_de: Callable[[str], PlanDeTramo], escala: float) -> list[_Corrida]:
    pares: dict[tuple[str, str], str] = {}
    for nodo_id in red.nodos:
        for t1, t2 in red.lineas_rectas(nodo_id):
            p1, p2 = plan_de(t1.id), plan_de(t2.id)
            if t1.id != t2.id and _clave_de_plan(p1) == _clave_de_plan(p2) and p1.pide and p1.inter_sep_m is not None:
                pares[(t1.id, nodo_id)] = t2.id
                pares[(t2.id, nodo_id)] = t1.id
    vistos: set[str] = set()
    corridas: list[_Corrida] = []
    for t in sorted(red.tramos.values(), key=lambda t: (t.orden, t.id)):
        plan = plan_de(t.id)
        if t.id in vistos or not plan.pide or plan.inter_sep_m is None or plan.inter_ref is None:
            continue
        actual, entra, atras = t, t.nodo_ini, {t.id}
        while (actual.id, entra) in pares:  # retrocede hasta la primera punta
            previo = red.tramos[pares[(actual.id, entra)]]
            if previo.id in atras:
                break
            atras.add(previo.id)
            entra = previo.nodo_fin if previo.nodo_ini == entra else previo.nodo_ini
            actual = previo
        segmentos: list[_Segmento] = []
        desde = Decimal(0)
        nodos: dict[str, Decimal] = {}
        while True:
            adelante = actual.nodo_ini == entra
            largo = _largo(red, actual, escala)
            segmentos.append(_Segmento(actual, adelante, desde, largo))
            vistos.add(actual.id)
            nodos[entra] = desde
            desde += largo
            sale = actual.nodo_fin if adelante else actual.nodo_ini
            nodos[sale] = desde
            siguiente = pares.get((actual.id, sale))
            if siguiente is None or siguiente in vistos:
                break
            actual, entra = red.tramos[siguiente], sale
        corridas.append(_Corrida(segmentos, plan, nodos))
    return corridas


@dataclass(frozen=True, slots=True)
class _Lugar:
    """Un lugar donde la separación pide un castillo."""

    corrida: str
    ref: str
    ancho: Decimal
    sep: Decimal
    nodo_id: str | None
    tramo_id: str | None
    distancia_m: Decimal | None
    posicion: Decimal


def _separados(
    red: RedDeMuros,
    plan_de: Callable[[str], PlanDeTramo],
    escala: float,
    anclas: Sequence[tuple[str | None, str | None, Decimal | None, Decimal]],
    huecos: Mapping[str, Sequence[tuple[Decimal, Decimal]]],
    anchos: Mapping[str, Decimal],
) -> list[_Lugar]:
    """Los lugares donde la regla de separación pone un castillo, repartidos sobre cada muro recto completo: entre dos anclas (las puntas del muro, los castillos de sus nodos y
    las jambas), si pasan de la separación, a partes iguales. Un lugar que cae dentro de un vano se corre a la jamba libre más cercana; si no cabe, no se pone."""
    lugares: list[_Lugar] = []
    for c in _corridas(red, plan_de, escala):
        ref, sep = c.plan.inter_ref, c.plan.inter_sep_m
        if ref is None or sep is None or ref not in anchos:
            continue
        w = anchos[ref]
        puestos: list[tuple[Decimal, Decimal]] = [(Decimal(0), Decimal(0)), (c.largo, Decimal(0))]
        for nodo_id, tramo_id, d, ancho in anclas:
            p = c.posicion(nodo_id, tramo_id, d)
            if p is not None:
                puestos.append((p, ancho))
        vacios: list[tuple[Decimal, Decimal]] = []
        for s in c.segmentos:
            for va, vb in huecos.get(s.tramo.id, ()):
                x, y = s.posicion(va), s.posicion(vb)
                vacios.append((min(x, y), max(x, y)))
        puestos.sort()
        candidatos: list[Decimal] = []
        for (a, _), (b, _) in pairwise(puestos):
            hueco = b - a
            if hueco <= sep + _EPS:
                continue
            faltan = int((hueco / sep).to_integral_value(ROUND_CEILING)) - 1
            candidatos.extend(_q(a + hueco * j / (faltan + 1)) for j in range(1, faltan + 1))
        for p in sorted(candidatos):
            candidato: Decimal = p
            en = next(((va, vb) for va, vb in vacios if va + _EPS < p + w / 2 and p - w / 2 < vb - _EPS), None)
            if en is not None:
                opciones = [q for q in (_q(en[0] - w / 2), _q(en[1] + w / 2)) if q - w / 2 >= -_EPS and q + w / 2 <= c.largo + _EPS]
                opciones = [
                    q
                    for q in opciones
                    if not any(va + _EPS < q + w / 2 and q - w / 2 < vb - _EPS for va, vb in vacios)
                    and not any(abs(q - x) < (w + a) / 2 - _EPS for x, a in puestos)
                ]
                if not opciones:
                    continue
                p = min(opciones, key=lambda q: (abs(q - candidato), q))  # noqa: PLW2901
            puestos.append((p, w))
            nodo_id, tramo_id, d = c.lugar(p)
            lugares.append(_Lugar(c.id, ref, w, sep, nodo_id, tramo_id, d, p))
    return lugares


def _punto(red: RedDeMuros, nodo_id: str | None, tramo_id: str | None, d: Decimal | None, escala: float) -> tuple[float, float] | None:
    """El punto del plano, en metros, donde está un castillo (colgado de un nodo, o de un tramo a una distancia)."""
    if nodo_id is not None:
        n = red.nodos.get(nodo_id)
        return None if n is None else (n.x * escala, n.y * escala)
    t = red.tramos.get(tramo_id or "")
    if t is None or d is None:
        return None
    a, b = red.nodos[t.nodo_ini], red.nodos[t.nodo_fin]
    largo = red.largo_m(t, escala)
    f = float(d) / largo if largo > 0 else 0.0
    return ((a.x + (b.x - a.x) * f) * escala, (a.y + (b.y - a.y) * f) * escala)


def punto_del_castillo(red: RedDeMuros, nodo_id: str | None, tramo_id: str | None, distancia_m: Decimal | None, escala: float) -> tuple[float, float] | None:
    """El punto del plano, en metros, donde está (o estaría) un castillo."""
    return _punto(red, nodo_id, tramo_id, distancia_m, escala)


def separaciones_excedidas(
    red: RedDeMuros,
    planes: Mapping[str, PlanDeTramo],
    escala: float,
    castillos: Sequence[CastilloGuardado],
    vanos: Sequence[VanoParaJamba],
    *,
    anchos: Mapping[str, Decimal] | None = None,
    memoria: RedEnMemoria | None = None,
) -> list[tuple[tuple[str, ...], Decimal, Decimal]]:
    """Donde hay más distancia entre dos castillos que la que pide el artefacto, medida sobre el muro recto completo y descontando los vanos que queden en medio:
    `(tramos del muro recto, distancia, separación que se pide)`. Solo avisa: nunca bloquea. Entre dos castillos o entre un castillo y la punta del muro."""
    de_la_hoja = PlanDeTramo.de_la_hoja(ReglasDeCastillos())
    m = memoria if memoria is not None else red_en_memoria(red, escala, planes, anchos)
    if m.partida:
        planes = {**planes, **{vid: planes.get(real, de_la_hoja) for vid, (real, _) in m.partes.items()}}
        return [
            (tuple(dict.fromkeys(m.id_real(t) for t in tramos_)), distancia, pide)
            for tramos_, distancia, pide in separaciones_excedidas(
                m.red, planes, escala, [m.guardado_virtual(g) for g in castillos],
                [replace(v, tramo_id=t or v.tramo_id, posicion_m=d if d is not None else v.posicion_m) for v in vanos for t, d in [m.a_virtual(v.tramo_id, v.posicion_m)]],
                anchos=anchos, memoria=RedEnMemoria(m.red),
            )
        ]
    def plan_de(t: str) -> PlanDeTramo:
        return planes.get(t, de_la_hoja)

    avisos: list[tuple[tuple[str, ...], Decimal, Decimal]] = []
    for c in _corridas(red, plan_de, escala):
        sep = c.plan.inter_sep_m
        if sep is None or not c.plan.con_artefacto:
            continue
        puntos: list[Decimal] = [Decimal(0), c.largo]
        for g in castillos:
            if g.suprimido:
                continue
            p = c.posicion(g.nodo_id, g.tramo_id, g.distancia_m)
            if p is not None:
                puntos.append(p)
        vacios: list[tuple[Decimal, Decimal]] = []
        for s in c.segmentos:
            for v in vanos:
                if v.tramo_id == s.tramo.id:
                    x, y = s.posicion(v.posicion_m - v.ancho_m / 2), s.posicion(v.posicion_m + v.ancho_m / 2)
                    vacios.append((min(x, y), max(x, y)))
        puntos = sorted(set(puntos))
        for a, b in pairwise(puntos):
            libre = b - a - sum((max(Decimal(0), min(b, vb) - max(a, va)) for va, vb in vacios), Decimal(0))
            if libre > sep + _EPS:
                avisos.append((tuple(seg.tramo.id for seg in c.segmentos), _q(libre), sep))
    return avisos


def _emparejar(red: RedDeMuros, escala: float, guardados: Sequence[CastilloGuardado], lugares: Sequence[_Lugar]) -> dict[int, CastilloGuardado]:
    """Cada castillo de separación guardado toma el lugar más cercano (a menos de una separación) de los que pide la regla ahora: lo tocado a mano sigue a su lugar aunque los lugares
    cambien (partir, una T nueva, otro muro en línea). Uno a uno: los más cercanos primero."""
    pares: list[tuple[float, str, int]] = []
    por_id = {g.id: g for g in guardados}
    for g in guardados:
        p = _punto(red, g.nodo_id, g.tramo_id, g.distancia_m, escala)
        if p is None:
            continue
        for i, lugar in enumerate(lugares):
            q = _punto(red, lugar.nodo_id, lugar.tramo_id, lugar.distancia_m, escala)
            if q is None:
                continue
            dist = math.hypot(p[0] - q[0], p[1] - q[1])
            if dist < float(lugar.sep):
                pares.append((dist, g.id, i))
    pares.sort()
    asignado: dict[int, CastilloGuardado] = {}
    usados: set[str] = set()
    for _, gid, i in pares:
        if i in asignado or gid in usados:
            continue
        asignado[i] = por_id[gid]
        usados.add(gid)
    return asignado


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


def repartir_al_partir(castillos: Iterable[CastilloGuardado], corte_m: Decimal) -> tuple[list[tuple[str, Decimal]], list[tuple[str, Decimal]]]:
    """De los castillos que cuelgan del tramo que se parte: `(quedan, pasan)`. Los que están antes del corte se quedan en el primer tramo con la misma distancia; los que
    están desde el corte pasan al segundo con la distancia desde el corte. Los quitados (`suprimido`) van igual que los demás: partir no los revive ni los borra, siguen quitados."""
    quedan: list[tuple[str, Decimal]] = []
    pasan: list[tuple[str, Decimal]] = []
    for c in castillos:
        if c.distancia_m is None:
            continue
        if c.distancia_m < corte_m:
            quedan.append((c.id, c.distancia_m))
        else:
            pasan.append((c.id, _q(c.distancia_m - corte_m)))
    return quedan, pasan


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
