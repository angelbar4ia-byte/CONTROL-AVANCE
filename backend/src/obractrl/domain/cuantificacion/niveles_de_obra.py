"""Nivel de obra (fase 1.1 del reordenamiento, D-659 §10): el nivel del catálogo en una obra, con sus cotas.

El nivel manda: guarda la cota de su piso, su altura de entrepiso (piso a piso) y el espesor de su losa; de ahí sale la **altura libre** (entrepiso menos
espesor), la que toma un muro bajo losa. Las **zonas** resuelven los desniveles dentro de un nivel (un entrepiso de 4.20 junto a uno de 3.00) y, cuando
cuelgan de la losa, ganan sobre el nivel (``zonas_de_losa.elegir_altura``); aquí solo se decide lo que el nivel aporta cuando no hay zona.

Numeración (usuario, §16): **cimentación = 0**, plantas 1, 2, 3… (PB = 1) y **azotea = última planta + 1**.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "NUMERO_DE_CIMENTACION",
    "NUMERO_MAXIMO_DE_NIVEL",
    "TIPOS_DE_NIVEL",
    "UBICACIONES_SIN_LOSA",
    "ErrorDeNivelDeObra",
    "NivelDeObra",
    "altura_de_nivel_para",
    "altura_libre",
    "numero_de_azotea",
    "validar_nivel_de_obra",
]

TIPOS_DE_NIVEL = ("cimentacion", "planta", "azotea")
NUMERO_DE_CIMENTACION = 0
NUMERO_MAXIMO_DE_NIVEL = 100
UBICACIONES_SIN_LOSA = ("barda", "pretil")
"""Un muro de barda o de pretil no tiene losa arriba: su altura la da el artefacto, no el nivel."""
_MILIMETRO = Decimal("0.001")


class ErrorDeNivelDeObra(ErrorDeCuantificacion):
    """Un dato de un nivel de obra que no vale."""


@dataclass(frozen=True)
class NivelDeObra:
    tipo: str
    cota_piso_m: Decimal | None = None
    altura_entrepiso_m: Decimal | None = None
    espesor_losa_m: Decimal | None = None

    @property
    def altura_libre_m(self) -> Decimal | None:
        return altura_libre(self.altura_entrepiso_m, self.espesor_losa_m)


def altura_libre(altura_entrepiso_m: Decimal | None, espesor_losa_m: Decimal | None) -> Decimal | None:
    """De piso a lecho bajo de la losa: el entrepiso menos el espesor. Solo existe con los dos capturados (no se inventa un espesor)."""
    if altura_entrepiso_m is None or espesor_losa_m is None:
        return None
    return (altura_entrepiso_m - espesor_losa_m).quantize(_MILIMETRO, ROUND_HALF_UP)


def altura_de_nivel_para(nivel: NivelDeObra | None, ubicacion: str | None) -> Decimal | None:
    """La altura que el nivel da a un muro, o ``None`` si no aplica: sin nivel, sin cotas capturadas, un nivel que no es planta (la cimentación y la azotea no
    tienen losa arriba del muro) o un muro de barda o pretil (lo da el artefacto)."""
    if nivel is None or nivel.tipo != "planta" or ubicacion in UBICACIONES_SIN_LOSA:
        return None
    libre = nivel.altura_libre_m
    return libre if libre is not None and libre > 0 else None


def numero_de_azotea(numeros_de_plantas: Iterable[int | None]) -> int | None:
    """El número de la azotea: la última planta + 1 (``None`` si no hay ninguna planta con número)."""
    conocidos = [n for n in numeros_de_plantas if n is not None]
    return max(conocidos) + 1 if conocidos else None


def _cota(valor: Any, nombre: str, minimo: Decimal, maximo: Decimal, *, abierto: bool) -> Decimal | None:
    if valor is None:
        return None
    try:
        d = Decimal(str(valor))
    except (InvalidOperation, ValueError) as exc:
        raise ErrorDeNivelDeObra(f"{nombre} tiene que ser un número.") from exc
    if not d.is_finite() or d < minimo or d > maximo or (abierto and d == minimo):
        raise ErrorDeNivelDeObra(
            f"{nombre} va de {'más de ' if abierto else ''}{minimo} a {maximo} m."
        )
    return d.quantize(_MILIMETRO, ROUND_HALF_UP)


def validar_nivel_de_obra(
    *,
    tipo: str,
    numero_de_nivel: int | None,
    numeros_de_plantas: Iterable[int | None] = (),
    cota_piso_m: Any = None,
    altura_entrepiso_m: Any = None,
    espesor_losa_m: Any = None,
) -> dict[str, Any]:
    """Valida el alta o el cambio de un nivel de obra y devuelve los datos limpios (cotas a milímetro).

    ``numero_de_nivel`` es el efectivo del nivel del catálogo; ``numeros_de_plantas`` los de las demás plantas de la obra (para la azotea):
    * cimentación: el número tiene que ser 0;
    * planta: de 1 en adelante (o sin número explícito, que no se adivina);
    * azotea: el número es obligatorio y mayor que el de toda planta de la obra (último + 1).
    """
    if tipo not in TIPOS_DE_NIVEL:
        raise ErrorDeNivelDeObra("El tipo de nivel es «cimentacion», «planta» o «azotea».")
    if tipo == "cimentacion" and numero_de_nivel != NUMERO_DE_CIMENTACION:
        raise ErrorDeNivelDeObra("La cimentación es el nivel 0: fija el número de nivel del catálogo en 0 antes.")
    if tipo == "planta" and numero_de_nivel is not None and not 1 <= numero_de_nivel < NUMERO_MAXIMO_DE_NIVEL:
        raise ErrorDeNivelDeObra("Una planta lleva un número de nivel de 1 (PB) en adelante; la cimentación es 0 y la azotea es la última planta + 1.")
    if tipo == "azotea":
        if numero_de_nivel is None:
            raise ErrorDeNivelDeObra("La azotea es la última planta + 1: fija su número de nivel del catálogo.")
        ultima = max((n for n in numeros_de_plantas if n is not None), default=None)
        if ultima is not None and numero_de_nivel <= ultima:
            raise ErrorDeNivelDeObra(f"La azotea es la última planta + 1: su número de nivel tiene que ser mayor que {ultima}.")
        if numero_de_nivel <= 1:
            raise ErrorDeNivelDeObra("La azotea va después de la planta baja: su número de nivel es 2 o más.")
    cota = _cota(cota_piso_m, "La cota del piso", Decimal(-30), Decimal(100), abierto=False)
    entrepiso = _cota(altura_entrepiso_m, "La altura de entrepiso", Decimal(0), Decimal(30), abierto=True)
    espesor = _cota(espesor_losa_m, "El espesor de la losa", Decimal(0), Decimal(3), abierto=True)
    if entrepiso is not None and espesor is not None and espesor >= entrepiso:
        raise ErrorDeNivelDeObra("El espesor de la losa tiene que ser menor que la altura de entrepiso (si no, no queda altura libre).")
    return {"tipo": tipo, "cota_piso_m": cota, "altura_entrepiso_m": entrepiso, "espesor_losa_m": espesor}
