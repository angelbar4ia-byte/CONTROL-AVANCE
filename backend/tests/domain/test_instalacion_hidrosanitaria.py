"""Instalación hidrosanitaria (SAL-HID, SAL-SAN, REC-HID, REC-SAN): salidas por aparato con los conceptos del catálogo y recorrido que solo cuenta el exceso.

Los números del baño tipo se calcularon a mano del catálogo vigente de opus (ANALISIS_DE_BASICOS_CONCEPTOS.csv):

- IHD-01040 (WC) tubo CPVC 1/2 = 1.0 m; IHD-01030 (lavamanos) = 2.0 m; IHD-01050 (regadera) = 3.0 m  → 6.0 m de CPVC en el baño.
- ISN-01040 (WC 4″) tubo 4″ = 0.5 TMO × 6 m = 3.0 m; ISN-01030 (lavamanos 2″, desarrollo 2 m) = 0.3333 TMO = 2.0 m; ISN-01053 (regadera 2″, 2 m) = 2.0 m → 7.0 m de PVC.
"""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.biblioteca_de_elementos import (
    BIBLIOTECA,
    elemento_de_la_biblioteca,
)
from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
    _CONCEPTOS,
    APARATOS,
    CONCEPTOS_NUEVOS,
    ELEMENTOS,
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacion,
    calcular_recorrido,
    calcular_salida,
    concepto_nuevo_de,
    definicion_de,
    diametro_que_toma,
    tubo_de_salida,
)

PROHIBIDAS = {"IHD-02050", "ISN-02050", "ISN-02061", "ISN-02001", "ISN-02002", "ISN-02003", "ISN-02004", "ISN-02005", "IHD-02202", "IHD-02203"}


def _salida(clave: str, aparato: str, **kw: object) -> dict:
    return calcular_salida(EntradaDeSalida(elemento_clave=clave, aparato=aparato, **kw))  # type: ignore[arg-type]


def _con(clave_salida: str, aparato: str, ident: str, **kw: object) -> Conectada:
    return Conectada(salida_id=ident, aparato=aparato, tubo=tuple(tubo_de_salida(clave_salida, aparato=aparato, **kw)))  # type: ignore[arg-type]


def test_la_salida_hidraulica_del_wc_toma_salida_ranura_y_el_mueble_si_se_pide() -> None:
    r = _salida("SAL-HID", "wc")
    assert [(c["parte"], c["concepto"]["clave"], c["cantidad"], c["unidad"]) for c in r["conceptos"]] == [("salida", "IHD-01040", 1.0, "sal"), ("ranura", "IHD-02040", 1.0, "sal")]
    assert r["tubo_incluido_m"] == pytest.approx(1.0) and r["servicio"] == "hidraulica"
    r = _salida("SAL-HID", "wc", con_mueble=True, con_ranura=False)
    assert [(c["parte"], c["concepto"]["clave"], c["unidad"]) for c in r["conceptos"]] == [("salida", "IHD-01040", "sal"), ("mueble", "MSA-01010", "pza")]
    assert all(c["concepto"]["estado"] == "catalogo" and not c["concepto"]["provisional"] for c in r["conceptos"])
    assert r["por_espacio"][0]["conceptos"][0]["concepto"]["clave"] == "IHD-01040"


