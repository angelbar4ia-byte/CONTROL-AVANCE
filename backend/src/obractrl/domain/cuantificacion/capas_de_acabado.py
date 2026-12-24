"""Las capas de acabado de un muro como datos: el catálogo, la copia que lleva cada cara de un artefacto y el ajuste a mano de un muro (0221, A1e).

Un artefacto lleva en cada cara (``interior`` y ``fachada``) una pila de capas. Cada capa trae sus conceptos del presupuesto por banda de altura
(``desde_m`` a ``hasta_m``; sin ``hasta_m`` no tiene tope) y es una **copia**: cambiar el catálogo no cambia lo guardado. Lo que mide cada capa en
un muro está en ``capas_de_muro``.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "CARAS_DE_CAPA",
    "DIBUJOS_DE_CAPA",
    "LADOS_DE_MURO",
    "ErrorDeCapa",
    "ajuste_de_lado",
    "normalizar_capa_del_catalogo",
    "normalizar_capas_del_artefacto",
    "normalizar_lista_de_capas",
]

CARAS_DE_CAPA: tuple[str, ...] = ("interior", "fachada")
DIBUJOS_DE_CAPA: tuple[str, ...] = ("repello", "fina", "pintura", "piedra", "azulejo", "otro")
LADOS_DE_MURO: tuple[str, ...] = ("a", "b")
"""``a``: la cara a la izquierda del sentido de dibujo del muro; ``b``: la de la derecha."""
_MAXIMO_DE_CAPAS = 12
_MAXIMO_DE_CONCEPTOS = 12


class ErrorDeCapa(ErrorDeCuantificacion):
    """Una capa, o el ajuste de un muro, que no vale."""


def _nombre(valor: Any) -> str:
    nombre = " ".join(str(valor or "").split())
    if not 1 <= len(nombre) <= 60:
        raise ErrorDeCapa("El nombre de la capa lleva entre 1 y 60 caracteres.")
    return nombre


def _dibujo(valor: Any) -> str:
    dibujo = str(valor or "otro")
    if dibujo not in DIBUJOS_DE_CAPA:
        raise ErrorDeCapa(f"El dibujo de la capa es {', '.join(DIBUJOS_DE_CAPA)} (no «{dibujo}»).")
    return dibujo


def _metros(valor: Any, que: str) -> Decimal:
    try:
        d = Decimal(str(valor))
    except InvalidOperation as e:
        raise ErrorDeCapa(f"{que} tiene que ser un número.") from e
    if not d.is_finite() or not 0 <= d <= 100:
        raise ErrorDeCapa(f"{que} va de 0 a 100 m.")
    return d.quantize(Decimal("0.001"))


def _banda(concepto: Mapping[str, Any]) -> tuple[Decimal, Decimal | None]:
    desde = _metros(concepto.get("desde_m") or 0, "El «desde» de la banda")
    hasta = None if concepto.get("hasta_m") is None else _metros(concepto["hasta_m"], "El «hasta» de la banda")
    if hasta is not None and hasta <= desde:
        raise ErrorDeCapa("La banda va de un «desde» a un «hasta» mayor.")
    return desde, hasta


def _concepto(entrada: Mapping[str, Any], claves: Mapping[str, str] | None) -> dict[str, Any]:
    ident = str(entrada.get("concepto_id") or "")
    if not ident:
        raise ErrorDeCapa("Cada concepto de una capa lleva su concepto del presupuesto.")
    if claves is not None and ident not in claves:
        raise ErrorDeCapa("Un concepto de la capa no está en el catálogo de tu organización.")
    clave = claves[ident] if claves is not None else str(entrada.get("clave") or "")
    desde, hasta = _banda(entrada)
    return {"concepto_id": ident, "clave": clave, "desde_m": str(desde), "hasta_m": None if hasta is None else str(hasta)}


def _exigir_sin_repetidos(conceptos: Sequence[Mapping[str, Any]], nombre: str, vistos: list[tuple[str, Decimal, Decimal | None, str]]) -> None:
    """En una misma cara un concepto no está dos veces en bandas que se traslapan (ni dentro de una capa ni entre dos): el mismo m² se cobraría
    dos veces. ``vistos`` junta lo que ya lleva la cara y recibe lo de esta capa."""
    for c in conceptos:
        desde, hasta = _banda(c)
        for concepto_id, d, h, capa in vistos:
            if concepto_id == c["concepto_id"] and (hasta is None or d < hasta) and (h is None or desde < h):
                raise ErrorDeCapa(f"{c['clave'] or 'El concepto'} ya está en la capa {capa} de esta cara.")
        vistos.append((c["concepto_id"], desde, hasta, nombre))


def normalizar_capa_del_catalogo(entrada: Mapping[str, Any], claves: Mapping[str, str]) -> dict[str, Any]:
    """Una capa del catálogo: nombre, dibujo (solo para la vista), si sigue bajo azulejo, orden y sus conceptos por cara y banda."""
    conceptos = []
    for i, c in enumerate(entrada.get("conceptos") or []):
        cara = str(c.get("cara") or "")
        if cara not in CARAS_DE_CAPA:
            raise ErrorDeCapa(f"La cara de un concepto es {' o '.join(CARAS_DE_CAPA)} (no «{cara}»).")
        limpio = _concepto(c, claves)
        conceptos.append({**limpio, "cara": cara, "orden": i})
    nombre = _nombre(entrada.get("nombre"))
    for cara in CARAS_DE_CAPA:
        _exigir_sin_repetidos([c for c in conceptos if c["cara"] == cara], nombre, [])
    return {
        "nombre": nombre,
        "dibujo": _dibujo(entrada.get("dibujo")),
        "sigue_bajo_azulejo": bool(entrada.get("sigue_bajo_azulejo")),
        "orden": int(entrada.get("orden") or 0),
        "activa": bool(entrada.get("activa", True)),
        "conceptos": conceptos,
    }


def normalizar_lista_de_capas(
    capas: Sequence[Mapping[str, Any]],
    *,
    cara: str,
    catalogo: Mapping[str, Mapping[str, Any]] | None = None,
    claves: Mapping[str, str] | None = None,
    usados: set[str] | None = None,
) -> list[dict[str, Any]]:
    """La pila de capas de una cara, completa y revisada.

    Lo que una capa no trae (nombre, dibujo, si sigue bajo azulejo, conceptos) se **copia** de la capa del catálogo que nombra (``capa_id``):
    los conceptos, los de esa ``cara``. Lo que sí trae se respeta tal cual, así que volver a mandar una capa guardada no la cambia. Cada capa
    queda con un ``uid`` propio. En la cara no se repite una capa del catálogo ni un concepto en bandas que se traslapan. ``claves`` (id → clave del concepto) comprueba que el concepto exista."""
    if len(capas) > _MAXIMO_DE_CAPAS:
        raise ErrorDeCapa(f"Una cara lleva a lo más {_MAXIMO_DE_CAPAS} capas.")
    usados = set() if usados is None else usados
    dados = {str(c["uid"]) for c in capas if c.get("uid")}
    salida: list[dict[str, Any]] = []
    siguiente = 1
    del_catalogo: set[str] = set()
    vistos: list[tuple[str, Decimal, Decimal | None, str]] = []
    for capa in capas:
        capa_id = str(capa["capa_id"]) if capa.get("capa_id") else None
        origen = (catalogo or {}).get(capa_id or "")
        if capa.get("conceptos") is None:
            if origen is None:
                raise ErrorDeCapa("La capa no está en el catálogo de acabados: elige una o di sus conceptos.")
            conceptos = [c for c in origen["conceptos"] if c["cara"] == cara]
            if not conceptos:
                raise ErrorDeCapa(f"La capa «{origen['nombre']}» no tiene conceptos para la cara {cara}.")
        else:
            conceptos = list(capa["conceptos"])
        if len(conceptos) > _MAXIMO_DE_CONCEPTOS:
            raise ErrorDeCapa(f"Una capa lleva a lo más {_MAXIMO_DE_CONCEPTOS} conceptos.")
        uid = str(capa.get("uid") or "")
        if not uid or uid in usados:
            while f"c{siguiente}" in usados or f"c{siguiente}" in dados:
                siguiente += 1
            uid = f"c{siguiente}"
        if len(uid) > 40 or ":" in uid:
            raise ErrorDeCapa("El identificador de la capa lleva hasta 40 caracteres, sin «:».")
        usados.add(uid)
        nombre = _nombre(capa.get("nombre") or (origen or {}).get("nombre"))
        if capa_id is not None:
            if capa_id in del_catalogo:
                raise ErrorDeCapa(f"La capa {nombre} ya está en esta cara.")
            del_catalogo.add(capa_id)
        limpios = [_concepto(c, claves) for c in conceptos]
        _exigir_sin_repetidos(limpios, nombre, vistos)
        sigue = capa.get("sigue_bajo_azulejo")
        if sigue is None:
            sigue = bool(origen and origen.get("sigue_bajo_azulejo"))
        salida.append(
            {
                "uid": uid,
                "capa_id": capa_id,
                "nombre": nombre,
                "dibujo": _dibujo(capa.get("dibujo") or (origen or {}).get("dibujo")),
                "sigue_bajo_azulejo": bool(sigue),
                "conceptos": limpios,
            }
        )
    return salida


def normalizar_capas_del_artefacto(
    capas: Mapping[str, Any] | None,
    *,
    catalogo: Mapping[str, Mapping[str, Any]] | None = None,
    claves: Mapping[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]] | None:
    """``{"interior": [...], "fachada": [...]}``; ``None`` (o sin ninguna capa) = el artefacto no lleva acabados y no cuenta ninguno."""
    if capas is None:
        return None
    usados: set[str] = set()
    salida = {cara: normalizar_lista_de_capas(capas.get(cara) or [], cara=cara, catalogo=catalogo, claves=claves, usados=usados) for cara in CARAS_DE_CAPA}
    return salida if any(salida.values()) else None


def ajuste_de_lado(
    actual: Mapping[str, Any] | None, *, lado: str, cambios: Mapping[str, Any]
) -> dict[str, Any] | None:
    """El ajuste a mano de un muro con los ``cambios`` de un lado (``cara`` y/o ``capas``, ya normalizadas; ``None`` = otra vez lo del artefacto).
    Devuelve ``None`` si ningún lado tiene ajuste."""
    if lado not in LADOS_DE_MURO:
        raise ErrorDeCapa("El lado del muro es «a» o «b».")
    if "cara" in cambios and cambios["cara"] not in (None, *CARAS_DE_CAPA):
        raise ErrorDeCapa(f"La cara es {' o '.join(CARAS_DE_CAPA)}.")
    salida = {k: dict((actual or {}).get(k) or {}) for k in LADOS_DE_MURO}
    salida[lado] = {"cara": salida[lado].get("cara"), "capas": salida[lado].get("capas"), "para": salida[lado].get("para"), **cambios}
    # `para` es la cara para la que se eligió la lista a mano: si el lado deja de dar a ella, la lista ya no aplica (`capas_de_muro.capas_que_aplican`).
    limpio = {}
    for k, v in salida.items():
        if v.get("cara") is None and v.get("capas") is None:
            continue
        limpio[k] = {"cara": v.get("cara"), "capas": v.get("capas")}
        if v.get("capas") is not None and v.get("para") is not None:
            limpio[k]["para"] = v["para"]
    return limpio or None
