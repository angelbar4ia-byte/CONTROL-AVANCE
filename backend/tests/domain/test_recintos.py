"""Recintos detectados de la red de muros (fase 2.4): caras del grafo plano, paño por grosor y alineación, línea divisoria, anidados y huecos."""

from __future__ import annotations

import random

import pytest

from obractrl.domain.cuantificacion.recintos import (
    Confirmado,
    ErrorDeRecintos,
    Recinto,
    Segmento,
    detectar_recintos,
    nombre_por_tipo,
    nombre_unico,
    proponer_nombre,
    reconocer,
    tipo_desde_texto,
)

G = 0.15


def _poligono(prefijo: str, puntos: list[tuple[float, float]], grosor: float = G, alineacion: str = "centro") -> list[Segmento]:
    n = len(puntos)
    return [Segmento(f"{prefijo}{i}", puntos[i], puntos[(i + 1) % n], grosor, alineacion) for i in range(n)]


def _rect(prefijo: str, x0: float, y0: float, x1: float, y1: float, grosor: float = G, alineacion: str = "centro") -> list[Segmento]:
    return _poligono(prefijo, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], grosor, alineacion)


def _divisoria(id_: str, a: tuple[float, float], b: tuple[float, float]) -> Segmento:
    return Segmento(id_, a, b, 0.0, "centro", divisoria=True)


def _unico(segmentos: list[Segmento], escala: float = 1.0) -> Recinto:
    r = detectar_recintos(segmentos, escala).recintos
    assert len(r) == 1, r
    return r[0]


def test_un_cuarto_cerrado_es_un_recinto_con_area_a_ejes_y_a_paño() -> None:
    r = _unico(_rect("m", 0, 0, 4, 3))
    assert r.area_ejes_m2 == pytest.approx(12.0)
    assert r.area_pano_m2 == pytest.approx((4 - G) * (3 - G))  # de cara a cara: medio grosor de cada muro
    assert r.centroide == pytest.approx((2.0, 1.5))
    assert r.contiene(2, 1.5) and not r.contiene(5, 1.5)
    assert r.segmentos == ("m0", "m1", "m2", "m3")


def test_un_muro_abierto_no_forma_recinto() -> None:
    abierto = _rect("m", 0, 0, 4, 3)[:3]  # falta el cuarto muro
    assert detectar_recintos(abierto).recintos == ()


def test_una_l_forma_un_recinto_y_su_paño_sigue_las_caras_de_los_muros() -> None:
    # Cuarto en L de 4×4 al que le falta el cuadrante de arriba a la derecha (2×2): 12 m² a ejes.
    r = _unico(_poligono("l", [(0, 0), (2, 0), (2, 2), (4, 2), (4, 4), (0, 4)]))
    assert r.area_ejes_m2 == pytest.approx(12.0)
    # Paño: cada muro cede medio grosor hacia adentro (los seis vértices de la L reducida se calculan a mano).
    assert r.area_pano_m2 == pytest.approx(_area_pano_l(), abs=1e-9)
    assert r.area_pano_m2 < r.area_ejes_m2