def test_el_tubo_que_ya_trae_cada_salida_del_bano_tipo_se_calculo_a_mano_del_apu() -> None:
    assert _salida("SAL-HID", "wc")["tubo_incluido_m"] == pytest.approx(1.0)
    assert _salida("SAL-HID", "lavamanos")["tubo_incluido_m"] == pytest.approx(2.0)
    assert _salida("SAL-HID", "regadera")["tubo_incluido_m"] == pytest.approx(3.0)
    assert _salida("SAL-HID", "boiler")["tubo_incluido"] == [{"material": "cpvc", "diametro": "3/4", "metros": 6.0}]
    assert _salida("SAL-SAN", "wc")["tubo_incluido"] == [{"material": "pvc", "diametro": "4", "metros": 3.0}]
    assert _salida("SAL-SAN", "lavamanos")["tubo_incluido_m"] == pytest.approx(2.0)
    assert _salida("SAL-SAN", "regadera")["salida"]["clave"] == "ISN-01053" and _salida("SAL-SAN", "regadera")["tubo_incluido_m"] == pytest.approx(2.0)
    assert _salida("SAL-SAN", "ban")["tubo_incluido_m"] == pytest.approx(4.0 + 6.0)  # tubo 4″ 0.667 TMO + 3″ 1 TMO
    assert _salida("SAL-HID", "hidroneumatico")["tubo_incluido"] == []


def test_la_variante_sanitaria_elige_la_clave_exacta_y_la_primera_es_la_de_omision() -> None:
    assert _salida("SAL-SAN", "wc")["conceptos"][0]["concepto"]["clave"] == "ISN-01040"
    for variante, clave in (("ISN-01041", "ISN-01041"), ("ISN-01042", "ISN-01042"), ("ISN-01043", "ISN-01043")):
        assert _salida("SAL-SAN", "wc", variante=variante)["conceptos"][0]["concepto"]["clave"] == clave
    assert _salida("SAL-SAN", "tarja_asador", variante="ISN-01062")["tubo_incluido_m"] == pytest.approx(9.0)
    with pytest.raises(ErrorDeInstalacion, match="no es de WC"):
        _salida("SAL-SAN", "wc", variante="ISN-01030")
    with pytest.raises(ErrorDeInstalacion, match="no tiene variantes"):
        _salida("SAL-HID", "wc", variante="ISN-01040")


def test_el_mueble_lo_cobra_un_solo_elemento_y_las_ranuras_en_revision_no_se_usan() -> None:
    hid, san = APARATOS["hidraulica"], APARATOS["sanitaria"]
    muebles_hid = {a["mueble"] for a in hid.values() if a["mueble"]}
    muebles_san = {a["mueble"] for a in san.values() if a["mueble"]}
    assert not muebles_hid & muebles_san
    assert hid["regadera"]["ranura"] is None and san["regadera"]["ranura"] is None and san["tarja"]["ranura"] == "ISN-02060"
    with pytest.raises(ErrorDeInstalacion, match="no trae ranura"):
        _salida("SAL-HID", "regadera", con_ranura=True)
    r = _salida("SAL-HID", "regadera")
    assert [c["parte"] for c in r["conceptos"]] == ["salida"] and any("no trae ranura" in a for a in r["advertencias"])
    with pytest.raises(ErrorDeInstalacion, match="no trae mueble"):
        _salida("SAL-SAN", "wc", con_mueble=True)


def test_ningun_aparato_ni_concepto_depende_de_las_claves_anomalas_del_catalogo() -> None:
    usadas = set()
    for aparatos in APARATOS.values():
        for a in aparatos.values():
            usadas |= {a.get("salida"), a.get("ranura"), a.get("mueble"), *(v[0] for v in a.get("variantes", ()))}
    assert not usadas & PROHIBIDAS and not set(_CONCEPTOS) & PROHIBIDAS
    # Todo lo que se usa existe en la tabla del catálogo.
    assert {u for u in usadas if u} <= set(_CONCEPTOS)


