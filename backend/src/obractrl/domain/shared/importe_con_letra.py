"""Un importe en pesos escrito con letra, como lo piden los catálogos de concurso."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

__all__ = ["importe_con_letra"]

_HASTA_TREINTA = (
    "", "UN", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE", "QUINCE",
    "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIÚN", "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO", "VEINTICINCO",
    "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO", "VEINTINUEVE",
)
_DECENAS = ("", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA")
_CENTENAS = ("", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS")
_MILLON = 1_000_000


def _hasta_mil(n: int) -> str:
    if n == 100:
        return "CIEN"
    centenas, resto = divmod(n, 100)
    decenas, unidades = divmod(resto, 10)
    if resto < 30:
        abajo = _HASTA_TREINTA[resto]
    else:
        abajo = _DECENAS[decenas] + (f" Y {_HASTA_TREINTA[unidades]}" if unidades else "")
    return f"{_CENTENAS[centenas]} {abajo}".strip()


def _hasta_un_millon(n: int) -> str:
    miles, resto = divmod(n, 1000)
    los_miles = "" if not miles else "MIL" if miles == 1 else f"{_hasta_mil(miles)} MIL"
    return f"{los_miles} {_hasta_mil(resto)}".strip()


def importe_con_letra(importe: Decimal) -> str:
    """`1234.5` → «MIL DOSCIENTOS TREINTA Y CUATRO PESOS 50/100 M.N.». Hasta un billón, sin negativos."""
    centavos = int((importe * 100).quantize(Decimal(1), ROUND_HALF_UP))
    pesos, centavos = divmod(centavos, 100)
    if not 0 <= pesos < _MILLON * _MILLON:
        raise ValueError(f"No se escribe con letra: {importe}.")
    millones, resto = divmod(pesos, _MILLON)
    los_millones = "" if not millones else "UN MILLÓN" if millones == 1 else f"{_hasta_un_millon(millones)} MILLONES"
    letra = f"{los_millones} {_hasta_un_millon(resto)}".strip() or "CERO"
    return f"{letra}{' DE' if millones and not resto else ''} {'PESO' if pesos == 1 else 'PESOS'} {centavos:02d}/100 M.N."
