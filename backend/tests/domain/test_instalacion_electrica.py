"""Instalación eléctrica (SAL-ELE, REC-DUC, REC-CAB): salidas con los conceptos del catálogo y recorridos que solo cuentan el exceso.

Los números del cuarto tipo se calcularon a mano del catálogo vigente de opus (ANALISIS_DE_BASICOS_CONCEPTOS.csv; poliducto en rollo de 100 m, cable en rollo de 100 m):

- apagador sencillo: IEC-01050 poliducto 1/2 = 0.04 rollo = 4 m; IEC-10010 cable cal. 14 negro 0.06 + blanco 0.06 rollo = 12 m de conductor.
- contacto duplex (×2): IEC-01011 poliducto 1/2 = 0.04 rollo = 4 m; IEC-10040 cal. 12 (0.06 + 0.06) = 12 m, cal. 14 verde 0.07 = 7 m, cal. 10 (0.01 + 0.01) = 2 m.
- spot de plafón: IEC-01260 poliducto 1/2 = 0.03 rollo = 3 m; IEC-20040 cable cal. 14 negro 0.04 = 4 m.

Ducto de las salidas del cuarto: 4 + 4 + 4 + 3 = 15 m. Cable cal. 14: 12 + 7 + 7 + 4 = 30 m; cal. 12: 24 m; cal. 10: 4 m.
"""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.biblioteca_de_elementos import (
    BIBLIOTECA,
    elemento_de_la_biblioteca,
)
from obractrl.domain.cuantificacion.instalacion_electrica import (
    _CONCEPTOS,
    ANOMALIAS,
    APARATOS,
    CONCEPTOS_DE_CERRAMIENTO,
    CONCEPTOS_NUEVOS,
    ELEMENTOS,
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacionElectrica,
    calcular_recorrido,
    calcular_salida,
    concepto_nuevo_de,
    definicion_de,
    evaluar_precedencia,
    tubo_de_salida,
)

PROHIBIDAS = {"IEC-02020", "IEC-01070", "IEC-00110", "IEC-00120", "IEC-00410", "IEC-00710"}


def _salida(aparato: str, **kw: object) -> dict:
    return calcular_salida(EntradaDeSalida(elemento_clave="SAL-ELE", aparato=aparato, **kw))  # type: ignore[arg-type]


def _con(aparato: str, ident: str, **kw: object) -> Conectada:
    return Conectada(salida_id=ident, aparato=aparato, tubo=tuple(tubo_de_salida(aparato, **kw)))  # type: ignore[arg-type]


def _cuarto() -> list[Conectada]:
    return [_con("apagador", "ap"), _con("contacto", "c1"), _con("contacto", "c2"), _con("spot_plafon", "sp")]


def test_el_apagador_toma_salida_ranura_cableado_y_placa_del_catalogo() -> None:
    r = _salida("apagador")
    assert [(c["parte"], c["concepto"]["clave"], c["cantidad"], c["unidad"]) for c in r["conceptos"]] == [
        ("salida", "IEC-01050", 1.0, "sal"), ("ranura", "IEC-02050", 1.0, "sal"), ("cableado", "IEC-10010", 1.0, "pza"), ("mecanismo", "IEC-11010", 1.0, "pza"),
    ]
    assert all(c["concepto"]["estado"] == "catalogo" and not c["concepto"]["provisional"] for c in r["conceptos"])
    assert r["tubo_incluido"] == [{"material": "poliducto", "diametro": "1/2", "metros": 4.0}, {"material": "cable", "diametro": "14", "metros": 12.0}]
    assert r["tubo_incluido_m"] == pytest.approx(4.0) and r["cable_incluido_m"] == pytest.approx(12.0)
    assert r["por_espacio"][0]["conceptos"][0]["concepto"]["clave"] == "IEC-01050"


