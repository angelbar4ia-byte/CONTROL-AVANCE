"""Qué pasa con las sucesoras cuando se mueve la fecha de una actividad (0215, 0218).

Vale para una reprogramación que se aplica, para una fecha editada a mano, para una
duración nueva, que mueve el término, y para otros vínculos, que mueven el inicio. La
fecha nueva mueve la actividad **también en la ruta crítica** y con ella a lo que le sigue:

* las sucesoras **libres** se recorren solas. Las que tienen fechas capturadas las
  recorren los mismos días hábiles que se movió el día al que las mandan sus
  predecesoras, para adelante o para atrás; las demás las deriva el motor;
* las **asignadas** a un contratista no se mueven (P-4): se quedan donde están y se
  avisa a dónde las empujaría el cambio, para que alguien proponga su reprogramación;
* las que **ya empezaron** o tienen un **arranque fijo** tampoco se mueven, y también se
  avisan. Lo que cuelga de una que se queda quieta no se recorre por culpa de ella;
* la que se **refuerza** con más cuadrillas dura menos (`reforzar`). Empieza cuando su
  predecesora la deja, pero puede terminar cuando ya estaba programada, y entonces lo
  que sigue no se recorre.

La que cambia de **vínculos** sigue a sus predecesoras nuevas con las mismas excepciones, y
también se avisa: se atrasa si la empujan más allá de donde está y se adelanta si iba pegada
a las de antes. Si le sobra lugar o se queda sin predecesoras, conserva su fecha capturada.

La que se queda sin **arranque fijo** conserva su día —como fecha capturada, si nada más la
detiene ahí— y se recorre solo si sus predecesoras terminan después. En una obra sin fecha de
arranque el ancla no era un día: va a donde la dejan ellas.

A varias se les quita de una vez (`quitar_arranques_fijos`) con la misma regla, pero nunca
adelanta a ninguna: en una obra sin fecha de arranque conserva su ancla la que sin ella se iría
antes. Son las que aún no tienen vínculos, y quitárselas amontonaría el programa en el día 1.

Para que «quedarse quieta» sea cierto en la ruta crítica, la que el cambio sacaría de su
lugar recibe un ancla (`inicio_dias`) en el día que ya tenía. Si ese día es de antes del
arranque de la obra ya no dice ninguno, y su lugar es el que le da la ruta.

Cuando la que se mueve es la obra (`recorrer_obra`), lo que cuenta sus días desde el arranque
se recorre solo. Las fechas capturadas lo siguen con esta misma regla, así que el programa se
mueve completo y conserva sus huecos. Las asignadas y las que ya empezaron conservan la suya, y
lo que va detrás de una de ellas la espera: se recorrerá cuando la reprogramen, no dos veces.

El desplazamiento se mide entre dos cálculos que solo difieren en la ventana de la
actividad reprogramada —la que tenía y la aceptada—, no contra la ruta vigente: una obra
cuyas fechas capturadas ya no coincidían con la ruta movería a sus sucesoras de más. En
los dos, cada actividad está donde de verdad está, con sus fechas capturadas.

Módulo puro: sin BD ni FastAPI (§12.11).
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_CEILING, Decimal
from enum import StrEnum
from typing import Any

from obractrl.domain.programacion.calendario import CalendarioLaboral
from obractrl.domain.programacion.cpm import (
    CicloEnGrafoError,
    Lugar,
    NodoCPM,
    ResultadoCPM,
    Tramo,
    calcular_cpm,
    pasada_adelante,
    span_de,
    trabajo_de,
)
from obractrl.domain.programacion.reglas import (
    ActividadProgramable,
    ErrorDeProgramacion,
    nodos_cpm,
)

__all__ = [
    "MAX_CUADRILLAS",
    "ArranquesQuitados",
    "Cascada",
    "FechaConservada",
    "MotivoDeQuedarse",
    "ObraRecorrida",
    "SucesoraAfectada",
    "quitar_arranques_fijos",
    "recorrer_obra",
    "recorrer_sucesoras",
    "reforzar",
]

MAX_CUADRILLAS = 50
"""El mismo tope que `ck_actividad_cuadrillas`."""

_MAX_SUGERIDAS = 10
"""Más que esto no es un refuerzo que se proponga solo: se dice que no alcanza."""


class MotivoDeQuedarse(StrEnum):
    ASIGNADA = "asignada"
    INICIADA = "iniciada"
    ARRANQUE_FIJO = "arranque_fijo"
    SIN_FECHA_DE_ARRANQUE = "sin_fecha_de_arranque"
    """La obra no la tiene, y sin su ancla la actividad se iría antes de su día."""


@dataclass(frozen=True, slots=True)
class SucesoraAfectada:
    actividad_id: str
    inicio_anterior: date
    inicio_nuevo: date
    """A dónde se recorrió o, si se quedó quieta, a dónde la empujaría el cambio."""
    motivo: MotivoDeQuedarse | None = None
    """Por qué no se movió. `None` = se recorrió."""
    termino_anterior: date | None = field(default=None, compare=False)
    termino_nuevo: date | None = field(default=None, compare=False)
    cuadrillas: int = field(default=1, compare=False)
    """Con cuántas queda, ya contando el refuerzo."""
    cuadrillas_sugeridas: int | None = field(default=None, compare=False)
    """Con cuántas terminaría cuando ya estaba programada. `None` = no hace falta o ni
    con `_MAX_SUGERIDAS` alcanza."""

    @property
    def se_movio(self) -> bool:
        return self.motivo is None


@dataclass(frozen=True, slots=True)
class Cascada:
    cambios: dict[str, dict[str, Any]]
    """Por actividad, los campos de `ActividadProgramable` que hay que escribir."""
    sucesoras: tuple[SucesoraAfectada, ...] = ()
    """Las que dependen de la editada y, si cambiaron sus vínculos o se le quitó el arranque
    fijo, antes que ellas la editada misma: también sigue a sus predecesoras."""


@dataclass(frozen=True, slots=True)
class ArranquesQuitados:
    sueltas: tuple[str, ...]
    """Las que se quedan sin arranque fijo."""
    conservan: dict[str, MotivoDeQuedarse]
    """Las que se pidieron y lo conservan, con el porqué."""
    cascada: Cascada
    """Lo que hay que escribir, en ellas y en las demás, y a cuáles mueve o empuja."""


@dataclass(frozen=True, slots=True)
class FechaConservada:
    """Las fechas capturadas de una que no sigue al arranque de la obra."""

    actividad_id: str
    motivo: MotivoDeQuedarse
    fecha_inicio: date | None
    fecha_termino: date | None
    inicio_con_la_obra: date | None
    """La que tendría si lo hubiera seguido: la que hay que proponer al reprogramarla."""
    termino_con_la_obra: date | None
    antes_del_arranque: bool = False
    """Empezaría antes que la obra."""


@dataclass(frozen=True, slots=True)
class ObraRecorrida:
    dias: int = 0
    """Días hábiles que se movió el arranque; negativo si se adelantó."""
    cambios: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Por actividad, los campos de `ActividadProgramable` que hay que escribir."""
    recorridas: tuple[str, ...] = ()
    """Las que cambian de fecha, la tengan capturada o no."""
    conservan: tuple[FechaConservada, ...] = ()
    esperan: tuple[str, ...] = ()
    """Libres que no se mueven porque van detrás de una que conserva su fecha."""


