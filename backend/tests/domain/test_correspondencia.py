"""Qué concepto nuestro es cada renglón del cliente: se liga lo que no deja duda y lo demás se sugiere."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from obractrl.domain.presupuesto.correspondencia import (
    ConceptoPropio,
    Correspondencia,
    LigadoAntes,
    Pedido,
    Razon,
    Unidades,
    corresponder,
)

UNIDADES = Unidades(
    {"m2": ["M²", "METRO CUADRADO"], "m3": ["M³"], "ml": ["METRO LINEAL"], "pza": ["PZ", "PIEZA"], "lote": ["LOT", "LT"], "kg": []}
)
CATALOGO = {
    clave: ConceptoPropio(uuid4(), clave, descripcion, unidad)
    for clave, descripcion, unidad in (
        ("ALB-001", "Muro de block hueco de concreto 15x20x40 cm asentado con mortero cemento-arena 1:4", "m2"),
        ("ALB-002", "Muro de block hueco de concreto 12x20x40 cm asentado con mortero cemento-arena 1:4", "m2"),
        ("ALB-003", "Muro de tabique rojo recocido de 14 cm", "m2"),
        ("ALB-004", "Castillo K-1 de 15x15 cm con armex 15x15-4, concreto f'c=150 kg/cm2", "ml"),
        ("CIM-005", "Losa de cimentación de 10 cm, concreto f'c=200 kg/cm2", "m2"),
        ("CIM-006", "Losa de cimentación de 12 cm, concreto f'c=200 kg/cm2", "m2"),
        ("ACA-009", "Pintura vinílica en muros interiores a dos manos", "m2"),
        ("HID-003", 'Tubo de cobre tipo M de 1/2"', "ml"),
        ("HID-004", 'Tubo de cobre tipo M de 3/4"', "ml"),
        ("MUE-002", "Lavabo de pedestal blanco", "pza"),
    )
}
INCLUYE = ", incluye: materiales, mano de obra, herramienta, acarreos y todo lo necesario para su correcta ejecución."


def _con(*pedidos: tuple[str | None, str, str | None], ligados: tuple[LigadoAntes, ...] = ()) -> list[Correspondencia]:
    return corresponder([Pedido(*p) for p in pedidos], list(CATALOGO.values()), UNIDADES, ligados)


def _claves(ids: tuple[UUID, ...]) -> list[str]:
    return [next(k for k, c in CATALOGO.items() if c.id == i) for i in ids]


def test_la_misma_descripcion_se_liga_sola_aunque_se_escriba_de_otro_modo() -> None:
    [igual, otra_unidad] = _con((None, "LAVABO  DE PEDESTAL, BLANCO.", "Pieza"), (None, "Lavabo de pedestal blanco", "m2"))
    assert igual == Correspondencia(CATALOGO["MUE-002"].id, Razon.MISMO_TEXTO)
    assert otra_unidad == Correspondencia()


def test_la_misma_clave_solo_basta_si_dice_lo_mismo() -> None:
    [misma, otro_numero, otra_cosa] = _con(
        ("alb-003", "Muro de tabique rojo recocido de 14 cm de espesor", "M2"), ("CIM-005", "Losa de cimentación de 15 cm, concreto f'c=200 kg/cm2", "m2"),
        ("MUE-002", "Tinaco de 1100 litros", "pza"),
    )
    assert misma == Correspondencia(CATALOGO["ALB-003"].id, Razon.MISMA_CLAVE)
    assert otro_numero.concepto_id is None and _claves(otro_numero.sugerencias)[0] == "CIM-005"
    assert otra_cosa.concepto_id is None and _claves(otra_cosa.sugerencias) == ["MUE-002"]


def test_lo_que_solo_se_parece_se_sugiere_en_orden_y_en_la_misma_unidad() -> None:
    r = _con(
        ("1", "Suministro y colocación de muro de 12 cm a base de block hueco de cemento de 12x20x40 cms, asentado con mortero" + INCLUYE, "M2"),
        ("2", "Losa de cimentación de 12 cm de espesor de concreto premezclado f'c=200 kg/cm²" + INCLUYE, "M2"),
        ("3", "Castillos de concreto armado K-1 sección 15 x 15 cm, armados con armex 15x15-4" + INCLUYE, "M.L."),
        ("4", "Suministro y aplicación de pintura vinílica en muros interiores" + INCLUYE, "MTS2"),
        ("5", 'Suministro y colocación de tubería de cobre tipo M de 19 mm (3/4") de diámetro' + INCLUYE, "ML"),
        ("6", "Suministro y colocación de elevador para 6 pasajeros" + INCLUYE, "PZA"),
        ("7", "Muro de tabique rojo recocido" + INCLUYE, "PZA"),
    )
    assert [x.concepto_id for x in r] == [None] * 7
    assert [_claves(x.sugerencias)[:1] for x in r] == [["ALB-002"], ["CIM-006"], ["ALB-004"], ["ACA-009"], ["HID-004"], [], []]
    assert all(len(x.sugerencias) <= 3 for x in r)


def test_lo_que_ya_se_ligo_antes_se_recuerda() -> None:
    texto = "Suministro y colocación de lavabo de cerámica" + INCLUYE
    castillo, lavabo = CATALOGO["ALB-004"].id, CATALOGO["MUE-002"].id
    ligados = (LigadoAntes(texto, "PZA", lavabo), LigadoAntes(texto, "PZA", CATALOGO["ALB-001"].id), LigadoAntes("Dala", "ML", uuid4()))
    [mismo, en_otra_unidad, inactivo, sin_ligar] = _con(
        (None, texto.upper(), "PIEZA"), (None, texto, "LOTE"), (None, "Dala", "ML"), (None, "Cerramiento", "ML"), ligados=ligados
    )
    assert mismo == Correspondencia(lavabo, Razon.LIGADO_ANTES)
    assert en_otra_unidad.concepto_id is None and inactivo == Correspondencia() and sin_ligar == Correspondencia()
    # Lo último que alguien decidió gana a la clave y a la descripción.
    [decidido] = _con(("MUE-002", "Lavabo de pedestal blanco", "ML"), ligados=(LigadoAntes("Lavabo de pedestal blanco", "ML", castillo),))
    assert decidido == Correspondencia(castillo, Razon.LIGADO_ANTES)


def test_dos_conceptos_con_el_mismo_texto_no_se_eligen_solos() -> None:
    gemelos = [ConceptoPropio(uuid4(), clave, "Limpieza de obra", "m2") for clave in ("LIM-1", "LIM-2")]
    [r] = corresponder([Pedido(None, "Limpieza de obra", "m2")], gemelos, UNIDADES)
    assert r == Correspondencia(sugerencias=(gemelos[0].id, gemelos[1].id))
    assert corresponder([], gemelos, UNIDADES) == []
    assert corresponder([Pedido(None, "—", None)], [], UNIDADES) == [Correspondencia()]


@pytest.mark.parametrize(
    ("escrita", "propia"),
    [
        ("PZAS.", "pza"), ("Pieza", "pza"), ("MTS2", "m2"), ("m²", "m2"), ("M.L.", "ml"), ("metros", "ml"), ("M³", "m3"), ("Lotes", "lote"),
        ("KGS", "kg"), ("LTS", None), ("JGO", None), ("", None), (None, None),
    ],
)
def test_las_unidades_se_reconocen_como_las_escriba_el_cliente(escrita: str | None, propia: str | None) -> None:
    assert UNIDADES.propia(escrita) == propia


def test_metro_y_metro_lineal_son_la_misma_al_ligar() -> None:
    assert UNIDADES.llave("M") == UNIDADES.llave("ml") and UNIDADES.llave("salida") == UNIDADES.llave("PZA") != UNIDADES.llave("lote")