def test_cada_parte_se_puede_quitar_y_el_tipo_y_la_variante_eligen_la_clave_exacta() -> None:
    r = _salida("contacto", con_ranura=False, con_cableado=False, con_mecanismo=False)
    assert [c["concepto"]["clave"] for c in r["conceptos"]] == ["IEC-01011"] and r["cable_incluido_m"] == 0.0
    claves = lambda **kw: [c["concepto"]["clave"] for c in _salida("contacto", **kw)["conceptos"]]  # noqa: E731
    assert claves() == ["IEC-01011", "IEC-02010", "IEC-10040", "IEC-11040"]
    assert claves(variante="IEC-01012", tipo="fuerza") == ["IEC-01012", "IEC-02010", "IEC-10041", "IEC-11041"]
    assert claves(tipo="usb") == ["IEC-01011", "IEC-02010", "IEC-10130", "IEC-11130"]
    assert claves(tipo="intemperie") == ["IEC-01011", "IEC-02010", "IEC-10150", "IEC-11150"]
    assert [c["concepto"]["clave"] for c in _salida("apagador", tipo="mixto_2_1")["conceptos"]] == ["IEC-01050", "IEC-02050", "IEC-10100", "IEC-11100"]
    with pytest.raises(ErrorDeInstalacionElectrica, match="no es de Contacto"):
        _salida("contacto", variante="IEC-01050")
    with pytest.raises(ErrorDeInstalacionElectrica, match="no es de Contacto"):
        _salida("contacto", tipo="sencillo")
    with pytest.raises(ErrorDeInstalacionElectrica, match="no es una salida eléctrica"):
        _salida("lavamanos")
    with pytest.raises(ErrorDeInstalacionElectrica, match="no es una salida eléctrica de la biblioteca"):
        calcular_salida(EntradaDeSalida(elemento_clave="REC-DUC", aparato="contacto"))


def test_lo_que_el_catalogo_no_trae_no_se_cuenta_ni_se_puede_pedir() -> None:
    r = _salida("spot_plafon")
    assert [c["parte"] for c in r["conceptos"]] == ["salida", "mecanismo"] and r["conceptos"][1]["concepto"]["clave"] == "IEC-20040"
    assert any("ranura" in a for a in r["advertencias"]) and any("cableado" in a for a in r["advertencias"])
    with pytest.raises(ErrorDeInstalacionElectrica, match="no trae ranura"):
        _salida("spot_plafon", con_ranura=True)
    # el apagador mixto de sencillo + 1 escalera no trae placa en el catálogo
    r = _salida("apagador", tipo="mixto_1_1")
    assert [c["concepto"]["clave"] for c in r["conceptos"]] == ["IEC-01050", "IEC-02050", "IEC-10090"] and any("placa" in a for a in r["advertencias"])
    with pytest.raises(ErrorDeInstalacionElectrica, match="no trae mecanismo"):
        _salida("apagador", tipo="mixto_1_1", con_mecanismo=True)
    with pytest.raises(ErrorDeInstalacionElectrica, match="sí o no"):
        _salida("contacto", con_ranura="si")  # type: ignore[arg-type]


def test_las_piezas_puntuales_caben_como_salidas() -> None:
    assert [c["concepto"]["clave"] for c in _salida("centro_de_carga")["conceptos"]] == ["IEC-01200", "IEC-01201"]
    assert [c["concepto"]["clave"] for c in _salida("acometida")["conceptos"]] == ["IEC-01060", "IEC-02060", "IEC-10001"]
    assert _salida("acometida", variante="IEC-01063")["tubo_incluido"][0] == {"material": "poliflex", "diametro": "1", "metros": 20.0}
    assert [c["concepto"]["clave"] for c in _salida("mini_split")["conceptos"]] == ["IEC-03010", "IEC-10140"]
    assert [c["concepto"]["clave"] for c in _salida("tv")["conceptos"]] == ["IEC-01080", "IEC-02080", "IEC-10141"]
    assert [c["concepto"]["clave"] for c in _salida("voz_y_datos")["conceptos"]] == ["IEC-01130", "IEC-02130", "IEC-10142"]
    assert [c["concepto"]["clave"] for c in _salida("arbotante", tipo="pergola")["conceptos"]] == ["IEC-01220", "IEC-20050"]


def test_el_ducto_y_el_cable_que_ya_trae_cada_salida_del_cuarto_tipo_se_calcularon_a_mano_del_apu() -> None:
    assert _salida("apagador")["tubo_incluido_m"] == pytest.approx(4.0)
    assert _salida("contacto")["tubo_incluido_m"] == pytest.approx(4.0)
    assert _salida("spot_plafon")["tubo_incluido_m"] == pytest.approx(3.0)
    c = tubo_de_salida("contacto")
    assert {(t["material"], t["diametro"]): t["metros"] for t in c} == {("poliducto", "1/2"): 4.0, ("cable", "12"): 12.0, ("cable", "14"): 7.0, ("cable", "10"): 2.0}
    assert tubo_de_salida("spot_plafon") == [{"material": "poliducto", "diametro": "1/2", "metros": 3.0}, {"material": "cable", "diametro": "14", "metros": 4.0}]
    assert sum(t["metros"] for c in _cuarto() for t in c.tubo if t["material"] != "cable") == pytest.approx(15.0)
    cable: dict[str, float] = {}
    for c in _cuarto():
        for t in c.tubo:
            if t["material"] == "cable":
                cable[t["diametro"]] = cable.get(t["diametro"], 0.0) + t["metros"]
    assert cable == {"14": 30.0, "12": 24.0, "10": 4.0}
    # sin cableado ni mecanismo no se resta cable; el ducto de la ranura (1 a 2 m en el muro) no es el del trazo
    assert tubo_de_salida("contacto", con_cableado=False, con_mecanismo=False) == [{"material": "poliducto", "diametro": "1/2", "metros": 4.0}]
    assert _salida("zumbador")["tubo_incluido_m"] == pytest.approx(12.0)  # el APU trae 12 m aunque la descripción diga 5 (anomalía del catálogo)
    assert _salida("mini_split")["tubo_incluido"] == [{"material": "poliducto", "diametro": "3/4", "metros": 12.5}]
    assert _salida("centro_de_carga")["tubo_incluido"] == []


