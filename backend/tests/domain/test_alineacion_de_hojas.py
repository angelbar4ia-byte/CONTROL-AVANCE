"""La alineación declarada de dos hojas del mismo nivel: semejanza (traslación, giro, escala) por dos pares de puntos homólogos, su coherencia con las escalas calibradas y el ruteo
por los muros de la hoja base llevados a la hoja de instalaciones. Funciones puras, sin base de datos."""

from __future__ import annotations

import math
from decimal import Decimal
from pathlib import Path

import pytest

from obractrl.domain.cuantificacion.alineacion_de_hojas import (
    DISTANCIA_MAXIMA_AL_MURO_M,
    DISTANCIA_MINIMA_M,
    TOLERANCIA_DE_ESCALA,
    TOLERANCIA_DE_RESIDUO_M,
    ErrorDeAlineacion,
    Semejanza,
    ajustar,
    evaluar,
    motivo_de_invalidez,
    ruta_por_alineacion,
    transformar_red,
)
from obractrl.domain.cuantificacion.recorrido_automatico import longitud

ESC = Decimal("0.01")  # 1 unidad = 1 cm


def _ajuste(hoja_1, hoja_2, base_1, base_2, e_hoja=ESC, e_base=ESC):
    return ajustar(hoja_1, hoja_2, base_1, base_2, escala_hoja_m_por_unidad=e_hoja, escala_base_m_por_unidad=e_base)


def _cerca(a, b, tol=1e-9):
    return math.isclose(a[0], b[0], abs_tol=tol) and math.isclose(a[1], b[1], abs_tol=tol)


def test_hojas_con_el_mismo_origen_dan_la_identidad() -> None:
    aj = _ajuste((0, 0), (1000, 0), (0, 0), (1000, 0))
    s = aj.semejanza
    assert s.escala == pytest.approx(1.0) and s.giro_rad == pytest.approx(0.0) and s.tx == pytest.approx(0.0) and s.ty == pytest.approx(0.0)
    assert aj.residuo_m == pytest.approx(0.0) and aj.discrepancia_de_escala == pytest.approx(0.0)
    assert _cerca(s.aplicar((123.0, -45.0)), (123.0, -45.0))


def test_solo_traslacion() -> None:
    aj = _ajuste((500, 300), (1500, 300), (0, 0), (1000, 0))
    assert aj.semejanza.escala == pytest.approx(1.0) and aj.semejanza.giro_rad == pytest.approx(0.0)
    assert _cerca(aj.semejanza.aplicar((250.0, 100.0)), (750.0, 400.0))


def test_giro_de_90_grados_y_de_cualquier_angulo() -> None:
    # La hoja base está girada 90° respecto a la de instalaciones: el eje x de B es el eje y de A.
    aj = _ajuste((0, 0), (0, 1000), (0, 0), (1000, 0))
    assert aj.semejanza.giro_grados == pytest.approx(90.0) and aj.semejanza.escala == pytest.approx(1.0)
    assert _cerca(aj.semejanza.aplicar((200.0, 50.0)), (-50.0, 200.0))
    # Un ángulo cualquiera (-33°) con traslación: la semejanza que se calcula es la que se usó para fabricar los puntos.
    verdad = Semejanza(escala=1.0, giro_rad=math.radians(-33), tx=40.0, ty=-70.0)
    b1, b2 = (100.0, 200.0), (900.0, 650.0)
    aj = _ajuste(verdad.aplicar(b1), verdad.aplicar(b2), b1, b2)
    assert aj.semejanza.giro_grados == pytest.approx(-33.0) and aj.semejanza.tx == pytest.approx(40.0) and aj.semejanza.ty == pytest.approx(-70.0)
    for p in [(0.0, 0.0), (1234.0, -88.0), (-50.0, 999.0)]:
        assert _cerca(aj.semejanza.aplicar(p), verdad.aplicar(p), 1e-6)


def test_hojas_en_otra_escala_de_unidades_cuadran_si_las_escalas_calibradas_lo_explican() -> None:
    # La base está dibujada al doble de resolución (1 unidad = 0.5 cm) que la hoja de instalaciones (1 unidad = 1 cm): la escala del ajuste es 0.5.
    verdad = Semejanza(escala=0.5, giro_rad=math.radians(10), tx=5.0, ty=7.0)
    b1, b2 = (0.0, 0.0), (2000.0, 0.0)
    aj = _ajuste(verdad.aplicar(b1), verdad.aplicar(b2), b1, b2, e_hoja=Decimal("0.01"), e_base=Decimal("0.005"))
    assert aj.semejanza.escala == pytest.approx(0.5) and aj.semejanza.giro_grados == pytest.approx(10.0)
    assert aj.distancia_hoja_m == pytest.approx(10.0) and aj.distancia_base_m == pytest.approx(10.0)
    assert aj.residuo_m == pytest.approx(0.0, abs=1e-9)
    assert evaluar(verdad.aplicar(b1), verdad.aplicar(b2), b1, b2, escala_hoja_m_por_unidad=Decimal("0.01"), escala_base_m_por_unidad=Decimal("0.005")).aceptable


