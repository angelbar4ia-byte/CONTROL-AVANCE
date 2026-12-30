"""Dónde se mide un concepto en el árbol de la obra: la partida (reordenamiento del Cuantificador, fase 1.3).

El concepto de un elemento vive **en el elemento** (`conceptos_de_elemento`, D-659 §2 y §16): el Paramétrico ya no enlaza por obra una ranura con otro
concepto (se retiró `enlace_ranura`). Lo único que queda de aquel módulo es la pregunta de dónde cae un concepto: la **partida** es el nodo del
árbol de la obra que contiene ese concepto en el nivel, la etapa y el espacio donde se mide; **si falta, el concepto avisa y no cuenta**.

**Una sola regla para saber en qué partida cuenta algo** (`destino_del_concepto`, A1f): puertas, ventanas, piezas, acabados, zonas y capas de muro dicen *dónde*
se miden (`Lugar`) y la regla responde la partida, las opciones si hay duda o que falta. Castillos, cadenas y acero tienen la suya (`partida_en_capa`,
`partida_en_rama`), ya aprobada.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

__all__ = [
    "ActividadSinNodo",
    "Contexto",
    "Destino",
    "Lugar",
    "MotivoSinPartida",
    "Partida",
    "PartidasDeLaObra",
    "PartidasPosibles",
    "SinPartida",
    "destino_del_concepto",
    "destino_en_varias_losas",
    "grado_de_la_variante",
    "opciones_distinguibles",
    "partida_en_capa",
    "partida_en_rama",
    "partida_entre",
    "partidas_posibles",
    "sin_partida_de",
    "texto_de_duda",
    "texto_de_falta",
    "texto_de_varias",
    "variante_preferida",
]


@dataclass(frozen=True, slots=True)
class Contexto:
    """Dónde se mide: el nivel y la etapa del plano o del trazo y el espacio donde cae."""

    nivel_id: UUID | None = None
    etapa_id: UUID | None = None
    espacio_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Partida:
    """Un nodo de concepto del árbol de la obra, con el nivel y la etapa que le dan sus ancestros."""

    id: UUID
    concepto_id: UUID
    nivel_id: UUID | None
    etapa_id: UUID | None
    nombre: str
    orden: int = 0
    espacio_id: UUID | None = None
    """El espacio de la rama del árbol donde está la partida (heredado); `None` = partida general (sin espacio)."""
    ruta: tuple[UUID, ...] = ()
    """Los nodos del camino de la partida, de ella hasta la raíz (0214): sirve para saber si está dentro de una rama, como la losa donde arranca un nivel."""
    ruta_nombres: tuple[str, ...] = ()
    """Los nombres de ese mismo camino (0224): la partida de una capa de acabado se reconoce por la planta o la fachada que nombra."""


def partida_en_capa(partidas: Sequence[Partida], concepto_id: UUID, ctx: Contexto) -> Partida | None:
    """La partida del árbol que contiene el concepto en el espacio, el nivel y la etapa donde se mide. Sin nivel (o sin etapa) en el
    contexto, vale cualquiera. Con espacio, gana la partida de ese espacio y, si no hay, la general (sin espacio); sin espacio solo vale una
    general (una partida de otro espacio nunca cuenta). Con varias, la de menor orden."""
    candidatas = [
        p
        for p in partidas
        if p.concepto_id == concepto_id
        and (ctx.nivel_id is None or p.nivel_id == ctx.nivel_id)
        and (ctx.etapa_id is None or p.etapa_id == ctx.etapa_id)
        and (p.espacio_id is None or p.espacio_id == ctx.espacio_id)
    ]
    return min(
        candidatas,
        key=lambda p: (0 if ctx.espacio_id is not None and p.espacio_id == ctx.espacio_id else 1, p.orden, p.nombre),
        default=None,
    )


def partida_en_rama(partidas: Sequence[Partida], concepto_id: UUID, rama_id: UUID, espacio_id: UUID | None = None) -> Partida | None:
    """La partida del concepto que está DENTRO de una rama del árbol (la losa donde arranca el nivel de un castillo): no mira el nivel ni la etapa que le dan sus ancestros, porque
    la rama de una losa cuelga del nivel de abajo. Con espacio, gana la de ese espacio y, si no hay, la general; con varias, la de menor orden."""
    candidatas = [p for p in partidas if p.concepto_id == concepto_id and rama_id in p.ruta and (p.espacio_id is None or p.espacio_id == espacio_id)]
    return min(candidatas, key=lambda p: (0 if espacio_id is not None and p.espacio_id == espacio_id else 1, p.orden, p.nombre), default=None)


@dataclass(frozen=True, slots=True)
class ActividadSinNodo:
    """Una actividad de la obra que no cuelga de ningún nodo del árbol (el concepto puesto con «Elegir del catálogo»)."""

    id: UUID
    concepto_id: UUID
    nivel_id: UUID | None
    nombre: str
    nivel: str | None = None
    """Cómo se llama su nivel, para distinguirla en un aviso."""


@dataclass(frozen=True, slots=True)
class PartidasPosibles:
    """Dónde puede contar un concepto en la obra. Solo uno de los tres primeros viene lleno; si ninguno, ninguna actividad lo puede recibir."""

    nodos: tuple[Partida, ...] = ()
    """Los nodos del árbol que tienen al menos una actividad: entre ellos se elige."""
    actividad: ActividadSinNodo | None = None
    """Sin nodos con actividad: la actividad sin nodo en que cuenta."""
    varias: tuple[ActividadSinNodo, ...] = ()
    """Sin nodos con actividad: varias actividades sin nodo y ninguna es la única del nivel."""


def partidas_posibles(
    partidas: Sequence[Partida],
    concepto_id: UUID,
    *,
    nodos_con_actividad: Set[UUID],
    sin_nodo: Sequence[ActividadSinNodo],
    nivel_id: UUID | None = None,
) -> PartidasPosibles:
    """Las partidas posibles de un concepto, en este orden: **los nodos del árbol con al menos una actividad** (un nodo sin actividad se ignora en todo)
    y, si ninguno tiene, **las actividades sin nodo** del concepto: la única que haya o, con varias, la única cuyo nivel sea `nivel_id` (donde se mide)."""
    nodos = tuple(p for p in partidas if p.concepto_id == concepto_id and p.id in nodos_con_actividad)
    if nodos:
        return PartidasPosibles(nodos=nodos)
    sueltas = tuple(a for a in sin_nodo if a.concepto_id == concepto_id)
    if len(sueltas) == 1:
        return PartidasPosibles(actividad=sueltas[0])
    del_nivel = [a for a in sueltas if nivel_id is not None and a.nivel_id == nivel_id]
    if len(del_nivel) == 1:
        return PartidasPosibles(actividad=del_nivel[0])
    return PartidasPosibles(varias=sueltas)


# ── La regla: en qué partida cuenta algo según dónde se mide ──────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Lugar:
    """Dónde se mide una cosa. Lo que no se sabe va vacío: la regla simplemente no puede usar ese paso."""

    planta_id: str | None = None
    """La planta (nivel de obra): con ella se guarda lo que se elige a mano."""
    nivel_de_planta: UUID | None = None
    """El nivel del catálogo de esa planta."""
    nombres_de_planta: tuple[str, ...] = ()
    """Cómo puede nombrarla una rama («PB», «PLANTA BAJA»)."""
    espacio_id: UUID | None = None
    rama_de_losa: UUID | None = None
    """La rama de la losa de la que cuelga (0214)."""
    etapa_id: UUID | None = None
    altura_m: Decimal | None = None
    """La altura de piso a techo de su nivel (D-662)."""
    guia: UUID | None = None
    """La actividad desde la que la persona empezó a trazar."""
    cara: str | None = None
    """``interior`` o ``fachada`` en una cara de muro; ``None`` en lo demás (una puerta, un mueble o un piso ni buscan ni excluyen la fachada)."""
    numero_de_planta: int | None = None
    """Cimentación 0, planta baja 1 (la primera arriba de ella), las de arriba y la azotea 2 en adelante."""
    niveles_de_cimentacion: frozenset[UUID] = frozenset()
    niveles_altos: frozenset[UUID] = frozenset()
    """Los niveles del catálogo de la cimentación y de lo que está arriba de la planta baja en esa obra."""
    nivel_de_la_cosa: str | None = None
    """El nivel de piso a techo (D-662) de la cosa: con él se sabe dónde arranca su muro."""
    rama: str | None = None
    """La rama que escribió quien hizo el artefacto (A2): sus conceptos van ahí si la obra la tiene."""


@dataclass(frozen=True)
class PartidasDeLaObra:
    """Lo que hay que saber de una obra para decidir: sus partidas, cuáles tienen actividad y lo que se eligió a mano."""

    partidas: tuple[Partida, ...] = ()
    nodos_con_actividad: frozenset[UUID] = frozenset()
    sin_nodo: tuple[ActividadSinNodo, ...] = ()
    elegidas: Mapping[tuple[str, str | None, bool], UUID] = field(default_factory=dict)
    """``(concepto, planta, fachada)`` → nodo elegido."""
    actividades: Mapping[UUID, tuple[UUID | None, UUID | None]] = field(default_factory=dict)
    """``actividad → (concepto, nodo)``: para saber a qué partida apunta la guía de un trazo."""


@dataclass(frozen=True, slots=True)
class Destino:
    """La respuesta de la regla. Cuenta en ``partida`` (un nodo del árbol) o en ``actividad`` (una sin nodo); si ninguna, hay duda (``opciones`` o ``varias``)
    o el concepto falta en el presupuesto."""

    partida: Partida | None = None
    actividad: ActividadSinNodo | None = None
    opciones: tuple[Partida, ...] = ()
    varias: tuple[ActividadSinNodo, ...] = ()
    en_su_lugar: bool = field(default=False, compare=False)
    """Si donde cuenta es su lugar (la guía, lo elegido, la rama de su espacio o de su losa, o su planta) y no la única partida de la obra en otro lado."""

    @property
    def cuenta(self) -> bool:
        return self.partida is not None or self.actividad is not None


_FACHADA = ("FACHADA", "FACHADAS")


def _llano(texto: str) -> str:
    sin = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return " ".join(sin.upper().split())


def _nombra_la_fachada(p: Partida) -> bool:
    return any(palabra in _FACHADA for n in p.ruta_nombres for palabra in _llano(n).split())


def _ramas(p: Partida) -> tuple[str, ...]:
    """Las ramas donde está la partida, sin su propio nombre: «LAVAMANOS CIM SAN» o «K1 - 4.00 ACERO» son la descripción del concepto, no dónde va."""
    return p.ruta_nombres[1:]


def _nombra_la_planta(p: Partida, nombres: Sequence[str]) -> bool:
    llanos = [_llano(n) for n in nombres if n]
    return any(ruta == n or ruta.endswith(f" {n}") for ruta in map(_llano, _ramas(p)) for n in llanos)


def _nombra_la_altura(p: Partida, altura_m: Decimal) -> bool:
    """La rama nombra la altura como número completo y con dos decimales: «3.00» no está en «13.00» ni en «3.000»."""
    entero, decimales = str(altura_m.quantize(Decimal("0.01"), ROUND_HALF_UP)).split(".")
    patron = re.compile(rf"(?<![\d.,]){entero}[.,]{decimales}(?![.,]?\d)")
    return any(patron.search(n) for n in _ramas(p))


_CIMENTACION = re.compile(r"\b(CIM|CIMENTACION)\b")
_ALTA = re.compile(r"\b(PA|PLANTA ALTA|AZ|AZOTEA)\b")


def _entre_cimentacion_y_lo_alto(p: Partida, lugar: Lugar) -> bool:
    """La partida es de cimentación y la cosa está arriba de la planta baja, o al revés. Planta baja y cimentación sí se comparten: la salida de un muro de PB va
    en la losa de cimentación."""
    if lugar.numero_de_planta is None:
        return False
    nombres = [_llano(n) for n in _ramas(p)]
    if lugar.numero_de_planta >= 2:
        return p.nivel_id in lugar.niveles_de_cimentacion or any(_CIMENTACION.search(n) for n in nombres)
    if lugar.numero_de_planta == 0:
        return p.nivel_id in lugar.niveles_altos or any(_ALTA.search(n) for n in nombres)
    return False


def _desempatar(candidatas: list[Partida], lugar: Lugar) -> Partida | None:
    """La de la etapa del trazo y, si no queda una, la que nombra la altura de su nivel. ``None``: sigue la duda."""
    if len(candidatas) == 1:
        return candidatas[0]
    if lugar.etapa_id is not None:
        de_la_etapa = [p for p in candidatas if p.etapa_id == lugar.etapa_id]
        if len(de_la_etapa) == 1:
            return de_la_etapa[0]
        candidatas = de_la_etapa or candidatas
    if lugar.altura_m is not None:
        de_la_altura = [p for p in candidatas if _nombra_la_altura(p, lugar.altura_m)]
        if len(de_la_altura) == 1:
            return de_la_altura[0]
    return None


def partida_entre(candidatas: Sequence[Partida], lugar: Lugar, elegida: UUID | None = None) -> tuple[Partida | None, list[Partida]]:
    """``(partida, opciones)`` entre las partidas de UN concepto, en este orden: la elegida a mano → las de la rama de su artefacto → las de la rama de su espacio y, después, las de la rama de su
    losa → la única de la obra (aunque su rama nombre otra planta, salvo entre cimentación y lo que no está encima de ella) → en fachada, la única cuya rama nombra
    la fachada → las de su planta (mismo nivel del catálogo o su rama la nombra). Entre varias de un mismo paso desempatan la etapa y la altura de su nivel. Con duda
    no se elige: se regresan las opciones. Nunca la primera."""
    todas = sorted(candidatas, key=lambda p: (p.orden, p.nombre, str(p.id)))
    if elegida is not None:
        hallada = next((p for p in todas if p.id == elegida), None)
        if hallada is not None:
            return hallada, []
    de_su_rama = [p for p in todas if _en_la_rama(p, lugar.rama)]
    if de_su_rama:  # la escribió una persona: no pasa por la salvedad de cimentación
        if len(de_su_rama) == 1:
            return de_su_rama[0], []
        de_su_planta = [p for p in de_su_rama if _es_de_su_planta(p, lugar)]
        suyas = de_su_planta or de_su_rama
        # La altura de un nivel solo dice algo dentro de su planta: la de arriba puede medir lo mismo que la losa de abajo.
        hallada = _desempatar(suyas, lugar if de_su_planta else replace(lugar, altura_m=None))
        return (hallada, []) if hallada is not None else (None, suyas)
    generales = [p for p in todas if p.espacio_id is None]
    de_la_rama = [p for p in todas if lugar.espacio_id is not None and p.espacio_id == lugar.espacio_id]
    if not de_la_rama and lugar.rama_de_losa is not None:
        de_la_rama = [p for p in generales if lugar.rama_de_losa in p.ruta]
    if de_la_rama:
        hallada = _desempatar(de_la_rama, lugar)
        return (hallada, []) if hallada is not None else (None, de_la_rama)
    if not generales:  # todas son de otros espacios: hay dónde ponerlo, pero alguien tiene que decirlo
        return None, todas
    if len(generales) == 1:
        return (None, generales) if _entre_cimentacion_y_lo_alto(generales[0], lugar) else (generales[0], [])
    de_fachada = [p for p in generales if _nombra_la_fachada(p)] if lugar.cara == "fachada" else []
    if len(de_fachada) == 1:
        return de_fachada[0], []
    de_la_planta = [
        p
        for p in generales
        if (lugar.cara != "interior" or not _nombra_la_fachada(p))
        and _es_de_su_planta(p, lugar)
    ]
    if de_la_planta:
        hallada = _desempatar(de_la_planta, lugar)
        if hallada is not None:
            return hallada, []
    # Las opciones son solo aquellas entre las que está la duda.
    return None, next((duda for duda in (de_fachada, de_la_planta) if len(duda) >= 2), generales)


def _en_la_rama(p: Partida, rama: str | None) -> bool:
    """La partida cuelga de un capítulo que se llama así (el nombre completo, sin contar el suyo)."""
    return bool(rama) and _llano(rama or "") in {_llano(n) for n in _ramas(p)}


def _es_de_su_planta(p: Partida, lugar: Lugar) -> bool:
    return (lugar.nivel_de_planta is not None and p.nivel_id == lugar.nivel_de_planta) or _nombra_la_planta(p, lugar.nombres_de_planta)


def _esta_en_su_lugar(p: Partida, lugar: Lugar, elegida: UUID | None) -> bool:
    return (
        p.id == elegida
        or _en_la_rama(p, lugar.rama)
        or (lugar.espacio_id is not None and p.espacio_id == lugar.espacio_id)
        or (lugar.rama_de_losa is not None and lugar.rama_de_losa in p.ruta)
        or _es_de_su_planta(p, lugar)
        or (lugar.cara == "fachada" and _nombra_la_fachada(p))  # la rama de fachada es el lugar de lo de fachada, aunque no diga la planta
    )


def grado_de_la_variante(destino: Destino | None) -> int:
    """Qué tan bien le queda a una salida una variante de su aparato: 1 tiene partida en su lugar, 2 cuenta en otro lado (la única de la obra), 3 no cuenta."""
    if destino is None or not destino.cuenta:
        return 3
    return 1 if destino.en_su_lugar else 2


def variante_preferida(destinos: Mapping[str, Destino]) -> str | None:
    """La de mejor grado y, entre iguales, la primera del catálogo (``destinos`` viene en ese orden); ``None`` si ninguna cuenta."""
    mejor = min(destinos, key=lambda clave: grado_de_la_variante(destinos[clave]), default=None)
    return mejor if mejor is not None and destinos[mejor].cuenta else None


def destino_del_concepto(obra: PartidasDeLaObra, concepto_id: UUID, lugar: Lugar) -> Destino:
    """Dónde cuenta un concepto medido en ``lugar``. Primero la partida con la que se empezó a trazar, si es de este concepto; después solo compiten las partidas
    con actividad (`partidas_posibles`) y decide `partida_entre`."""
    if lugar.guia is not None:
        concepto_guia, nodo_guia = obra.actividades.get(lugar.guia, (None, None))
        if concepto_guia == concepto_id:
            if nodo_guia is None:
                suelta = next((a for a in obra.sin_nodo if a.id == lugar.guia), None)
                if suelta is not None:
                    return Destino(actividad=suelta, en_su_lugar=True)
            else:
                guiada = next((p for p in obra.partidas if p.id == nodo_guia), None)
                if guiada is not None:
                    return Destino(partida=guiada, en_su_lugar=True)
    posibles = partidas_posibles(
        obra.partidas, concepto_id, nodos_con_actividad=obra.nodos_con_actividad, sin_nodo=obra.sin_nodo, nivel_id=lugar.nivel_de_planta
    )
    if not posibles.nodos:
        suelta = posibles.actividad
        return Destino(actividad=suelta, varias=posibles.varias, en_su_lugar=suelta is not None and suelta.nivel_id is not None and suelta.nivel_id == lugar.nivel_de_planta)
    fachada = lugar.cara == "fachada"
    elegida = obra.elegidas.get((str(concepto_id), None if fachada else lugar.planta_id, fachada))
    partida, opciones = partida_entre(posibles.nodos, lugar, elegida)
    return Destino(partida=partida, opciones=tuple(opciones), en_su_lugar=partida is not None and _esta_en_su_lugar(partida, lugar, elegida))


def destino_en_varias_losas(obra: PartidasDeLaObra, concepto_id: UUID, lugares: Sequence[Lugar]) -> Destino:
    """Cuando el muro arranca en varias losas: si todas dan la misma partida, esa; si no, es duda entre lo que dan."""
    destinos = [destino_del_concepto(obra, concepto_id, lugar) for lugar in lugares]
    primero = destinos[0]
    if all(d == primero for d in destinos) or (primero.cuenta and all(d.partida == primero.partida and d.actividad == primero.actividad for d in destinos)):
        return replace(primero, en_su_lugar=all(d.en_su_lugar for d in destinos))
    opciones = {p.id: p for d in destinos for p in ((d.partida,) if d.partida is not None else d.opciones)}
    varias = {a.id: a for d in destinos for a in d.varias}
    return Destino(opciones=tuple(opciones.values()), varias=() if opciones else tuple(varias.values()))


# ── Cómo se dice ──────────────────────────────────────────────────────────────────────────────────


def _rama(p: Partida) -> str:
    return " › ".join(reversed(p.ruta_nombres[1:])) or p.nombre


def opciones_distinguibles(opciones: Sequence[Partida]) -> list[tuple[Partida, list[str], str]]:
    """``(partida, rama de la raíz a la hoja, nombre)`` en orden de rama. Dos partidas con la misma rama y el mismo nombre se numeran para poder distinguirlas."""
    ordenadas = sorted(opciones, key=lambda o: (o.ruta_nombres[::-1], o.orden, str(o.id)))
    veces: dict[tuple[tuple[str, ...], str], int] = {}
    for o in ordenadas:
        veces[(o.ruta_nombres[1:], o.nombre)] = veces.get((o.ruta_nombres[1:], o.nombre), 0) + 1
    vistas: dict[tuple[tuple[str, ...], str], int] = {}
    salida = []
    for o in ordenadas:
        llave = (o.ruta_nombres[1:], o.nombre)
        nombre = o.nombre
        if veces[llave] > 1:
            vistas[llave] = vistas.get(llave, 0) + 1
            nombre = f"{o.nombre} ({vistas[llave]} de {veces[llave]})"
        salida.append((o, list(reversed(o.ruta_nombres[1:])), nombre))
    return salida


def texto_de_falta(clave: str) -> str:
    return f"{clave} no está en el presupuesto de la obra: ponlo con «Elegir del catálogo»; mientras tanto no cuenta."


def texto_de_duda(clave: str, donde: str, opciones: Sequence[Partida]) -> str:
    rutas = [(_rama(o), nombre) for o, _, nombre in opciones_distinguibles(opciones)]
    if len({r for r, _ in rutas}) < len(rutas):  # dos partidas en la misma rama: se dice cuál es cada una
        lista = " o ".join(sorted(f"{r} › {n}" for r, n in rutas))
    else:
        lista = ", ".join(sorted(r for r, _ in rutas))
    return f"{clave} en {donde} puede ir en: {lista}."


def texto_de_varias(clave: str, varias: Sequence[ActividadSinNodo]) -> str:
    lista = " o ".join(sorted(f"{a.nombre} ({a.nivel or 'sin nivel'})" for a in varias))
    return f"{clave} puede contar en {lista}: no se escribe en ninguna."


class MotivoSinPartida(StrEnum):
    ELIGE = "elige_su_partida"
    FALTA = "falta_partida"
    VARIAS = "varias_partidas"


@dataclass(frozen=True)
class SinPartida:
    """Por qué algo medido no tiene partida: lo que se dice y, si hay que elegir, entre cuáles."""

    motivo: MotivoSinPartida
    texto: str
    planta_id: str | None = None
    planta: str | None = None
    opciones: tuple[Partida, ...] = ()
    retenido: bool = True
    """No se escribe en ninguna parte. Con ``False`` (falta la partida) todavía puede alimentar una matriz interna de otra actividad, como siempre."""
    fachada: bool = False
    """Lo medido es de fachada: lo que se elige a mano se guarda para la fachada, sin planta."""


def sin_partida_de(destino: Destino, clave: str, lugar: Lugar, planta: str | None = None, *, puede_ir_a_una_matriz: bool = True) -> SinPartida | None:
    """``None`` si cuenta. Un concepto sin ninguna partida puede ser la matriz interna de otra actividad: entonces no se retiene."""
    if destino.cuenta:
        return None
    fachada = lugar.cara == "fachada"
    donde = "la fachada" if fachada else planta or next((n for n in lugar.nombres_de_planta if n), "su planta")
    planta_id = None if fachada else lugar.planta_id
    if destino.opciones:
        return SinPartida(MotivoSinPartida.ELIGE, texto_de_duda(clave, donde, destino.opciones), planta_id, planta, destino.opciones, fachada=fachada)
    if destino.varias:
        return SinPartida(MotivoSinPartida.VARIAS, texto_de_varias(clave, destino.varias), planta_id, planta, fachada=fachada)
    return SinPartida(MotivoSinPartida.FALTA, texto_de_falta(clave), planta_id, planta, retenido=not puede_ir_a_una_matriz, fachada=fachada)