def test_el_recorrido_de_ducto_del_cuarto_solo_cuenta_el_exceso() -> None:
    # 12 m medidos de poliducto; las cuatro salidas ya traen 15 m: no suma
    r = calcular_recorrido(EntradaDeRecorrido("REC-DUC", 12.0, conectadas=tuple(_cuarto())))
    assert (r["medido_m"], r["resta_m"], r["exceso_m"], r["suma"]) == (12.0, 15.0, 0.0, False)
    assert r["conceptos"][0]["cantidad"] == 0.0 and any("no suma" in a for a in r["advertencias"])
    # el apagador y un contacto (4 + 4 = 8 m): 12 − 8 = 4 ml
    r = calcular_recorrido(EntradaDeRecorrido("REC-DUC", 12.0, conectadas=tuple(_cuarto()[:2])))
    assert (r["resta_m"], r["exceso_m"], r["suma"]) == (8.0, 4.0, True)
    assert r["conceptos"][0]["cantidad"] == 4.0 and r["conceptos"][0]["concepto"]["clave"] == "EJ-890"
    assert [x["tubo_m"] for x in r["restas"]] == [4.0, 4.0] and "4.00 ml de exceso = 12.00 m medidos − 8.00 m" in r["conceptos"][0]["nota"]
    # insumo: 4 ml × 0.01 rollo por ml = 0.04 rollo de poliducto 1/2 (ELE-00001)
    assert r["insumos"][0]["clave"] == "ELE-00001" and r["insumos"][0]["cantidad"] == pytest.approx(0.04)
    # sin salidas conectadas se cuenta todo y avisa; la subida suma
    r = calcular_recorrido(EntradaDeRecorrido("REC-DUC", 12.0, subida_m=3.0))
    assert (r["trayecto_m"], r["exceso_m"]) == (15.0, 15.0) and any("no tiene salidas conectadas" in a for a in r["advertencias"])
    # un recorrido de poliflex 1": su concepto y su insumo por metro
    r = calcular_recorrido(EntradaDeRecorrido("REC-DUC", 5.0, tipo_de_ducto="poliflex", diametro="1"))
    assert r["conceptos"][0]["concepto"]["clave"] == "EJ-894" and r["insumos"][0]["clave"] == "ELE-00046" and r["insumos"][0]["cantidad"] == pytest.approx(5.0)


def test_el_recorrido_de_cableado_cuenta_metros_de_conductor_y_resta_solo_su_calibre() -> None:
    # 15 m de línea × 2 conductores = 30 m de conductor cal. 14; el apagador (12) y el spot (4) ya traen 16 → 14 ml
    r = calcular_recorrido(EntradaDeRecorrido("REC-CAB", 15.0, calibre="14", conectadas=(_cuarto()[0], _cuarto()[3])))
    assert (r["medido_m"], r["resta_m"], r["exceso_m"]) == (30.0, 16.0, 14.0)
    assert r["conceptos"][0]["concepto"]["clave"] == "EJ-895" and r["conceptos"][0]["cantidad"] == 14.0
    assert r["insumos"][0]["clave"] == "ELE-00027" and r["insumos"][0]["cantidad"] == pytest.approx(0.14)
    # con las cuatro salidas el cable cal. 14 ya trae 30 m: queda en cero
    r = calcular_recorrido(EntradaDeRecorrido("REC-CAB", 15.0, calibre="14", conectadas=tuple(_cuarto())))
    assert (r["resta_m"], r["exceso_m"], r["suma"]) == (30.0, 0.0, False)
    # cal. 12: solo los contactos traen (12 + 12); un apagador de cal. 14 no se resta y avisa
    r = calcular_recorrido(EntradaDeRecorrido("REC-CAB", 20.0, calibre="12", conductores=3, conectadas=tuple(_cuarto()[:3])))
    assert (r["medido_m"], r["resta_m"], r["exceso_m"]) == (60.0, 24.0, 36.0)
    assert any("otro calibre" in a and "apagador" in a for a in r["advertencias"])
    assert calcular_recorrido(EntradaDeRecorrido("REC-CAB", 10.0, calibre="8"))["conceptos"][0]["concepto"]["clave"] == "EJ-898"