class _Programa:
    """La obra como está hoy y las cuentas de días con las que se recorre."""

    def __init__(
        self,
        vigente: Mapping[str, ResultadoCPM],
        arranque: date,
        calendario: CalendarioLaboral,
    ) -> None:
        self._vigente = vigente
        self._calendario = calendario
        self._dia_uno = calendario.primer_habil(arranque)

    # Lo que se ve en pantalla: lo capturado y, donde no hay, lo que calcula el motor.
    def inicio_de(self, a: ActividadProgramable, ruta: Mapping[str, ResultadoCPM]) -> date:
        return a.fecha_inicio or ruta[a.id].inicio_temprano

    def termino_de(self, a: ActividadProgramable, ruta: Mapping[str, ResultadoCPM]) -> date:
        return a.fecha_termino or ruta[a.id].fin_temprano

    def lugar_de(self, a: ActividadProgramable) -> date:
        """El día en que está: el que se ve o, si es de antes del arranque, el de la ruta."""
        dia = self._calendario.primer_habil(self.inicio_de(a, self._vigente))
        return dia if dia >= self._dia_uno else self._vigente[a.id].inicio_temprano

    def sumar(self, dia: date, dias: float) -> date:
        return self._calendario.conversor(dia)(dias)

    def recorrer(self, a: ActividadProgramable, dias: float) -> ActividadProgramable:
        """Con sus fechas capturadas `dias` más tarde; las que no tiene se quedan así."""
        if not dias:
            return a
        return replace(
            a,
            fecha_inicio=a.fecha_inicio and self.sumar(a.fecha_inicio, dias),
            fecha_termino=a.fecha_termino and self.sumar(a.fecha_termino, dias),
        )

    def ancla(self, dia: date) -> Decimal:
        return Decimal(max(0, self._calendario.dias_entre(self._dia_uno, dia)))

    def soltar(
        self, a: ActividadProgramable, *, de: date, a_dia: date, la_mandan: date
    ) -> ActividadProgramable:
        """Sin su ancla y con sus fechas recorridas de un día a otro.

        Si sus predecesoras la dejarían antes de `a_dia`, lo que la detenía era el ancla;
        ahora, la fecha de ese día."""
        a = self.recorrer(replace(a, inicio_dias=None), self._calendario.dias_entre(de, a_dia))
        if a.fecha_inicio is None and la_mandan < a_dia:
            a = replace(a, fecha_inicio=a_dia)
        return a

    def detener(self, a: ActividadProgramable, la_mandan: date) -> Decimal | None:
        """El ancla que fija en su sitio a la quieta que el programa sacaría de él."""
        donde = self.lugar_de(a)
        iria = la_mandan
        if a.fecha_inicio is not None:
            iria = max(iria, self._calendario.primer_habil(a.fecha_inicio))
        # A la que ya estaba encimada de sus predecesoras no la movió este cambio si la ruta
        # la deja en el mismo día que antes.
        if iria in (donde, self._vigente[a.id].inicio_temprano):
            return None
        return self.ancla(donde)