def test_el_recorrido_hidraulico_del_bano_cuenta_solo_el_exceso_sobre_el_tubo_de_las_salidas() -> None:
    conectadas = (_con("SAL-HID", "wc", "a"), _con("SAL-HID", "lavamanos", "b"), _con("SAL-HID", "regadera", "c"))
    r = calcular_recorrido(EntradaDeRecorrido("REC-HID", largo_m=10.0, conectadas=conectadas))
    assert r["medido_m"] == pytest.approx(10.0) and r["resta_m"] == pytest.approx(6.0) and r["exceso_m"] == pytest.approx(4.0)
    assert [x["tubo_m"] for x in r["restas"]] == [1.0, 2.0, 3.0]
    [c] = r["conceptos"]
    assert (c["concepto"]["clave"], c["cantidad"], c["unidad"], c["concepto"]["estado"], c["concepto"]["provisional"]) == ("EJ-870", pytest.approx(4.0), "ml", "propuesto", True)
    # La subida a Planta Alta suma al largo medido.
    r = calcular_recorrido(EntradaDeRecorrido("REC-HID", largo_m=10.0, subida_m=2.8, conectadas=conectadas))
    assert r["medido_m"] == pytest.approx(12.8) and r["exceso_m"] == pytest.approx(6.8)
    # Cada diámetro tiene su concepto.
    for d, clave in (("1/2", "EJ-870"), ("3/4", "EJ-871"), ("1", "EJ-872")):
        assert calcular_recorrido(EntradaDeRecorrido("REC-HID", largo_m=5.0, diametro=d))["conceptos"][0]["concepto"]["clave"] == clave


def test_el_recorrido_sanitario_del_bano_resta_el_pvc_de_las_salidas_y_no_el_hd() -> None:
    conectadas = (_con("SAL-SAN", "wc", "a"), _con("SAL-SAN", "lavamanos", "b"), _con("SAL-SAN", "regadera", "c", variante="ISN-01053"))
    r = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=8.0, diametro="4", conectadas=conectadas))
    assert r["resta_m"] == pytest.approx(7.0) and r["exceso_m"] == pytest.approx(1.0) and r["conceptos"][0]["concepto"]["clave"] == "EJ-875"
    assert r["insumos"][0]["clave"] == "SAN-00019" and r["insumos"][0]["cantidad"] == pytest.approx(1.0 / 6.0, rel=1e-5)
    hd = _con("SAL-SAN", "mini_split", "d")
    r = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=8.0, diametro="2", conectadas=(hd,)))
    assert r["resta_m"] == 0.0 and r["exceso_m"] == pytest.approx(8.0) and any("otro material" in a for a in r["advertencias"])


def test_si_lo_medido_no_alcanza_el_tubo_de_las_salidas_el_recorrido_no_suma_y_muestra_la_resta() -> None:
    r = calcular_recorrido(EntradaDeRecorrido("REC-HID", largo_m=5.0, conectadas=(_con("SAL-HID", "regadera", "c"), _con("SAL-HID", "boiler", "d"))))
    assert r["resta_m"] == pytest.approx(9.0) and r["exceso_m"] == 0.0 and r["suma"] is False
    assert r["conceptos"][0]["cantidad"] == 0.0 and any("no suma" in a for a in r["advertencias"])
    sin = calcular_recorrido(EntradaDeRecorrido("REC-HID", largo_m=5.0))
    assert sin["exceso_m"] == pytest.approx(5.0) and any("no tiene salidas conectadas" in a for a in sin["advertencias"])
    with pytest.raises(ErrorDeInstalacion, match="solo se conecta una vez"):
        calcular_recorrido(EntradaDeRecorrido("REC-HID", largo_m=5.0, conectadas=(_con("SAL-HID", "wc", "a"), _con("SAL-HID", "wc", "a"))))


def test_lo_que_no_vale_se_rechaza() -> None:
    for kw, texto in (
        ({"largo_m": 0}, "más de 0"),
        ({"largo_m": float("nan")}, "más de 0"),
        ({"largo_m": 5, "diametro": "2"}, "no es de la tubería"),
        ({"largo_m": 5, "subida_m": -1}, "subida"),
        ({"largo_m": 5, "subida_m": 50}, "subida"),
        ({"largo_m": 5, "servicio_de_agua": "tibia"}, "fria"),
    ):
        with pytest.raises(ErrorDeInstalacion, match=texto):
            calcular_recorrido(EntradaDeRecorrido("REC-HID", **kw))  # type: ignore[arg-type]
    with pytest.raises(ErrorDeInstalacion, match="solo de la instalación hidráulica"):
        calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=5, servicio_de_agua="fria"))
    with pytest.raises(ErrorDeInstalacion, match="no es un aparato"):
        _salida("SAL-HID", "bidet")
    with pytest.raises(ErrorDeInstalacion, match="no es una salida"):
        _salida("REC-HID", "wc")
    with pytest.raises(ErrorDeInstalacion, match="no es un recorrido"):
        calcular_recorrido(EntradaDeRecorrido("SAL-HID", largo_m=1))


