"""Lo que dice cada lámina: cómo se agrupa lo medido en sus tablas y cómo se dice lo que falta."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.laminas import (
    CastilloDeLamina,
    ElementoDeLamina,
    MuroDeLamina,
    PiezaDeLamina,
    VanoDeLamina,
    avisos_de_la_hoja,
    donde_va_el_vano,
    donde_van_los_castillos,
    elemento_de_lamina,
    filas_de_muros,
    filas_de_piezas,
    filas_de_vanos,
    lado_exterior,
    lados_del_rectangulo,
    lados_del_vano,
    nivel_como_se_dice,
    sin_capturar,
)


def muro(trazo: str, orden: int, artefacto: str = "a", altura: str | None = "2.7", m2: str | None = "10") -> MuroDeLamina:
    return MuroDeLamina(
        trazo_id=trazo, orden=orden, artefacto_id=artefacto, artefacto=f"Muro {artefacto}", material="tabique", grosor_m=Decimal("0.15"),
        altura_m=Decimal(altura) if altura else None, m2=Decimal(m2) if m2 else None,
    )


def test_un_renglon_por_artefacto_y_altura_en_el_orden_en_que_se_trazaron() -> None:
    filas = filas_de_muros([muro("3", 3, "b"), muro("1", 1), muro("2", 2, altura="1.1"), muro("4", 4, m2="2.5")])
    assert [(f.clave, f.artefacto, f.altura_m, f.m2, f.trazo_ids) for f in filas] == [
        ("M-1", "Muro a", Decimal("2.7"), Decimal("12.500000"), ("1", "4")),
        ("M-2", "Muro a", Decimal("1.1"), Decimal("10.000000"), ("2",)),
        ("M-3", "Muro b", Decimal("2.7"), Decimal("10.000000"), ("3",)),
    ]


def test_un_renglon_con_un_muro_sin_medida_no_dice_cantidad() -> None:
    (fila,) = filas_de_muros([muro("1", 1), muro("2", 2, m2=None)])
    assert fila.m2 is None


def test_castillos_por_clave_y_cadenas_por_altura_lo_estimado_aparte() -> None:
    k1 = ElementoDeLamina(clave="K-1", seccion="15 × 15 cm")
    filas = filas_de_piezas(
        [
            PiezaDeLamina("CE-1", "cadena", "M-1", metros=Decimal("3"), z_m=Decimal("2.3")),
            PiezaDeLamina("K-1", "castillo", "A-1", piezas=Decimal(1)),
            PiezaDeLamina("K-1", "castillo", "A-1", piezas=Decimal(1)),
            PiezaDeLamina("K-1", "castillo", "M-2", piezas=Decimal("2.4"), estimado=True),
            PiezaDeLamina("CE-1", "cadena", "M-2", metros=Decimal("1.5"), z_m=Decimal("2.3")),
            PiezaDeLamina("CE-1", "cadena", "M-1", metros=Decimal("4"), z_m=Decimal("0")),
        ],
        {"K-1": k1},
    )
    assert [(f.clave, f.estimado, f.z_m, f.piezas, f.metros, f.donde) for f in filas] == [
        ("K-1", False, None, Decimal(2), None, ("A-1",)),
        ("K-1", True, None, Decimal("2.4"), None, ("M-2",)),
        ("CE-1", False, Decimal(0), None, Decimal("4.000000"), ("M-1",)),
        ("CE-1", False, Decimal("2.3"), None, Decimal("4.500000"), ("M-1", "M-2")),
    ]
    assert filas[0].elemento is k1 and filas[2].elemento.seccion is None


def _puesto(clave: str, x: float) -> CastilloDeLamina:
    return CastilloDeLamina(clave=clave, x=x, y=0, ancho=0.15, alto=0.15, angulo=0)


def test_con_un_solo_tipo_de_castillo_van_todos_los_marcados() -> None:
    filas = filas_de_piezas(
        [PiezaDeLamina("K-1", "castillo", "A-1", piezas=Decimal(1)), PiezaDeLamina("K-1", "castillo", "M-2", piezas=Decimal(2), estimado=True)], {},
    )
    salida, sin_clave = donde_van_los_castillos(filas, [_puesto("K-1", 0)])
    assert sin_clave == "K-1"
    # Lo estimado no está en la planta: conserva la clave de su muro.
    assert [(f.estimado, f.donde) for f in salida] == [(False, ("Todos los marcados",)), (True, ("M-2",))]


def test_con_varios_tipos_el_que_mas_se_repite_va_sin_clave_y_los_demas_dicen_sus_cruces() -> None:
    filas = filas_de_piezas(
        [
            PiezaDeLamina("K-1", "castillo", "A-1", piezas=Decimal(1)),
            PiezaDeLamina("K-2", "castillo", "B-10", piezas=Decimal(1)),
            PiezaDeLamina("K-2", "castillo", "B-2", piezas=Decimal(1)),
            PiezaDeLamina("K-3", "castillo", "", piezas=Decimal(1)),
        ],
        {},
    )
    salida, sin_clave = donde_van_los_castillos(filas, [_puesto("K-1", 0), _puesto("K-1", 1), _puesto("K-1", 2), _puesto("K-2", 3), _puesto("K-2", 4), _puesto("K-3", 5)])
    assert sin_clave == "K-1"
    assert [(f.clave, f.donde) for f in salida] == [("K-1", ("Los marcados sin clave",)), ("K-2", ("B-2", "B-10")), ("K-3", ("Marcados en la planta",))]


def test_la_seccion_se_dice_con_un_decimal_como_mucho() -> None:
    e = elemento_de_lamina("CE", None, "lineal", {"ancho": 0.154317, "alto": 0.200936, "n_sup": 2, "no_sup": 3, "n_inf": 2, "no_inf": 3, "no_est": 2, "sep": 0.2})
    assert e.seccion == "15.4 × 20.1 cm"


def test_la_seccion_y_el_armado_salen_del_elemento_y_con_armex_no_se_inventan_varillas() -> None:
    k = elemento_de_lamina("K-1", "Castillo", "castillo", {"largo": 0.2, "ancho": 0.15, "n_var": 4, "no_var": 3, "no_est": 2, "sep": 0.2})
    assert (k.seccion, k.armado, k.varillas, k.ancho_m, k.alto_m) == ("15 × 20 cm", "4 varillas del 3, estribos del 2 a cada 20 cm", 4, Decimal("0.15"), Decimal("0.2"))
    c = elemento_de_lamina("CE-1", "Cadena", "lineal", {"ancho": 0.15, "alto": 0.2}, armex="Armex 10 × 15")
    assert (c.seccion, c.armado, c.varillas) == ("15 × 20 cm", "Armex 10 × 15", None)
    assert elemento_de_lamina("X", None, "castillo", None).seccion is None


def vano(id_: str, clave: str, tipo: str, ancho: str, piezas: int = 1) -> VanoDeLamina:
    return VanoDeLamina(id=id_, clave=clave, tipo=tipo, ancho_m=Decimal(ancho), alto_m=Decimal("2.1"), antepecho_m=Decimal(0), piezas=piezas)


def test_vanos_por_clave_y_medidas_puertas_primero() -> None:
    filas = filas_de_vanos([vano("1", "V-1", "ventana", "1.5"), vano("2", "P-2", "puerta", "0.8", 2), vano("3", "V-1", "ventana", "1.5"), vano("4", "V-1", "ventana", "1.2")])
    assert [(f.clave, f.que_es, f.ancho_m, f.piezas, f.vano_ids) for f in filas] == [
        ("P-2", "Puerta", Decimal("0.8"), 2, ("2",)),
        ("V-1", "Ventana", Decimal("1.2"), 1, ("4",)),
        ("V-1", "Ventana", Decimal("1.5"), 2, ("1", "3")),
    ]


def test_las_medidas_de_un_cuarto_solo_si_es_rectangulo() -> None:
    # Con un punto a media pared (llega otro muro) sigue siendo rectángulo.
    assert lados_del_rectangulo([[0, 0], [2, 0], [3.25, 0], [3.25, 3.45], [0, 3.45], [0, 0]]) == (3.25, 3.45)
    assert lados_del_rectangulo([[0, 0], [4, 0], [4, 2], [2, 2], [2, 3], [0, 3]]) is None
    assert lados_del_rectangulo([[0, 0], [4, 0], [5, 3], [0, 3]]) is None


def test_los_textos() -> None:
    assert nivel_como_se_dice("Planta baja", Decimal(0)) == "Planta baja · N.P.T. ±0.00"
    assert nivel_como_se_dice("Planta alta", Decimal("3.25")) == "Planta alta · N.P.T. +3.25"
    assert nivel_como_se_dice("Azotea", None) == "Azotea" and nivel_como_se_dice(None, Decimal(0)) is None
    assert avisos_de_la_hoja(cuartos_por_confirmar=0, artefactos_sin_validar=0, trazos_por_revisar=0, muros_en_diagonal=0) == []
    assert avisos_de_la_hoja(cuartos_por_confirmar=2, artefactos_sin_validar=1, trazos_por_revisar=1, muros_en_diagonal=2) == [
        "2 cuartos sin confirmar: van sin nombre.", "1 artefacto sin validar.", "1 trazo por revisar contra la versión nueva de la hoja.",
        "2 muros en diagonal: sin eje.",
    ]
    assert sin_capturar(
        muros_sin_artefacto=2, muros_sin_altura=0, castillos_sin_altura=1, prototipo=False, nivel=True, cota=False, norte=False, cuartos=False,
        secciones_sin_datos=["K-9"],
    ) == ["artefacto de 2 muros", "altura de 1 castillo", "sección de K-9", "cuartos", "prototipo", "cota del piso terminado", "norte"]


def test_un_castillo_con_clave_que_no_cae_siempre_en_un_cruce_lo_dice() -> None:
    piezas = [
        PiezaDeLamina("K-1", "castillo", "A-1", piezas=Decimal(1)), PiezaDeLamina("K-1", "castillo", "", piezas=Decimal(1)),
        PiezaDeLamina("K-2", "castillo", "", piezas=Decimal(3)),
    ]
    dibujados = [CastilloDeLamina("K-1", 0, 0, 0.15, 0.15)] * 2 + [CastilloDeLamina("K-2", 0, 0, 0.15, 0.15)] * 3
    filas, sin_clave = donde_van_los_castillos(filas_de_piezas(piezas, {}), dibujados)
    assert sin_clave == "K-2"
    assert {f.clave: f.donde for f in filas} == {"K-1": ("A-1 y los demás con su clave",), "K-2": ("Los marcados sin clave",)}


def test_el_vano_dice_entre_que_cuartos_queda_y_su_area() -> None:
    cocina = ([(0, 0), (3, 0), (3, 3), (0, 3)], "Cocina")
    patio = ([(3.15, 0), (6, 0), (6, 3), (3.15, 3)], "Patio")
    # Muro vertical entre los dos; muro de fachada arriba de la cocina; en medio de la nada no se sabe.
    assert donde_va_el_vano(3.075, 1.5, 90, 0.225, [cocina, patio]) == "Cocina / Patio"
    assert donde_va_el_vano(1.5, -0.075, 0, 0.225, [cocina, patio]) == "Cocina, al exterior"
    assert donde_va_el_vano(9, 9, 0, 0.225, [cocina, patio]) == ""
    assert donde_va_el_vano(3.075, 1.5, 90, 0.225, [cocina, (patio[0], "un cuarto sin confirmar")]) == "Cocina / un cuarto sin confirmar"

    def vano(i: str, como: str | None, donde: str) -> VanoDeLamina:
        return VanoDeLamina(i, "V-1", "ventana", Decimal("1.5"), Decimal("1.2"), Decimal("0.9"), 2, como_abre=como, donde=donde)

    filas = filas_de_vanos([vano("a", "corrediza", "Recámara 2, al exterior"), vano("b", "corrediza", "Recámara 1, al exterior"), vano("c", "fija", "")])
    assert [(f.como_abre, f.piezas, f.area_m2, f.donde) for f in filas] == [
        ("corrediza", 4, Decimal("7.200000"), ("Recámara 1, al exterior", "Recámara 2, al exterior")),
        ("fija", 2, Decimal("3.600000"), ()),
    ]



_CASA = [([(0, 0), (6, 0), (6, 3), (0, 3)], "Cocina"), ([(0, 3), (6, 3), (6, 6), (0, 6)], "Patio")]


@pytest.mark.parametrize(
    ("x", "y", "angulo", "lado"),
    [
        # El muro de arriba (y = 0): la calle está hacia -y, a la izquierda si corre hacia +x.
        (3, -0.075, 0, "izquierda"), (3, -0.075, 180, "derecha"),
        # El muro de la izquierda (x = 0): la calle está hacia -x, a la derecha si corre hacia +y.
        (-0.075, 1.5, 90, "derecha"), (-0.075, 1.5, -90, "izquierda"),
    ],
)
def test_el_lado_del_muro_que_da_al_exterior_con_el_muro_en_cada_sentido(x: float, y: float, angulo: float, lado: str) -> None:
    assert lado_exterior(lados_del_vano(x, y, angulo, 0.225, _CASA)) == lado


def test_entre_dos_cuartos_o_sin_cuartos_no_hay_lado_exterior() -> None:
    assert lado_exterior(lados_del_vano(3, 3, 0, 0.225, _CASA)) is None
    assert lado_exterior(lados_del_vano(3, 3, 0, 0.225, [])) is None
    assert lado_exterior(lados_del_vano(9, 9, 0, 0.225, _CASA)) is None


def test_de_frente_va_la_primera_pieza_que_da_al_exterior_y_si_ninguna_la_primera() -> None:
    def vano(i: str, exterior: str | None) -> VanoDeLamina:
        return VanoDeLamina(i, "P-1", "puerta", Decimal("0.9"), Decimal("2.1"), Decimal(0), 1, exterior=exterior)

    fila = filas_de_vanos([vano("a", None), vano("b", "izquierda"), vano("c", "derecha")])[0]
    assert (fila.vano_de_frente, fila.exterior) == ("b", "izquierda")
    fila = filas_de_vanos([vano("a", None), vano("b", None)])[0]
    assert (fila.vano_de_frente, fila.exterior) == ("a", None)


def test_las_claves_van_en_orden_natural() -> None:
    def vano(clave: str) -> VanoDeLamina:
        return VanoDeLamina(id=clave, clave=clave, tipo="puerta", ancho_m=Decimal("0.9"), alto_m=Decimal("2.1"), antepecho_m=Decimal(0), piezas=1)

    assert [f.clave for f in filas_de_vanos([vano("PU-12"), vano("PU-5"), vano("PU-8")])] == ["PU-5", "PU-8", "PU-12"]
    piezas = [PiezaDeLamina(c, "castillo", "A-1", piezas=Decimal(1)) for c in ("K-10", "K-2")]
    assert [f.clave for f in filas_de_piezas(piezas, {})] == ["K-2", "K-10"]