def recorrer_sucesoras(
    actividades: Sequence[ActividadProgramable],
    *,
    actividad_id: str,
    fecha_inicio: date | None,
    fecha_termino: date | None,
    arranque: date,
    calendario: CalendarioLaboral,
    asignadas: frozenset[str] = frozenset(),
    fijar_anclas: bool = True,
    editada: ActividadProgramable | None = None,
    trae_inicio: bool = True,
    trae_termino: bool = True,
    refuerzos: Mapping[str, int] | None = None,
) -> Cascada:
    """Lo que hay que escribir para que el programa siga a la fecha aceptada.

    `actividades` es la obra como está hoy; las fechas son las que la actividad debe
    tener al final. `fijar_anclas=False` es para una obra sin fecha de arranque: un ancla
    cuenta días desde él y, sin arranque, se iría corriendo cada día. Entonces no se
    escribe ninguna y a cada actividad solo la detiene su fecha capturada.

    `editada` es la actividad con lo que la misma edición le cambió a su estructura. Si
    cambió su duración o sus tramos, esos mandan y no se deducen de las fechas. Si ya no
    trae el ancla que tenía, se le quitó el arranque fijo.

    Con `trae_inicio=False` o `trae_termino=False` esa fecha nadie la pidió, es la que ya
    tenía, y sigue a lo que cambió: el inicio a los vínculos, y el término al inicio y a la
    duración. Las de una asignada no: esperan su reprogramación (P-4).

    `refuerzos` son las cuadrillas nuevas de la actividad o de sus sucesoras.
    """
    refuerzos = dict(refuerzos or {})
    por_id = {a.id: a for a in actividades}
    editada = editada or por_id[actividad_id]
    try:
        vigente = calcular_cpm(nodos_cpm(actividades), arranque, calendario=calendario)
    except CicloEnGrafoError:
        # Ya traía un ciclo, que quizá estos vínculos deshacen. Sin una ruta de antes con
        # qué comparar, se mide con ellos.
        por_id[actividad_id] = replace(
            por_id[actividad_id], dependencias=editada.dependencias
        )
        actividades = list(por_id.values())
        vigente = calcular_cpm(nodos_cpm(actividades), arranque, calendario=calendario)
    movida = por_id[actividad_id]
    fecha_de = calendario.conversor(arranque)
    programa = _Programa(vigente, arranque, calendario)
    inicio_de, termino_de = programa.inicio_de, programa.termino_de
    sumar, recorrer, ancla = programa.sumar, programa.recorrer, programa.ancla

    def a_donde_la_mandan(a: ActividadProgramable) -> date:
        """El día al que sus predecesoras mandan a la editada si queda como `a`."""
        obra = [a if otra.id == actividad_id else otra for otra in actividades]
        lugar = pasada_adelante(nodos_cpm(obra), arranque, calendario=calendario)[a.id]
        return fecha_de(lugar.empuje)

    toca_fechas = (fecha_inicio, fecha_termino) != (movida.fecha_inicio, movida.fecha_termino)
    duracion_dada = (editada.duracion_dias, editada.tramos) != (
        movida.duracion_dias,
        movida.tramos,
    )
    # La ventana que se capturó ya dice cuánto dura con más gente.
    se_acorta = actividad_id in refuerzos and not (
        duracion_dada or fecha_termino != movida.fecha_termino
    )
    revinculada = editada.dependencias != movida.dependencias
    suelta = movida.inicio_dias is not None and editada.inicio_dias is None
    sigue_vinculos = revinculada and not trae_inicio and not suelta
    solo_vinculos = sigue_vinculos and not trae_termino
    # Cambiar lo que dura no cambia cuándo empieza: la sigue colocando el motor.
    solo_dura_distinto = (
        not toca_fechas
        and not revinculada
        and not suelta
        and (duracion_dada or bool(refuerzos))
    )

    # --- A dónde la mandan sus vínculos nuevos ---------------------------------
    inicio_antes, estaba = inicio_de(movida, vigente), programa.lugar_de(movida)
    sitio = destino = calendario.primer_habil(inicio_antes)
    motivo = _motivo_de_quedarse(movida, asignadas) if sigue_vinculos else None
    # Sin predecesoras nadie la manda a otro día: conserva el que se capturó.
    if sigue_vinculos and (
        movida.fecha_inicio is None or any(dep.ref in por_id for dep in editada.dependencias)
    ):
        nueva = reforzar(editada, refuerzos[actividad_id]) if se_acorta else editada
        la_mandan = a_donde_la_mandan(nueva)
        if _la_mueve(a_donde_la_mandan(movida), la_mandan, estaba):
            destino = la_mandan
    if destino != sitio and motivo is None:
        fecha_inicio = fecha_inicio and destino
        if not trae_termino and fecha_termino is not None:
            fecha_termino = sumar(fecha_termino, calendario.dias_entre(sitio, destino))

    # --- La ventana de la reprogramada: la que tenía y la aceptada -------------
    span = _span(movida)
    # Sin término capturado, lo que mide su barra en la ruta: una predecesora pudo
    # empujarla más allá del inicio que se capturó, y eso no la hace más larga.
    en_la_ruta = vigente[actividad_id]
    fin_de_la_barra = sumar(
        inicio_antes, calendario.dias_entre(en_la_ruta.inicio_temprano, en_la_ruta.fin_temprano)
    )
    termino_antes = movida.fecha_termino or fin_de_la_barra
    inicio = fecha_inicio or (destino if motivo is None and destino != sitio else inicio_antes)
    termino = fecha_termino or sumar(
        termino_antes, calendario.dias_entre(inicio_antes, inicio)
    )
    if (sigue_vinculos or suelta) and trae_termino and termino < inicio:
        raise ErrorDeProgramacion(
            f"Así la actividad empezaría el {inicio}, después del término que se capturó "
            f"({termino})."
        )
    # La duración cambia en lo que cambió la ventana, no se iguala a ella: así vale lo
    # mismo si las fechas se capturaron contando el último día o sin contarlo.
    ventana = calendario.dias_entre(inicio, termino)
    estirado = ventana - calendario.dias_entre(inicio_antes, termino_antes)
    if estirado and calendario.dias_entre(termino_antes, fin_de_la_barra) > 1:
        # No cabía en la que tenía: su duración cambió sin que se moviera su término, como
        # la de una asignada que esperaba esta reprogramación. Dura lo que dice la nueva.
        estirado = ventana - calendario.dias_entre(inicio_antes, fin_de_la_barra)
    termino_por_duracion = (
        duracion_dada
        and fecha_termino is not None
        and not trae_termino
        and actividad_id not in asignadas
    )
    aceptada = editada if duracion_dada or not estirado else _estirar(editada, estirado)
    if se_acorta:
        aceptada = reforzar(aceptada, refuerzos[actividad_id])
        if fecha_termino is not None:
            fecha_termino = sumar(fecha_termino, _span(aceptada) - span)
    elif actividad_id in refuerzos:
        aceptada = replace(aceptada, cuadrillas=refuerzos[actividad_id])
    aceptada = replace(
        aceptada,
        fecha_inicio=fecha_inicio,
        # El que sigue a la duración se sabe al colocarla; el viejo no la detiene.
        fecha_termino=None if termino_por_duracion else fecha_termino,
    )

    # --- Sin su arranque fijo: conserva su día y solo la atrasan sus predecesoras ----
    pegada = no_la_dejan = False
    if suelta:
        # Donde la tenía el ancla, también si su fecha capturada es de antes del arranque.
        sitio = en_la_ruta.inicio_temprano
        la_mandan = a_donde_la_mandan(aceptada)
        destino = max(la_mandan, calendario.primer_habil(inicio) if trae_inicio else sitio)
        if fecha_inicio is None and not fijar_anclas:
            destino = la_mandan
        aceptada = programa.soltar(aceptada, de=inicio, a_dia=destino, la_mandan=la_mandan)
        pegada = la_mandan == destino
        # Se pidió un día en que sus predecesoras todavía no terminan.
        no_la_dejan = trae_inicio and calendario.dias_entre(inicio, destino) != 0
        fecha_inicio, inicio = aceptada.fecha_inicio, destino

    queda = estaba if inicio == inicio_antes else inicio

    # --- Quién se queda quieta -------------------------------------------------
    sucesoras = _sucesoras_de(actividad_id, actividades)
    _exigir_refuerzos_validos(refuerzos, por_id, actividad_id, sucesoras, asignadas)
    # Las sucesoras como quedan antes de moverse: la reforzada termina antes.
    final = {ref: por_id[ref] for ref in sucesoras}
    for ref in refuerzos.keys() & final.keys():
        a = reforzar(por_id[ref], refuerzos[ref])
        acortado = _span(a) - _span(por_id[ref])
        if a.fecha_termino is not None and acortado:
            a = replace(a, fecha_termino=sumar(a.fecha_termino, acortado))
        final[ref] = a
    quietas = {
        ref: razon
        for ref in sucesoras
        if (razon := _motivo_de_quedarse(por_id[ref], asignadas)) is not None
    }
    if motivo is not None:
        quietas[actividad_id] = motivo

    def lugares(
        reprogramada: ActividadProgramable,
        dia: date | None,
        con: Mapping[str, ActividadProgramable],
        ajustar: Callable[[NodoCPM, float], NodoCPM] | None = None,
    ) -> dict[str, Lugar]:
        """Dónde queda cada una con la reprogramada en `dia` y las quietas en su sitio.

        Sin `dia`, la reprogramada va donde la pone el motor, con sus fracciones de día."""
        grafo: list[ActividadProgramable] = []
        for original in actividades:
            a = con.get(original.id, original)
            if a.id == actividad_id:
                a = (
                    reprogramada
                    if dia is None
                    else replace(reprogramada, inicio_dias=ancla(dia), fecha_inicio=None)
                )
            elif a.id in quietas and a.inicio_dias is None:
                a = replace(a, inicio_dias=ancla(programa.lugar_de(a)))
            grafo.append(a)
        return pasada_adelante(
            nodos_cpm(grafo), arranque, calendario=calendario, ajustar=ajustar
        )

    la_pone_el_motor = (
        solo_dura_distinto
        or pegada
        or (solo_vinculos and motivo is None and en_la_ruta.inicio_temprano == estaba)
    )
    antes = lugares(movida, None if la_pone_el_motor else estaba, {})

    def corrido(ref: str, empuje: float) -> int:
        """Cuánto se movió el día al que la mandan sus predecesoras."""
        return calendario.dias_entre(fecha_de(antes[ref].empuje), fecha_de(empuje))

    def llevar(nodo: NodoCPM, empuje: float) -> NodoCPM:
        if nodo.ref not in final or nodo.ref in quietas:
            return nodo
        a = recorrer(final[nodo.ref], corrido(nodo.ref, empuje))
        return replace(
            nodo, inicio_capturado=a.fecha_inicio, termino_capturado=a.fecha_termino
        )

    despues = lugares(aceptada, None if la_pone_el_motor else queda, final, llevar)
    empujada = {ref: fecha_de(lugar.empuje) for ref, lugar in despues.items()}
    if termino_por_duracion:
        en_su_lugar = despues[actividad_id]
        fecha_termino = fecha_de(en_su_lugar.termino)
        if fecha_inicio and fecha_de(en_su_lugar.inicio) != calendario.primer_habil(fecha_inicio):
            # Una predecesora la empuja más allá del inicio capturado, pero se dibuja en él.
            fecha_termino = sumar(fecha_inicio, _span(aceptada))
        aceptada = replace(aceptada, fecha_termino=fecha_termino)

    # --- Cómo queda cada una -----------------------------------------------------
    # La fecha que alguien pidió se fija si sus predecesoras no la mandan ahí.
    if (
        fijar_anclas
        and not suelta
        and not solo_vinculos
        and not solo_dura_distinto
        and (
            movida.inicio_dias is not None
            or empujada[actividad_id] != calendario.primer_habil(queda)
        )
    ):
        aceptada = replace(aceptada, inicio_dias=ancla(queda))
    escritas = {**por_id, **final, actividad_id: aceptada}
    for ref in sucesoras:
        if ref not in quietas:
            escritas[ref] = recorrer(final[ref], corrido(ref, despues[ref].empuje))

    def detener(nodo: NodoCPM, empuje: float) -> NodoCPM:
        if nodo.ref not in quietas or nodo.inicio_dias is not None:
            return nodo
        fija = programa.detener(por_id[nodo.ref], fecha_de(empuje))
        if fija is None:
            return nodo
        escritas[nodo.ref] = replace(escritas[nodo.ref], inicio_dias=fija)
        return replace(nodo, inicio_dias=float(fija))

    if fijar_anclas:
        pasada_adelante(
            nodos_cpm(list(escritas.values())), arranque, calendario=calendario, ajustar=detener
        )
    ruta = calcular_cpm(nodos_cpm(list(escritas.values())), arranque, calendario=calendario)

    # --- Qué se avisa ------------------------------------------------------------
    afectadas: list[SucesoraAfectada] = []
    siguen = sucesoras
    if sigue_vinculos or no_la_dejan or (suelta and not trae_inicio):
        siguen = [actividad_id, *sucesoras]
        empujada[actividad_id] = estaba if destino == sitio else destino
    for ref in siguen:
        a = por_id[ref]
        mostrado = inicio_de(a, vigente)
        termino_mostrado = termino_de(a, vigente)
        if ref in quietas:
            if _la_mueve(fecha_de(antes[ref].empuje), empujada[ref], programa.lugar_de(a)):
                afectadas.append(
                    SucesoraAfectada(
                        ref,
                        mostrado,
                        empujada[ref],
                        quietas[ref],
                        termino_anterior=termino_mostrado,
                        termino_nuevo=sumar(empujada[ref], _span(escritas[ref])),
                        cuadrillas=escritas[ref].cuadrillas,
                    )
                )
            continue

        nuevo = inicio_de(escritas[ref], ruta)
        aunque_no_se_mueva = no_la_dejan if ref == actividad_id else ref in refuerzos
        if nuevo != mostrado or aunque_no_se_mueva:
            afectadas.append(
                SucesoraAfectada(
                    ref,
                    mostrado,
                    nuevo,
                    termino_anterior=termino_mostrado,
                    termino_nuevo=termino_de(escritas[ref], ruta),
                    cuadrillas=escritas[ref].cuadrillas,
                    # A la que se le captura la duración, más gente no la acorta.
                    cuadrillas_sugeridas=None
                    if duracion_dada and ref == actividad_id
                    else _cuadrillas_para_absorber(a, calendario.dias_entre(mostrado, nuevo)),
                )
            )

    return Cascada(
        cambios={
            a.id: cambio
            for a in actividades
            if (cambio := _diferencias(a, escritas[a.id]))
        },
        sucesoras=tuple(afectadas),
    )


