"""Las reglas de las láminas de acabados e instalaciones: las pilas con sus bandas, la numeración (la misma con las filas en cualquier orden), por dónde va
cada cara, las columnas de la tabla y los tramos compartidos."""

from __future__ import annotations

import itertools
from decimal import Decimal

import pytest

from obractrl.application.casos_uso.laminas_de_instalaciones import _lamina, _orden
from obractrl.domain.cuantificacion.laminas_acabados import (
    Capa,
    Cara,
    aristas_de_cara,
    como_se_dice_la_pila,
    lado_del_trazo,
    numerar,
    pila_de_cara,
    sin_lo_tapado,
    tabla_de_cantidades,
)
from obractrl.domain.cuantificacion.laminas_instalaciones import (
    Segmento,
    juntar_tramos,
    solo_para,
    suma,
)

REPELLO = {"nombre": "Repello", "dibujo": "repello", "sigue_bajo_azulejo": True, "conceptos": [{"desde_m": "0", "hasta_m": "3"}, {"desde_m": "3", "hasta_m": None}]}
FINA = {"nombre": "Fina", "dibujo": "fina", "sigue_bajo_azulejo": False, "conceptos": []}
CHAPEO = {"nombre": "Chapeo", "dibujo": "piedra", "sigue_bajo_azulejo": False, "conceptos": [{"desde_m": "0", "hasta_m": "1.2"}]}


def test_la_pila_dice_sus_bandas_y_el_azulejo_tapa_solo_lo_que_no_sigue_debajo() -> None:
    assert como_se_dice_la_pila(pila_de_cara([REPELLO, FINA])) == ["1 Repello", "2 Fina"]
    con_azulejo = pila_de_cara([REPELLO, FINA], azulejo="Azulejo", azulejo_m=2.1)
    assert como_se_dice_la_pila(con_azulejo) == ["1 Repello", "2 Fina arriba de 2.10 m", "3 Azulejo hasta 2.10 m"]
    assert [c.azulejo for c in con_azulejo] == [False, False, True]
    # Lo que termina debajo del azulejo ya no se ve.
    assert como_se_dice_la_pila(pila_de_cara([CHAPEO], azulejo="Azulejo", azulejo_m=2.1)) == ["1 Azulejo hasta 2.10 m"]
    assert como_se_dice_la_pila(pila_de_cara([CHAPEO])) == ["1 Chapeo hasta 1.20 m"]


def test_el_muro_del_tipo_solo_va_en_la_cara_sin_capas_y_sin_nada_no_hay_pila() -> None:
    assert como_se_dice_la_pila(pila_de_cara([], muro="Yeso")) == ["1 Yeso"]
    assert como_se_dice_la_pila(pila_de_cara([FINA], muro="Yeso")) == ["1 Fina"]
    assert pila_de_cara([]) == ()
    # Sin altura, el azulejo del tipo no se sabe hasta dónde llega: no se pinta.
    assert pila_de_cara([], azulejo="Azulejo", azulejo_m=None) == ()


def test_la_numeracion_no_depende_del_orden_de_las_filas() -> None:
    usos = {"a": (1, "Loseta 10"), "b": (3, "Parquet"), "c": (1, "Loseta 9"), "d": (1, "cemento")}
    esperado = {"b": 1, "d": 2, "c": 3, "a": 4}
    for orden in itertools.permutations(usos):
        assert numerar({k: usos[k] for k in orden}) == esperado


def test_las_caras_miran_a_su_lado_con_el_trazo_en_cualquier_sentido() -> None:
    [a] = lado_del_trazo([(0, 0), (4, 0)], "a", 0.2, "centro")
    [b] = lado_del_trazo([(0, 0), (4, 0)], "b", 0.2, "centro")
    assert (a.y1, a.ny) == (-0.1, -1.0) and (b.y1, b.ny) == (0.1, 1.0)
    # Al revés, la izquierda es la otra banda: la cara «a» del trazo invertido es la «b» del derecho.
    [al_reves] = lado_del_trazo([(4, 0), (0, 0)], "a", 0.2, "centro")
    assert al_reves.y1 == b.y1 and al_reves.ny == b.ny
    # Alineado a un lado, el paño del otro queda sobre la línea.
    [justo] = lado_del_trazo([(0, 0), (4, 0)], "b", 0.2, "izquierda")
    assert justo.y1 == 0.0


def test_las_aristas_del_cuarto_toman_su_muro_y_miran_hacia_dentro_en_los_dos_sentidos() -> None:
    anillo = [(0.1, 0.1), (3.9, 0.1), (3.9, 2.9), (0.1, 2.9)]
    muros = [("norte", "b", [(0, 0), (4, 0)], 0.2), ("sur", "a", [(0, 3), (4, 3)], 0.2)]
    for puntos in (anillo, anillo[::-1]):
        aristas = aristas_de_cara([puntos], muros, 0.02)
        assert {(t, lado, round(c.ny, 3)) for t, lado, c in aristas} == {("norte", "b", 1.0), ("sur", "a", -1.0)}


