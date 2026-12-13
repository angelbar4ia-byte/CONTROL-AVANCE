"""Versiones de prototipo por cantidades (fase 4.2 del reordenamiento del Cuantificador, D-659 §5; migración 0185).

La versión de un prototipo es una **copia completa e inmutable** de sus cantidades (árbol, espacios base y cotas por nivel; no diferencias) y **cambia por cantidades**:
la primera es «1.0», al publicar con cantidades distintas nace «1.1», «1.2»… Los **precios** tienen su propio eje (la versión del catálogo) y no viajan aquí.

La obra guarda de qué versión salió y **queda en ella**: no hereda lo que el prototipo cambie después (espacios incluidos) salvo que Control de obra la actualice a mano.
Lo que cambia a las casas ya asignadas lo decide la base (`app.obra_actualizar_version`); este módulo fija lo que no depende de ella:

- quién publica y quién actualiza una casa (solo Control de obra);
- la nota de la versión (texto limpio, hasta 500 caracteres);
- las cotas por nivel del prototipo (las mismas reglas que las del nivel de obra);
- cuántas versiones le lleva de atraso una casa a la vigente;
- el resumen de diferencias entre dos versiones (cuánto sube, baja, nace o se quita), para mostrarlo antes de actualizar.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.niveles_de_obra import validar_nivel_de_obra
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "ROLES_QUE_PUBLICAN",
    "ErrorDeVersionDePrototipo",
    "estado_de_la_version_de_la_obra",
    "exigir_que_publica",
    "limpiar_nota",
    "resumen_de_diferencias",
    "validar_cota_de_prototipo",
]

ROLES_QUE_PUBLICAN: tuple[str, ...] = ("control_obra",)
LARGO_MAXIMO_DE_LA_NOTA = 500


class ErrorDeVersionDePrototipo(ErrorDeCuantificacion):
    """Una versión de prototipo, una cota o un permiso que no valen."""


def exigir_que_publica(rol: str) -> None:
    if rol not in ROLES_QUE_PUBLICAN:
        raise ErrorDeVersionDePrototipo("Solo Control de obra publica versiones de un prototipo y actualiza las casas a otra versión.")


def limpiar_nota(nota: str | None) -> str | None:
    """La nota sin espacios sobrantes; vacía = sin nota; más de 500 caracteres no vale."""
    if nota is None:
        return None
    limpia = " ".join(nota.split())
    if len(limpia) > LARGO_MAXIMO_DE_LA_NOTA:
        raise ErrorDeVersionDePrototipo(f"La nota de la versión admite hasta {LARGO_MAXIMO_DE_LA_NOTA} caracteres.")
    return limpia or None


def validar_cota_de_prototipo(
    *, tipo: str, numero_de_nivel: int | None, cota_piso_m: Any = None, altura_entrepiso_m: Any = None, espesor_losa_m: Any = None
) -> dict[str, Any]:
    """Las cotas de un nivel del prototipo, con las mismas reglas del nivel de obra (cimentación = 0, plantas desde 1, entrepiso mayor que el espesor de la losa)."""
    return validar_nivel_de_obra(
        tipo=tipo,
        numero_de_nivel=numero_de_nivel,
        cota_piso_m=cota_piso_m,
        altura_entrepiso_m=altura_entrepiso_m,
        espesor_losa_m=espesor_losa_m,
    )


def estado_de_la_version_de_la_obra(numero_de_la_obra: int | None, numero_vigente: int | None) -> dict[str, Any]:
    """Cuánto le falta a la casa para la versión vigente. Sin versión (obra sin prototipo) o ya en la vigente: no está desfasada."""
    if numero_de_la_obra is None or numero_vigente is None:
        return {"desfasada": False, "versiones_atras": 0}
    atras = max(numero_vigente - numero_de_la_obra, 0)
    return {"desfasada": atras > 0, "versiones_atras": atras}


def _num(v: Any) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal(0)


def resumen_de_diferencias(diferencias: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    """Cuenta lo que cambió entre dos versiones: partidas nuevas, quitadas y con otra cantidad (sube/baja y por cuánto), otros cambios del árbol, espacios y niveles.

    Solo cuentan las partidas (nodos de tipo «concepto») en las cantidades; las ramas (nivel, etapa, agrupador) nuevas o quitadas se cuentan aparte."""
    nodos = diferencias.get("nodos", [])
    partidas = [n for n in nodos if n.get("tipo") == "concepto"]
    sube = [n for n in partidas if n["cambio"] == "cantidad" and _num(n.get("ahora")) > _num(n.get("antes"))]
    baja = [n for n in partidas if n["cambio"] == "cantidad" and _num(n.get("ahora")) < _num(n.get("antes"))]
    espacios = diferencias.get("espacios", [])
    niveles = diferencias.get("niveles", [])
    resumen = {
        "partidas_nuevas": sum(1 for n in partidas if n["cambio"] == "nuevo"),
        "partidas_quitadas": sum(1 for n in partidas if n["cambio"] == "quitado"),
        "cantidades_que_suben": len(sube),
        "cantidades_que_bajan": len(baja),
        "otros_cambios_del_arbol": sum(1 for n in nodos if not (n.get("tipo") == "concepto" and n["cambio"] in ("nuevo", "quitado", "cantidad"))),
        "espacios_nuevos": sum(1 for e in espacios if e["cambio"] == "nuevo"),
        "espacios_quitados": sum(1 for e in espacios if e["cambio"] == "quitado"),
        "espacios_cambiados": sum(1 for e in espacios if e["cambio"] == "cambiado"),
        "niveles_con_cambio": len(niveles),
    }
    resumen["hay_cambios"] = any(v for v in resumen.values())
    return resumen