def quitar_arranques_fijos(
    actividades: Sequence[ActividadProgramable],
    *,
    de: Collection[str],
    arranque: date,
    calendario: CalendarioLaboral,
    asignadas: frozenset[str] = frozenset(),
    fijar_anclas: bool = True,
) -> ArranquesQuitados:
    """Les quita el arranque fijo a las de `de` que lo tienen, todas a la vez.

    Cada una conserva su día y solo se recorre si una predecesora termina después, con lo que
    le sigue: lo mismo que quitárselo una por una, de la primera a la última. Las asignadas y
    las que ya empezaron lo conservan, porque no se mueven solas.

    `fijar_anclas=False` es una obra sin fecha de arranque (`recorrer_sucesoras`).
    """
    nodos = nodos_cpm(actividades)
    vigente = calcular_cpm(nodos, arranque, calendario=calendario)
    antes = pasada_adelante(nodos, arranque, calendario=calendario)
    fecha_de = calendario.conversor(arranque)
    programa = _Programa(vigente, arranque, calendario)

    quietas = {
        a.id: motivo
        for a in actividades
        if (motivo := _motivo_de_quedarse(a, asignadas)) is not None
    }
    pedidas = [a.id for a in actividades if a.id in de and a.inicio_dias is not None]
    por_soltar = {ref for ref in pedidas if quietas[ref] is MotivoDeQuedarse.ARRANQUE_FIJO}
    conservan = {ref: quietas[ref] for ref in pedidas if ref not in por_soltar}
    for ref in por_soltar:
        del quietas[ref]
    escritas = {a.id: a for a in actividades}

    def acomodar(nodo: NodoCPM, empuje: float) -> NodoCPM:
        a = escritas[nodo.ref]
        la_mandan = fecha_de(empuje)
        if a.id in por_soltar:
            sitio = vigente[a.id].inicio_temprano
            if a.fecha_inicio is None and not fijar_anclas and la_mandan < sitio:
                conservan[a.id] = MotivoDeQuedarse.SIN_FECHA_DE_ARRANQUE
                return nodo
            a = programa.soltar(
                a,
                de=programa.inicio_de(a, vigente),
                a_dia=max(la_mandan, sitio),
                la_mandan=la_mandan,
            )
        elif a.id not in quietas:
            corrido = calendario.dias_entre(fecha_de(antes[a.id].empuje), la_mandan)
            a = programa.recorrer(a, max(0, corrido))
        elif fijar_anclas and a.inicio_dias is None:
            a = replace(a, inicio_dias=programa.detener(a, la_mandan))
        escritas[a.id] = a
        return nodos_cpm([a])[0]

    despues = pasada_adelante(nodos, arranque, calendario=calendario, ajustar=acomodar)
    ruta = calcular_cpm(nodos_cpm(list(escritas.values())), arranque, calendario=calendario)

    afectadas: list[SucesoraAfectada] = []
    for a in actividades:
        mostrado = programa.inicio_de(a, vigente)
        nuevo = programa.inicio_de(escritas[a.id], ruta)
        termino = programa.termino_de(escritas[a.id], ruta)
        motivo = None
        if nuevo == mostrado:
            motivo = quietas.get(a.id)
            la_mandaban, nuevo = fecha_de(antes[a.id].empuje), fecha_de(despues[a.id].empuje)
            if motivo is None or not _la_mueve(la_mandaban, nuevo, programa.lugar_de(a)):
                continue
            termino = programa.sumar(nuevo, _span(a))
        afectadas.append(
            SucesoraAfectada(
                a.id,
                mostrado,
                nuevo,
                motivo,
                termino_anterior=programa.termino_de(a, vigente),
                termino_nuevo=termino,
                cuadrillas=a.cuadrillas,
            )
        )

    return ArranquesQuitados(
        sueltas=tuple(ref for ref in pedidas if ref not in conservan),
        conservan={ref: conservan[ref] for ref in pedidas if ref in conservan},
        cascada=Cascada(
            cambios={
                a.id: cambio
                for a in actividades
                if (cambio := _diferencias(a, escritas[a.id]))
            },
            sucesoras=tuple(afectadas),
        ),
    )