def test_los_conceptos_nuevos_son_nueve_provisionales_sin_precio_ni_destajo_con_claves_correlativas() -> None:
    assert sorted(c["clave"] for c in CONCEPTOS_NUEVOS.values()) == [f"EJ-87{n}" for n in range(9)]
    for (servicio, d), c in CONCEPTOS_NUEVOS.items():
        p = concepto_nuevo_de(servicio, d)
        assert p["clase"] == "concepto_nuevo" and p["concepto_clave"] == c["clave"] and c["unidad"] == "ml" and c["estado"] == "propuesto"
        con_insumo = [] if c["insumo"] is None else [c["insumo"][0]]  # el catálogo no trae el tubo de PVC HD de 3/4″ (EJ-878)
        assert p["detalle"]["clave_provisional"] is True and list(p["detalle"]["insumos"]) == con_insumo and "destajo" not in p["detalle"]
        assert p["elemento_clave"] == ("REC-HID" if servicio == "hidraulica" else "REC-SAN")
    r = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=3.0, diametro="6"))
    assert r["mano_de_obra"]["estado"] == "sin_mano_de_obra" and r["conceptos"][0]["concepto"]["clave"] == "EJ-876"


def test_la_biblioteca_trae_los_cuatro_elementos_separados_por_servicio() -> None:
    claves = {e["clave"]: (c["clave"], e["tipo"]) for c in BIBLIOTECA for s in c["subcategorias"] for e in s["elementos"] if e["clave"] in ELEMENTOS}
    assert claves == {
        "SAL-HID": ("instalacion_hidraulica", "salida_hidraulica"), "REC-HID": ("instalacion_hidraulica", "recorrido_hidraulico"),
        "SAL-SAN": ("instalacion_sanitaria", "salida_sanitaria"), "REC-SAN": ("instalacion_sanitaria", "recorrido_sanitario"),
    }
    assert all(elemento_de_la_biblioteca(c) is None for c in ELEMENTOS)  # no pasan por la ficha de la losa ni del muro
    f = definicion_de("SAL-SAN")
    assert f is not None and {a["clave"] for a in f["aparatos"]} >= {"wc", "lavamanos", "regadera", "tarja"} and definicion_de("OTRA") is None
    wc = next(a for a in f["aparatos"] if a["clave"] == "wc")
    assert [v["clave"] for v in wc["variantes"]] == ["ISN-01040", "ISN-01041", "ISN-01042", "ISN-01043"] and wc["ranura"] is None
    g = definicion_de("REC-HID")
    assert g is not None and g["diametros"] == ["1/2", "3/4", "1"] and [c["clave"] for c in g["conceptos_nuevos"]] == ["EJ-870", "EJ-871", "EJ-872"] and g["pendientes"]


@pytest.mark.parametrize(("medido", "exceso"), [(6.54, 0.54), (15.85, 9.85), (6.0, 0.0), (4.0, 0.0)])
def test_el_desague_del_mini_split_va_en_pvc_hd_de_media_y_solo_paga_lo_que_pasa_de_su_salida(medido: float, exceso: float) -> None:
    r = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=medido, diametro="1/2", conectadas=(_con("SAL-SAN", "mini_split", "a"),)))
    assert r["material"] == {"clave": "pvc_hd", "nombre": "PVC HD"} and r["resta_m"] == pytest.approx(6.0) and r["exceso_m"] == pytest.approx(exceso)
    [c] = r["conceptos"]
    assert (c["concepto"]["clave"], c["unidad"], c["cantidad"]) == ("EJ-877", "ml", pytest.approx(exceso))
    [i] = r["insumos"]
    assert i["clave"] == "HID-00061" and i["unidad"] == "TMO" and i["cantidad"] == pytest.approx(exceso / 6, rel=1e-5)