def test_los_puntos_marcados_caen_exactos_uno_sobre_el_otro() -> None:
    a1, a2, b1, b2 = (10.0, 20.0), (800.0, 90.0), (-300.0, 40.0), (400.0, 700.0)
    s = _ajuste(a1, a2, b1, b2).semejanza
    assert _cerca(s.aplicar(b1), a1, 1e-6) and _cerca(s.aplicar(b2), a2, 1e-6)


def test_puntos_coincidentes_o_demasiado_juntos_se_rechazan() -> None:
    with pytest.raises(ErrorDeAlineacion, match="coinciden"):
        _ajuste((5, 5), (5, 5), (0, 0), (1000, 0))
    with pytest.raises(ErrorDeAlineacion, match="coinciden"):
        _ajuste((0, 0), (1000, 0), (7, 7), (7, 7))
    # A 50 cm (menos del mínimo) en la base.
    with pytest.raises(ErrorDeAlineacion, match="muy juntos"):
        _ajuste((0, 0), (1000, 0), (0, 0), (50, 0))
    # Justo en el mínimo sí se calcula.
    assert _ajuste((0, 0), (100, 0), (0, 0), (100, 0)).distancia_hoja_m == pytest.approx(DISTANCIA_MINIMA_M)


def test_sin_escala_calibrada_o_con_datos_no_finitos_no_hay_ajuste() -> None:
    with pytest.raises(ErrorDeAlineacion, match="escala calibrada"):
        _ajuste((0, 0), (1000, 0), (0, 0), (1000, 0), e_hoja=None)
    with pytest.raises(ErrorDeAlineacion, match="escala calibrada"):
        _ajuste((0, 0), (1000, 0), (0, 0), (1000, 0), e_base=Decimal(0))
    for malo in (math.nan, math.inf):
        with pytest.raises(ErrorDeAlineacion, match="no son números"):
            _ajuste((0, 0), (malo, 0), (0, 0), (1000, 0))


def test_dos_puntos_siempre_son_colineales_y_eso_no_es_degenerado_solo_la_base_corta_o_nula() -> None:
    # Dos pares determinan la semejanza aunque (como siempre) sean colineales; lo degenerado es que coincidan o estén casi juntos.
    aj = _ajuste((0, 0), (500, 500), (10, 10), (510, 510))
    assert aj.semejanza.giro_rad == pytest.approx(0.0)


def test_dentro_de_tolerancia_se_acepta_y_fuera_se_rechaza_con_el_motivo() -> None:
    # 10 m en la hoja de instalaciones contra 10.1 m en la base (1 %): se acepta.
    ok = evaluar((0, 0), (1000, 0), (0, 0), (1010, 0), escala_hoja_m_por_unidad=ESC, escala_base_m_por_unidad=ESC)
    assert ok.aceptable and ok.ajuste is not None and ok.ajuste.discrepancia_de_escala < TOLERANCIA_DE_ESCALA
    # 10 m contra 11 m (≈ 9.5 %): la escala implícita no es coherente con las calibradas.
    mal = evaluar((0, 0), (1000, 0), (0, 0), (1100, 0), escala_hoja_m_por_unidad=ESC, escala_base_m_por_unidad=ESC)
    assert not mal.aceptable and mal.ajuste is not None and any("escala" in r for r in mal.rechazos)
    assert mal.ajuste.residuo_m == pytest.approx(0.5)
    assert any("error de ajuste" in r for r in mal.rechazos)