def recorrer_obra(
    actividades: Sequence[ActividadProgramable],
    *,
    arranque: date,
    nuevo: date,
    calendario: CalendarioLaboral,
    asignadas: frozenset[str] = frozenset(),
) -> ObraRecorrida:
    """El programa cuando la obra arranca en `nuevo` y no en `arranque`.

    Lo que cuenta sus días desde el arranque —lo que deriva el motor y los arranques fijos— se
    recorre solo. Las fechas **capturadas** lo siguen: cada una se recorre los días hábiles que se
    movió el día al que la mandan sus predecesoras o, si tiene arranque fijo, los de la obra.

    Las asignadas y las que ya empezaron conservan las suyas, y detienen a lo que va detrás. Si
    el día de una quedó antes de `nuevo`, la ruta la espera en el que le tocaría.
    """
    dias = calendario.dias_entre(arranque, nuevo)
    if not dias:
        return ObraRecorrida()
    vigente = calcular_cpm(nodos_cpm(actividades), arranque, calendario=calendario)
    hoy = _Programa(vigente, arranque, calendario)
    programa = _Programa(vigente, nuevo, calendario)
    dia_uno, nuevo_dia_uno = calendario.primer_habil(arranque), calendario.primer_habil(nuevo)
    fecha_antes, fecha_de = calendario.conversor(arranque), calendario.conversor(nuevo)
    capturado = {
        a.id: calendario.primer_habil(a.fecha_inicio) for a in actividades if a.fecha_inicio
    }

    quietas = {
        a.id: motivo
        for a in actividades
        if (a.fecha_inicio or a.fecha_termino)
        and (motivo := _motivo_de_quedarse(a, asignadas)) is not None
        and motivo is not MotivoDeQuedarse.ARRANQUE_FIJO
    }
    # Dónde están y dónde las deja la ruta. La que solo tiene capturado su término empieza
    # cuando la dejan las demás.
    estaban = {
        a.id: hoy.lugar_de(a) for a in actividades if a.id in quietas and a.id in capturado
    }
    se_quedan = {
        ref: capturado[ref] if capturado[ref] >= nuevo_dia_uno else programa.sumar(dia, dias)
        for ref, dia in estaban.items()
    }

    def con_las_quietas(p: _Programa, donde: Mapping[str, date]) -> list[NodoCPM]:
        return nodos_cpm(
            [
                replace(a, inicio_dias=p.ancla(donde[a.id])) if a.id in donde else a
                for a in actividades
            ]
        )

    # --- Cuánto se recorre cada fecha capturada ----------------------------------
    antes = pasada_adelante(con_las_quietas(hoy, estaban), arranque, calendario=calendario)
    escritas = {a.id: a for a in actividades}

    def llevar(nodo: NodoCPM, empuje: float) -> NodoCPM:
        a = escritas[nodo.ref]
        if a.id in quietas:
            return nodo
        corrido = dias
        if a.inicio_dias is None:
            empujada = calendario.dias_entre(fecha_antes(antes[a.id].empuje), fecha_de(empuje))
            corrido = max(empujada, min(dias, 0))
            if a.id in capturado and capturado[a.id] >= dia_uno:
                # Encimada con una que se queda, tampoco empieza antes que la obra.
                corrido = max(corrido, calendario.dias_entre(capturado[a.id], nuevo_dia_uno))
        escritas[a.id] = programa.recorrer(a, corrido)
        return nodos_cpm([escritas[a.id]])[0]

    pasada_adelante(
        con_las_quietas(programa, se_quedan), nuevo, calendario=calendario, ajustar=llevar
    )

    # --- El ancla que necesita cada quieta para que la ruta no la saque de su sitio ------
    def detener(nodo: NodoCPM, empuje: float) -> NodoCPM:
        a = escritas[nodo.ref]
        if a.id not in se_quedan:
            return nodo
        la_mandan, fija = fecha_de(empuje), a.inicio_dias
        if capturado[a.id] >= nuevo_dia_uno:
            fija = programa.detener(a, la_mandan) if fija is None else fija
        elif se_quedan[a.id] != (la_mandan if fija is None else fecha_de(float(fija))):
            fija = programa.ancla(se_quedan[a.id])
        escritas[a.id] = replace(a, inicio_dias=fija)
        return nodos_cpm([escritas[a.id]])[0]

    pasada_adelante(
        nodos_cpm(list(escritas.values())), nuevo, calendario=calendario, ajustar=detener
    )
    ruta = calcular_cpm(nodos_cpm(list(escritas.values())), nuevo, calendario=calendario)

    # --- Qué se dice -------------------------------------------------------------
    conservan: list[FechaConservada] = []
    recorridas: list[str] = []
    esperan: list[str] = []
    for a in actividades:
        if a.id in quietas:
            siguiendola = programa.recorrer(a, dias)
            conservan.append(
                FechaConservada(
                    a.id,
                    quietas[a.id],
                    a.fecha_inicio,
                    a.fecha_termino,
                    siguiendola.fecha_inicio,
                    siguiendola.fecha_termino,
                    a.id in capturado and capturado[a.id] < nuevo_dia_uno,
                )
            )
            continue
        queda = escritas[a.id]
        igual = (hoy.inicio_de(a, vigente), hoy.termino_de(a, vigente)) == (
            hoy.inicio_de(queda, ruta),
            hoy.termino_de(queda, ruta),
        )
        (esperan if igual else recorridas).append(a.id)
    return ObraRecorrida(
        dias=dias,
        cambios={
            a.id: cambio for a in actividades if (cambio := _diferencias(a, escritas[a.id]))
        },
        recorridas=tuple(recorridas),
        conservan=tuple(conservan),
        esperan=tuple(esperan),
    )


