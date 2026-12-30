"""En qué partida cuenta cada cosa (A1f): cada paso de la regla y que con duda nunca se elige sola."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    FuenteDeAporte,
    misma_unidad,
    repartir_aportes,
)
from obractrl.domain.cuantificacion.conversion import coincide_la_unidad
from obractrl.domain.cuantificacion.partidas_de_obra import (
    ActividadSinNodo,
    Lugar,
    MotivoSinPartida,
    Partida,
    PartidasDeLaObra,
    destino_del_concepto,
    grado_de_la_variante,
    opciones_distinguibles,
    sin_partida_de,
    variante_preferida,
)
from obractrl.domain.cuantificacion.plan_de_escritura import (
    ActividadDestino,
    MatrizDestino,
    MotivoDeEscritura,
    planear_escritura,
)
from obractrl.domain.cuantificacion.unidades import son_la_misma_unidad

CONCEPTO = uuid4()
PB, PA = uuid4(), uuid4()
"""Niveles del catálogo de las dos plantas."""


def _partida(
    *ruta: str, nivel: UUID | None = None, etapa: UUID | None = None, espacio: UUID | None = None, nodos: tuple[UUID, ...] = (), orden: int = 0
) -> Partida:
    """``ruta`` va de la partida a la raíz, como en el árbol."""
    ident = uuid4()
    return Partida(
        id=ident, concepto_id=CONCEPTO, nivel_id=nivel, etapa_id=etapa, nombre=ruta[0], espacio_id=espacio, ruta=(ident, *nodos), ruta_nombres=ruta,
        orden=orden,
    )


def _obra(*partidas: Partida, sin_nodo: tuple[ActividadSinNodo, ...] = (), elegidas=None, actividades=None) -> PartidasDeLaObra:  # noqa: ANN001
    return PartidasDeLaObra(
        partidas=partidas, nodos_con_actividad=frozenset(p.id for p in partidas), sin_nodo=sin_nodo, elegidas=elegidas or {},
        actividades=actividades or {},
    )


EN_PB = Lugar(planta_id="planta-pb", nivel_de_planta=PB, nombres_de_planta=("PB", "PLANTA BAJA"), altura_m=Decimal("3.00"))


def test_la_guia_del_trazo_manda_sobre_todo_si_es_de_ese_concepto() -> None:
    a, b = _partida("X", "ELÉCTRICA 3.00", "ACABADOS PB"), _partida("X", "ELÉCTRICA 4.20", "ACABADOS PB")
    actividad = uuid4()
    obra = _obra(a, b, actividades={actividad: (CONCEPTO, b.id)}, elegidas={(str(CONCEPTO), "planta-pb", False): a.id})
    assert destino_del_concepto(obra, CONCEPTO, Lugar(planta_id="planta-pb", guia=actividad)).partida == b
    de_otro = _obra(a, b, actividades={actividad: (uuid4(), b.id)}, elegidas={(str(CONCEPTO), "planta-pb", False): a.id})
    assert destino_del_concepto(de_otro, CONCEPTO, Lugar(planta_id="planta-pb", guia=actividad)).partida == a


def test_luego_la_elegida_para_el_concepto_la_planta_y_la_fachada() -> None:
    a, b = _partida("X", "ACABADOS PB", nivel=PB), _partida("X", "OTRA PB", nivel=PB)
    obra = _obra(a, b, elegidas={(str(CONCEPTO), "planta-pb", False): b.id})
    assert destino_del_concepto(obra, CONCEPTO, EN_PB).partida == b
    # La elección de otra planta o de la fachada no vale aquí.
    assert destino_del_concepto(obra, CONCEPTO, Lugar(planta_id="planta-pa", nombres_de_planta=("PB",))).partida is None
    assert destino_del_concepto(obra, CONCEPTO, Lugar(planta_id="planta-pb", cara="fachada")).partida is None


def test_luego_la_del_espacio_y_despues_la_de_la_rama_de_su_losa() -> None:
    cuarto, rama = uuid4(), uuid4()
    del_espacio = _partida("X", "BAÑO", espacio=cuarto)
    de_la_losa = _partida("X", "LOSA", nodos=(rama,), orden=1)
    otra = _partida("X", "GENERAL PB", nivel=PB)
    obra = _obra(del_espacio, de_la_losa, otra)
    assert destino_del_concepto(obra, CONCEPTO, Lugar(espacio_id=cuarto, rama_de_losa=rama)).partida == del_espacio
    assert destino_del_concepto(obra, CONCEPTO, Lugar(espacio_id=uuid4(), rama_de_losa=rama)).partida == de_la_losa
    # La partida de otro espacio nunca cuenta.
    assert destino_del_concepto(_obra(del_espacio), CONCEPTO, Lugar(espacio_id=uuid4())).partida is None


def test_la_unica_de_la_obra_cuenta_aunque_su_rama_nombre_otra_planta() -> None:
    unica = _partida("X", "CARPINTERÍA PB", nivel=PB)
    en_pa = Lugar(planta_id="planta-pa", nivel_de_planta=PA, nombres_de_planta=("PA",))
    assert destino_del_concepto(_obra(unica), CONCEPTO, en_pa).partida == unica


def test_en_fachada_gana_la_unica_que_la_nombra_y_solo_en_una_cara_de_muro() -> None:
    fachada = _partida("X", "PINTURA FACHADA", nivel=PA)
    planta = _partida("X", "PINTURA PB", nivel=PB)
    obra = _obra(fachada, planta)
    assert destino_del_concepto(obra, CONCEPTO, Lugar(cara="fachada", nivel_de_planta=PB, nombres_de_planta=("PB",))).partida == fachada
    # Una puerta o un mueble (sin cara) ni la busca ni la excluye; una cara interior sí la excluye.
    solo_fachada_pb = _partida("X", "FACHADA PB", nivel=PB)
    obra = _obra(solo_fachada_pb, _partida("X", "PINTURA PA", nivel=PA))
    assert destino_del_concepto(obra, CONCEPTO, EN_PB).partida == solo_fachada_pb
    assert destino_del_concepto(obra, CONCEPTO, Lugar(cara="interior", nivel_de_planta=PB, nombres_de_planta=("PB",))).partida is None


def test_la_de_su_planta_por_su_nivel_o_porque_la_rama_la_nombra() -> None:
    por_nivel = _partida("X", "CAPÍTULO", nivel=PB)
    por_nombre = _partida("X", "CANCELERÍA PA")
    obra = _obra(por_nivel, por_nombre)
    assert destino_del_concepto(obra, CONCEPTO, EN_PB).partida == por_nivel
    assert destino_del_concepto(obra, CONCEPTO, Lugar(nivel_de_planta=PA, nombres_de_planta=("PA",))).partida == por_nombre


def test_entre_las_de_su_planta_la_de_su_etapa_y_despues_la_de_su_altura() -> None:
    etapa = uuid4()
    a = _partida("X", "LOSA ENTREPISO 3.00", "INSTALACIONES PB")
    b = _partida("X", "LOSA ENTREPISO 4.20", "INSTALACIONES PB", etapa=etapa)
    obra = _obra(a, b)
    assert destino_del_concepto(obra, CONCEPTO, EN_PB).partida == a
    assert destino_del_concepto(obra, CONCEPTO, Lugar(nombres_de_planta=("PB",), altura_m=Decimal("4.2"))).partida == b
    assert destino_del_concepto(obra, CONCEPTO, Lugar(nombres_de_planta=("PB",), etapa_id=etapa, altura_m=Decimal("3.00"))).partida == b


def test_la_altura_es_un_numero_completo() -> None:
    a = _partida("X", "LOSA 13.00", "PB")
    b = _partida("X", "LOSA 3.000", "PB")
    destino = destino_del_concepto(_obra(a, b), CONCEPTO, EN_PB)
    assert not destino.cuenta and len(destino.opciones) == 2


def test_con_duda_nunca_se_elige_sola_y_se_dicen_las_opciones() -> None:
    a = _partida("X", "LOSA INCLINADA", "INSTALACIONES PB")
    b = _partida("X", "LOSA ENTREPISO 4.20", "INSTALACIONES PB")
    destino = destino_del_concepto(_obra(a, b), CONCEPTO, EN_PB)
    assert not destino.cuenta and set(destino.opciones) == {a, b}
    sin = sin_partida_de(destino, "IEC-01210", EN_PB, "PLANTA BAJA")
    assert sin is not None and sin.motivo is MotivoSinPartida.ELIGE and sin.retenido
    assert sin.texto == "IEC-01210 en PLANTA BAJA puede ir en: INSTALACIONES PB › LOSA ENTREPISO 4.20, INSTALACIONES PB › LOSA INCLINADA."


def test_una_hoja_sin_planta_solo_llega_hasta_la_unica() -> None:
    a, b = _partida("X", "LOSA 3.00", "PB", nivel=PB), _partida("X", "PA", nivel=PA)
    destino = destino_del_concepto(_obra(a, b), CONCEPTO, Lugar(altura_m=Decimal("3.00")))
    assert not destino.cuenta and len(destino.opciones) == 2
    assert destino_del_concepto(_obra(a), CONCEPTO, Lugar()).partida == a


def test_un_nodo_sin_actividad_no_compite_y_sin_partida_se_usa_la_actividad_suelta() -> None:
    hueco = _partida("X", "PB", nivel=PB)
    suelta = ActividadSinNodo(uuid4(), CONCEPTO, None, "puesta del catálogo")
    obra = PartidasDeLaObra(partidas=(hueco,), sin_nodo=(suelta,))
    assert destino_del_concepto(obra, CONCEPTO, EN_PB).actividad == suelta
    falta = destino_del_concepto(PartidasDeLaObra(partidas=(hueco,)), CONCEPTO, EN_PB)
    sin = sin_partida_de(falta, "Z", EN_PB)
    assert sin is not None and sin.motivo is MotivoSinPartida.FALTA and not sin.retenido
    assert sin.texto == "Z no está en el presupuesto de la obra: ponlo con «Elegir del catálogo»; mientras tanto no cuenta."


def test_dos_partidas_iguales_en_la_misma_rama_se_distinguen() -> None:
    a, b = _partida("X", "PB", orden=1), _partida("X", "PB", orden=2)
    assert [n for _, _, n in opciones_distinguibles([b, a])] == ["X (1 de 2)", "X (2 de 2)"]


def _aporte(**x) -> Aporte:  # noqa: ANN003
    base = {"fuente": FuenteDeAporte.VANO, "concepto_id": CONCEPTO, "cantidad": Decimal(1), "unidad": "pza", "nivel_id": PB}
    return Aporte(**{**base, **x})


def test_lo_que_esta_en_duda_no_se_reparte_aunque_haya_una_sola_actividad_de_su_nivel() -> None:
    a, b = _partida("X", "A", "PB"), _partida("X", "B", "PB")
    destino = destino_del_concepto(_obra(a, b), CONCEPTO, EN_PB)
    retenido = _aporte(sin_partida=sin_partida_de(destino, "X", EN_PB))
    assert repartir_aportes([retenido], set()).por_nivel == {}
    plan = planear_escritura([retenido], set(), [ActividadDestino(uuid4(), a.id, PB, CONCEPTO, "pza")], _nada_medido())
    assert plan.actividades[0].escrituras == ()
    assert [o.motivo for o in plan.omitidos] == [MotivoDeEscritura.ELIGE_SU_PARTIDA]


def test_los_m2_de_subcontrato_van_con_la_partida_de_su_pieza() -> None:
    sub, nodo = uuid4(), uuid4()
    pieza_en = ActividadDestino(uuid4(), nodo, uuid4(), CONCEPTO, "pza", (MatrizDestino(sub, "m2"),))
    m2 = _aporte(concepto_id=sub, unidad="m²", acompana_a=nodo)
    plan = planear_escritura([m2], set(), [pieza_en], _nada_medido())
    assert [(e.concepto_id, e.cantidad) for e in plan.actividades[0].escrituras] == [(sub, Decimal(1))]


def _nada_medido():  # noqa: ANN202
    from obractrl.domain.cuantificacion.aportes import LoMedido

    return LoMedido()


@pytest.mark.parametrize(("a", "b"), [("pza", "sal"), ("sal", "PZA"), ("salida", "pza"), ("Salidas", "sal"), ("m", "ml"), ("m²", "m2")])
def test_la_pieza_y_la_salida_son_la_misma_unidad(a: str, b: str) -> None:
    assert son_la_misma_unidad(a, b) and misma_unidad(a, b) and coincide_la_unidad(a, b)


@pytest.mark.parametrize(("a", "b"), [("pza", "m"), ("sal", "ml"), ("m2", "m"), ("act", "pza"), ("act", "sal"), ("pza", "lote")])
def test_nada_mas_se_junta(a: str, b: str) -> None:
    assert not son_la_misma_unidad(a, b) and not misma_unidad(a, b) and not coincide_la_unidad(a, b)


def test_una_pieza_entra_en_una_partida_en_salidas_y_la_partida_conserva_su_unidad() -> None:
    nodo = uuid4()
    plan = planear_escritura([_aporte(partida_id=nodo)], set(), [ActividadDestino(uuid4(), nodo, PB, CONCEPTO, "sal")], _nada_medido())
    assert [(e.unidad, e.cantidad) for e in plan.actividades[0].escrituras] == [("sal", Decimal(1))]
    assert plan.omitidos == ()


@pytest.mark.parametrize(("numero", "ruta", "cuenta"), [
    (1, "INSTALACIONES ELECTRICAS CIM", True), (2, "INSTALACIONES ELECTRICAS CIM", False), (3, "CIMENTACIÓN", False), (0, "INSTALACIONES PA", False),
    (0, "AZOTEA", False), (0, "INSTALACIONES PB", True), (2, "CARPINTERÍA PB", True),
])
def test_entre_cimentacion_y_lo_alto_se_pregunta_aunque_haya_una_sola(numero: int, ruta: str, cuenta: bool) -> None:
    unica = _partida("X", ruta)
    destino = destino_del_concepto(_obra(unica), CONCEPTO, Lugar(numero_de_planta=numero))
    assert destino.cuenta is cuenta and destino.opciones == (() if cuenta else (unica,))


def test_dos_en_la_rama_de_la_losa_o_del_espacio_no_toman_la_primera() -> None:
    rama, cuarto = uuid4(), uuid4()
    a, b = _partida("X", "A 3.00", nodos=(rama,)), _partida("X", "B", nodos=(rama,), orden=1)
    obra = _obra(a, b)
    assert set(destino_del_concepto(obra, CONCEPTO, Lugar(rama_de_losa=rama)).opciones) == {a, b}
    assert destino_del_concepto(_obra(_partida("Y", "B", nodos=(rama,)), b, a), CONCEPTO, Lugar(rama_de_losa=uuid4())).partida is None
    c, d = _partida("X", "A", espacio=cuarto), _partida("X", "B", espacio=cuarto)
    assert set(destino_del_concepto(_obra(c, d), CONCEPTO, Lugar(espacio_id=cuarto)).opciones) == {c, d}


def test_si_todas_son_de_otros_espacios_es_duda_y_no_falta() -> None:
    a = _partida("X", "BAÑO", espacio=uuid4())
    destino = destino_del_concepto(_obra(a), CONCEPTO, Lugar(espacio_id=uuid4()))
    sin = sin_partida_de(destino, "X", Lugar())
    assert destino.opciones == (a,) and sin is not None and sin.motivo is MotivoSinPartida.ELIGE


def test_la_descripcion_del_concepto_no_cuenta_como_rama() -> None:
    unica = _partida("LAVAMANOS CIM SAN", "SAN LOSA ENTREPISO 3.00", "PLANTA BAJA")
    assert destino_del_concepto(_obra(unica), CONCEPTO, Lugar(numero_de_planta=2)).partida == unica
    a, b = _partida("K1 - 3.00 ACERO", "OTRA", "PB"), _partida("K1", "LOSA 4.20", "PB")
    assert not destino_del_concepto(_obra(a, b), CONCEPTO, EN_PB).cuenta


def test_una_variante_con_partida_en_su_lugar_gana_a_la_que_solo_cuenta_por_ser_la_unica() -> None:
    nivel_pb, otro = uuid4(), uuid4()
    lugar = Lugar(nivel_de_planta=nivel_pb, nombres_de_planta=("CIM", "CIMENTACION"), numero_de_planta=1)
    en_otra_losa = destino_del_concepto(_obra(_partida("X", "SAN LOSA ENTREPISO 4.20", nivel=otro)), CONCEPTO, lugar)
    en_su_lugar = destino_del_concepto(_obra(_partida("X", "INSTALACIONES SANITARIAS CIM", nivel=otro)), CONCEPTO, lugar)
    sin_partida = destino_del_concepto(_obra(), CONCEPTO, lugar)
    assert [grado_de_la_variante(d) for d in (en_su_lugar, en_otra_losa, sin_partida, None)] == [1, 2, 3, 3]
    assert variante_preferida({"a": en_otra_losa, "b": en_su_lugar}) == "b"
    assert variante_preferida({"a": sin_partida, "b": en_otra_losa}) == "b"
    assert variante_preferida({"a": sin_partida, "b": sin_partida}) is None


def test_en_fachada_la_rama_es_la_que_nombra_la_fachada_no_el_nombre_de_la_partida() -> None:
    """Como en el presupuesto real: «BOQUILLA FINA EN FACHADA» está en la obra gris de planta alta y la de los acabados de fachada no la nombra."""
    obra_gris = _partida("BOQUILLA FINA EN FACHADA", "OBRA GRIS PA", "PLANTA ALTA", nivel=PA)
    acabados = _partida("BOQUILLA FINA EXTERIOR", "ACABADOS FACHADAS", "ACABADOS")
    obra = _obra(obra_gris, acabados)
    for nivel, nombres in ((PB, ("PB", "PLANTA BAJA")), (PA, ("PA", "PLANTA ALTA"))):
        assert destino_del_concepto(obra, CONCEPTO, Lugar(cara="fachada", nivel_de_planta=nivel, nombres_de_planta=nombres)).partida == acabados


def test_la_pintura_de_fachada_va_a_la_rama_de_fachada_aunque_las_dos_se_llamen_igual() -> None:
    en_fachada = _partida("PINTURA FACHADA VINÍLICA", "FACHADA", "PINTURA")
    en_azotea = _partida("PINTURA FACHADA VINÍLICA", "AZOTEA", "PINTURA")
    obra = _obra(en_azotea, en_fachada)
    assert destino_del_concepto(obra, CONCEPTO, Lugar(cara="fachada", nivel_de_planta=PB, nombres_de_planta=("PB",))).partida == en_fachada
