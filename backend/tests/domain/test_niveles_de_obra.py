"""El nivel de obra (fase 1.1): altura libre, qué altura da el nivel a un muro y la numeración cimentación = 0 / azotea = última + 1. Funciones puras."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.niveles_de_obra import (
    ErrorDeNivelDeObra,
    NivelDeObra,
    altura_de_nivel_para,
    altura_libre,
    numero_de_azotea,
    validar_nivel_de_obra,
)
from obractrl.domain.cuantificacion.zonas_de_losa import elegir_altura

D = Decimal


def _planta(entrepiso: str | None = "3.00", espesor: str | None = "0.15") -> NivelDeObra:
    return NivelDeObra(tipo="planta", cota_piso_m=D(0), altura_entrepiso_m=D(entrepiso) if entrepiso else None, espesor_losa_m=D(espesor) if espesor else None)


def test_la_altura_libre_es_el_entrepiso_menos_el_espesor() -> None:
    assert altura_libre(D("3.00"), D("0.15")) == D("2.850")
    assert _planta().altura_libre_m == D("2.850")


@pytest.mark.parametrize(("entrepiso", "espesor"), [(None, "0.15"), ("3.00", None), (None, None)])
def test_sin_entrepiso_o_sin_espesor_no_hay_altura_libre(entrepiso: str | None, espesor: str | None) -> None:
    """No se inventa un espesor: mientras falte uno de los dos el nivel no da altura."""
    assert altura_libre(D(entrepiso) if entrepiso else None, D(espesor) if espesor else None) is None
    assert altura_de_nivel_para(_planta(entrepiso, espesor), "interior") is None


def test_un_muro_bajo_losa_toma_la_altura_libre_del_nivel() -> None:
    for ubicacion in (None, "interior", "fachada_a", "fachada_b", "personalizada"):
        assert altura_de_nivel_para(_planta(), ubicacion) == D("2.850")


@pytest.mark.parametrize("ubicacion", ["barda", "pretil"])
def test_barda_y_pretil_no_toman_la_altura_del_nivel(ubicacion: str) -> None:
    """Sin losa arriba, la altura la da el artefacto."""
    assert altura_de_nivel_para(_planta(), ubicacion) is None


@pytest.mark.parametrize("tipo", ["cimentacion", "azotea"])
def test_solo_la_planta_da_altura_a_un_muro(tipo: str) -> None:
    nivel = NivelDeObra(tipo=tipo, altura_entrepiso_m=D("3"), espesor_losa_m=D("0.15"))
    assert altura_de_nivel_para(nivel, "interior") is None


def test_sin_nivel_no_hay_altura_del_nivel() -> None:
    assert altura_de_nivel_para(None, "interior") is None


def test_la_cadena_de_altura_con_nivel_respeta_trazo_y_zona() -> None:
    """trazo > zona > nivel/artefacto/herramienta: el nivel entra como la base y la zona (que es del nivel) gana sobre ella."""
    base = altura_de_nivel_para(_planta(), "interior")
    assert base is not None
    assert elegir_altura(explicita_m=D("2.4"), de_zona_m=D("4.05"), base_m=base, origen_de_base="nivel") == (D("2.4"), "trazo")
    assert elegir_altura(explicita_m=None, de_zona_m=D("4.05"), base_m=base, origen_de_base="nivel") == (D("4.05"), "zona")
    assert elegir_altura(explicita_m=None, de_zona_m=None, base_m=base, origen_de_base="nivel") == (D("2.850"), "nivel")


def test_la_azotea_es_la_ultima_planta_mas_uno() -> None:
    assert numero_de_azotea([1, 2, 3]) == 4
    assert numero_de_azotea([None, 2]) == 3
    assert numero_de_azotea([None]) is None
    assert numero_de_azotea([]) is None


def test_un_nivel_valido_sale_a_milimetro() -> None:
    datos = validar_nivel_de_obra(tipo="planta", numero_de_nivel=1, cota_piso_m="0", altura_entrepiso_m="3.0004", espesor_losa_m="0.1")
    assert datos == {"tipo": "planta", "cota_piso_m": D("0.000"), "altura_entrepiso_m": D("3.000"), "espesor_losa_m": D("0.100")}


def test_las_cotas_son_opcionales() -> None:
    assert validar_nivel_de_obra(tipo="planta", numero_de_nivel=None) == {
        "tipo": "planta", "cota_piso_m": None, "altura_entrepiso_m": None, "espesor_losa_m": None,
    }


def test_la_cimentacion_es_el_nivel_cero() -> None:
    validar_nivel_de_obra(tipo="cimentacion", numero_de_nivel=0, cota_piso_m="-1.2")
    for numero in (1, None):
        with pytest.raises(ErrorDeNivelDeObra, match="nivel 0"):
            validar_nivel_de_obra(tipo="cimentacion", numero_de_nivel=numero)


@pytest.mark.parametrize("numero", [0, 100, -1])
def test_una_planta_va_de_1_en_adelante(numero: int) -> None:
    with pytest.raises(ErrorDeNivelDeObra, match="1 \\(PB\\)"):
        validar_nivel_de_obra(tipo="planta", numero_de_nivel=numero)


def test_la_azotea_es_la_ultima_planta_mas_uno_y_exige_numero() -> None:
    validar_nivel_de_obra(tipo="azotea", numero_de_nivel=4, numeros_de_plantas=[1, 2, 3])
    validar_nivel_de_obra(tipo="azotea", numero_de_nivel=9, numeros_de_plantas=[1, 2, 3])  # más alta que la última: vale (el hueco no se adivina)
    with pytest.raises(ErrorDeNivelDeObra, match="mayor que 3"):
        validar_nivel_de_obra(tipo="azotea", numero_de_nivel=3, numeros_de_plantas=[1, 2, 3])
    with pytest.raises(ErrorDeNivelDeObra, match="fija su número"):
        validar_nivel_de_obra(tipo="azotea", numero_de_nivel=None)
    with pytest.raises(ErrorDeNivelDeObra, match="2 o más"):
        validar_nivel_de_obra(tipo="azotea", numero_de_nivel=1)


@pytest.mark.parametrize(
    ("campo", "valor"),
    [("cota_piso_m", "101"), ("cota_piso_m", "-31"), ("altura_entrepiso_m", "0"), ("altura_entrepiso_m", "31"), ("espesor_losa_m", "0"), ("espesor_losa_m", "3.5"), ("cota_piso_m", "abc")],
)
def test_las_cotas_fuera_de_rango_no_valen(campo: str, valor: str) -> None:
    with pytest.raises(ErrorDeNivelDeObra):
        validar_nivel_de_obra(tipo="planta", numero_de_nivel=1, **{campo: valor})


def test_el_espesor_tiene_que_dejar_altura_libre() -> None:
    with pytest.raises(ErrorDeNivelDeObra, match="menor que la altura de entrepiso"):
        validar_nivel_de_obra(tipo="planta", numero_de_nivel=1, altura_entrepiso_m="0.5", espesor_losa_m="0.5")


def test_un_tipo_desconocido_no_vale() -> None:
    with pytest.raises(ErrorDeNivelDeObra, match="tipo"):
        validar_nivel_de_obra(tipo="sotano", numero_de_nivel=1)