def _area_pano_l() -> float:
    # L reducida medio grosor por dentro, calculada a mano con sus seis vértices.
    h = G / 2
    puntos = [(h, h), (2 - h, h), (2 - h, 2 + h), (4 - h, 2 + h), (4 - h, 4 - h), (h, 4 - h)]
    s = 0.0
    for i, (x1, y1) in enumerate(puntos):
        x2, y2 = puntos[(i + 1) % len(puntos)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def test_una_te_un_muro_que_llega_a_otro_parte_el_cuarto_en_dos() -> None:
    # Un rectángulo de 6×3 con un muro divisorio en x=2 que va de arriba a abajo: dos recintos (2×3 y 4×3).
    muros = _rect("m", 0, 0, 6, 3)
    # El muro de arriba y el de abajo se parten en el nodo (2, 0) y (2, 3) para que el divisorio llegue a nodos.
    muros = [
        Segmento("a1", (0, 0), (2, 0), G), Segmento("a2", (2, 0), (6, 0), G), Segmento("b", (6, 0), (6, 3), G),
        Segmento("c1", (6, 3), (2, 3), G), Segmento("c2", (2, 3), (0, 3), G), Segmento("d", (0, 3), (0, 0), G),
        Segmento("t", (2, 0), (2, 3), G),
    ]
    d = detectar_recintos(muros)
    assert len(d.recintos) == 2
    chico, grande = sorted(d.recintos, key=lambda r: r.area_ejes_m2)
    assert chico.area_ejes_m2 == pytest.approx(6.0) and grande.area_ejes_m2 == pytest.approx(12.0)
    assert chico.area_pano_m2 == pytest.approx((2 - G) * (3 - G))
    assert grande.area_pano_m2 == pytest.approx((4 - G) * (3 - G))
    # El muro «t» da a un recinto por cada lado: es la cara compartida.
    assert set(d.caras()["t"]) == {"izq", "der"}
    assert d.caras()["t"]["izq"] != d.caras()["t"]["der"]


def test_un_muro_que_cruza_sin_nodo_parte_el_recinto_igual() -> None:
    # Dos muros que se cruzan a media luz (sin nodo en el cruce) dentro de un marco: cuatro recintos.
    muros = [*_rect("m", 0, 0, 4, 4), Segmento("h", (0, 2), (4, 2), G), Segmento("v", (2, 0), (2, 4), G)]
    d = detectar_recintos(muros)
    assert len(d.recintos) == 4
    assert all(r.area_ejes_m2 == pytest.approx(4.0) for r in d.recintos)
    # Cada uno es de 2×2 a ejes y de (2 − g)×(2 − g) a paño.
    assert all(r.area_pano_m2 == pytest.approx((2 - G) ** 2) for r in d.recintos)


def test_un_cruce_con_nodo_de_cuatro_tramos_da_cuatro_recintos_de_igual_area() -> None:
    muros = [
        Segmento("a1", (0, 0), (2, 0), G), Segmento("a2", (2, 0), (4, 0), G), Segmento("b1", (4, 0), (4, 2), G), Segmento("b2", (4, 2), (4, 4), G),
        Segmento("c1", (4, 4), (2, 4), G), Segmento("c2", (2, 4), (0, 4), G), Segmento("d1", (0, 4), (0, 2), G), Segmento("d2", (0, 2), (0, 0), G),
        Segmento("n", (2, 0), (2, 2), G), Segmento("s", (2, 2), (2, 4), G), Segmento("o", (0, 2), (2, 2), G), Segmento("e", (2, 2), (4, 2), G),
    ]
    d = detectar_recintos(muros)
    assert len(d.recintos) == 4
    assert {round(r.area_pano_m2, 6) for r in d.recintos} == {round((2 - G) ** 2, 6)}


def test_un_recinto_dentro_de_otro_deja_un_hueco_y_el_exterior_no_cuenta_lo_de_adentro() -> None:
    # Un cuarto de 10×10 y adentro, sin tocarlo, un cuarto de 2×2 (un baño exento, un cuarto de máquinas).
    d = detectar_recintos([*_rect("g", 0, 0, 10, 10), *_rect("c", 4, 4, 6, 6)])
    assert len(d.recintos) == 2
    interior = min(d.recintos, key=lambda r: r.area_ejes_m2)
    exterior = max(d.recintos, key=lambda r: r.area_ejes_m2)
    assert interior.area_ejes_m2 == pytest.approx(4.0) and interior.huecos == ()
    assert len(exterior.huecos) == 1
    assert exterior.area_ejes_m2 == pytest.approx(100.0 - 4.0)
    # A paño: el exterior pierde lo que ocupa el muro del cuarto de adentro por fuera: (2 + g)², y el interior se reduce por dentro: (2 − g)².
    assert exterior.area_pano_m2 == pytest.approx((10 - G) ** 2 - (2 + G) ** 2)
    assert interior.area_pano_m2 == pytest.approx((2 - G) ** 2)
    # El punto interior del exterior no cae en el hueco.
    assert exterior.contiene(*exterior.punto_interior)
    assert not interior.contiene(*exterior.punto_interior)


def test_un_muro_suelto_adentro_es_un_hueco_que_resta_su_huella_a_paño() -> None:
    d = detectar_recintos([*_rect("g", 0, 0, 10, 10), Segmento("pilastra", (4, 5), (6, 5), 0.30)])
    r = _unico_de(d.recintos)
    assert r.area_ejes_m2 == pytest.approx(100.0)  # a ejes un muro suelto no tiene área
    assert r.area_pano_m2 == pytest.approx((10 - G) ** 2 - 2 * 0.30, abs=1e-9)
    assert r.segmentos == ("g0", "g1", "g2", "g3")  # el muro suelto no entra en la firma del recinto


def _unico_de(recintos: tuple[Recinto, ...]) -> Recinto:
    assert len(recintos) == 1
    return recintos[0]


def test_un_muro_que_sale_de_la_pared_hacia_adentro_sin_cerrar_no_parte_el_recinto_y_resta_su_huella() -> None:
    d = detectar_recintos([*_rect("g", 0, 0, 10, 10), Segmento("espolon", (0, 5), (3, 5), 0.20)])
    r = _unico_de(d.recintos)
    assert r.area_ejes_m2 == pytest.approx(100.0)
    assert r.area_pano_m2 == pytest.approx((10 - G) ** 2 - (3 - G / 2) * 0.20, abs=1e-9)


def test_la_linea_divisoria_parte_un_recinto_abierto_y_no_cuenta_como_muro() -> None:
    marco = _rect("m", 0, 0, 8, 4)
    sin = detectar_recintos(marco)
    assert len(sin.recintos) == 1
    con = detectar_recintos([*marco, _divisoria("div", (4, 0), (4, 4))])
    assert len(con.recintos) == 2
    # A ejes suman lo mismo que el recinto entero.
    assert sum(r.area_ejes_m2 for r in con.recintos) == pytest.approx(32.0)
    # A paño la línea no quita nada (no tiene grosor): la suma pierde solo lo de los muros reales.
    izq, der = sorted(con.recintos, key=lambda r: r.centroide[0])
    assert izq.area_pano_m2 == pytest.approx((4 - G / 2) * (4 - G))
    assert der.area_pano_m2 == pytest.approx((4 - G / 2) * (4 - G))
    # La línea divisoria da a un recinto por cada lado.
    assert set(con.caras()["div"]) == {"izq", "der"}


def test_una_divisoria_que_no_cierra_no_parte_nada() -> None:
    d = detectar_recintos([*_rect("m", 0, 0, 8, 4), _divisoria("suelta", (4, 0), (4, 2))])
    assert len(d.recintos) == 1
    assert d.recintos[0].area_pano_m2 == pytest.approx((8 - G) * (4 - G))


def test_la_divisoria_puede_cerrar_un_hueco_de_muros_abiertos() -> None:
    # Tres muros de un cuarto y la divisoria como cuarto lado (la cocina abierta): el recinto existe aunque no haya muro.
    tres = _rect("m", 0, 0, 4, 3)[:3]
    d = detectar_recintos([*tres, _divisoria("cierre", (0, 3), (0, 0))])
    r = _unico_de(d.recintos)
    assert r.area_ejes_m2 == pytest.approx(12.0)
    assert r.area_pano_m2 == pytest.approx((4 - G / 2) * (3 - G))


def test_la_alineacion_mueve_el_paño_del_lado_donde_queda_el_cuerpo_del_muro() -> None:
    # Cuarto trazado en sentido horario (en pantalla) con el cuerpo de los muros hacia AFUERA (izquierda del sentido de trazo): el paño es el del eje.
    # En pantalla (y hacia abajo) el recinto queda a la derecha del recorrido (0,0)→(4,0)→(4,3)→(0,3).
    hacia_afuera = _unico(_rect("m", 0, 0, 4, 3, G, "izquierda"))
    assert hacia_afuera.area_pano_m2 == pytest.approx(12.0)
    # Con el cuerpo hacia ADENTRO (derecha del sentido de trazo) el muro come todo el grosor de ese lado.
    hacia_adentro = _unico(_rect("m", 0, 0, 4, 3, G, "derecha"))
    assert hacia_adentro.area_pano_m2 == pytest.approx((4 - 2 * G) * (3 - 2 * G))
    centro = _unico(_rect("m", 0, 0, 4, 3, G, "centro"))
    assert hacia_adentro.area_pano_m2 < centro.area_pano_m2 < hacia_afuera.area_pano_m2


def test_muros_de_grosor_distinto_en_el_mismo_cuarto_cada_uno_cede_su_mitad() -> None:
    muros = [
        Segmento("n", (0, 0), (4, 0), 0.30), Segmento("e", (4, 0), (4, 3), 0.15),
        Segmento("s", (4, 3), (0, 3), 0.15), Segmento("o", (0, 3), (0, 0), 0.15),
    ]
    r = _unico(muros)
    assert r.area_pano_m2 == pytest.approx((4 - 0.15) * (3 - 0.15 - 0.075))


def test_la_escala_convierte_unidades_de_plano_a_metros() -> None:
    # Un cuarto de 400 × 300 unidades a 0.01 m por unidad es de 4 × 3 m.
    r = _unico(_rect("m", 0, 0, 400, 300), escala=0.01)
    assert r.area_ejes_m2 == pytest.approx(12.0)
    assert r.area_pano_m2 == pytest.approx((4 - G) * (3 - G))
    assert [b.largo_m for b in r.bordes] == pytest.approx([4.0, 3.0, 4.0, 3.0])


def test_dos_extremos_a_menos_de_5_cm_se_funden_y_cierran_el_recinto() -> None:
    muros = [
        Segmento("a", (0, 0), (4, 0), G), Segmento("b", (4.03, 0.02), (4, 3), G),
        Segmento("c", (4, 3.04), (0, 3), G), Segmento("d", (0.02, 3), (0, 0.03), G),
    ]
    assert len(detectar_recintos(muros).recintos) == 1
    # A 20 cm ya no cierra.
    abiertos = [*muros[:3], Segmento("d", (0.2, 2.5), (0, 0), G)]
    assert detectar_recintos(abiertos).recintos == ()


def test_un_hueco_diminuto_de_una_columna_no_es_un_recinto() -> None:
    columna = _rect("c", 0, 0, 0.4, 0.4, 0.15)
    assert detectar_recintos(columna).recintos == ()


def test_el_resultado_no_depende_del_orden_de_los_segmentos() -> None:
    muros = [*_rect("g", 0, 0, 10, 10), *_rect("c", 4, 4, 6, 6), Segmento("t", (0, 5), (4, 5), G), _divisoria("d", (10, 5), (6, 5))]
    base = detectar_recintos(muros)
    for semilla in range(6):
        barajado = list(muros)
        random.Random(semilla).shuffle(barajado)
        assert detectar_recintos(barajado) == base


def test_la_firma_sigue_igual_al_mover_un_nodo_y_cambia_si_cambia_el_contorno() -> None:
    antes = _unico(_rect("m", 0, 0, 4, 3))
    movido = _unico(
        [Segmento("m0", (0, 0), (5, 0), G), Segmento("m1", (5, 0), (5, 3), G), Segmento("m2", (5, 3), (0, 3), G), Segmento("m3", (0, 3), (0, 0), G)]
    )
    assert movido.firma == antes.firma and movido.area_ejes_m2 == pytest.approx(15.0)
    partido = detectar_recintos([*_rect("m", 0, 0, 4, 3), _divisoria("d", (2, 0), (2, 3))]).recintos
    assert len(partido) == 2 and antes.firma not in {r.firma for r in partido}


def test_las_caras_dicen_de_que_lado_de_cada_muro_cae_el_recinto() -> None:
    # Cuarto trazado en sentido horario en pantalla: el recinto queda a la derecha de cada tramo.
    d = detectar_recintos(_rect("m", 0, 0, 4, 3))
    firma = d.recintos[0].firma
    assert d.caras() == {f"m{i}": {"der": firma} for i in range(4)}
    # Trazado al revés (antihorario en pantalla) queda a la izquierda.
    puntos = [(0, 0), (0, 3), (4, 3), (4, 0)]
    inverso = detectar_recintos(_poligono("i", puntos))
    assert len(inverso.recintos) == 1
    assert all(v == {"izq": inverso.recintos[0].firma} for v in inverso.caras().values())


def test_el_exterior_de_un_muro_perimetral_no_da_a_ningun_recinto() -> None:
    d = detectar_recintos(_rect("m", 0, 0, 4, 3))
    assert all(len(lados) == 1 for lados in d.caras().values())


def test_los_bordes_suman_el_perimetro_a_ejes_de_los_muros_del_contorno() -> None:
    r = _unico(_rect("m", 0, 0, 4, 3))
    assert sum(b.largo_m for b in r.bordes) == pytest.approx(14.0)


def test_entradas_invalidas_se_rechazan() -> None:
    with pytest.raises(ErrorDeRecintos):
        detectar_recintos(_rect("m", 0, 0, 1, 1), escala=0)
    with pytest.raises(ErrorDeRecintos):
        detectar_recintos([Segmento("x", (0, 0), (1, 0), 0.1), Segmento("x", (1, 0), (1, 1), 0.1)])
    with pytest.raises(ErrorDeRecintos):
        detectar_recintos([Segmento("x", (0, 0), (1, 0), -0.1)])
    with pytest.raises(ErrorDeRecintos):
        detectar_recintos([Segmento("x", (0, 0), (1, 0), 0.1, "arriba")])
    assert detectar_recintos([]).recintos == ()
    assert detectar_recintos([Segmento("x", (1, 1), (1.01, 1), 0.1)]).recintos == ()


# ── Nombre y tipo desde el texto del plano ──


def test_el_tipo_sale_del_texto_sin_importar_acentos_ni_mayusculas() -> None:
    assert tipo_desde_texto("RECÁMARA 1") == "recamara"
    assert tipo_desde_texto("Baño") == "bano"
    assert tipo_desde_texto("WC") == "bano"
    assert tipo_desde_texto("SALA-COMEDOR") == "sala"
    assert tipo_desde_texto("Cocina") == "cocina"
    assert tipo_desde_texto("urbanizacion") is None
    assert tipo_desde_texto("3.00 x 4.00") is None
    assert tipo_desde_texto("Cuarto de lavado") is None


def test_el_nombre_se_propone_de_la_nota_que_cae_adentro_y_prefiere_la_que_dice_un_tipo() -> None:
    r = _unico(_rect("m", 0, 0, 4, 3))
    notas = [(50.0, 50.0, "Recámara 9"), (1.0, 2.0, "3.00 x 4.00"), (2.0, 1.0, "  RECÁMARA   1 ")]
    assert proponer_nombre(r, notas) == ("RECÁMARA 1", "recamara")
    assert proponer_nombre(r, [(1.0, 1.0, "3 x 4")]) == ("3 x 4", None)
    assert proponer_nombre(r, [(9.0, 9.0, "Baño")]) == (None, None)
    assert proponer_nombre(r, []) == (None, None)


def test_una_nota_dentro_del_hueco_de_un_recinto_no_es_de_ese_recinto() -> None:
    d = detectar_recintos([*_rect("g", 0, 0, 10, 10), *_rect("c", 4, 4, 6, 6)])
    exterior = max(d.recintos, key=lambda r: r.area_ejes_m2)
    interior = min(d.recintos, key=lambda r: r.area_ejes_m2)
    notas = [(5.0, 5.0, "Baño"), (1.0, 1.0, "Sala")]
    assert proponer_nombre(exterior, notas) == ("Sala", "sala")
    assert proponer_nombre(interior, notas) == ("Baño", "bano")


def test_nombre_unico_agrega_numero_sin_chocar() -> None:
    assert nombre_unico("Baño", []) == "Baño"
    assert nombre_unico("Baño", ["baño"]) == "Baño 2"
    assert nombre_unico("Baño", ["Baño", "baño 2"]) == "Baño 3"
    assert len(nombre_unico("x" * 60, ["x" * 60])) <= 60
    assert nombre_por_tipo("recamara") == "Recámara" and nombre_por_tipo(None) == "Espacio" and nombre_por_tipo("otro") == "Espacio"


# ── Reconocer los espacios confirmados ──


def test_un_confirmado_se_reconoce_por_firma_aunque_los_nodos_se_hayan_movido() -> None:
    antes = _unico(_rect("m", 0, 0, 4, 3))
    ahora = _unico(_rect("m", 0, 0, 9, 7))
    res = reconocer([ahora], [Confirmado("e1", antes.firma, antes.punto_interior, 12.0)])
    assert res == {"e1": ahora}


def test_un_confirmado_se_reconoce_por_su_punto_si_cambia_la_firma_y_los_dos_que_se_juntan_dejan_uno_sin_recinto() -> None:
    marco = _rect("m", 0, 0, 8, 4)
    dos = detectar_recintos([*marco, Segmento("t", (4, 0), (4, 4), G)]).recintos
    izq, der = sorted(dos, key=lambda r: r.centroide[0])
    confirmados = [Confirmado("izq", izq.firma, izq.punto_interior, 10.0), Confirmado("der", der.firma, der.punto_interior, 12.0)]
    uno = _unico(marco)  # se quitó el muro que los separaba
    res = reconocer([uno], confirmados)
    # Se queda el de más área; el otro queda sin recinto (conserva nombre y ajustes, pero ya no hay recinto cerrado).
    assert res == {"izq": None, "der": uno}
    # El mismo resultado con otro orden de entrada.
    assert reconocer([uno], list(reversed(confirmados))) == res


def test_un_confirmado_cuyo_recinto_se_abrio_no_tiene_recinto() -> None:
    antes = _unico(_rect("m", 0, 0, 4, 3))
    abierto = detectar_recintos(_rect("m", 0, 0, 4, 3)[:3]).recintos
    assert reconocer(abierto, [Confirmado("e1", antes.firma, antes.punto_interior, 12.0)]) == {"e1": None}


def test_al_partir_con_una_divisoria_el_confirmado_sigue_a_la_parte_que_contiene_su_punto() -> None:
    entero = _unico(_rect("m", 0, 0, 8, 4))
    partidos = detectar_recintos([*_rect("m", 0, 0, 8, 4), _divisoria("d", (4, 0), (4, 4))]).recintos
    res = reconocer(partidos, [Confirmado("e1", entero.firma, (1.0, 2.0), 32.0)])
    assert res["e1"] is not None and res["e1"].centroide[0] < 4
