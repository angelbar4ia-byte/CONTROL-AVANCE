"""Tipo, ubicación y plantilla de muro (Ola 4A): reglas de ubicación por cara, plantilla normalizada, versiones (Q9) y validación
contra la matriz. Sin base de datos."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.muro_plantilla import (
    ConceptoDelElemento,
    ElementoParaValidar,
    ErrorDePlantillaDeMuro,
    InfoDeElemento,
    admite_castillos_a_mano,
    admite_castillos_ubicados,
    cambia_la_plantilla,
    clase_de_elemento,
    normalizar_plantilla,
    puede_validar,
    requiere_version_nueva,
    validar_contra_matriz,
    validar_que_edita,
    validar_que_valida,
)
from obractrl.domain.cuantificacion.muro_tipo import TIPOS_DE_MURO, tipo_valido
from obractrl.domain.cuantificacion.muro_ubicacion import (
    aplicar_ubicacion,
    caras_de_ubicacion,
    sugerencia_por_losa,
    ubicacion_resultante,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

K1 = InfoDeElemento("K-1", "Castillo K-1", "castillo", "castillos", "muro")
CE1 = InfoDeElemento("CE-1", "Cadena CE-1", "cadena", "cadenas", "intermedia")
CE2 = InfoDeElemento("CE-2", "Cadena CE-2", "cadena", "cadenas", "sobre_vano")
CD1 = InfoDeElemento("CD-1", "Cadena CD-1", "cadena", "cadenas", "desplante")
CEA1 = InfoDeElemento("CEA-1", "Cadena CEA-1", "cadena", "cadenas", "cerramiento_aparente")
MURO = InfoDeElemento("EST-02010", "Muro de tabique de 14 cm", "muro")
INFO = {e.ref: e for e in (K1, CE1, CE2, CD1, CEA1, MURO)}

PARTES = [
    {"nombre": "Media altura", "desde_m": "0", "hasta_m": "1.2", "rol": "cuerpo"},
    {"nombre": "Enrase", "desde_m": "1.2", "hasta_m": "2.6", "rol": "enrase"},
]


def _base(**cambios: object) -> dict:
    return {"nombre": "Fachada", "tipo": "con_cadena", "material": "tabique_rojo", "ubicacion": "fachada_a", "elementos": [{"ref": "K-1"}, {"ref": "CE-1"}], **cambios}


# --- Tipos de muro ------------------------------------------------------------------------------------------------------------


def test_los_tipos_de_muro_son_tres_y_los_viejos_se_explican() -> None:
    assert TIPOS_DE_MURO == ("confinado", "con_cadena", "tabique")
    for viejo in ("pretil", "barda", "sillar"):
        with pytest.raises(ErrorDeCuantificacion, match="ya no es un tipo de muro"):
            tipo_valido(viejo)
    with pytest.raises(ErrorDeCuantificacion):
        tipo_valido("adobe")
    assert tipo_valido(None) is None


# --- Ubicación por cara -------------------------------------------------------------------------------------------------------


def test_la_ubicacion_fija_las_caras_y_el_enrase_interior_sale_exterior() -> None:
    assert caras_de_ubicacion("fachada_a") == ("exterior", "interior")
    assert caras_de_ubicacion("fachada_b") == ("interior", "exterior")
    assert caras_de_ubicacion("pretil") == ("exterior", "exterior")
    assert caras_de_ubicacion("personalizada") is None
    partes = aplicar_ubicacion("interior", PARTES)
    assert [(p["cara_a"], p["cara_b"]) for p in partes] == [("interior", "interior"), ("exterior", "exterior")]


def test_cambiar_la_cara_de_una_parte_vuelve_personalizada_la_ubicacion() -> None:
    partes = aplicar_ubicacion("fachada_a", PARTES)
    assert ubicacion_resultante("fachada_a", partes) == "fachada_a"
    partes[1]["cara_b"] = "exterior"
    assert ubicacion_resultante("fachada_a", partes) == "personalizada"
    # Las partes sin caras (aún no ubicadas) no cuentan.
    assert ubicacion_resultante("fachada_a", PARTES) == "fachada_a"


def test_losa_mas_baja_que_el_muro_solo_sugiere() -> None:
    sugeridas = sugerencia_por_losa(aplicar_ubicacion("interior", PARTES), Decimal("1.2"))
    assert sugeridas == [{"indice": 1, "nombre": "Enrase", "cara_a": "exterior", "cara_b": "exterior"}]
    with pytest.raises(ErrorDeCuantificacion):
        sugerencia_por_losa(PARTES, Decimal(0))


def test_las_partes_y_las_caras_se_validan() -> None:
    with pytest.raises(ErrorDeCuantificacion, match="desde"):
        aplicar_ubicacion("interior", [{"nombre": "x", "desde_m": "2", "hasta_m": "1"}])
    with pytest.raises(ErrorDeCuantificacion, match="cara A"):
        aplicar_ubicacion("interior", [{"nombre": "x", "desde_m": "0", "hasta_m": "1", "cara_a": "afuera"}])
    with pytest.raises(ErrorDeCuantificacion, match="rol"):
        aplicar_ubicacion("interior", [{"nombre": "x", "desde_m": "0", "hasta_m": "1", "rol": "raro"}])


# --- Plantilla -------------------------------------------------------------------------------------------------------------------


def test_una_plantilla_con_cadena_coloca_los_castillos_y_la_confinada_los_estima() -> None:
    p = normalizar_plantilla(_base(partes=PARTES), INFO)
    assert p["ubicacion"] == "fachada_a"
    assert [(e["ref"], e["clase"], e["modo"], e["posicion"]) for e in p["elementos"]] == [
        ("K-1", "castillo", "ubicado", None), ("CE-1", "cadena", None, "intermedia"),
    ]
    assert admite_castillos_ubicados(p["elementos"]) is True
    assert all(x["cara_a"] == "exterior" and x["cara_b"] == "interior" for x in p["partes"])
    c = normalizar_plantilla(_base(tipo="confinado"), INFO)
    assert c["elementos"][0]["modo"] == "estimado" and admite_castillos_ubicados(c["elementos"]) is False


def test_el_tabique_no_lleva_castillos_ni_cadenas_y_el_modo_sale_del_tipo() -> None:
    with pytest.raises(ErrorDePlantillaDeMuro, match="no lleva castillos ni cadenas"):
        normalizar_plantilla(_base(tipo="tabique"), INFO)
    ok = normalizar_plantilla(_base(tipo="tabique", elementos=[{"ref": "EST-02010"}]), INFO)
    assert ok["elementos"][0]["clase"] == "muro"
    with pytest.raises(ErrorDePlantillaDeMuro, match=r"estimados|ubicados"):
        normalizar_plantilla(_base(tipo="confinado", elementos=[{"ref": "K-1", "modo": "ubicado"}]), INFO)


def test_la_posicion_de_una_cadena_respeta_su_subcategoria() -> None:
    ok = normalizar_plantilla(_base(ubicacion="barda", elementos=[{"ref": "CD-1"}]), INFO)
    assert ok["elementos"][0]["posicion"] == "desplante"
    with pytest.raises(ErrorDePlantillaDeMuro, match="desplante"):
        normalizar_plantilla(_base(ubicacion="barda", elementos=[{"ref": "CD-1", "posicion": "remate"}]), INFO)


def test_el_muro_de_tabique_no_lleva_cadena_de_desplante_y_la_barda_si() -> None:
    """D-659 §15: el muro de tabique sobre la losa desplanta de la losa de cimentación; el desplante es de la barda."""
    for ubicacion in ("interior", "fachada_a", "fachada_b"):
        with pytest.raises(ErrorDePlantillaDeMuro, match="no lleva cadena de desplante"):
            normalizar_plantilla(_base(ubicacion=ubicacion, elementos=[{"ref": "K-1"}, {"ref": "CD-1"}]), INFO)
    ok = normalizar_plantilla(_base(ubicacion="barda", elementos=[{"ref": "K-1"}, {"ref": "CD-1"}, {"ref": "CEA-1"}]), INFO)
    assert [(e["ref"], e["posicion"]) for e in ok["elementos"] if e["clase"] == "cadena"] == [("CD-1", "desplante"), ("CEA-1", "cerramiento")]


def test_la_cadena_intermedia_va_a_230_por_defecto_y_la_altura_es_editable() -> None:
    p = normalizar_plantilla(_base(elementos=[{"ref": "K-1"}, {"ref": "CE-1"}, {"ref": "CE-2"}]), INFO)
    cadenas = {e["ref"]: e for e in p["elementos"] if e["clase"] == "cadena"}
    assert (cadenas["CE-1"]["posicion"], cadenas["CE-1"]["z_m"]) == ("intermedia", "2.30")
    assert (cadenas["CE-2"]["posicion"], cadenas["CE-2"]["z_m"]) == ("sobre_vano", "2.30")
    editada = normalizar_plantilla(_base(elementos=[{"ref": "CE-1", "z_m": "2.1"}]), INFO)
    assert editada["elementos"][0]["z_m"] == "2.1"
    with pytest.raises(ErrorDePlantillaDeMuro, match="intermedia"):
        normalizar_plantilla(_base(elementos=[{"ref": "CE-1", "posicion": "remate"}]), INFO)


def test_la_misma_cadena_se_coloca_varias_veces_con_su_propio_uid() -> None:
    p = normalizar_plantilla(_base(elementos=[{"ref": "CEA-1"}, {"ref": "CEA-1", "posicion": "remate"}]), INFO)
    assert [e["uid"] for e in p["elementos"]] == ["CEA-1", "CEA-1#2"]
    with pytest.raises(ErrorDePlantillaDeMuro, match="se repite"):
        normalizar_plantilla(_base(elementos=[{"uid": "a", "ref": "K-1"}, {"uid": "a", "ref": "CE-1"}]), INFO)


def test_lo_que_no_vale_se_rechaza() -> None:
    with pytest.raises(ErrorDePlantillaDeMuro, match="no existe en el catálogo"):
        normalizar_plantilla(_base(elementos=[{"ref": "T-3"}]), INFO)
    with pytest.raises(ErrorDePlantillaDeMuro, match="un solo elemento de muro"):
        normalizar_plantilla(_base(tipo="tabique", elementos=[{"ref": "EST-02010"}, {"uid": "b", "ref": "EST-02010"}]), INFO)
    with pytest.raises(ErrorDePlantillaDeMuro, match="nombre"):
        normalizar_plantilla(_base(nombre="  "), INFO)
    with pytest.raises(ErrorDeCuantificacion, match="Material"):
        normalizar_plantilla(_base(material="adobe"), INFO)
    with pytest.raises(ErrorDeCuantificacion, match="Ubicación"):
        normalizar_plantilla(_base(ubicacion="azotea"), INFO)
    with pytest.raises(ErrorDePlantillaDeMuro, match="altura"):
        normalizar_plantilla(_base(altura_m="0"), INFO)


def test_una_cara_distinta_vuelve_personalizada_la_plantilla() -> None:
    partes = [{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "2.6", "cara_a": "interior", "cara_b": "interior"}]
    assert normalizar_plantilla(_base(partes=partes), INFO)["ubicacion"] == "personalizada"


def test_solo_castillos_y_cadenas_se_colocan_en_un_muro() -> None:
    assert clase_de_elemento("castillos", "muro") == "castillo"
    assert clase_de_elemento("cadenas", "desplante") == "cadena"
    assert clase_de_elemento("dalas", "repison") == "cadena"
    assert clase_de_elemento("trabes", "losa") is None
    assert clase_de_elemento("columnas", "forjada") is None


# --- Versiones y roles -----------------------------------------------------------------------------------------------------------


def test_cambiar_una_plantilla_validada_crea_version_y_la_por_validar_se_edita() -> None:
    assert requiere_version_nueva("validada") is True
    assert requiere_version_nueva("por_validar") is False
    antes = normalizar_plantilla(_base(), INFO)
    assert cambia_la_plantilla(antes, normalizar_plantilla(_base(), INFO)) is False
    assert cambia_la_plantilla(antes, normalizar_plantilla(_base(altura_m="3"), INFO)) is True
    assert cambia_la_plantilla(antes, normalizar_plantilla(_base(elementos=[{"ref": "K-1"}]), INFO)) is True
    # Lo guardado vuelve de la base con números en otra forma y no cuenta como cambio.
    guardado = {**antes, "altura_m": None}
    assert cambia_la_plantilla(guardado, normalizar_plantilla(_base(altura_m=None), INFO)) is False


def test_solo_control_de_obra_valida_y_costos_edita() -> None:
    validar_que_edita("costos")
    validar_que_edita("control_obra")
    validar_que_valida("control_obra")
    for rol in ("costos", "residente", "supervisor", "super_intendente"):
        with pytest.raises(ErrorDePlantillaDeMuro):
            validar_que_valida(rol)
    with pytest.raises(ErrorDePlantillaDeMuro):
        validar_que_edita("residente")


# --- Validación contra la matriz -------------------------------------------------------------------------------------------------


def _elemento(conceptos: list[ConceptoDelElemento], **kw: object) -> ElementoParaValidar:
    partes = {"concreto": frozenset({"MEZ-01020"}), "acero": frozenset({"ACE-00011"}), "cimbra": frozenset()}
    return ElementoParaValidar("K-1", "K-1", "Castillo K-1", "castillo", partes=partes, conceptos=conceptos, **kw)  # type: ignore[arg-type]


def _c(clave: str, toma: set[str], matriz: set[str] | None, **kw: object) -> ConceptoDelElemento:
    return ConceptoDelElemento(clave, frozenset(toma), matriz=frozenset(matriz) if matriz is not None else None, **kw)  # type: ignore[arg-type]


def test_una_plantilla_que_cuadra_no_tiene_alertas() -> None:
    e = _elemento([_c("EST-02110", {"concreto", "acero", "cimbra"}, {"MEZ-01020", "ACE-00011"})])
    assert validar_contra_matriz([e]) == []


def test_parte_sin_concepto_parte_doble_y_parte_fuera_de_la_matriz() -> None:
    sin = validar_contra_matriz([_elemento([_c("EST-02110", {"concreto"}, {"MEZ-01020"})])])
    assert {(a.codigo, a.parte) for a in sin} == {("sin_concepto", "acero"), ("sin_concepto", "cimbra")}
    doble = validar_contra_matriz(
        [_elemento([_c("A", {"concreto", "acero", "cimbra"}, {"MEZ-01020", "ACE-00011"}), _c("B", {"acero"}, {"ACE-00011"})])]
    )
    assert [(a.codigo, a.parte) for a in doble] == [("parte_doble", "acero")]
    fuera = validar_contra_matriz([_elemento([_c("A", {"concreto", "acero", "cimbra"}, {"MEZ-01020"})])])
    assert [(a.codigo, a.parte, a.concepto) for a in fuera] == [("parte_fuera_de_matriz", "acero", "A")]
    # C3: una parte sin concepto del catálogo BLOQUEA; la parte doble y la que no está en la matriz son avisos que se aceptan con casilla.
    assert all(a.nivel == "bloquea" for a in sin) and not puede_validar(sin)
    assert all(a.nivel == "alerta" for a in (*doble, *fuera)) and puede_validar([*doble, *fuera])


def test_escalones_de_altura_distinta_no_son_parte_doble() -> None:
    a = _c("EST-10013", {"acero"}, {"ACE-00011"}, contexto=(None, None, None, Decimal("1.0")))
    b = _c("EST-10012", {"acero"}, {"ACE-00011"}, contexto=(None, None, None, Decimal("1.5")))
    resto = _c("EST-02110", {"concreto", "cimbra"}, {"MEZ-01020"})
    assert validar_contra_matriz([_elemento([a, b, resto])]) == []


def test_concepto_propuesto_provisional_y_sin_conceptos_avisan() -> None:
    propuesto = _c("EJ-1", {"concreto", "acero", "cimbra"}, None, estado="propuesto")
    codigos = {a.codigo for a in validar_contra_matriz([_elemento([propuesto], provisional=True)])}
    assert codigos == {"concepto_propuesto", "elemento_provisional"}
    assert [a.codigo for a in validar_contra_matriz([_elemento([])])] == ["sin_concepto"]
    sin_matriz = _c("X", {"concreto", "acero", "cimbra"}, None, estado="sin_matriz")
    assert [a.codigo for a in validar_contra_matriz([_elemento([sin_matriz])])] == ["concepto_sin_matriz"]


# --- Plantilla por prototipo: varios castillos con su regla, planta y notas (0136) ------------------------------------------------

K2 = InfoDeElemento("K-2", "Castillo K-2", "castillo", "castillos", "muro")
K3 = InfoDeElemento("K-3", "Castillo K-3", "castillo", "castillos", "muro")
INFO_K = {**INFO, "K-2": K2, "K-3": K3}


def _confinada(**cambios: object) -> dict:
    return {
        "nombre": "Oro PB", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "prototipo": "oro_401", "planta": "PB",
        "por_confirmar": True, "notas": "  Celdas del Excel.  ",
        "elementos": [
            {"ref": "K-1", "regla": "total", "total_m": "126", "base_m2": "286", "origen": "ASIGNACIÓN!K2152"},
            {"ref": "K-2", "regla": "separacion", "sep_m": "2.5"},
            {"ref": "K-3", "regla": "por_ml", "piezas_por_ml": "0.4"},
            {"ref": "CE-1"},
        ],
        **cambios,
    }


def test_la_plantilla_de_un_prototipo_lleva_varios_castillos_cada_uno_con_su_regla() -> None:
    p = normalizar_plantilla(_confinada(), INFO_K)
    assert (p["prototipo"], p["planta"], p["por_confirmar"], p["notas"]) == ("oro_401", "PB", True, "Celdas del Excel.")
    k1, k2, k3, ce = p["elementos"]
    assert (k1["regla"], k1["total_m"], k1["base_m2"], k1["sep_m"], k1["origen"]) == ("total", "126", "286", None, "ASIGNACIÓN!K2152")
    assert (k2["regla"], k2["sep_m"]) == ("separacion", "2.5")
    assert (k3["regla"], k3["piezas_por_ml"]) == ("por_ml", "0.4")
    assert ce["clase"] == "cadena" and "regla" not in ce


def test_el_prototipo_pide_su_planta_y_solo_vale_en_muro_confinado() -> None:
    for malo in ({"planta": None}, {"planta": "PA", "prototipo": "zafiro_1"}, {"tipo": "con_cadena", "elementos": []}, {"tipo": "tabique", "elementos": []}):
        with pytest.raises(ErrorDeCuantificacion):
            normalizar_plantilla(_confinada(**malo), INFO_K)
    sin = normalizar_plantilla(_confinada(prototipo=None, planta=None, notas="", por_confirmar=None), INFO_K)
    assert (sin["prototipo"], sin["planta"], sin["notas"], sin["por_confirmar"]) == (None, None, None, False)


def test_las_reglas_de_un_castillo_piden_sus_datos_y_un_castillo_ubicado_solo_cuenta_enteros() -> None:
    for malo in (
        {"ref": "K-1", "regla": "por_ml"},
        {"ref": "K-1", "regla": "total", "total_m": "5"},
        {"ref": "K-1", "regla": "total", "total_m": "0", "base_m2": "10"},
        {"ref": "K-1", "regla": "nada"},
    ):
        with pytest.raises(ErrorDePlantillaDeMuro):
            normalizar_plantilla(_confinada(elementos=[malo]), INFO_K)
    with pytest.raises(ErrorDePlantillaDeMuro, match="por ml"):
        normalizar_plantilla(_base(elementos=[{"ref": "K-1", "regla": "total", "total_m": "5", "base_m2": "10"}]), INFO_K)
    ok = normalizar_plantilla(_base(elementos=[{"ref": "K-1", "regla": "extremos", "sep_m": "2"}]), INFO_K)
    assert (ok["elementos"][0]["regla"], ok["elementos"][0]["sep_m"]) == ("extremos", None)  # «solo extremos» ignora la separación


def test_sin_regla_se_normaliza_como_siempre() -> None:
    p = normalizar_plantilla(_base(elementos=[{"ref": "K-1"}, {"uid": "K-1#2", "ref": "K-1", "sep_m": "2"}]), INFO_K)
    assert [(e["regla"], e["sep_m"]) for e in p["elementos"]] == [("extremos", None), ("separacion", "2")]  # ubicado: extremos o separación propia
    c = normalizar_plantilla(_base(tipo="confinado", elementos=[{"ref": "K-1"}]), INFO_K)
    assert [(e["regla"], e["sep_m"]) for e in c["elementos"]] == [("separacion", None)]  # estimado: la separación del driver


def test_cambiar_el_prototipo_las_notas_o_si_esta_por_confirmar_es_un_cambio() -> None:
    a = normalizar_plantilla(_confinada(), INFO_K)
    assert not cambia_la_plantilla(a, normalizar_plantilla(_confinada(), INFO_K))
    for cambio in ({"notas": "Otra nota"}, {"por_confirmar": False}, {"planta": None, "prototipo": None}, {"planta": "PA"}):
        assert cambia_la_plantilla(a, normalizar_plantilla(_confinada(**cambio), INFO_K)), cambio


# --- Plantilla 2 «muros y cadena»: los castillos se siembran a mano ---------------------------------------------------------------


def test_la_plantilla_de_muros_y_cadena_admite_castillos_a_mano_con_o_sin_castillos_propios_y_el_confinado_no() -> None:
    assert admite_castillos_a_mano("con_cadena") is True
    for tipo in ("confinado", "tabique", None):
        assert admite_castillos_a_mano(tipo) is False
    # «Muros y cadena»: el muro y la cadena, sin castillos; se normaliza y no lleva elementos ubicados que colocar.
    p = normalizar_plantilla(_base(elementos=[{"ref": "CE-1"}]), INFO)
    assert [e["ref"] for e in p["elementos"]] == ["CE-1"]
    assert admite_castillos_ubicados(p["elementos"]) is False and admite_castillos_a_mano(p["tipo"]) is True
