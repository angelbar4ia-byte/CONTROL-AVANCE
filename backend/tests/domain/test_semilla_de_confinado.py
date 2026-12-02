"""La semilla del muro confinado (primer artefacto muro, F1): cada elemento y concepto es válido, coincide con la calculadora de estructura y
las cadenas salen de la tabla ranura → concepto propuesto (por confirmar)."""

from __future__ import annotations

from decimal import Decimal

from obractrl.domain.cuantificacion.clasificacion_de_elementos import (
    firma_de_elemento,
    validar_clasificacion,
)
from obractrl.domain.cuantificacion.conceptos_de_elemento import (
    ConceptoDeElemento,
    Contexto,
    resolver,
    validar_alta,
)
from obractrl.domain.cuantificacion.drivers import CATALOGO_DE_DRIVERS
from obractrl.domain.cuantificacion.elementos_parametricos import (
    normalizar_parametros,
    toma_por_unidad,
)
from obractrl.domain.cuantificacion.enlaces_de_ranura import (
    ranuras_de_cadena,
    ranuras_de_plantilla,
)
from obractrl.domain.cuantificacion.estructura_de_catalogo import (
    ELEMENTOS_DE_ESTRUCTURA,
    claves_de_concepto,
)
from obractrl.domain.cuantificacion.semilla_de_confinado import (
    RANURAS_DE_CADENA,
    ranura_de_cadena,
    semilla_de_confinado,
)


def test_la_semilla_trae_k1_a_k8_los_aparentes_y_las_cadenas() -> None:
    claves = [e.clave for e in semilla_de_confinado()]
    assert claves[:8] == [f"K-{n}" for n in range(1, 9)]
    assert set(claves[8:]) == {"CDA-1", "CEA-1", "KA-1", "CE-1", "CE-2", "CD-1"}
    assert len(set(claves)) == len(claves)


def test_cada_elemento_es_valido_y_ninguno_comparte_firma() -> None:
    firmas: dict[str, str] = {}
    for e in semilla_de_confinado():
        parametros = normalizar_parametros(e.tipo, e.parametros)
        categoria, subcategoria = validar_clasificacion(e.tipo, e.categoria, e.subcategoria)
        firma = firma_de_elemento(categoria, subcategoria, e.tipo, parametros, {})
        assert firma not in firmas, f"{e.clave} repite la firma de {firmas.get(firma)}"
        firmas[firma] = e.clave
        assert len(e.nombre) <= 80 and 1 <= len(e.clave) <= 20


def test_cada_concepto_toma_una_parte_valida_y_las_partes_no_se_repiten() -> None:
    for e in semilla_de_confinado():
        parametros = normalizar_parametros(e.tipo, e.parametros)
        existentes: list[ConceptoDeElemento] = []
        for c in e.conceptos:
            toma_por_unidad(e.tipo, parametros, c.unidad, c.toma)  # no levanta: la unidad y las partes valen para el tipo
            nuevo = ConceptoDeElemento(
                None, c.clave, c.descripcion, c.unidad, c.toma, Contexto(c.nivel_min, c.nivel_max, c.ubicacion), c.alto_hasta_m, "autorizado", "x"
            )
            validar_alta(existentes, nuevo)  # cada parte la toma un solo concepto por contexto (o es un escalón)
            existentes.append(nuevo)


def test_los_castillos_k_traen_los_conceptos_de_la_calculadora_de_estructura() -> None:
    por_clave = {e.clave: e for e in semilla_de_confinado()}
    for estructura in ELEMENTOS_DE_ESTRUCTURA.values():
        alias = estructura.alias or estructura.clave
        if not alias.startswith("K-"):
            continue
        esperadas = {c for c in claves_de_concepto(estructura) if c != "EJ-780"}
        assert {c.clave for c in por_clave[alias].conceptos} == esperadas, alias


def test_el_escalon_del_acero_de_k1_sale_del_alto() -> None:
    k1 = next(e for e in semilla_de_confinado() if e.clave == "K-1")
    conceptos = [
        ConceptoDeElemento(None, c.clave, c.descripcion, c.unidad, c.toma, Contexto(), c.alto_hasta_m, "autorizado", "x") for c in k1.conceptos
    ]
    r = resolver(conceptos, nivel=1, alto_m=Decimal("3.00"))
    assert {p: c.clave for p, c in r.por_parte.items()} == {"acero": "EST-10010", "concreto": "EST-02110", "cimbra": "EST-02110"}
    assert resolver(conceptos, nivel=1, alto_m=Decimal("1.20")).por_parte["acero"].clave == "EST-10012"
    assert resolver(conceptos, nivel=1, alto_m=Decimal("5.00")).por_parte["acero"].clave == "EST-10011"


def test_el_concepto_de_cada_cadena_sale_de_su_ranura_propuesta() -> None:
    for e in semilla_de_confinado():
        r = ranura_de_cadena(e.clave)
        if r is None:
            continue
        assert [(c.clave, c.unidad, c.por_confirmar) for c in e.conceptos] == [(r.concepto, "ml", True)]
        assert e.subcategoria == r.posicion
        assert r.ranura == f"elemento:{e.clave}:completo"
    assert {r.elemento: r.concepto for r in RANURAS_DE_CADENA} == {"CE-1": "EST-02310", "CE-2": "EST-02320", "CD-1": "BAP-01100"}


def test_las_ranuras_de_cadena_aparecen_en_el_parametrico_como_por_confirmar() -> None:
    cadenas = ranuras_de_cadena()
    assert {r.ranura: r.sugerido_clave for r in cadenas} == {r.ranura: r.concepto for r in RANURAS_DE_CADENA}
    assert all(r.por_confirmar and r.fuente for r in cadenas)
    # Las ranuras de mampostería y acabado siguen como estaban.
    assert all(not r.por_confirmar for r in ranuras_de_plantilla())


def test_ningun_driver_numerico_nombra_un_concepto_de_cadena() -> None:
    """Hallazgo: los drivers de la aplicación son números (alturas, separaciones, traslapes, desperdicios); por eso el concepto de las cadenas
    se propone en una ranura por confirmar y no sale de un driver."""
    for d in CATALOGO_DE_DRIVERS:
        assert not any(clave in d.nota for clave in ("EST-02310", "EST-02320", "BAP-01100")), d.clave