_CAMPOS_QUE_SE_ESCRIBEN = (
    "fecha_inicio",
    "fecha_termino",
    "duracion_dias",
    "tramos",
    "cuadrillas",
    "inicio_dias",
)


def _diferencias(
    antes: ActividadProgramable, despues: ActividadProgramable
) -> dict[str, Any]:
    return {
        campo: getattr(despues, campo)
        for campo in _CAMPOS_QUE_SE_ESCRIBEN
        if getattr(despues, campo) != getattr(antes, campo)
    }


def _sucesoras_de(origen: str, actividades: Sequence[ActividadProgramable]) -> list[str]:
    """Todo lo que cuelga de `origen`, directo o no, de la más cercana a la más lejana."""
    directas: dict[str, list[str]] = defaultdict(list)
    for a in actividades:
        for dep in a.dependencias:
            directas[dep.ref].append(a.id)
    vistas = {origen}
    orden: list[str] = []
    cola = deque([origen])
    while cola:
        for ref in directas[cola.popleft()]:
            if ref not in vistas:
                vistas.add(ref)
                orden.append(ref)
                cola.append(ref)
    return orden


def _motivo_de_quedarse(
    a: ActividadProgramable, asignadas: frozenset[str]
) -> MotivoDeQuedarse | None:
    if a.id in asignadas:
        return MotivoDeQuedarse.ASIGNADA
    if a.ya_empezo:
        return MotivoDeQuedarse.INICIADA
    return None if a.inicio_dias is None else MotivoDeQuedarse.ARRANQUE_FIJO


