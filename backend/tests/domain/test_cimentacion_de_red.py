"""La cimentación como red por nodos (fase 2.5): tipos con su concepto, altura del nivel 0 y copia de la red de planta baja reutilizando la red de muros."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.cimentacion_de_red import (
    TIPO_POR_OMISION,
    TIPOS,
    ErrorDeCimentacion,
    altura_de_cimentacion,
    concepto_del_tipo,
    corona_de_cimentacion,
    plan_de_copia,
    tipo_de_cimentacion,
)
from obractrl.domain.cuantificacion.red_de_muros import Nodo, RedDeMuros, Tramo

D = Decimal


def _l(escala: float = 1.0) -> RedDeMuros:
    red = RedDeMuros(nodos={"a": Nodo("a", 0, 0), "b": Nodo("b", 6, 0), "c": Nodo("c", 6, 4)})
    red = red.con_tramo(Tramo("t1", "a", "b", D("0.15"), 1), escala)
    return red.con_tramo(Tramo("t2", "b", "c", D("0.20"), 2), escala)


def test_los_cinco_tipos_y_su_concepto_salen_del_elemento() -> None:
    assert set(TIPOS) == {"cimiento_mamposteria", "zapata_corrida", "cadena_desplante", "contratrabe", "muro_concreto"}
    assert concepto_del_tipo("cimiento_mamposteria", None)["clave"] == "MCT-01011"  # type: ignore[index]
    z = concepto_del_tipo("zapata_corrida", None)
    assert z is not None and z["clave"] == "EJ-860" and z["provisional"] is True
    assert concepto_del_tipo("contratrabe", "CT1-15x25")["clave"] == "EJ-725"  # type: ignore[index]
    assert concepto_del_tipo("contratrabe", "no-existe") is None
    assert concepto_del_tipo("cadena_desplante", None) is None
    assert TIPOS[TIPO_POR_OMISION].escribe and not TIPOS["contratrabe"].escribe
    with pytest.raises(ErrorDeCimentacion):
        tipo_de_cimentacion("columpio")


def test_la_altura_va_del_desplante_al_piso_de_planta_baja_menos_la_cadena() -> None:
    assert corona_de_cimentacion(0.0) == -0.2
    assert altura_de_cimentacion(-0.6, 0.0) == pytest.approx(0.4)
    assert altura_de_cimentacion(-0.6, 0.0, corona_m=0.1) == pytest.approx(0.7)  # una corona tecleada manda
    assert altura_de_cimentacion(-1.0, 0.3) == pytest.approx(1.1)  # PB no tiene que estar en 0
    with pytest.raises(ErrorDeCimentacion, match="arriba del desplante"):
        altura_de_cimentacion(0.5, 0.0)


def test_la_copia_conserva_nodos_tramos_y_grosores_con_ids_nuevos() -> None:
    red = _l()
    plan = plan_de_copia(red, escala_origen=1.0, escala_destino=1.0)
    assert len(plan.nodos) == 3 and len(plan.tramos) == 2
    assert {n["id"] for n in plan.nodos}.isdisjoint(red.nodos)
    assert [t["origen_id"] for t in plan.tramos] == ["t1", "t2"] and [t["grosor_m"] for t in plan.tramos] == [D("0.15"), D("0.20")]
    ids = {n["id"] for n in plan.nodos}
    assert all(t["nodo_ini_id"] in ids and t["nodo_fin_id"] in ids for t in plan.tramos)
    assert plan.tramos[0]["wkt"] == "LINESTRING(0.0 0.0, 6.0 0.0)"
    # El tramo 2 sale del nodo donde termina el 1: se comparten nodos.
    assert plan.tramos[0]["nodo_fin_id"] == plan.tramos[1]["nodo_ini_id"]


def test_la_copia_reescala_para_conservar_los_metros_y_reproduce_los_recortes() -> None:
    red = _l(1.0)
    plan = plan_de_copia(red, escala_origen=1.0, escala_destino=0.5)  # el destino tiene unidades de medio metro
    assert plan.tramos[0]["wkt"] == "LINESTRING(0.0 0.0, 12.0 0.0)"
    # Reconstruida la red copiada, mide lo mismo (largo y recortes) que la de origen.
    nueva = RedDeMuros(nodos={n["id"]: Nodo(n["id"], n["x"], n["y"]) for n in plan.nodos})
    for i, t in enumerate(plan.tramos, start=1):
        nueva = nueva.con_tramo(Tramo(t["trazo_id"], t["nodo_ini_id"], t["nodo_fin_id"], t["grosor_m"], i), 0.5)
    original = sorted(red.recortes().values())
    copiada = sorted(nueva.recortes().values())
    assert original == copiada
    assert sorted(red.largo_m(t, 1.0) for t in red.tramos.values()) == pytest.approx(sorted(nueva.largo_m(t, 0.5) for t in nueva.tramos.values()))


def test_lo_que_no_se_puede_copiar_se_rechaza() -> None:
    with pytest.raises(ErrorDeCimentacion, match="no tiene tramos"):
        plan_de_copia(RedDeMuros(nodos={}), escala_origen=1.0, escala_destino=1.0)
    with pytest.raises(ErrorDeCimentacion, match="escala"):
        plan_de_copia(_l(), escala_origen=0.0, escala_destino=1.0)
    with pytest.raises(ErrorDeCimentacion, match="escala"):
        plan_de_copia(_l(), escala_origen=1.0, escala_destino=float("nan"))