def test_el_de_tres_cuartos_no_presta_el_tubo_de_media_y_dice_que_falta() -> None:
    falta = "El catálogo no trae tubo de PVC HD de 3/4″: falta darlo de alta"
    r = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=10.0, diametro="3/4", conectadas=(_con("SAL-SAN", "mini_split", "a"),)))
    assert r["resta_m"] == pytest.approx(6.0) and r["exceso_m"] == pytest.approx(4.0) and r["insumos"] == [] and f"{falta}." in r["advertencias"]
    assert r["conceptos"][0]["concepto"]["clave"] == "EJ-878" and falta in r["conceptos"][0]["concepto"]["descripcion"]
    p = concepto_nuevo_de("sanitaria", "3/4")
    assert p["detalle"]["insumos"] == {} and any(m.startswith(falta) for m in p["detalle"]["motivos"])


def test_el_material_va_con_el_diametro_y_cada_recorrido_solo_resta_el_suyo() -> None:
    conectadas = (_con("SAL-SAN", "mini_split", "a"), _con("SAL-SAN", "lavamanos", "b"))
    de_4 = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=10.0, conectadas=conectadas))  # sin diámetro: sigue en 4″
    assert de_4["parametros"]["diametro"] == "4" and de_4["resta_m"] == pytest.approx(2.0) and de_4["exceso_m"] == pytest.approx(8.0)
    assert "La salida de Mini split (condensado, PVC HD) trae tubo de otro material (PVC HD): no se resta de este recorrido." in de_4["advertencias"]
    de_media = calcular_recorrido(EntradaDeRecorrido("REC-SAN", largo_m=10.0, diametro="1/2", conectadas=conectadas))
    assert de_media["resta_m"] == pytest.approx(6.0)
    assert "La salida de Lavamanos trae tubo de otro material (PVC sanitario): no se resta de este recorrido." in de_media["advertencias"]


def test_un_automatico_toma_el_tubo_de_su_salida_solo_cuando_ninguna_de_las_suyas_trae_su_material() -> None:
    mini, lavamanos, wc = (tubo_de_salida("SAL-SAN", aparato=a) for a in ("mini_split", "lavamanos", "wc"))
    assert diametro_que_toma("sanitaria", "4", mini) == "1/2" and diametro_que_toma("sanitaria", "1/2", lavamanos) == "2" and diametro_que_toma("sanitaria", "3/4", wc) == "4"
    # El material coincide: se respeta el que tenga, aunque se haya puesto a mano.
    assert diametro_que_toma("sanitaria", "3/4", mini) is None and diametro_que_toma("sanitaria", "4", lavamanos) is None
    # Otra salida conectada trae ese material: no se toca.
    assert diametro_que_toma("sanitaria", "4", mini, lavamanos) is None
    assert diametro_que_toma("sanitaria", "4", []) is None and diametro_que_toma("hidraulica", "1", tubo_de_salida("SAL-HID", aparato="wc")) is None


def test_la_ficha_del_recorrido_sanitario_ordena_diametros_y_claves() -> None:
    f = definicion_de("REC-SAN")
    assert f is not None and f["diametros"] == ["1/2", "3/4", "2", "3", "4", "6"] and f["parametros_por_defecto"]["diametro"] == "4"
    assert [(c["diametro"], c["clave"]) for c in f["conceptos_nuevos"]] == [("2", "EJ-873"), ("3", "EJ-874"), ("4", "EJ-875"), ("6", "EJ-876"), ("1/2", "EJ-877"), ("3/4", "EJ-878")]
