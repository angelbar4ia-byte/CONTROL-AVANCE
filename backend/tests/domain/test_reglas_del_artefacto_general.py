"""El artefacto general (A2), sin base: cada forma con cada regla, extremos, tipos, opciones, la rama del artefacto y los equivalentes."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from obractrl.domain.cuantificacion.artefacto_general import (
    REGLAS,
    REGLAS_DE_LA_FORMA,
    ConceptoDelElemento,
    ElementoDeArtefacto,
    ErrorDeArtefactoGeneral,
    HechosDelConcepto,
    Medida,
    cantidades_del_colocado,
    exigir_elementos,
    limpiar_opciones,
    limpiar_tipos,
    nombre_del_elemento,
    revisar,
    tipo_del_colocado,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Lugar,
    Partida,
    PartidasDeLaObra,
    destino_del_concepto,
    variante_preferida,
)

PIEZA = ConceptoDelElemento(uuid4(), "OBE-1", "Registro", "pza")
METRO = ConceptoDelElemento(uuid4(), "OBE-2", "Zoclo", "m")


def D(x: object) -> Decimal:
    return Decimal(str(x))


def elemento(regla: str, cantidad: object = 1, **cambios: object) -> ElementoDeArtefacto:
    base = ElementoDeArtefacto(uid=regla, nombre=regla, regla=regla, cantidad=D(cantidad), conceptos=(PIEZA,))
    if regla == "uno_cada":
        base = replace(base, cada_m=D(1))
    return replace(base, **cambios)


def cantidad(forma: str, e: ElementoDeArtefacto, medida: Medida) -> Decimal | None:
    renglones, sin_medida = cantidades_del_colocado(forma, [e], medida)
    assert not sin_medida
    return renglones[0].cantidad if renglones else None


LINEA = Medida(largo_m=D("4.6"))
AREA = Medida(area_m2=D("12.5"), perimetro_m=D("15"))
VANO = Medida(ancho_m=D("1.2"), alto_m=D("2.1"), piezas=2)


@pytest.mark.parametrize(
    "forma,regla,medida,esperado",
    [
        ("punto", "por_pieza", Medida(), "3"),
        ("linea", "por_pieza", LINEA, "3"),
        ("linea", "por_metro", LINEA, "13.8"),
        ("linea", "uno_cada", LINEA, "12"),  # piso(4.6) = 4
        ("area", "por_pieza", AREA, "3"),
        ("area", "por_m2", AREA, "37.5"),
        ("area", "por_metro_de_perimetro", AREA, "45"),
        ("area", "uno_cada", AREA, "45"),
        ("vano", "por_pieza", VANO, "6"),
        ("vano", "por_metro_de_perimetro", VANO, "39.6"),  # 4 lados: 6.6 × 2 puertas × 3
        ("vano", "por_metro_de_ancho", VANO, "7.2"),
        ("vano", "por_m2", VANO, "15.12"),
    ],
)
def test_cada_forma_con_cada_regla(forma: str, regla: str, medida: Medida, esperado: str) -> None:
    assert regla in REGLAS_DE_LA_FORMA[forma]
    assert cantidad(forma, elemento(regla, 3), medida) == D(esperado)


def test_el_perimetro_de_tres_lados_no_cuenta_el_de_abajo() -> None:
    assert cantidad("vano", elemento("por_metro_de_perimetro", lados=3), VANO) == D("10.8")  # (1.2 + 2 × 2.1) × 2


@pytest.mark.parametrize("largo,cada,extremos,esperado", [("4.6", "1.5", False, 3), ("4.5", "1.5", True, 4), ("2.9999999", "1", False, 3), ("0.8", "1", True, 1)])
def test_uno_cada_tantos_metros_da_enteros(largo: str, cada: str, extremos: bool, esperado: int) -> None:
    assert cantidad("linea", elemento("uno_cada", cada_m=D(cada), con_extremos=extremos), Medida(largo_m=D(largo))) == esperado


def test_uno_cada_que_no_alcanza_no_sale() -> None:
    assert cantidad("linea", elemento("uno_cada", cada_m=D(2)), Medida(largo_m=D("1.5"))) is None


def test_sin_medida_se_dice_y_no_es_cero() -> None:
    renglones, sin_medida = cantidades_del_colocado("linea", [elemento("por_metro"), elemento("por_pieza")], Medida())
    assert [r.uid for r in renglones] == ["por_pieza"]
    assert [e.uid for e in sin_medida] == ["por_metro"]


def test_seis_decimales() -> None:
    assert cantidad("linea", elemento("por_metro", "0.0600001"), Medida(largo_m=D("1.234567"))) == D("0.074074")


def test_tipos_y_opciones() -> None:
    otro = ConceptoDelElemento(uuid4(), "OBE-9", "Otro", "pza")
    elementos = [
        elemento("por_pieza", uid="siempre"),
        elemento("por_pieza", uid="doble", tipos=("doble",)),
        elemento("por_pieza", uid="opcional", va=False),
        elemento("por_pieza", uid="elegible", conceptos=(PIEZA, otro)),
    ]
    tipos = limpiar_tipos([{"clave": "sencillo", "nombre": "Sencillo"}, {"clave": "doble", "nombre": "Doble"}])
    assert tipo_del_colocado(tipos, None) == "sencillo"

    def uids(tipo: str, op: dict | None = None) -> list[str]:
        return [r.uid for r in cantidades_del_colocado("punto", elementos, Medida(), tipo, op)[0]]

    assert uids("sencillo") == ["siempre", "elegible"]
    assert uids("doble") == ["siempre", "doble", "elegible"]
    opciones = limpiar_opciones(
        {"siempre": {"va": False}, "opcional": {"va": True}, "elegible": {"concepto_id": str(otro.concepto_id)}, "doble": {"va": True}}, elementos
    )
    assert "doble" not in opciones  # repite a la ficha: no se guarda
    assert uids("sencillo", opciones) == ["opcional", "elegible"]
    assert cantidades_del_colocado("punto", elementos, Medida(), "sencillo", opciones)[0][1].elegido == otro.concepto_id
    for mala in ({"nadie": {"va": False}}, {"siempre": {"concepto_id": str(uuid4())}}, {"siempre": {"cantidad": 2}}):
        with pytest.raises(ErrorDeArtefactoGeneral):
            limpiar_opciones(mala, elementos)
    with pytest.raises(ErrorDeArtefactoGeneral):
        tipo_del_colocado(tipos, "triple")


@pytest.mark.parametrize("forma,regla", [(f, r) for f in REGLAS_DE_LA_FORMA for r in REGLAS if r not in REGLAS_DE_LA_FORMA[f]])
def test_una_regla_que_la_forma_no_admite_no_se_guarda_ni_se_valida(forma: str, regla: str) -> None:
    with pytest.raises(ErrorDeArtefactoGeneral):
        exigir_elementos(forma, [elemento(regla)])
    assert revisar(forma, [elemento(regla)])[0]


@pytest.mark.parametrize(
    "cambios",
    [{"cantidad": D(0)}, {"nombre": "  "}, {"conceptos": ()}, {"conceptos": (PIEZA, PIEZA)}, {"lugar": "techo"}, {"lados": 5}, {"cada_m": D(1)}, {"tipos": ("x",)}],
)
def test_lo_que_no_se_guarda(cambios: dict[str, object]) -> None:
    with pytest.raises(ErrorDeArtefactoGeneral):
        exigir_elementos("punto", [replace(elemento("por_pieza"), **cambios)])


def test_uno_cada_lleva_cantidad_entera_y_extremos_solo_en_linea() -> None:
    exigir_elementos("linea", [elemento("uno_cada", 2, con_extremos=True)])
    for forma, e in (("area", elemento("uno_cada", con_extremos=True)), ("linea", elemento("por_metro", con_extremos=True)), ("linea", elemento("uno_cada", "1.5"))):
        with pytest.raises(ErrorDeArtefactoGeneral):
            exigir_elementos(forma, [e])


def test_la_revision_bloquea_y_avisa() -> None:
    assert revisar("punto", []) == (["No lleva ningún elemento."], [])
    baja = replace(PIEZA, concepto_id=uuid4(), clave="B-1", activo=False)
    bloqueos, _ = revisar("punto", [elemento("por_pieza", conceptos=(baja,))])
    assert bloqueos == ["B-1 está dado de baja en el catálogo."]
    bloqueos, _ = revisar("linea", [elemento("uno_cada", conceptos=(METRO,))])
    assert "solo admite conceptos por pieza o salida" in bloqueos[0]
    sal = replace(PIEZA, unidad="sal")
    assert revisar("linea", [elemento("uno_cada", conceptos=(sal,))]) == ([], [])
    hechos = {PIEZA.concepto_id: HechosDelConcepto(con_precio=False, en_solicitud=True, en_algun_presupuesto=False)}
    bloqueos, avisos = revisar("punto", [elemento("por_pieza")], hechos)
    assert not bloqueos and len(avisos) == 3


# -- La rama del artefacto y los equivalentes ------------------------------------------------------------------------------------------------------


CONCEPTO = uuid4()
PB, PA = uuid4(), uuid4()


def partida(*ruta: str, nivel: object = None, concepto: object = CONCEPTO, etapa: object = None) -> Partida:
    """``ruta``: de la raíz al capítulo que la contiene."""
    return Partida(
        id=uuid4(), nombre="concepto", ruta=tuple(uuid4() for _ in ruta), concepto_id=concepto, nivel_id=nivel, etapa_id=etapa,
        ruta_nombres=("concepto", *reversed(ruta)),
    )


def destino(partidas: list[Partida], lugar: Lugar, concepto: object = CONCEPTO, elegidas: dict | None = None):
    obra = PartidasDeLaObra(partidas=tuple(partidas), nodos_con_actividad=frozenset(p.id for p in partidas), elegidas=elegidas or {})
    return destino_del_concepto(obra, concepto, lugar)


def test_la_rama_del_artefacto_manda_sobre_la_planta_y_sin_ella_sigue_la_regla() -> None:
    en_pb = partida("Planta baja", "Muros", nivel=PB)
    en_asador = partida("Asador", "Estructura")
    lugar = Lugar(nivel_de_planta=PB, nombres_de_planta=("PB",))
    assert destino([en_pb, en_asador], lugar).partida == en_pb
    con_rama = destino([en_pb, en_asador], replace(lugar, rama="ASADOR"))
    assert con_rama.partida == en_asador and con_rama.en_su_lugar
    for rama in ("Pergolado", "Asado"):  # la obra no la tiene (o no es el nombre completo)
        assert destino([en_pb, en_asador], replace(lugar, rama=rama)).partida == en_pb


def test_la_rama_no_pasa_por_la_salvedad_de_cimentacion() -> None:
    cim = uuid4()
    solo = partida("Cimentación", "Cisterna", nivel=cim)
    lugar = Lugar(nivel_de_planta=PB, numero_de_planta=2, niveles_de_cimentacion=frozenset({cim}))
    assert not destino([solo], lugar).cuenta
    assert destino([solo], replace(lugar, rama="Cisterna")).partida == solo


def test_varias_en_la_rama_la_de_su_planta_y_si_queda_duda_pregunta() -> None:
    pb = partida("Obras exteriores", "Planta baja", nivel=PB)
    pa = partida("Obras exteriores", "Planta alta", nivel=PA)
    fuera = partida("Asador")
    lugar = Lugar(nivel_de_planta=PA, nombres_de_planta=("PA",), rama="Obras exteriores")
    assert destino([pb, pa, fuera], lugar).partida == pa
    duda = destino([pb, pa, fuera], replace(lugar, nivel_de_planta=uuid4(), nombres_de_planta=()))
    assert not duda.cuenta and {o.id for o in duda.opciones} == {pb.id, pa.id}


def test_la_altura_de_otra_planta_no_desempata_dentro_de_la_rama() -> None:
    """Oro 4.01: rama «INSTALACIONES HIDRAULICAS PB», puesto en planta alta sobre la losa 4.20; el nivel de arriba mide 3.00, que es la losa de abajo."""
    baja = partida("INSTALACIONES HIDRAULICAS PB", "HID LOSA ENTREPISO 3.00", nivel=PB)
    alta = partida("INSTALACIONES HIDRAULICAS PB", "HID LOSA ENTREPISO 4.20", nivel=PB)
    arriba = Lugar(nivel_de_planta=PA, nombres_de_planta=("PA",), altura_m=Decimal("3.00"), rama="INSTALACIONES HIDRAULICAS PB")
    duda = destino([baja, alta], arriba)
    assert not duda.cuenta and {o.id for o in duda.opciones} == {baja.id, alta.id}


def test_la_altura_de_su_planta_si_desempata_dentro_de_la_rama() -> None:
    baja = partida("Instalaciones", "HID LOSA ENTREPISO 3.00", nivel=PA)
    alta = partida("Instalaciones", "HID LOSA ENTREPISO 4.20", nivel=PA)
    lugar = Lugar(nivel_de_planta=PA, altura_m=Decimal("3.00"), rama="Instalaciones")
    assert destino([baja, alta], lugar).partida == baja
    assert destino([baja, alta], replace(lugar, altura_m=Decimal("4.20"))).partida == alta


def test_lo_elegido_a_mano_manda_sobre_la_rama() -> None:
    elegida = partida("Muros", nivel=PB)
    de_rama = partida("Asador")
    lugar = Lugar(planta_id="p", rama="Asador")
    assert destino([elegida, de_rama], lugar, elegidas={(str(CONCEPTO), "p", False): elegida.id}).partida == elegida


def test_entre_equivalentes_el_que_tiene_partida_en_su_lugar() -> None:
    a, b = uuid4(), uuid4()
    de_a = partida("Planta alta", concepto=a, nivel=PA)
    de_b = partida("Asador", concepto=b)
    lugar = Lugar(nivel_de_planta=PB, rama="Asador")
    destinos = {str(c): destino([de_a, de_b], lugar, c) for c in (a, b)}
    assert variante_preferida(destinos) == str(b)
    assert variante_preferida({str(c): destino([de_a, de_b], Lugar(nivel_de_planta=PB), c) for c in (a, b)}) == str(a)
    assert variante_preferida({str(c): destino([], lugar, c) for c in (a, b)}) is None


def test_el_elemento_de_una_rama_se_llama_como_su_partida_y_si_falta_como_el_concepto() -> None:
    assert nombre_del_elemento("ZAPATA Z-1 60X60X20 CM", "Zapata Z-1 de 60x60 cm de 20 cm de peralte") == "ZAPATA Z-1 60X60X20 CM"
    for sin_nombre in (None, "", "   "):
        assert nombre_del_elemento(sin_nombre, "Chaflán cemento-arena") == "Chaflán cemento-arena"


def test_un_nombre_de_mas_de_80_letras_se_corta_en_una_palabra_entera() -> None:
    largo = "Columna forrada de cantera de 25x25 cm armada con 4 var del #3/8 est @15. Incluye: Limpieza, materiales"
    corto = nombre_del_elemento(None, largo)
    assert corto == "Columna forrada de cantera de 25x25 cm armada con 4 var del #3/8 est @15…" and len(corto) <= 80
    assert nombre_del_elemento("a" * 80, "") == "a" * 80
    assert nombre_del_elemento("a" * 90, "") == "a" * 79 + "…"
    assert nombre_del_elemento("palabra " * 11, "") == " ".join(["palabra"] * 10) + "…"  # 80 justas
