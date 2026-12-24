"""Reglas de la versión única del concepto en el catálogo global (0223)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.catalogos.version_global import (
    ErrorDeVersion,
    EstadoDeVersion,
    RenglonDeMatriz,
    TransicionNoPermitida,
    comparar_matrices,
    estado_al_guardar,
    precio_capturado,
    validar_que_autoriza,
    validar_transicion,
    verificar_que_se_puede_enviar,
)
from obractrl.domain.shared.diccionario import Rol, TipoHijoExplosion


def _r(clave: str, cantidad: str = "1", costo: str | None = "10", categoria: str = "material") -> RenglonDeMatriz:
    return RenglonDeMatriz(TipoHijoExplosion.INSUMO, clave, categoria, Decimal(cantidad), Decimal(costo) if costo is not None else None)


def test_costos_manda_a_autorizar_y_control_de_obra_pone_en_vigor() -> None:
    assert estado_al_guardar(Rol.COSTOS, enviar=False) is EstadoDeVersion.BORRADOR
    assert estado_al_guardar(Rol.COSTOS, enviar=True) is EstadoDeVersion.POR_AUTORIZAR
    assert estado_al_guardar(Rol.CONTROL_OBRA, enviar=False) is EstadoDeVersion.BORRADOR
    assert estado_al_guardar(Rol.CONTROL_OBRA, enviar=True) is EstadoDeVersion.ACTIVA


@pytest.mark.parametrize("rol", [Rol.PROYECTOS, Rol.SUPER_INTENDENTE, Rol.RESIDENTE, Rol.SUPERVISOR])
def test_nadie_mas_prepara_precios(rol: Rol) -> None:
    with pytest.raises(PermissionError):
        estado_al_guardar(rol, enviar=True)


def test_solo_control_de_obra_autoriza() -> None:
    validar_que_autoriza(Rol.CONTROL_OBRA)
    for rol in set(Rol) - {Rol.CONTROL_OBRA}:
        with pytest.raises(PermissionError):
            validar_que_autoriza(rol)


@pytest.mark.parametrize(
    ("paso", "permitido"),
    [("autorizar", EstadoDeVersion.POR_AUTORIZAR), ("devolver", EstadoDeVersion.POR_AUTORIZAR), ("usar_como_principal", EstadoDeVersion.ACTIVA)],
)
def test_cada_paso_sale_de_un_solo_estado(paso: str, permitido: EstadoDeVersion) -> None:
    for estado in EstadoDeVersion:
        if estado is permitido:
            validar_transicion(paso, estado, es_principal=False)
        else:
            with pytest.raises(TransicionNoPermitida):
                validar_transicion(paso, estado, es_principal=False)


def test_la_principal_no_se_retira() -> None:
    with pytest.raises(TransicionNoPermitida, match="principal"):
        validar_transicion("retirar", EstadoDeVersion.ACTIVA, es_principal=True)
    validar_transicion("retirar", EstadoDeVersion.ACTIVA, es_principal=False)
    with pytest.raises(TransicionNoPermitida):
        validar_transicion("retirar", EstadoDeVersion.RETIRADA, es_principal=False)


def test_un_renglon_sin_costo_se_dice_y_no_se_manda() -> None:
    precio = precio_capturado(Decimal(100), Decimal(0))
    with pytest.raises(ErrorDeVersion, match="Sin precio: MAT-2"):
        verificar_que_se_puede_enviar(precio, [_r("MAT-1"), _r("MAT-2", costo=None)], capturado=False)
    # Con el precio capturado a mano, la matriz no lo decide.
    verificar_que_se_puede_enviar(precio, [_r("MAT-2", costo=None)], capturado=True)


def test_un_precio_en_cero_no_se_manda() -> None:
    with pytest.raises(ErrorDeVersion, match="sin precio"):
        verificar_que_se_puede_enviar(precio_capturado(Decimal(0), Decimal(0)), [], capturado=True)


def test_el_precio_capturado_lleva_destajo_y_no_lo_supera() -> None:
    with pytest.raises(ErrorDeVersion, match="destajo"):
        precio_capturado(Decimal(100), None)
    with pytest.raises(ErrorDeVersion):
        precio_capturado(Decimal(100), Decimal(101))


def test_comparar_matrices_dice_lo_agregado_lo_quitado_y_lo_cambiado() -> None:
    cambios = comparar_matrices(
        [_r("IGUAL"), _r("SUBE", "1", "10"), _r("SALE")],
        [_r("IGUAL"), _r("SUBE", "1.5", "12"), _r("ENTRA", "2", "5")],
    )
    assert [(c.clave, c.accion) for c in cambios] == [("SUBE", "cambiado"), ("SALE", "quitado"), ("ENTRA", "agregado")]
    assert (cambios[0].cantidad_antes, cambios[0].cantidad_despues) == (Decimal(1), Decimal("1.5"))
    assert cambios[2].cantidad_antes is None


def test_un_insumo_repetido_se_empareja_en_orden() -> None:
    cambios = comparar_matrices([_r("X", "1"), _r("X", "2")], [_r("X", "1"), _r("X", "3")])
    assert [(c.cantidad_antes, c.cantidad_despues) for c in cambios] == [(Decimal(2), Decimal(3))]