def test_el_tope_en_metros_manda_cuando_los_puntos_estan_lejos() -> None:
    # 40 m contra 40.2 m: solo 0.5 % de escala (pasa), pero cada punto queda a 10 cm... y 40 m contra 40.4 m son 20 cm por punto: el tope de residuo lo rechaza aunque la escala (1 %) pase.
    ok = evaluar((0, 0), (4000, 0), (0, 0), (4020, 0), escala_hoja_m_por_unidad=ESC, escala_base_m_por_unidad=ESC)
    assert ok.aceptable and ok.ajuste is not None and ok.ajuste.residuo_m == pytest.approx(0.1)
    mal = evaluar((0, 0), (4000, 0), (0, 0), (4040, 0), escala_hoja_m_por_unidad=ESC, escala_base_m_por_unidad=ESC)
    assert not mal.aceptable and mal.ajuste is not None
    assert mal.ajuste.discrepancia_de_escala < TOLERANCIA_DE_ESCALA and mal.ajuste.residuo_m > TOLERANCIA_DE_RESIDUO_M
    assert len(mal.rechazos) == 1 and "error de ajuste" in mal.rechazos[0]


def test_evaluar_nunca_lanza_y_dice_por_que_no_pudo_calcular() -> None:
    e = evaluar((0, 0), (0, 0), (0, 0), (1000, 0), escala_hoja_m_por_unidad=ESC, escala_base_m_por_unidad=ESC)
    assert e.ajuste is None and not e.aceptable and "coinciden" in e.rechazos[0]
    e = evaluar((0, 0), (1000, 0), (0, 0), (1000, 0), escala_hoja_m_por_unidad=None, escala_base_m_por_unidad=ESC)
    assert e.ajuste is None and "escala calibrada" in e.rechazos[0]


def test_las_tolerancias_del_dominio_son_las_de_la_base() -> None:
    sql = next(Path(__file__).resolve().parents[3].glob("database/migrations/*_alineacion_de_hojas.sql")).read_text(encoding="utf-8")
    assert f"discrepancia_de_escala <= {TOLERANCIA_DE_ESCALA}" in sql
    assert f"residuo_m <= {TOLERANCIA_DE_RESIDUO_M}" in sql
    assert f"{DISTANCIA_MINIMA_M:g}" in sql


def test_con_los_pares_cambiados_la_hoja_gira_180_grados_y_las_distancias_no_lo_delatan() -> None:
    # Límite conocido: A1↔B2 y A2↔B1 conserva las distancias (pasa las tolerancias) y gira la hoja 180°. Lo atrapa el pie lejano al rutear y el aviso, no `evaluar`.
    e = evaluar((0, 0), (1000, 0), (1000, 0), (0, 0), escala_hoja_m_por_unidad=ESC, escala_base_m_por_unidad=ESC)
    assert e.aceptable and e.ajuste is not None and abs(e.ajuste.semejanza.giro_grados) == pytest.approx(180.0)


def test_vigencia() -> None:
    base = {
        "version_hoja": 1, "version_hoja_actual": 1, "version_base": 2, "version_base_actual": 2, "escala_hoja": Decimal("0.01"), "escala_hoja_actual": Decimal("0.01"),
        "escala_base": Decimal("0.02"), "escala_base_actual": Decimal("0.02"), "mismo_nivel": True,
    }
    assert motivo_de_invalidez(**base) is None
    assert motivo_de_invalidez(**{**base, "version_hoja_actual": 2}) == "version_de_la_hoja"
    assert motivo_de_invalidez(**{**base, "version_base_actual": 3}) == "version_de_la_hoja_base"
    assert motivo_de_invalidez(**{**base, "escala_hoja_actual": Decimal("0.011")}) == "escala_de_la_hoja"
    assert motivo_de_invalidez(**{**base, "escala_base_actual": None}) == "escala_de_la_hoja_base"
    assert motivo_de_invalidez(**{**base, "mismo_nivel": False}) == "nivel"


# ── El ruteo por los muros de la hoja base alineada ──────────────────────────────────────────────────────
# Un cuarto de 10 × 6 m en la hoja base (1 unidad = 1 cm), con la esquina suroeste en (0, 0):
#   D(0,600) ───────── E(1000,600)
#   A(0,0) ─────────── F(1000,0)        más un muro que sale del sur en x = 400 hasta y = 400
BASE = {"A": (0.0, 0.0), "B": (400.0, 0.0), "F": (1000.0, 0.0), "E": (1000.0, 600.0), "D": (0.0, 600.0), "C": (400.0, 400.0)}
TRAMOS = [("t1", "A", "B"), ("t2", "B", "F"), ("t3", "F", "E"), ("t4", "E", "D"), ("t5", "D", "A"), ("t6", "B", "C")]


def test_transformar_la_red_conserva_el_largo_por_la_escala() -> None:
    s = Semejanza(escala=2.0, giro_rad=math.pi / 2, tx=10.0, ty=0.0)
    red = transformar_red({"a": (0.0, 0.0), "b": (100.0, 0.0)}, s)
    assert _cerca(red["a"], (10.0, 0.0)) and _cerca(red["b"], (10.0, 200.0))


