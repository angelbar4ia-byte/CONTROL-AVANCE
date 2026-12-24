"""Qué cambió entre dos versiones de un presupuesto (§10.8)."""

from __future__ import annotations

from decimal import Decimal

from obractrl.domain.presupuesto.versiones import PartidaDeVersion, comparar_versiones


def partida(clave: str, cantidad: str, importe: str) -> PartidaDeVersion:
    return PartidaDeVersion(clave, clave, f"Concepto {clave}", "m2", Decimal(cantidad), Decimal(importe))


def tipos(antes: list[PartidaDeVersion], despues: list[PartidaDeVersion]) -> dict[str | None, str]:
    return {c.concepto_clave: c.tipo for c in comparar_versiones(antes, despues)}


def test_dice_que_le_paso_a_cada_concepto_y_calla_lo_que_no_cambio() -> None:
    antes = [partida("A", "10", "1000"), partida("B", "10", "1000"), partida("C", "10", "1000"),
             partida("D", "10", "1000"), partida("E", "10", "1000")]
    despues = [partida("A", "10", "1000"), partida("B", "12", "1200"), partida("C", "10", "1100"),
               partida("D", "12", "1500"), partida("F", "1", "50")]
    assert tipos(antes, despues) == {
        "B": "cantidad", "C": "precio", "D": "cantidad_y_precio", "E": "quitado", "F": "agregado",
    }


def test_primero_lo_que_mas_mueve_el_monto() -> None:
    cambios = comparar_versiones(
        [partida("A", "10", "1000"), partida("B", "10", "1000")],
        [partida("A", "10", "1100"), partida("B", "5", "500")],
    )
    assert [c.concepto_clave for c in cambios] == ["B", "A"]
    assert cambios[0].diferencia == Decimal(-500)


def test_un_concepto_en_varios_niveles_se_suma_antes_de_comparar() -> None:
    # Solo cambió de nivel: la cantidad total es la misma.
    antes = [partida("A", "4", "400"), partida("A", "6", "600")]
    assert comparar_versiones(antes, [partida("A", "10", "1000")]) == []


def test_lo_agregado_no_dice_que_antes_habia_cero() -> None:
    cambio = comparar_versiones([], [partida("A", "1", "10")])[0]
    assert cambio.cantidad_antes is None
    assert cambio.importe_antes is None