def _la_mueve(la_mandaban: date, la_mandan: date, sitio: date) -> bool:
    """¿Que sus predecesoras ya no la manden al mismo día mueve a la que está en `sitio`?

    Sí, si la empujan más allá de donde está o si iba pegada a ellas y ahora podría
    adelantarse. Si le sobra lugar, no."""
    return la_mandan != la_mandaban and (la_mandan > sitio or la_mandaban == sitio)


def _estirar(a: ActividadProgramable, dias: int) -> ActividadProgramable:
    """La actividad con `dias` más (o menos) de largo, sin bajar de un día.

    Con interrupciones, lo que se estira o encoge es el último tramo; si no alcanza para
    encogerlo, la actividad queda corrida en la ventana nueva.
    """
    if a.tramos:
        *previos, ultimo = a.tramos
        if ultimo.duracion_dias + dias > 0:
            tramos = (
                *previos,
                Tramo(
                    duracion_dias=ultimo.duracion_dias + dias,
                    offset_dias=ultimo.offset_dias,
                ),
            )
            return replace(
                a, tramos=tramos, duracion_dias=Decimal(str(trabajo_de(0.0, tramos)))
            )
    largo = Decimal(str(span_de(float(a.duracion_dias), a.tramos))) + dias
    return replace(a, tramos=(), duracion_dias=largo if largo > 0 else Decimal(1))