def test_los_parametros_del_recorrido_se_validan() -> None:
    r = calcular_recorrido(EntradaDeRecorrido("REC-DUC", 3.0))
    assert r["parametros"] == {"tipo_de_ducto": "poliducto", "diametro": "1/2", "calibre": None, "conductores": None, "subida_m": 0.0}
    r = calcular_recorrido(EntradaDeRecorrido("REC-CAB", 3.0))
    assert r["parametros"] == {"tipo_de_ducto": None, "diametro": None, "calibre": "14", "conductores": 2, "subida_m": 0.0}
    for malo, texto in (
        (EntradaDeRecorrido("REC-DUC", 3.0, diametro="1"), "no es de poliducto"),
        (EntradaDeRecorrido("REC-DUC", 3.0, tipo_de_ducto="pvc"), "no existe"),
        (EntradaDeRecorrido("REC-DUC", 3.0, calibre="14"), "solo del recorrido de cableado"),
        (EntradaDeRecorrido("REC-CAB", 3.0, calibre="16"), "no está en el catálogo"),
        (EntradaDeRecorrido("REC-CAB", 3.0, conductores=7), "van de 1 a 6"),
        (EntradaDeRecorrido("REC-CAB", 3.0, conductores=True), "van de 1 a 6"),  # type: ignore[arg-type]
        (EntradaDeRecorrido("REC-CAB", 3.0, diametro="1/2"), "solo del recorrido de ducto"),
        (EntradaDeRecorrido("REC-DUC", 3.0, subida_m=31.0), "subida"),
        (EntradaDeRecorrido("REC-DUC", 3.0, subida_m=-1.0), "subida"),
        (EntradaDeRecorrido("REC-DUC", 0.0), "largo"),
        (EntradaDeRecorrido("REC-DUC", float("nan")), "largo"),
        (EntradaDeRecorrido("SAL-ELE", 3.0), "no es un recorrido"),
        (EntradaDeRecorrido("REC-DUC", 3.0, conectadas=(_con("apagador", "x"), _con("contacto", "x"))), "una vez"),
    ):
        with pytest.raises(ErrorDeInstalacionElectrica, match=texto):
            calcular_recorrido(malo)


def test_los_conceptos_nuevos_son_propuestos_provisionales_sin_precio_ni_destajo_y_no_chocan() -> None:
    claves = [c["clave"] for c in CONCEPTOS_NUEVOS.values()]
    assert claves == [f"EJ-{n}" for n in range(890, 899)] and len(set(claves)) == 9
    for c in CONCEPTOS_NUEVOS.values():
        assert (c["unidad"], c["estado"], c["provisional"]) == ("ml", "propuesto", True) and "precio" not in c and "destajo" not in c
    p = concepto_nuevo_de("REC-DUC", tipo_de_ducto="poliflex", diametro="3/4")
    assert (p["concepto_clave"], p["clase"], p["detalle"]["unidad"], p["detalle"]["clave_provisional"]) == ("EJ-893", "concepto_nuevo", "ml", True)
    assert p["detalle"]["insumos"] == {"ELE-00043": 0.02} and "precio" not in p["detalle"] and "destajo" not in p["detalle"]
    assert concepto_nuevo_de("REC-CAB", calibre="10")["detalle"]["insumos"] == {"ELE-00032": 0.01}
    assert calcular_recorrido(EntradaDeRecorrido("REC-DUC", 3.0))["mano_de_obra"]["estado"] == "sin_mano_de_obra"
    assert calcular_salida(EntradaDeSalida("SAL-ELE", "contacto"))["mano_de_obra"]["estado"] == "incluida_en_el_catalogo"


def test_no_usa_las_claves_anomalas_del_catalogo_y_todo_aparato_tiene_su_concepto() -> None:
    usadas = {
        x for ap in APARATOS.values() for x in (ap["ranura"], *(v[0] for v in ap["variantes"]), *(y for t in ap["tipos"] for y in (t[2], t[3]))) if x
    }
    assert not usadas & PROHIBIDAS and usadas <= set(_CONCEPTOS)
    assert not set(_CONCEPTOS) & PROHIBIDAS
    assert {a for an in ANOMALIAS for a in an["claves"]} >= PROHIBIDAS
    # lo que el módulo no usa del catálogo de IEC es solo lo anómalo o lo que no es salida
    assert all(c.startswith("IEC-") for c in _CONCEPTOS)
    for ap in APARATOS.values():
        assert ap["variantes"] and ap["tipos"]