def test_la_tabla_suma_por_renglon_y_columna_y_lo_que_no_hay_queda_vacio() -> None:
    d = Decimal
    filas, total = tabla_de_cantidades(
        ["sala", "bano"],
        [("sala", "piso", "", d(10)), ("sala", "piso", "", d(2)), ("sala", "capa", "Fina", d(5)), ("Fachada", "capa", "Fina", d(7)), ("Fachada", "capa", "Pintura", d(1))],
        ["Fina", "Pintura"],
    )
    assert [f["espacio"] for f in filas] == ["sala", "bano", "Fachada"]
    assert filas[0] == {"espacio": "sala", "piso": d(12), "techo": None, "capas": [d(5), None]}
    assert filas[1] == {"espacio": "bano", "piso": None, "techo": None, "capas": [None, None]}
    assert total == {"espacio": None, "piso": d(12), "techo": None, "capas": [d(12), d(1)]}


def _s(llave: str, a: tuple[float, float], b: tuple[float, float], recorrido: int) -> Segmento:
    return Segmento((llave,), a, b, recorrido)


def test_lo_compartido_se_dibuja_una_vez_y_lo_distinto_va_lado_a_lado() -> None:
    segmentos = [_s("media", (0, 0), (5, 0), 0), _s("media", (8, 0), (2, 0), 1), _s("tres cuartos", (1, 0.005), (3, 0.005), 2), _s("media", (0, 1), (2, 1), 0)]
    esperado = None
    for orden in itertools.permutations(segmentos):
        tramos = juntar_tramos(list(orden), 0.02)
        if esperado is None:
            esperado = tramos
        assert tramos == esperado
    assert esperado is not None
    sobre = [t for t in esperado if t.llave == ("media",) and abs(t.a[1]) < 0.01]
    assert [(t.a[0], t.b[0], t.carril, t.recorridos) for t in sobre] == [(0.0, 8.0, 0, (0, 1))]
    [otro] = [t for t in esperado if t.llave == ("tres cuartos",)]
    assert otro.carril == 1
    assert len(esperado) == 3


def test_un_diametro_solo_se_dice_de_algo_si_todos_van_a_lo_mismo() -> None:
    assert solo_para([["Mini split"], ["Mini split"]]) == "Mini split"
    assert solo_para([["Mini split"], []]) is None
    assert solo_para([["Mini split", "Boiler"]]) is None
    assert solo_para([]) is None
    assert suma([Decimal(1), None]) is None and suma([Decimal(1), Decimal(2)]) == Decimal(3)


def test_una_capa_solo_tiene_su_nombre_si_llega_de_piso_a_techo() -> None:
    assert Capa("Fina").como_se_dice() == "Fina"
    assert Capa("Fina", 0.5, 2.0).como_se_dice() == "Fina de 0.50 a 2.00 m"


def test_de_la_cara_entera_solo_queda_lo_que_no_tapa_un_cuarto() -> None:
    entera = Cara(0, 0, 10, 0, 0, -1)
    pedazos = sin_lo_tapado(entera, [Cara(4, 0, 0, 0, 0, -1), Cara(5, 1, 9, 1, 0, -1), Cara(9.9, 0, 10, 0, 0, -1)], 0.02, 0.3)
    assert [(p.x1, p.x2, p.ny) for p in pedazos] == [(4.0, 9.9, -1)]
    assert sin_lo_tapado(entera, [entera], 0.02, 0.3) == []


@pytest.mark.parametrize("al_reves", [False, True])
def test_el_agua_caliente_de_un_mueble_es_la_del_ramal_que_llega_hasta_el(al_reves: bool) -> None:
    # El ramal caliente no está conectado a la salida (la salida ya alimenta al frío): cuenta porque termina en el mueble, trazado en cualquier sentido.
    puntos = {"c": [[0.0, 2.0], [3.0, 2.0]]}
    if al_reves:
        puntos["c"].reverse()
    caliente = {
        "servicio": "hidraulica", "trazo": "c", "medido": Decimal("3"), "material": "CPVC", "material_clave": "cpvc", "diametro": "1/2",
        "caliente": True, "automatico": False, "llega_a": [],
    }
    mueble = {"id": "p", "trazo_id": "t", "giro": 0.0, "x": 3.1, "y": 2.0, "nombre": "Tarja", "simbolo": "TAR", "aparato": None, "tipo": None, "salidas": {}}
    lejos = {**mueble, "id": "q", "x": 6.0, "nombre": "WC", "simbolo": "WC"}
    lamina = _lamina("hidraulica", piezas=[mueble, lejos], recorridos=[caliente], lineas=[], puntos_de=puntos, m=1.0, origenes=[], gestor=None, sin_medir=0, pendiente=set())
    assert {f["nombre"]: f["caliente"] for f in lamina["muebles"]} == {"Tarja": '1/2"', "WC": None}


def test_sobre_el_muro_queda_la_linea_de_agua_fria_y_los_ramales_despues_de_las_lineas() -> None:
    turnos = [_orden(clase, principal) for principal in (True, False) for clase in ("af", "dr", "ac", "ch", "td")]
    assert turnos == sorted(turnos) and len(set(turnos)) == len(turnos)
    juntos = juntar_tramos(
        [Segmento((clase, principal), (0.0, 0.0), (4.0, 0.0), 0, _orden(clase, principal)) for clase, principal in (("ac", True), ("af", False), ("af", True))], 0.02,
    )
    assert {t.llave: t.carril for t in juntos} == {("af", True): 0, ("ac", True): 1, ("af", False): -1}