def _span(a: ActividadProgramable) -> float:
    return span_de(float(a.duracion_dias), a.tramos)


def reforzar(a: ActividadProgramable, cuadrillas: int) -> ActividadProgramable:
    """La actividad con otras cuadrillas: lo que **falta** se hace en proporción.

    El doble de gente hace lo pendiente en la mitad de los días, redondeado al día
    completo hacia arriba. Lo ya ejecutado no se acorta.
    """
    pendiente = a.duracion_dias * (100 - min(a.avance_pct, Decimal(100))) / 100
    larga = a.duracion_dias - pendiente + pendiente * a.cuadrillas / cuadrillas
    nueva = larga.to_integral_value(ROUND_CEILING)
    if cuadrillas > a.cuadrillas:
        nueva = min(nueva, a.duracion_dias)
    dias = int(nueva - a.duracion_dias)
    if a.tramos:
        return replace(_estirar(a, dias) if dias else a, cuadrillas=cuadrillas)
    return replace(a, duracion_dias=nueva, cuadrillas=cuadrillas)


def _cuadrillas_para_absorber(a: ActividadProgramable, dias: float) -> int | None:
    """Con cuántas cuadrillas terminaría en su fecha aunque empiece `dias` más tarde."""
    if dias <= 0:
        return None
    for cuadrillas in range(a.cuadrillas + 1, _MAX_SUGERIDAS + 1):
        if _span(reforzar(a, cuadrillas)) <= _span(a) - dias:
            return cuadrillas
    return None


def _exigir_refuerzos_validos(
    refuerzos: Mapping[str, int],
    por_id: Mapping[str, ActividadProgramable],
    actividad_id: str,
    sucesoras: Sequence[str],
    asignadas: frozenset[str],
) -> None:
    for ref, cuadrillas in refuerzos.items():
        if not 1 <= cuadrillas <= MAX_CUADRILLAS:
            raise ErrorDeProgramacion(
                f"Las cuadrillas van de 1 a {MAX_CUADRILLAS}; llegaron {cuadrillas}."
            )
        if ref != actividad_id and ref not in sucesoras:
            raise ErrorDeProgramacion(
                "Solo se refuerza la actividad que se edita o las que dependen de ella."
            )
        if ref in asignadas:
            raise ErrorDeProgramacion(
                "Una de las actividades a reforzar está asignada a un contratista: su "
                "fecha se cambia proponiendo una reprogramación."
            )
        a = por_id[ref]
        if a.fecha_real_termino is not None or a.avance_pct >= 100:
            raise ErrorDeProgramacion("Una actividad terminada no se refuerza.")
        if ref != actividad_id and cuadrillas <= a.cuadrillas:
            raise ErrorDeProgramacion(
                f"Reforzar es poner más cuadrillas de las que ya tiene ({a.cuadrillas})."
            )