def test_la_ruta_alineada_equivale_a_rutear_en_la_base_y_llevar_la_linea_a_la_hoja() -> None:
    # La hoja de instalaciones está girada 90° y desplazada respecto a la base. La salida y el origen son los mismos puntos del cuarto, en las coordenadas de la hoja de instalaciones.
    verdad = Semejanza(escala=1.0, giro_rad=math.radians(90), tx=3000.0, ty=-500.0)
    salida_base, origen_base = (100.0, 50.0), (950.0, 100.0)
    res = ruta_por_alineacion(verdad.aplicar(salida_base), verdad.aplicar(origen_base), BASE, TRAMOS, verdad, escala_hoja_m_por_unidad=ESC)
    assert res.causa == "" and res.ruta is not None
    # Misma ruta que en la base (sale perpendicular al muro sur, corre por él y llega perpendicular al muro este), llevada a la hoja de instalaciones.
    esperada = [verdad.aplicar(p) for p in [(100.0, 50.0), (100.0, 0.0), (1000.0, 0.0), (1000.0, 100.0), (950.0, 100.0)]]
    assert len(res.ruta.puntos) == len(esperada) and all(_cerca(p, q, 1e-6) for p, q in zip(res.ruta.puntos, esperada, strict=True))
    # El largo es el de la ruta por los muros (50 + 900 + 100 + 50 cm = 11 m), no el de un codo.
    assert longitud(list(res.ruta.puntos)) * float(ESC) == pytest.approx(11.0)


def test_la_ruta_alineada_con_otra_escala_de_unidades() -> None:
    # La hoja de instalaciones tiene la mitad de unidades por metro: la semejanza (escala 0.5) encoge los muros y el largo en metros sigue siendo el mismo.
    s = Semejanza(escala=0.5, giro_rad=0.0, tx=0.0, ty=0.0)
    res = ruta_por_alineacion((50.0, 25.0), (475.0, 50.0), BASE, TRAMOS, s, escala_hoja_m_por_unidad=Decimal("0.02"))
    assert res.ruta is not None and longitud(list(res.ruta.puntos)) * 0.02 == pytest.approx(11.0)


def test_sin_muros_en_la_base_lejos_de_los_muros_y_sin_camino_cada_uno_con_su_causa() -> None:
    ident = Semejanza(1.0, 0.0, 0.0, 0.0)
    assert ruta_por_alineacion((100.0, 50.0), (950.0, 100.0), {}, [], ident, escala_hoja_m_por_unidad=ESC).causa == "sin_muros"
    # Una salida a 4 m de cualquier muro alineado (p. ej. la hoja quedó desplazada): no se inventa ruta con ella.
    res = ruta_por_alineacion((100.0, -950.0), (950.0, 100.0), BASE, TRAMOS, ident, escala_hoja_m_por_unidad=ESC)
    assert res.ruta is None and res.causa == "lejos_de_los_muros" and res.distancia_al_muro_m is not None and res.distancia_al_muro_m > DISTANCIA_MAXIMA_AL_MURO_M
    # Dos muros que no se tocan: el pie de la salida y el del origen caen en partes de la red sin conexión.
    nodos = {"a": (0.0, 0.0), "b": (1000.0, 0.0), "c": (0.0, 200.0), "d": (1000.0, 200.0)}
    res = ruta_por_alineacion((100.0, 50.0), (900.0, 150.0), nodos, [("t1", "a", "b"), ("t2", "c", "d")], ident, escala_hoja_m_por_unidad=ESC)
    assert res.ruta is None and res.causa == "sin_camino"


def test_hoja_base_sugerida_es_la_de_arquitectura_y_ante_la_duda_ninguna() -> None:
    from obractrl.domain.cuantificacion.alineacion_de_hojas import hoja_base_sugerida

    assert hoja_base_sugerida([("1", "Estructura PB"), ("2", "Planta arquitectónica PB"), ("3", "Fachadas")]) == "2"
    assert hoja_base_sugerida([("1", "ARQUITECTURA"), ("2", "Estructura")]) == "1"
    assert hoja_base_sugerida([("9", "Plano único")]) == "9"
    assert hoja_base_sugerida([("1", "Arquitectura A"), ("2", "Arquitectura B")]) is None
    assert hoja_base_sugerida([("1", "Estructura"), ("2", "Fachadas")]) is None
    assert hoja_base_sugerida([]) is None
