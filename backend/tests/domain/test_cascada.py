"""Las sucesoras al aplicar una reprogramación (0215): las libres se recorren solas y las
asignadas se quedan donde están y se avisan."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from obractrl.domain.programacion.calendario import SEMANA_NATURAL, CalendarioLaboral
from obractrl.domain.programacion.cascada import (
    Cascada,
    FechaConservada,
    MotivoDeQuedarse,
    ObraRecorrida,
    SucesoraAfectada,
    quitar_arranques_fijos,
    recorrer_obra,
    recorrer_sucesoras,
    reforzar,
)
from obractrl.domain.programacion.cpm import (
    CicloEnGrafoError,
    Dependencia,
    Tramo,
    calcular_cpm,
)
from obractrl.domain.programacion.reglas import (
    ActividadProgramable,
    ErrorDeProgramacion,
    nodos_cpm,
)

ARRANQUE = date(2026, 3, 2)  # lunes
LUNES_A_VIERNES = CalendarioLaboral((1, 2, 3, 4, 5))


def act(id_: str, dias: int | Decimal, *preds: str, **campos) -> ActividadProgramable:  # type: ignore[no-untyped-def]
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
        arranque=kw.pop("arranque", ARRANQUE),
        calendario=calendario,
        **kw,
    )


def con_cambios(actividades, resultado):  # type: ignore[no-untyped-def]
    return [replace(a, **resultado.cambios.get(a.id, {})) for a in actividades]


def inicios(actividades, resultado, calendario=SEMANA_NATURAL, arranque=ARRANQUE) -> dict[str, date]:  # type: ignore[no-untyped-def]
    """La ruta crítica después de escribir los cambios."""
    nodos = nodos_cpm(con_cambios(actividades, resultado))
    ruta = calcular_cpm(nodos, arranque, calendario=calendario)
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


def test_capturar_la_ventana_que_ya_tenia_no_cambia_la_duracion() -> None:
    # Solo tiene capturado el inicio y x termina una semana después: en la ruta va del 12
    # al 15, y eso es lo que se captura.
    empujada = [act("x", 10), act("a", 3, "x", fecha_inicio=dia(5))]
    r = mover(empujada, dia(12), dia(15))
    assert r.cambios["a"] == {"fecha_inicio": dia(12), "fecha_termino": dia(15)}
    # Con fracciones de día la barra se ve del 4 al 7: recorrerla no la alarga.
    con_fracciones = [act("x", Decimal("2.4")), act("a", Decimal("2.7"), "x")]
    assert "duracion_dias" not in mover(con_fracciones, dia(9), dia(12)).cambios["a"]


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


def test_sin_arranque_no_se_escriben_anclas_y_lo_que_sigue_se_recorre_igual() -> None:
    obra = [
        act("a", 5),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
        act("c", 5, "a"),
    ]
    r = mover(obra, dia(9), fijar_anclas=False)
    assert r.cambios == {
        "a": {"fecha_inicio": dia(9)},
        "b": {"fecha_inicio": dia(14), "fecha_termino": dia(19)},
    }
    # c no tiene fecha: la fecha nueva de a la recorre en la ruta, sin escribirle nada.
    assert inicios(obra, r) == {"a": dia(9), "b": dia(14), "c": dia(14)}
    assert r.sucesoras == (
        SucesoraAfectada("b", dia(7), dia(14)),
        SucesoraAfectada("c", dia(7), dia(14)),
    )


# --- Con fechas capturadas en medio (la ruta las toma en cuenta, §6) ----------


def test_lo_que_cuelga_de_una_capturada_se_avisa_donde_va_a_quedar() -> None:
    # b espera su fecha cinco días después de a; c no tiene fecha y va detrás de b.
    obra = [
        act("a", 5),
        act("b", 3, "a", fecha_inicio=dia(12), fecha_termino=dia(15)),
        act("c", 2, "b"),
    ]
    r = mover(obra, dia(5))
    assert inicios(obra, r) == {"a": dia(5), "b": dia(15), "c": dia(18)}
    assert r.sucesoras == (
        SucesoraAfectada("b", dia(12), dia(15)),
        SucesoraAfectada("c", dia(15), dia(18)),
    )


def test_adelantar_tambien_recorre_las_capturadas() -> None:
    obra = [
        act("a", 5, fecha_inicio=dia(12), fecha_termino=dia(17), inicio_dias=Decimal(10)),
        act("b", 3, "a", fecha_inicio=dia(17), fecha_termino=dia(20)),
        act("c", 2, "b"),
    ]
    r = mover(obra, dia(5), dia(10))
    assert r.cambios["b"] == {"fecha_inicio": dia(10), "fecha_termino": dia(13)}
    assert inicios(obra, r) == {"a": dia(5), "b": dia(10), "c": dia(13)}


def test_no_se_recorre_la_que_espera_a_otra_capturada_mas_tarde() -> None:
    # z no depende de a y su fecha capturada es lo que detiene a b.
    obra = [
        act("a", 5),
        act("z", 3, fecha_inicio=dia(20), fecha_termino=dia(23)),
        act("b", 3, "a", "z", fecha_inicio=dia(23), fecha_termino=dia(26)),
    ]
    r = mover(obra, dia(9))
    assert r.sucesoras == ()
    assert set(r.cambios) == {"a"}


def test_se_avisa_la_asignada_que_va_detras_de_una_capturada() -> None:
    obra = [
        act("a", 5),
        act("b", 3, "a", fecha_inicio=dia(12), fecha_termino=dia(15)),
        act("c", 2, "b", fecha_inicio=dia(15), fecha_termino=dia(17)),
    ]
    r = mover(obra, dia(5), asignadas=frozenset({"c"}))
    assert r.sucesoras == (
        SucesoraAfectada("b", dia(12), dia(15)),
        SucesoraAfectada("c", dia(15), dia(18), MotivoDeQuedarse.ASIGNADA),
    )
    assert inicios(obra, r)["c"] == dia(15)


def test_ninguna_queda_encima_de_su_predecesora_capturada() -> None:
    # Sin contar fechas, a d la detiene z, que no se mueve. Pero c está capturada más
    # tarde: es la que de verdad la detiene, y si c se recorre d va con ella.
    obra = [
        act("a", 5),
        act("z", 10),
        act("c", 2, "a", fecha_inicio=dia(20), fecha_termino=dia(22)),
        act("d", 3, "z", "c", fecha_inicio=dia(22), fecha_termino=dia(25)),
    ]
    r = mover(obra, dia(5))
    assert r.cambios["c"] == {"fecha_inicio": dia(23), "fecha_termino": dia(25)}
    assert r.cambios["d"] == {"fecha_inicio": dia(25), "fecha_termino": dia(28)}


def test_reforzar_la_empezada_adelanta_su_termino_capturado() -> None:
    obra = [
        act("a", 5),
        act(
            "b",
            6,
            "a",
            avance_pct=Decimal(50),
            fecha_inicio=dia(7),
            fecha_termino=dia(13),
        ),
        act("c", 2, "b"),
    ]
    # b no se mueve; con el doble de gente lo que le falta (3 días) sale en uno y medio.
    r = mover(obra, dia(3), refuerzos={"b": 2})
    assert r.cambios["b"]["fecha_termino"] == dia(12)
    assert inicios(obra, r) == {"a": dia(3), "b": dia(7), "c": dia(12)}


# --- Reforzar con más cuadrillas (0218) --------------------------------------


def test_la_reforzada_absorbe_el_atraso_y_lo_que_sigue_no_se_recorre() -> None:
    obra = [act("a", 5), act("b", 6, "a"), act("c", 5, "b")]
    r = mover(obra, dia(5), refuerzos={"b": 2})
    # b arranca 3 días después (no puede antes que termine a) y dura 3 en vez de 6.
    assert r.cambios["b"] == {"duracion_dias": Decimal(3), "cuadrillas": 2}
    assert inicios(obra, r) == {"a": dia(5), "b": dia(10), "c": dia(13)}
    [b] = r.sucesoras
    assert (b.termino_anterior, b.termino_nuevo) == (dia(13), dia(13))


def test_un_refuerzo_que_no_alcanza_recorre_solo_lo_que_falto() -> None:
    obra = [act("a", 5), act("b", 6, "a"), act("c", 5, "b")]
    r = mover(obra, dia(7), refuerzos={"b": 2})
    assert inicios(obra, r)["c"] == dia(15)  # 5 de atraso menos 3 que se ganaron


def test_la_reforzada_con_fechas_capturadas_conserva_su_termino() -> None:
    obra = [
        act("a", 5),
        act("b", 6, "a", fecha_inicio=dia(7), fecha_termino=dia(13)),
        act("c", 5, "b", fecha_inicio=dia(13), fecha_termino=dia(18)),
    ]
    r = mover(obra, dia(5), refuerzos={"b": 2})
    assert r.cambios["b"]["fecha_inicio"] == dia(10)
    assert obra[1].fecha_termino == r.cambios["b"].get("fecha_termino", dia(13))
    assert "c" not in r.cambios


def test_se_sugiere_con_cuantas_cuadrillas_alcanza() -> None:
    obra = [act("a", 5), act("b", 6, "a"), act("c", 2, "b")]
    b, c = mover(obra, dia(5)).sucesoras
    assert b.cuadrillas_sugeridas == 2
    # Dura 2 y se atrasa 3: ni con toda la gente del mundo.
    assert c.cuadrillas_sugeridas is None


def test_solo_se_acorta_lo_que_falta_por_ejecutar() -> None:
    a = act("a", 10, avance_pct=Decimal(40))
    assert reforzar(a, 2).duracion_dias == Decimal(7)  # 4 hechos + 6 entre 2
    # Lo que no se puede partir en días completos se redondea hacia arriba.
    assert reforzar(act("a", 5), 2).duracion_dias == Decimal(3)


def test_reforzar_la_misma_actividad_adelanta_lo_que_le_sigue() -> None:
    obra = [
        act("a", 6, fecha_inicio=dia(2), fecha_termino=dia(8)),
        act("b", 5, "a", fecha_inicio=dia(8), fecha_termino=dia(13)),
    ]
    r = mover(obra, dia(2), dia(8), refuerzos={"a": 2})
    assert r.cambios["a"] == {
        "fecha_termino": dia(5),
        "duracion_dias": Decimal(3),
        "cuadrillas": 2,
    }
    assert r.cambios["b"] == {"fecha_inicio": dia(5), "fecha_termino": dia(10)}


@pytest.mark.parametrize(
    ("refuerzos", "asignadas"),
    [({"suelta": 2}, ()), ({"b": 1}, ()), ({"b": 2}, ("b",)), ({"b": 51}, ())],
)
def test_no_se_refuerza_lo_ajeno_lo_asignado_ni_con_menos_gente(refuerzos, asignadas) -> None:  # type: ignore[no-untyped-def]
    obra = [act("a", 5), act("b", 6, "a"), act("suelta", 5)]
    with pytest.raises(ErrorDeProgramacion):
        mover(obra, dia(5), refuerzos=refuerzos, asignadas=frozenset(asignadas))


def test_la_duracion_que_se_captura_junto_con_la_fecha_es_la_que_vale() -> None:
    obra = [act("a", 5), act("b", 5, "a")]
    r = mover(obra, dia(4), dia(12), editada=replace(obra[0], duracion_dias=Decimal(8)))
    assert r.cambios["a"]["duracion_dias"] == Decimal(8)
    assert inicios(obra, r)["b"] == dia(12)


# --- Cambiar solo la duración -------------------------------------------------


def durar(actividades, dias, *, tramos=(), **kw) -> Cascada:  # type: ignore[no-untyped-def]
    """Cambia lo que dura `a` y nada más: las fechas son las que ya tenía."""
    a = next(x for x in actividades if x.id == "a")
    return mover(
        actividades,
        a.fecha_inicio,
        a.fecha_termino,
        editada=replace(a, duracion_dias=Decimal(dias), tramos=tramos),
        trae_termino=False,
        **kw,
    )


def test_cambiar_la_duracion_mueve_el_termino_y_recorre_lo_que_sigue() -> None:
    obra = [
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7)),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
        act("d", 3, "a", fecha_inicio=dia(7), fecha_termino=dia(10)),
        act("c", 2, "b"),
    ]
    r = durar(obra, 8, asignadas=frozenset({"d"}))
    # No cambia cuándo empieza, así que tampoco se clava.
    assert r.cambios["a"] == {"duracion_dias": Decimal(8), "fecha_termino": dia(10)}
    assert r.cambios["b"] == {"fecha_inicio": dia(10), "fecha_termino": dia(15)}
    assert inicios(obra, r) == {"a": dia(2), "b": dia(10), "c": dia(15), "d": dia(7)}
    assert r.sucesoras == (
        SucesoraAfectada("b", dia(7), dia(10)),
        SucesoraAfectada("d", dia(7), dia(10), MotivoDeQuedarse.ASIGNADA),
        SucesoraAfectada("c", dia(12), dia(15)),
    )
    # Y si dura menos, se adelantan.
    r = durar(obra, 3)
    assert r.cambios["a"]["fecha_termino"] == dia(5)
    assert r.cambios["b"] == {"fecha_inicio": dia(5), "fecha_termino": dia(10)}


def test_el_termino_por_duracion_cuenta_dias_de_trabajo_y_pausas() -> None:
    obra = [
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(9)),
        act("b", 2, "a", fecha_inicio=dia(9), fecha_termino=dia(11)),
    ]
    r = durar(obra, 7, calendario=LUNES_A_VIERNES)
    assert r.cambios["a"]["fecha_termino"] == dia(11)
    assert r.cambios["b"] == {"fecha_inicio": dia(11), "fecha_termino": dia(13)}
    # Los mismos cinco días de trabajo, con cuatro de pausa en medio.
    tramos = (Tramo(duracion_dias=2), Tramo(duracion_dias=3, offset_dias=6))
    r = durar(obra, 5, tramos=tramos, calendario=LUNES_A_VIERNES)
    assert r.cambios["a"] == {"tramos": tramos, "fecha_termino": dia(13)}
    assert r.cambios["b"] == {"fecha_inicio": dia(13), "fecha_termino": dia(17)}


def test_el_termino_por_duracion_aunque_la_ventana_no_coincidiera() -> None:
    # Capturada once días y con uno de duración: al decir nueve, ocupa nueve.
    holgada = [
        act("a", 1, fecha_inicio=dia(2), fecha_termino=dia(13)),
        act("b", 2, "a", fecha_inicio=dia(13), fecha_termino=dia(15)),
    ]
    r = durar(holgada, 9)
    assert r.cambios["a"]["fecha_termino"] == dia(11)
    assert r.cambios["b"] == {"fecha_inicio": dia(11), "fecha_termino": dia(13)}
    # Solo el término capturado: empieza donde la deja x.
    sin_inicio = [act("x", 3), act("a", 5, "x", fecha_termino=dia(10))]
    assert durar(sin_inicio, 8).cambios["a"]["fecha_termino"] == dia(13)
    # x termina el 12, pero a se capturó y se dibuja desde el 5.
    encimada = [act("x", 10), act("a", 3, "x", fecha_inicio=dia(5), fecha_termino=dia(8))]
    assert durar(encimada, 5).cambios["a"]["fecha_termino"] == dia(10)


def test_la_que_cierra_con_otra_no_mueve_lo_que_sigue_por_durar_distinto() -> None:
    # a termina cuando termina x: si dura más, empieza antes.
    obra = [
        act("x", 10),
        replace(act("a", 4), dependencias=(Dependencia("x", "FF"),)),
        act("b", 2, "a", fecha_inicio=dia(12), fecha_termino=dia(14)),
    ]
    r = durar(obra, 6)
    assert r.cambios == {"a": {"duracion_dias": Decimal(6)}}
    assert inicios(obra, r) == {"x": dia(2), "a": dia(6), "b": dia(12)}
    reforzada = mover(obra, None, refuerzos={"a": 2})
    assert set(reforzada.cambios) == {"a"}
    assert reforzada.sucesoras == ()


def test_la_asignada_conserva_su_termino_hasta_su_reprogramacion() -> None:
    asignadas = frozenset({"a"})
    obra = [
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7)),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
    ]
    r = durar(obra, 8, asignadas=asignadas)
    assert r.cambios == {
        "a": {"duracion_dias": Decimal(8)},
        "b": {"fecha_inicio": dia(10), "fecha_termino": dia(15)},
    }
    # La reprogramación la lleva a donde ya la tenía la ruta: ni dura más ni vuelve a
    # recorrer a b.
    obra = [replace(x, **r.cambios[x.id]) for x in obra]
    aplicada = mover(obra, dia(2), dia(10), asignadas=asignadas)
    assert aplicada.cambios == {"a": {"fecha_termino": dia(10)}}
    # Recorrerla con la ventana que tenía tampoco le cambia lo que dura.
    assert "duracion_dias" not in mover(obra, dia(9), dia(14), asignadas=asignadas).cambios["a"]


def test_el_termino_que_se_manda_le_gana_a_la_duracion() -> None:
    obra = [act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7))]
    ocho = replace(obra[0], duracion_dias=Decimal(8))
    assert mover(obra, dia(2), dia(12), editada=ocho).cambios["a"]["fecha_termino"] == dia(12)
    # Con otro inicio y otra duración, el término es el que les toca a los dos.
    r = mover(obra, dia(9), dia(7), editada=ocho, trae_termino=False)
    assert r.cambios["a"]["fecha_termino"] == dia(17)


def test_la_que_ya_estaba_encimada_no_se_fija_si_el_cambio_no_la_mueve() -> None:
    # b está capturada el 4 y debe esperar cinco días a que a empiece: la ruta la pone el 7.
    b = act("b", 5, fecha_inicio=dia(4), fecha_termino=dia(9))
    obra = [
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7)),
        replace(b, dependencias=(Dependencia("a", "SS", 5),)),
        act("c", 2, "b"),
    ]
    asignadas = frozenset({"b", "c"})
    r = durar(obra, 8, asignadas=asignadas)
    assert set(r.cambios) == {"a"}
    assert r.sucesoras == ()
    # Si el cambio sí la empuja a otro día, se quedan las dos donde se ven.
    r = mover(obra, dia(5), dia(10), asignadas=asignadas)
    assert r.cambios["b"] == {"inicio_dias": Decimal(2)}
    assert r.cambios["c"] == {"inicio_dias": Decimal(10)}
    assert inicios(obra, r) == {"a": dia(5), "b": dia(4), "c": dia(12)}


# --- Cambiar los vínculos ------------------------------------------------------


def con_vinculos(actividades, *vinculos) -> list[ActividadProgramable]:  # type: ignore[no-untyped-def]
    deps = tuple(Dependencia(v) if isinstance(v, str) else v for v in vinculos)
    return [replace(x, dependencias=deps) if x.id == "a" else x for x in actividades]


def vincular(actividades, *vinculos, **kw) -> Cascada:  # type: ignore[no-untyped-def]
    """Cambia de quién depende `a`. Sus fechas, si no se dice otra cosa, son las que tenía."""
    a = next(x for x in actividades if x.id == "a")
    nueva = next(x for x in con_vinculos(actividades, *vinculos) if x.id == "a")
    kw = {"termino": a.fecha_termino, "trae_termino": "termino" in kw, **kw}
    return mover(actividades, a.fecha_inicio, editada=nueva, trae_inicio=False, **kw)


def test_la_que_se_vincula_empieza_cuando_la_dejan_y_recorre_lo_que_sigue() -> None:
    obra = [
        act("p", 10),
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7)),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
        act("d", 3, "a", fecha_inicio=dia(7), fecha_termino=dia(10)),
        act("c", 2, "b"),
    ]
    r = vincular(obra, "p", asignadas=frozenset({"d"}))
    # No queda con arranque fijo: seguirá a sus predecesoras.
    assert r.cambios["a"] == {"fecha_inicio": dia(12), "fecha_termino": dia(17)}
    assert r.cambios["b"] == {"fecha_inicio": dia(17), "fecha_termino": dia(22)}
    assert r.sucesoras == (
        SucesoraAfectada("a", dia(2), dia(12)),
        SucesoraAfectada("b", dia(7), dia(17)),
        SucesoraAfectada("d", dia(7), dia(17), MotivoDeQuedarse.ASIGNADA),
        SucesoraAfectada("c", dia(12), dia(22)),
    )
    assert inicios(con_vinculos(obra, "p"), r) == {
        "p": dia(2),
        "a": dia(12),
        "b": dia(17),
        "d": dia(7),
        "c": dia(22),
    }


def test_solo_se_adelanta_la_que_iba_pegada_a_su_predecesora() -> None:
    pegada = [
        act("p", 10),
        act("q", 4),
        act("z", 20),
        act("a", 5, "p", fecha_inicio=dia(12), fecha_termino=dia(17)),
        act("b", 5, "a", fecha_inicio=dia(17), fecha_termino=dia(22)),
    ]
    r = vincular(pegada, "q")
    assert r.cambios == {
        "a": {"fecha_inicio": dia(6), "fecha_termino": dia(11)},
        "b": {"fecha_inicio": dia(11), "fecha_termino": dia(16)},
    }
    # La misma espera vale como otro vínculo.
    r = vincular(pegada, Dependencia("p", "FS", 3))
    assert r.cambios["a"]["fecha_inicio"] == dia(15)
    # Dos días después de que la dejaba p: esperaba por otra cosa.
    con_lugar = [
        replace(x, fecha_inicio=dia(14), fecha_termino=dia(19)) if x.id == "a" else x
        for x in pegada
    ]
    assert vincular(con_lugar, "q") == Cascada(cambios={})
    assert vincular(con_lugar, "z").cambios["a"]["fecha_inicio"] == dia(22)


def test_sin_predecesoras_conserva_la_fecha_que_se_capturo() -> None:
    obra = [
        act("p", 10),
        act("a", 5, "p", fecha_inicio=dia(12), fecha_termino=dia(17)),
        act("b", 5, "a"),
    ]
    assert vincular(obra) == Cascada(cambios={})
    # Sin fecha capturada nada la detiene: empieza con la obra.
    obra[1] = act("a", 5, "p")
    r = vincular(obra)
    assert r.cambios == {}
    assert r.sucesoras == (
        SucesoraAfectada("a", dia(12), dia(2)),
        SucesoraAfectada("b", dia(17), dia(7)),
    )


@pytest.mark.parametrize(
    ("campos", "asignadas", "motivo", "cambios"),
    [
        ({}, {"a"}, MotivoDeQuedarse.ASIGNADA, {"a": {"inicio_dias": Decimal(0)}}),
        (
            {"avance_pct": Decimal(40)},
            set(),
            MotivoDeQuedarse.INICIADA,
            {"a": {"inicio_dias": Decimal(0)}},
        ),
        ({"inicio_dias": Decimal(0)}, set(), MotivoDeQuedarse.ARRANQUE_FIJO, {}),
    ],
)
def test_la_que_no_se_mueve_sola_solo_avisa_a_donde_la_mandan(  # type: ignore[no-untyped-def]
    campos, asignadas, motivo, cambios
) -> None:
    obra = [
        act("p", 10),
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7), **campos),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
    ]
    r = vincular(obra, "p", asignadas=frozenset(asignadas))
    assert r == Cascada(
        cambios=cambios, sucesoras=(SucesoraAfectada("a", dia(2), dia(12), motivo),)
    )
    [a] = r.sucesoras
    assert a.termino_nuevo == dia(17)
    assert inicios(con_vinculos(obra, "p"), r) == {"p": dia(2), "a": dia(2), "b": dia(7)}


def test_la_fecha_que_se_captura_junto_con_los_vinculos_es_la_que_vale() -> None:
    obra = [
        act("p", 10),
        act("a", 5, fecha_inicio=dia(2), fecha_termino=dia(7)),
        act("b", 5, "a"),
    ]
    [_, nueva, _] = con_vinculos(obra, "p")
    r = mover(obra, dia(15), dia(20), editada=nueva)
    assert r.cambios["a"]["fecha_inicio"] == dia(15)
    assert r.sucesoras == (SucesoraAfectada("b", dia(7), dia(20)),)
    # Si solo se capturó el término, empieza cuando la dejan y dura lo que queda.
    r = vincular(obra, "p", termino=dia(20))
    assert r.cambios["a"] == {
        "fecha_inicio": dia(12),
        "fecha_termino": dia(20),
        "duracion_dias": Decimal(8),
    }
    with pytest.raises(ErrorDeProgramacion, match="después del término"):
        vincular(obra, "p", termino=dia(10))


def test_los_vinculos_dicen_cuando_empieza_y_la_duracion_cuando_termina() -> None:
    obra = [
        act("p", 10),
        act("a", 6, fecha_inicio=dia(2), fecha_termino=dia(8)),
        act("b", 5, "a"),
    ]
    [_, nueva, _] = con_vinculos(obra, "p")
    juntos = {"trae_inicio": False, "trae_termino": False}
    r = mover(obra, dia(2), dia(8), editada=replace(nueva, duracion_dias=Decimal(8)), **juntos)
    assert r.cambios["a"] == {
        "fecha_inicio": dia(12),
        "fecha_termino": dia(20),
        "duracion_dias": Decimal(8),
    }
    # Con el doble de gente, la mitad de los días.
    r = mover(obra, dia(2), dia(8), editada=nueva, refuerzos={"a": 2}, **juntos)
    assert r.cambios["a"] == {
        "fecha_inicio": dia(12),
        "fecha_termino": dia(15),
        "duracion_dias": Decimal(3),
        "cuadrillas": 2,
    }


def test_los_vinculos_que_deshacen_un_ciclo_se_pueden_guardar() -> None:
    en_ciclo = [act("p", 10), act("a", 5, "b"), act("b", 5, "a")]
    assert vincular(en_ciclo, "p") == Cascada(cambios={})
    obra = [act("p", 10), act("a", 5), act("b", 5, "a")]
    with pytest.raises(CicloEnGrafoError):
        vincular(obra, "b")


# --- Quitar el arranque fijo ---------------------------------------------------


def soltar(actividades, **kw) -> Cascada:  # type: ignore[no-untyped-def]
    """Le quita el arranque fijo a `a`; lo que no se dice queda como estaba."""
    a = next(x for x in actividades if x.id == "a")
    pedido = {"trae_inicio": "inicio" in kw, "trae_termino": "termino" in kw}
    actual = {"inicio": a.fecha_inicio, "termino": a.fecha_termino}
    return mover(actividades, **{"editada": replace(a, inicio_dias=None), **actual, **pedido, **kw})


def test_sin_arranque_fijo_conserva_su_dia_y_desde_ahi_sigue_a_su_predecesora() -> None:
    obra = [act("p", 5), act("a", 5, "p", inicio_dias=Decimal(10)), act("b", 5, "a")]
    r = soltar(obra)
    # p la deja el 7 y ella empieza el 12: se queda ahí, ya sin nada que la fije.
    assert r == Cascada(cambios={"a": {"fecha_inicio": dia(12), "inicio_dias": None}})
    p, a, b = [replace(x, **r.cambios.get(x.id, {})) for x in obra]
    r = recorrer_sucesoras(
        [p, a, b],
        actividad_id="p",
        fecha_inicio=None,
        fecha_termino=None,
        arranque=ARRANQUE,
        calendario=SEMANA_NATURAL,
        editada=replace(p, duracion_dias=Decimal(8)),
        trae_inicio=False,
        trae_termino=False,
    )
    assert r.sucesoras == (
        SucesoraAfectada("a", dia(12), dia(15)),
        SucesoraAfectada("b", dia(17), dia(20)),
    )


def test_si_sus_predecesoras_terminan_despues_se_recorre_con_lo_que_le_sigue() -> None:
    obra = [
        act("p", 10),
        act("a", 5, "p", fecha_inicio=dia(2), fecha_termino=dia(7), inicio_dias=Decimal(0)),
        act("b", 5, "a", fecha_inicio=dia(7), fecha_termino=dia(12)),
        act("d", 3, "a", fecha_inicio=dia(7), fecha_termino=dia(10)),
    ]
    r = soltar(obra, asignadas=frozenset({"d"}))
    assert r.cambios["a"] == {
        "fecha_inicio": dia(12),
        "fecha_termino": dia(17),
        "inicio_dias": None,
    }
    assert r.cambios["b"] == {"fecha_inicio": dia(17), "fecha_termino": dia(22)}
    assert r.sucesoras == (
        SucesoraAfectada("a", dia(2), dia(12)),
        SucesoraAfectada("b", dia(7), dia(17)),
        SucesoraAfectada("d", dia(7), dia(17), MotivoDeQuedarse.ASIGNADA),
    )
    # Sin fechas capturadas no se le inventan: la coloca el motor.
    obra[1] = act("a", 5, "p", inicio_dias=Decimal(0))
    r = soltar(obra)
    assert r.cambios["a"] == {"inicio_dias": None}
    assert inicios(obra, r)["a"] == dia(12)


def test_sin_fecha_de_arranque_no_hay_dia_que_conservar() -> None:
    obra = [act("p", 5), act("a", 5, "p", inicio_dias=Decimal(10))]
    r = soltar(obra, fijar_anclas=False)
    assert r.cambios == {"a": {"inicio_dias": None}}
    assert r.sucesoras == (SucesoraAfectada("a", dia(12), dia(7)),)


def test_una_fecha_de_antes_del_arranque_cede_su_lugar_al_dia_del_ancla() -> None:
    febrero = {"fecha_inicio": date(2026, 2, 2), "fecha_termino": date(2026, 2, 7)}
    obra = [
        act("a", 5, inicio_dias=Decimal(10), **febrero),
        act("b", 5, "a", fecha_inicio=dia(17), fecha_termino=dia(22)),
    ]
    r = soltar(obra)
    assert r == Cascada(
        cambios={
            "a": {"fecha_inicio": dia(12), "fecha_termino": dia(17), "inicio_dias": None}
        },
        sucesoras=(SucesoraAfectada("a", date(2026, 2, 2), dia(12)),),
    )


def test_la_fecha_que_se_pide_al_soltarla_vale_si_sus_predecesoras_la_dejan() -> None:
    obra = [
        act("p", 10),
        act("a", 5, "p", fecha_inicio=dia(20), fecha_termino=dia(25), inicio_dias=Decimal(18)),
    ]
    r = soltar(obra, inicio=dia(15), termino=dia(20))
    assert r == Cascada(
        cambios={"a": {"fecha_inicio": dia(15), "fecha_termino": dia(20), "inicio_dias": None}}
    )
    # Antes de que p termine no puede: se avisa a dónde queda, con lo mismo de largo.
    r = soltar(obra, inicio=dia(5), termino=dia(12))
    assert r.cambios["a"] == {
        "fecha_inicio": dia(12),
        "fecha_termino": dia(19),
        "duracion_dias": Decimal(7),
        "inicio_dias": None,
    }
    assert r.sucesoras == (SucesoraAfectada("a", dia(20), dia(12)),)
    # También si al final queda donde estaba: no es el día que se pidió.
    obra[1] = replace(obra[1], fecha_inicio=dia(12), fecha_termino=dia(17))
    r = soltar(obra, inicio=dia(10), termino=dia(15))
    assert r.cambios == {"a": {"inicio_dias": None}}
    assert r.sucesoras == (SucesoraAfectada("a", dia(12), dia(12)),)
    with pytest.raises(ErrorDeProgramacion, match="después del término"):
        soltar(obra, termino=dia(10))


def test_soltarla_junto_con_otros_vinculos_u_otra_duracion() -> None:
    obra = [act("p", 10), act("q", 4), act("a", 5, "q", inicio_dias=Decimal(4)), act("b", 5, "a")]
    libre = replace(obra[2], inicio_dias=None)
    r = soltar(obra, editada=replace(libre, dependencias=(Dependencia("p"),)))
    assert r.cambios == {"a": {"inicio_dias": None}}
    assert r.sucesoras == (
        SucesoraAfectada("a", dia(6), dia(12)),
        SucesoraAfectada("b", dia(11), dia(17)),
    )
    r = soltar(obra, editada=replace(libre, duracion_dias=Decimal(8)))
    assert r.cambios == {"a": {"duracion_dias": Decimal(8), "inicio_dias": None}}
    assert r.sucesoras == (SucesoraAfectada("b", dia(11), dia(14)),)


def test_si_termina_con_otra_cuanto_dura_dice_hasta_donde_la_mandan() -> None:
    con_p = replace(act("a", 5, inicio_dias=Decimal(0)), dependencias=(Dependencia("p", "FF"),))
    obra = [act("p", 10), con_p]
    # Con 8 días, para terminar con p empieza el 4.
    r = soltar(obra, inicio=dia(2), termino=dia(10))
    assert r.cambios["a"] == {
        "fecha_inicio": dia(4),
        "fecha_termino": dia(12),
        "duracion_dias": Decimal(8),
        "inicio_dias": None,
    }


# --- Quitar varios arranques fijos de una vez -----------------------------------


def soltar_varias(actividades, *ids: str, **kw):  # type: ignore[no-untyped-def]
    return quitar_arranques_fijos(
        actividades,
        de=set(ids) or {a.id for a in actividades},
        arranque=ARRANQUE,
        calendario=kw.pop("calendario", SEMANA_NATURAL),
        **kw,
    )


def test_de_varias_cada_una_conserva_su_dia_o_sigue_a_la_que_termina_despues() -> None:
    obra = [
        act("p", 5, inicio_dias=Decimal(0)),
        act("a", 5, "p", inicio_dias=Decimal(10)),
        act("b", 5, "a", fecha_inicio=dia(14), fecha_termino=dia(19), inicio_dias=Decimal(12)),
        act("c", 5, "b", inicio_dias=Decimal(20)),
    ]
    r = soltar_varias(obra)
    assert (r.sueltas, r.conservan) == (("p", "a", "b", "c"), {})
    # a se queda en el 12 y termina el 17: b, que empezaba el 14, la espera, y c a ella no.
    assert r.cascada.cambios == {
        "p": {"inicio_dias": None},
        "a": {"fecha_inicio": dia(12), "inicio_dias": None},
        "b": {"fecha_inicio": dia(17), "fecha_termino": dia(22), "inicio_dias": None},
        "c": {"inicio_dias": None},
    }
    assert r.cascada.sucesoras == (SucesoraAfectada("b", dia(14), dia(17)),)
    assert inicios(obra, r.cascada) == {"p": dia(2), "a": dia(12), "b": dia(17), "c": dia(22)}


def test_las_asignadas_y_las_iniciadas_conservan_su_arranque_fijo() -> None:
    obra = [
        act("p", 10, inicio_dias=Decimal(0)),
        act("a", 5, "p", inicio_dias=Decimal(4)),
        act("b", 5, "p", inicio_dias=Decimal(4), avance_pct=Decimal(20)),
        act("c", 5, inicio_dias=Decimal(4), fecha_real_termino=dia(11)),
    ]
    r = soltar_varias(obra, asignadas=frozenset({"a"}))
    assert r.sueltas == ("p",)
    assert r.conservan == {
        "a": MotivoDeQuedarse.ASIGNADA,
        "b": MotivoDeQuedarse.INICIADA,
        "c": MotivoDeQuedarse.INICIADA,
    }
    # Ya estaban encimadas de p, que no se movió: no hay nada que avisar.
    assert r.cascada == Cascada(cambios={"p": {"inicio_dias": None}})


def test_de_una_parte_lo_demas_solo_se_recorre_o_se_avisa() -> None:
    obra = [
        act("p", 10, inicio_dias=Decimal(0)),
        act("a", 5, "p", inicio_dias=Decimal(4)),
        act("libre", 5, "a", fecha_inicio=dia(11), fecha_termino=dia(16)),
        act("fija", 5, "a", inicio_dias=Decimal(9)),
        act("asignada", 5, "a", fecha_inicio=dia(11), fecha_termino=dia(16)),
    ]
    r = soltar_varias(obra, "a", "libre", asignadas=frozenset({"asignada"}))
    assert (r.sueltas, r.conservan) == (("a",), {})
    assert r.cascada.cambios == {
        "a": {"inicio_dias": None},
        "libre": {"fecha_inicio": dia(17), "fecha_termino": dia(22)},
        # Para que la ruta crítica tampoco la mueva.
        "asignada": {"inicio_dias": Decimal(9)},
    }
    assert r.cascada.sucesoras == (
        SucesoraAfectada("a", dia(6), dia(12)),
        SucesoraAfectada("libre", dia(11), dia(17)),
        SucesoraAfectada("fija", dia(11), dia(17), MotivoDeQuedarse.ARRANQUE_FIJO),
        SucesoraAfectada("asignada", dia(11), dia(17), MotivoDeQuedarse.ASIGNADA),
    )


def test_sin_fecha_de_arranque_conserva_el_suyo_la_que_se_iria_antes() -> None:
    """Como nace la obra con las semanas del presupuesto: todas fijas y sin vínculos."""
    obra = [
        act("p", 5, inicio_dias=Decimal(0)),
        act("a", 5, inicio_dias=Decimal(10)),
        act("b", 5, "a", inicio_dias=Decimal(12)),
        act("c", 5, "a", inicio_dias=Decimal(20)),
    ]
    r = soltar_varias(obra, fijar_anclas=False)
    # Sin su ancla a empezaría el día 1, y c en cuanto termina a.
    assert r.conservan == {
        "a": MotivoDeQuedarse.SIN_FECHA_DE_ARRANQUE,
        "c": MotivoDeQuedarse.SIN_FECHA_DE_ARRANQUE,
    }
    assert r.cascada == Cascada(
        cambios={"p": {"inicio_dias": None}, "b": {"inicio_dias": None}},
        sucesoras=(SucesoraAfectada("b", dia(14), dia(17)),),
    )
    # Con fecha de arranque su día sí es un día: se queda capturado.
    assert soltar_varias(obra).conservan == {}


def test_da_lo_mismo_que_quitarselo_una_por_una() -> None:
    obra = [
        act("a", 4, inicio_dias=Decimal(1)),
        act("b", 6, "a", fecha_inicio=dia(4), fecha_termino=dia(12), inicio_dias=Decimal(2)),
        act("c", 3, "a", fecha_inicio=dia(20), inicio_dias=Decimal(14)),
        act("d", 5, "b", "c", inicio_dias=Decimal(3), avance_pct=Decimal(10)),
        act("e", 5, "b", fecha_inicio=dia(12), fecha_termino=dia(18)),
        act("f", 2, "e", "c", fecha_inicio=dia(18), inicio_dias=Decimal(12)),
        act("g", 7, "f"),
        act("h", 1, "g", "d", inicio_dias=Decimal(9)),
    ]
    de_una_vez = soltar_varias(
        obra, asignadas=frozenset({"h"}), calendario=LUNES_A_VIERNES
    )
    assert de_una_vez.sueltas == ("a", "b", "c", "f")

    escritas = obra
    for ref in de_una_vez.sueltas:
        una = next(a for a in escritas if a.id == ref)
        paso = recorrer_sucesoras(
            escritas,
            actividad_id=ref,
            fecha_inicio=una.fecha_inicio,
            fecha_termino=una.fecha_termino,
            arranque=ARRANQUE,
            calendario=LUNES_A_VIERNES,
            asignadas=frozenset({"h"}),
            editada=replace(una, inicio_dias=None),
            trae_inicio=False,
            trae_termino=False,
        )
        escritas = [replace(a, **paso.cambios.get(a.id, {})) for a in escritas]
    assert escritas == [replace(a, **de_una_vez.cascada.cambios.get(a.id, {})) for a in obra]


def test_sin_arranques_fijos_que_quitar_no_cambia_nada() -> None:
    obra = [act("a", 5), act("b", 5, "a", fecha_inicio=dia(20)), act("c", 5, inicio_dias=Decimal(3))]
    r = soltar_varias(obra, "a", "b", "no es de la obra")
    assert (r.sueltas, r.conservan, r.cascada) == ((), {}, Cascada(cambios={}))


# --- La junta de arranque mueve la obra completa -----------------------------------


def arrancar(actividades, el: date, **kw) -> ObraRecorrida:  # type: ignore[no-untyped-def]
    return recorrer_obra(
        actividades,
        arranque=ARRANQUE,
        nuevo=el,
        calendario=kw.pop("calendario", SEMANA_NATURAL),
        **kw,
    )


@pytest.mark.parametrize("dias", [7, -5])
def test_al_mover_el_arranque_todo_el_programa_lo_sigue(dias: int) -> None:
    junta = ARRANQUE + timedelta(days=dias)
    obra = [
        act("a", 5),
        act("b", 5, "a", fecha_inicio=dia(9), fecha_termino=dia(14)),
        act("c", 5, "b"),
        act("d", 5, "c", fecha_termino=dia(25)),
        act("fija", 5, inicio_dias=Decimal(10)),
        act("fija con fecha", 5, fecha_inicio=dia(20), inicio_dias=Decimal(18)),
    ]
    r = arrancar(obra, junta)
    # Solo se escribe lo capturado: lo demás cuenta sus días desde el arranque.
    assert r == ObraRecorrida(
        dias=dias,
        cambios={
            "b": {
                "fecha_inicio": dia(9) + timedelta(days=dias),
                "fecha_termino": dia(14) + timedelta(days=dias),
            },
            "d": {"fecha_termino": dia(25) + timedelta(days=dias)},
            "fija con fecha": {"fecha_inicio": dia(20) + timedelta(days=dias)},
        },
        recorridas=tuple(a.id for a in obra),
    )
    de_antes = inicios(obra, Cascada(cambios={}))
    assert inicios(obra, r, arranque=junta) == {
        ref: inicio + timedelta(days=dias) for ref, inicio in de_antes.items()
    }


def test_la_obra_se_recorre_en_dias_laborables() -> None:
    obra = [act("a", 3, fecha_inicio=dia(5), fecha_termino=dia(10))]  # jueves a martes
    r = arrancar(obra, dia(4), calendario=LUNES_A_VIERNES)
    assert (r.dias, r.cambios) == (
        2,
        {"a": {"fecha_inicio": dia(9), "fecha_termino": dia(12)}},
    )
    # El sábado no se trabaja: arrancar ese día es arrancar el lunes.
    assert arrancar(obra, dia(7), calendario=LUNES_A_VIERNES).cambios == {
        "a": {"fecha_inicio": dia(12), "fecha_termino": dia(17)}
    }


def test_si_arranca_el_dia_planeado_no_cambia_nada() -> None:
    obra = [act("a", 5, fecha_inicio=dia(4)), act("b", 5, "a", fecha_inicio=dia(20))]
    assert arrancar(obra, ARRANQUE, asignadas=frozenset({"b"})) == ObraRecorrida()
    assert arrancar(obra, date(2026, 2, 28), calendario=LUNES_A_VIERNES) == ObraRecorrida()


def test_las_asignadas_y_las_iniciadas_conservan_su_fecha_capturada() -> None:
    obra = [
        act("a", 5),
        act("asignada", 5, "a", fecha_inicio=dia(20), fecha_termino=dia(25)),
        act("sigue", 5, "asignada", fecha_inicio=dia(25), fecha_termino=dia(30)),
        act("fija", 5, "asignada", fecha_inicio=dia(25), inicio_dias=Decimal(23)),
        act("iniciada", 5, fecha_inicio=dia(18), avance_pct=Decimal(10)),
        act("sin fecha", 5, "a"),
    ]
    r = arrancar(obra, dia(9), asignadas=frozenset({"asignada", "sin fecha"}))
    assert r.conservan == (
        FechaConservada(
            "asignada", MotivoDeQuedarse.ASIGNADA, dia(20), dia(25), dia(27), date(2026, 4, 1)
        ),
        FechaConservada(
            "iniciada", MotivoDeQuedarse.INICIADA, dia(18), None, dia(25), None
        ),
    )
    # La que sigue a la asignada la espera. La de arranque fijo cuenta desde el de la obra, y la
    # asignada sin fecha capturada va con ella.
    assert r.cambios == {"fija": {"fecha_inicio": date(2026, 4, 1)}}
    assert (r.esperan, r.recorridas) == (("sigue",), ("a", "fija", "sin fecha"))
    assert inicios(obra, r, arranque=dia(9)) == {
        "a": dia(9),
        "asignada": dia(20),
        "sigue": dia(25),
        "fija": date(2026, 4, 1),
        "iniciada": dia(18),
        "sin fecha": dia(14),
    }


def test_la_que_se_queda_no_la_empuja_la_ruta_critica() -> None:
    obra = [
        act("a", 5),
        act("asignada", 5, "a", fecha_inicio=dia(10), fecha_termino=dia(15)),
        act("sigue", 5, "asignada"),
    ]
    r = arrancar(obra, dia(9), asignadas=frozenset({"asignada"}))
    # a termina ahora el 14, encima de ella: el ancla cuenta desde la junta.
    assert r.cambios == {"asignada": {"inicio_dias": Decimal(1)}}
    assert inicios(obra, r, arranque=dia(9)) == {
        "a": dia(9),
        "asignada": dia(10),
        "sigue": dia(15),
    }


@pytest.mark.parametrize(
    ("de", "a_", "se_queda_en"),
    [
        (dia(20), dia(25), dia(20)),
        # La junta quedó después de su fecha: la ruta la espera en la que le tocaría.
        (dia(4), dia(9), dia(11)),
    ],
)
def test_reprogramar_despues_a_la_que_se_quedo_completa_el_recorrido(
    de: date, a_: date, se_queda_en: date
) -> None:
    obra = [
        act("a", 5, fecha_inicio=de, fecha_termino=a_),
        act("b", 5, "a", fecha_inicio=a_ + timedelta(days=3)),
        act("c", 5, "b"),
    ]
    junta, asignadas = dia(9), frozenset({"a"})
    r = arrancar(obra, junta, asignadas=asignadas)
    assert inicios(obra, r, arranque=junta)["a"] == se_queda_en

    [quieta] = r.conservan
    assert quieta.antes_del_arranque is (de < junta)
    asi_quedo = con_cambios(obra, r)
    paso = mover(
        asi_quedo,
        quieta.inicio_con_la_obra,
        quieta.termino_con_la_obra,
        arranque=junta,
        asignadas=asignadas,
    )
    assert con_cambios(asi_quedo, paso)[1].fecha_inicio == a_ + timedelta(days=3 + 7)
    de_antes = inicios(obra, Cascada(cambios={}))
    assert inicios(asi_quedo, paso, arranque=junta) == {
        ref: inicio + timedelta(days=7) for ref, inicio in de_antes.items()
    }


def test_nada_libre_queda_antes_de_la_junta() -> None:
    """Estaba encimada de la asignada: esperarla sería empezar antes que la obra."""
    obra = [
        act("asignada", 5, fecha_inicio=dia(20), fecha_termino=dia(25)),
        act("encimada", 5, "asignada", fecha_inicio=dia(4), fecha_termino=dia(9)),
    ]
    r = arrancar(obra, dia(9), asignadas=frozenset({"asignada"}))
    assert r.cambios == {"encimada": {"fecha_inicio": dia(9), "fecha_termino": dia(14)}}


def test_nada_libre_se_adelanta_mas_que_la_obra() -> None:
    """Su fecha era de antes del arranque; con la obra adelantada vuelve a decir un día."""
    obra = [
        act("iniciada", 5, fecha_inicio=dia(1), inicio_dias=Decimal(20), avance_pct=Decimal(5)),
        act("b", 5, "iniciada", fecha_inicio=dia(27), fecha_termino=date(2026, 4, 1)),
    ]
    r = arrancar(obra, date(2026, 2, 27))
    assert r.cambios == {"b": {"fecha_inicio": dia(24), "fecha_termino": dia(29)}}


def test_alargar_una_con_fecha_de_antes_del_arranque_no_la_saca_de_su_lugar() -> None:
    febrero = date(2026, 2, 2)
    obra = [
        act("p", 10),
        act("a", 5, "p", fecha_inicio=febrero),
        act("b", 5, "a", fecha_inicio=dia(17)),
    ]
    r = mover(obra, febrero, febrero + timedelta(days=7))
    assert r.cambios == {
        "a": {"fecha_termino": febrero + timedelta(days=7), "duracion_dias": Decimal(7)},
        "b": {"fecha_inicio": dia(19)},
    }
    assert inicios(obra, r) == {"p": dia(2), "a": dia(12), "b": dia(19)}


def test_otros_vinculos_que_mandan_al_mismo_dia_no_avisan_de_una_fecha_de_antes() -> None:
    obra = [act("p", 5), act("q", 5), act("a", 5, "p", fecha_inicio=date(2026, 2, 2))]
    r = mover(
        obra,
        date(2026, 2, 2),
        asignadas=frozenset({"a"}),
        editada=replace(obra[2], dependencias=(Dependencia("q"),)),
        trae_inicio=False,
        trae_termino=False,
    )
    assert r == Cascada(cambios={})