def test_la_ficha_la_biblioteca_y_los_tipos() -> None:
    assert set(ELEMENTOS) == {"SAL-ELE", "REC-DUC", "REC-CAB"} and definicion_de("SAL-HID") is None
    d = definicion_de("SAL-ELE")
    assert d and d["forma"] == "salida" and len(d["aparatos"]) == len(APARATOS) and d["anomalias"] and d["pendientes"][0]["clave"] == "E1"
    contacto = next(a for a in d["aparatos"] if a["clave"] == "contacto")
    assert contacto["ranura"]["clave"] == "IEC-02010" and [v["clave"] for v in contacto["variantes"]] == ["IEC-01011", "IEC-01010", "IEC-01012"]
    assert [v["tubo_m"] for v in contacto["variantes"]] == [4.0, 5.0, 10.0]
    assert next(t for t in contacto["tipos"] if t["clave"] == "duplex")["cable_m"] == pytest.approx(21.0)
    duc = definicion_de("REC-DUC")
    assert duc and [t["clave"] for t in duc["tipos_de_ducto"]] == ["poliducto", "poliflex"] and len(duc["conceptos_nuevos"]) == 5
    cab = definicion_de("REC-CAB")
    assert cab and cab["calibres"] == ["14", "12", "10", "8"] and [c["clave"] for c in cab["conceptos_nuevos"]] == ["EJ-895", "EJ-896", "EJ-897", "EJ-898"]
    cat = next(c for c in BIBLIOTECA if c["clave"] == "instalacion_electrica")
    assert [s["clave"] for s in cat["subcategorias"]] == ["salidas", "recorridos"]
    assert [e["clave"] for s in cat["subcategorias"] for e in s["elementos"]] == ["SAL-ELE", "REC-DUC", "REC-CAB"]
    # la biblioteca genérica no las trata como elementos de estructura
    assert elemento_de_la_biblioteca("SAL-ELE") is None and elemento_de_la_biblioteca("REC-DUC") is None


def _ranura(**kw: object) -> dict:
    return {"espacio_id": "e1", "espacio_nombre": "Sala", "concepto": "IEC-02010", "nivel_id": "n1", "nivel_nombre": "PB", "etapa_nombre": "Instalaciones eléctricas PB", "etapa_orden": 40, **kw}


def _cadena(**kw: object) -> dict:
    return {"concepto": "EST-02310", "nivel_id": "n1", "espacio_id": None, "etapa_nombre": "Estructura PB", "etapa_orden": 30, **kw}


def test_la_precedencia_avisa_si_la_cadena_de_cerramiento_va_antes_que_la_ranura() -> None:
    assert {"EST-02310", "EST-02320", "BAP-03030"} == set(CONCEPTOS_DE_CERRAMIENTO)
    avisos = evaluar_precedencia([_ranura()], [_cadena()])
    assert len(avisos) == 1 and avisos[0]["cadena"] == "EST-02310" and avisos[0]["ranura"] == "IEC-02010" and avisos[0]["nivel"] == "PB"
    assert "D-387/D-388" in avisos[0]["texto"] and "Sala" in avisos[0]["texto"]
    # la instalación va antes de la cadena (lo correcto): sin aviso
    assert evaluar_precedencia([_ranura(etapa_orden=20)], [_cadena()]) == []
    # misma etapa: el orden de las partidas no es un programa, no se puede decir
    assert evaluar_precedencia([_ranura(etapa_orden=30)], [_cadena()]) == []
    # otro nivel, otro espacio o sin datos de etapa: no se avisa; una cadena general (sin espacio) sí cuenta
    assert evaluar_precedencia([_ranura()], [_cadena(nivel_id="n2")]) == []
    assert evaluar_precedencia([_ranura()], [_cadena(espacio_id="e2")]) == []
    assert len(evaluar_precedencia([_ranura()], [_cadena(espacio_id="e1")])) == 1
    assert evaluar_precedencia([_ranura(etapa_orden=None)], [_cadena()]) == [] and evaluar_precedencia([_ranura()], [_cadena(etapa_orden=None)]) == []
    # una ranura y dos cadenas en etapa anterior = dos avisos; la repetida no se duplica
    assert len(evaluar_precedencia([_ranura(), _ranura()], [_cadena(), _cadena(concepto="EST-02320")])) == 2
