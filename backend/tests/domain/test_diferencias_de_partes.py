"""El resumen de diferencias de una parte antes de aceptarla (fase 4.1; D-659 §4): qué sube, qué baja y cuánto cambia el importe."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from obractrl.domain.cuantificacion.aportes import cantidad_de_la_actividad
from obractrl.domain.partes.diferencias import LineaDeParte, Sentido, resumir_parte

D = Decimal


def _linea(base: str, medida: str | None, precio: str = "10", modo: str | None = "capturada", clave: str = "C-1") -> LineaDeParte:
    return LineaDeParte(
        actividad_id=uuid4(), concepto_clave=clave, descripcion=f"Renglón {clave}", unidad="m2", modo_cantidad=modo,
        cant_base=D(base), precio_unitario=D(precio), cant_medida=D(medida) if medida is not None else None,
    )


def test_lo_medido_mayor_sube_y_lo_menor_baja_con_su_importe() -> None:
    sube = _linea("100", "120", clave="C-1")
    baja = _linea("50", "40", precio="20", clave="C-2")
    assert sube.sentido is Sentido.SUBE and baja.sentido is Sentido.BAJA
    assert (sube.delta, sube.delta_importe) == (D("20"), D("200"))
    assert (baja.delta, baja.delta_importe) == (D("-10"), D("-200"))


def test_lo_que_nadie_ha_medido_no_es_una_baja_a_cero() -> None:
    sin_medir = _linea("100", None)
    assert sin_medir.sentido is Sentido.SIN_MEDIR
    assert (sin_medir.cant_despues, sin_medir.delta, sin_medir.delta_importe) == (D("100"), D("0"), D("0"))


def test_lo_medido_que_coincide_no_cambia_ni_aparece_en_el_resumen() -> None:
    igual = _linea("100", "100.0000004")  # a 6 decimales, que es lo que guarda la base, es lo mismo
    assert igual.sentido is Sentido.IGUAL
    resumen = resumir_parte("etapa:x", [igual])
    assert (resumen.n_iguales, resumen.n_cambios, resumen.delta_importe) == (1, 0, D("0"))


def test_el_resumen_de_la_parte_cuenta_suben_bajan_y_suma_el_importe_de_toda_la_parte() -> None:
    lineas = [
        _linea("100", "120", clave="C-2"),  # +200
        _linea("50", "40", precio="20", clave="C-1"),  # −200
        _linea("10", "10", clave="C-3"),
        _linea("5", None, clave="C-4"),
        _linea("1", "3", precio="0.5", clave="C-5"),  # +1
    ]
    resumen = resumir_parte("etapa:x", lineas)
    assert (resumen.n_suben, resumen.n_bajan, resumen.n_iguales, resumen.n_sin_medir) == (2, 1, 1, 1)
    # Importe de TODA la parte antes y después, no solo de lo que cambia.
    assert resumen.importe_antes == D("100") * 10 + D("50") * 20 + D("10") * 10 + D("5") * 10 + D("0.5")
    assert resumen.delta_importe == D("1.00")
    # Solo los renglones que cambian, por clave de concepto.
    assert [x.concepto_clave for x in resumen.lineas] == ["C-1", "C-2", "C-5"]


def test_una_parte_sin_renglones_no_cambia() -> None:
    resumen = resumir_parte("sin_etapa:-", [])
    assert (resumen.importe_antes, resumen.importe_despues, resumen.n_cambios) == (D("0"), D("0"), 0)


def test_la_cantidad_de_una_actividad_la_decide_una_sola_regla() -> None:
    # Con matriz que cuenta, es la de la matriz (cero si aún no tiene medida, y entonces no se midió).
    assert cantidad_de_la_actividad(D("7"), hay_enlaces_vigentes=True, hay_matriz_que_cuenta=True, de_la_matriz_que_cuenta=D("3")) == (D("3"), True)
    assert cantidad_de_la_actividad(D("7"), hay_enlaces_vigentes=True, hay_matriz_que_cuenta=True, de_la_matriz_que_cuenta=None) == (D("0"), False)
    # Sin matriz, cuentan los enlaces vigentes.
    assert cantidad_de_la_actividad(D("7"), hay_enlaces_vigentes=True, propia=D("99")) == (D("7"), True)
    # Sin enlaces vigentes, lo que el concepto toma de un elemento colocado.
    assert cantidad_de_la_actividad(D("0"), hay_enlaces_vigentes=False, propia=D("4")) == (D("4"), True)
    # Sin nada: no se midió.
    assert cantidad_de_la_actividad(D("0"), hay_enlaces_vigentes=False) == (D("0"), False)
