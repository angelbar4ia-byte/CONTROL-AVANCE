"""Las sucesoras al aplicar una reprogramación (0215): las libres se recorren solas y las
asignadas se quedan donde están y se avisan."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

from obractrl.domain.programacion.calendario import SEMANA_NATURAL, CalendarioLaboral
from obractrl.domain.programacion.cascada import (
    Cascada,
    MotivoDeQuedarse,
    SucesoraAfectada,
    recorrer_sucesoras,
)
from obractrl.domain.programacion.cpm import Dependencia, Tramo, calcular_cpm
from obractrl.domain.programacion.reglas import ActividadProgramable, nodos_cpm

ARRANQUE = date(2026, 3, 2)  # lunes
LUNES_A_VIERNES = CalendarioLaboral((1, 2, 3, 4, 5))


def act(id_: str, dias: int, *preds: str, **campos) -> ActividadProgramable:  # type: ignore[no-untyped-def]
    return ActividadProgramable(
        id=id_,
        duracion_dias=Decimal(dias),
        dependencias=tuple(Dependencia(ref=p) for p in preds),
        **campos,
    )


def dia(n: int) -> date:
    return date(2026, 3, n)


def mover(actividades, inicio, termino=None, *, calendario=SEMANA_NATURAL, **kw) -> Cascada:  # type: ignore[no-untyped-def]
    return recorrer_sucesoras(
        actividades,
        actividad_id="a",
        fecha_inicio=inicio,
        fecha_termino=termino,
        arranque=ARRANQUE,
        calendario=calendario,
        **kw,
    )


def inicios(actividades, cascada, calendario=SEMANA_NATURAL) -> dict[str, date]:  # type: ignore[no-untyped-def]
    """La ruta crítica después de escribir los cambios."""
    escritas = [replace(a, **cascada.cambios.get(a.id, {})) for a in actividades]
    ruta = calcular_cpm(nodos_cpm(escritas), ARRANQUE, calendario=calendario)
    return {ref: r.inicio_temprano for ref, r in ruta.items()}


def test_las_libres_se_recorren_en_cadena() -> None:
    obra = [act("a", 5), act("b", 5, "a"), act("c", 5, "b"), act("suelta", 5)]
    r = mover(obra, dia(9))
    assert inicios(obra, r) == {"a": dia(9), "b": dia(14), "c": dia(19), "suelta": dia(2)}
    assert r.sucesoras == (
        SucesoraAfectada("b", dia(7), dia(14)),
        SucesoraAfectada("c", dia(12), dia(19)),
    )
    # Lo que deriva el motor no se escribe: solo cambia la reprogramada.
    assert set(r.cambios) == {"a"}


def test_la_asignada_no_se_mueve_y_se_avisa_a_donde_iria() -> None:
    obra = [act("a", 5), act("b", 5, "a"), act("c", 5, "b")]
    r = mover(obra, dia(9), asignadas=frozenset({"a", "b"}))
    assert inicios(obra, r) == {"a": dia(9), "b": dia(7), "c": dia(12)}
    # Lo que cuelga de la asignada no se recorre: su predecesora no se movió.
    assert r.sucesoras == (
        SucesoraAfectada("b", dia(7), dia(14), MotivoDeQuedarse.ASIGNADA),
    )


def test_una_asignada_con_lugar_de_sobra_no_se_avisa() -> None:
    obra = [act("a", 5), act("z", 30), act("b", 5, "a", "z")]
    r = mover(obra, dia(9), asignadas=frozenset({"b"}))
    assert r.sucesoras == ()
    assert set(r.cambios) == {"a"}


def test_una_segunda_reprogramacion_vuelve_a_avisar_de_la_misma() -> None:
    obra = [act("a", 5), act("b", 5, "a")]
    asignadas = frozenset({"b"})
    primera = mover(obra, dia(9), asignadas=asignadas)
    obra = [replace(x, **primera.cambios.get(x.id, {})) for x in obra]
    segunda = mover(obra, dia(16), asignadas=asignadas)
    assert segunda.sucesoras == (
        SucesoraAfectada("b", dia(7), dia(21), MotivoDeQuedarse.ASIGNADA),
    )
    assert inicios(obra, segunda) == {"a": dia(16), "b": dia(7)}


def test_las_fechas_capturadas_se_recorren_los_mismos_dias() -> None:
    # Las capturadas ya no coincidían con la ruta: se mueven 7 días, no el hueco entero.
    obra = [
        act("a", 5, fecha_inicio=dia(10), fecha_termino=dia(15)),
        act("b", 3, "a", fecha_inicio=dia(16), fecha_termino=dia(19)),
    ]
    r = mover(obra, dia(17), dia(22))
    assert r.cambios["b"] == {"fecha_inicio": dia(23), "fecha_termino": dia(26)}
    assert r.sucesoras == (SucesoraAfectada("b", dia(16), dia(23)),)


def test_en_semana_laboral_se_recorre_en_dias_habiles() -> None:
    obra = [
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(9)),
        act("b", 2, "a", fecha_inicio=dia(9), fecha_termino=dia(11)),
    ]
    # Cuatro días hábiles: del lunes 2 al viernes 6.
    r = mover(obra, dia(6), dia(13), calendario=LUNES_A_VIERNES)
    assert r.cambios["b"] == {"fecha_inicio": dia(13), "fecha_termino": dia(17)}
    assert inicios(obra, r, LUNES_A_VIERNES) == {"a": dia(6), "b": dia(13)}
    assert "duracion_dias" not in r.cambios["a"]


def test_alargar_el_termino_estira_la_duracion_y_empuja() -> None:
    obra = [
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7)),
        act("b", 5, "a"),
    ]
    r = mover(obra, dia(2), dia(10))
    # El inicio no cambió y nada la empuja: no hace falta clavarla.
    assert r.cambios["a"] == {"fecha_termino": dia(10), "duracion_dias": Decimal(8)}
    assert inicios(obra, r) == {"a": dia(2), "b": dia(10)}


def test_la_duracion_no_cambia_si_el_termino_se_capturo_contando_el_ultimo_dia() -> None:
    obra = [act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(6))]
    assert "duracion_dias" not in mover(obra, dia(9), dia(13)).cambios["a"]


def test_estirar_una_interrumpida_alarga_el_ultimo_tramo() -> None:
    tramos = (Tramo(duracion_dias=2), Tramo(duracion_dias=3, offset_dias=5))
    obra = [act("a", 5, tramos=tramos, fecha_inicio=dia(2), fecha_termino=dia(10))]
    cambio = mover(obra, dia(2), dia(12)).cambios["a"]
    assert cambio["tramos"][-1].duracion_dias == 5
    assert cambio["duracion_dias"] == 7


def test_la_empezada_y_la_de_arranque_fijo_tampoco_se_mueven() -> None:
    obra = [
        act("a", 5),
        act("b", 5, "a", avance_pct=Decimal(10)),
        act("c", 5, "a", inicio_dias=Decimal(5)),
    ]
    r = mover(obra, dia(9))
    assert {s.actividad_id: s.motivo for s in r.sucesoras} == {
        "b": MotivoDeQuedarse.INICIADA,
        "c": MotivoDeQuedarse.ARRANQUE_FIJO,
    }
    assert inicios(obra, r) == {"a": dia(9), "b": dia(7), "c": dia(7)}


def test_adelantar_tambien_recorre_y_avisa() -> None:
    obra = [act("a", 5, inicio_dias=Decimal(10)), act("b", 5, "a"), act("c", 5, "a")]
    r = mover(obra, dia(5), asignadas=frozenset({"c"}))
    assert inicios(obra, r) == {"a": dia(5), "b": dia(10), "c": dia(17)}
    assert [(s.actividad_id, s.inicio_nuevo, s.se_movio) for s in r.sucesoras] == [
        ("b", dia(10), True),
        ("c", dia(10), False),
    ]


def test_sin_arranque_solo_se_mueven_las_fechas_capturadas() -> None:
    obra = [
        act("a", 5),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
        act("c", 5, "a"),
    ]
    r = mover(obra, dia(9), fijar_anclas=False)
    assert all("inicio_dias" not in c for c in r.cambios.values())
    assert [s.actividad_id for s in r.sucesoras] == ["b"]
