"""Versiones de concepto por cambio de parámetro (Presupuesto como catálogo guía, fase P2; migración 0205).

Modelo del usuario: el **concepto** es la descripción y utilización de un **elemento** en un presupuesto; el elemento es cómo está compuesto el concepto y
puede tener variaciones o **parámetros**; **cada cambio de parámetro genera una versión nueva del concepto**. Se reutiliza `version_concepto` (0096, D-227):
la versión guarda el elemento y la fotografía de parámetros y materiales que la originaron.

Lo que decide este módulo es puro (sin base de datos):

- `huella_de_parametros`: el hash de lo que distingue una versión de otra (parámetros normalizados y materiales del elemento). Dos cambios que dejan
  lo mismo no crean versión, y deshacer un cambio (volver a 15 cm) crea una versión nueva, no reescribe la vieja: el historial solo crece.
- `decidir_version`: qué hacer ante un cambio del elemento: nada (misma huella), alta inicial + versión nueva (el concepto aún no tenía versiones) o
  versión nueva, que queda «precio por actualizar» en el catálogo global (0223). **No inventa precios** (D-226, D-228): el PU de la versión nueva es el de la anterior; solo cambia al confirmar el cálculo del APU.
- `motivo_de_version`: el texto «seccion_b_cm: 15 → 20».
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.autorizacion_de_elementos import diferencias

__all__ = ["DecisionDeVersion", "decidir_version", "fotografia_del_elemento", "huella_de_parametros", "motivo_de_version"]

MOTIVO_DE_ALTA = "Alta inicial: la receta antes del primer cambio de parámetros del elemento."


def fotografia_del_elemento(tipo: str, parametros: Mapping[str, Any] | None, materiales: Mapping[str, Any] | None) -> dict[str, Any]:
    """Lo que distingue a una versión: el tipo, los parámetros y los materiales del elemento, en una forma estable."""
    return {"tipo": tipo, "parametros": dict(parametros or {}), "materiales": dict(materiales or {})}


def _canonico(valor: Any) -> Any:
    if isinstance(valor, Mapping):
        return {str(k): _canonico(v) for k, v in sorted(valor.items(), key=lambda kv: str(kv[0]))}
    if isinstance(valor, (list, tuple)):
        return [_canonico(v) for v in valor]
    if isinstance(valor, bool) or valor is None or isinstance(valor, str):
        return valor
    if isinstance(valor, (int, float, Decimal)):
        # 15, 15.0 y «15.00» son el mismo parámetro: se comparan por valor, no por cómo se escribió.
        d = Decimal(str(valor)).normalize()
        return format(d, "f")
    return str(valor)


def huella_de_parametros(tipo: str, parametros: Mapping[str, Any] | None, materiales: Mapping[str, Any] | None) -> str:
    """El hash estable (sha256) de la fotografía del elemento."""
    cuerpo = json.dumps(_canonico(fotografia_del_elemento(tipo, parametros, materiales)), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(cuerpo.encode()).hexdigest()


def motivo_de_version(antes: Mapping[str, Any], despues: Mapping[str, Any]) -> str:
    """Qué cambió entre dos fotografías, en palabras («Parámetro seccion_b_cm: 15 → 20»)."""
    cambios = diferencias(
        {"parametros": antes.get("parametros") or {}, "materiales": antes.get("materiales") or {}},
        {"parametros": despues.get("parametros") or {}, "materiales": despues.get("materiales") or {}},
    )
    return "; ".join(cambios) or "Cambio de parámetros del elemento."


@dataclass(frozen=True, slots=True)
class DecisionDeVersion:
    """Las versiones que hay que escribir para un concepto, en orden. Vacía si no hay nada que hacer."""

    nuevas: tuple[dict[str, Any], ...] = ()
    completar: dict[str, Any] | None = None
    """Lo que hay que anotarle a la última versión, que nació de un precio y aún no decía de qué parámetros es."""

    @property
    def crea_versiones(self) -> bool:
        return bool(self.nuevas)


def decidir_version(
    versiones: Sequence[Mapping[str, Any]],
    *,
    antes: Mapping[str, Any],
    despues: Mapping[str, Any],
    pu_inicial: Decimal | None = None,
) -> DecisionDeVersion:
    """Qué versiones de un concepto se escriben cuando su elemento cambia de `antes` a `despues` (fotografías de `fotografia_del_elemento`).

    `versiones` son las que el concepto ya tiene (con `version`, `huella` y `pu`). Sin versiones, primero se da de alta la versión 1 con lo que había
    (`antes`) y luego la 2 con lo nuevo; el PU de la 1 es `pu_inicial` (el del CPU vigente; 0 si no tiene). Cada versión nueva hereda el PU de la anterior.
    """
    huella_antes = huella_de_parametros(antes["tipo"], antes.get("parametros"), antes.get("materiales"))
    huella_despues = huella_de_parametros(despues["tipo"], despues.get("parametros"), despues.get("materiales"))
    if huella_antes == huella_despues:
        return DecisionDeVersion()
    ordenadas = sorted(versiones, key=lambda v: int(v["version"]))
    completar: dict[str, Any] | None = None
    nuevas: list[dict[str, Any]] = []
    if not ordenadas:
        pu = pu_inicial if pu_inicial is not None else Decimal(0)
        nuevas.append(
            {"version": 1, "huella": huella_antes, "parametros": dict(antes), "motivo": MOTIVO_DE_ALTA, "pu": pu, "estado": "retirada"}
        )
        siguiente, pu_heredado = 2, pu
    else:
        ultima = ordenadas[-1]
        if ultima.get("huella") == huella_despues:
            return DecisionDeVersion()
        if ultima.get("huella") is None and ultima.get("id") is not None:
            completar = {"id": ultima["id"], "huella": huella_antes, "parametros": dict(antes), "motivo": MOTIVO_DE_ALTA}
        siguiente, pu_heredado = int(ultima["version"]) + 1, Decimal(str(ultima["pu"]))
    nuevas.append(
        {"version": siguiente, "huella": huella_despues, "parametros": dict(despues), "motivo": motivo_de_version(antes, despues), "pu": pu_heredado,
         "estado": "precio_por_actualizar"}
    )
    return DecisionDeVersion(nuevas=tuple(nuevas), completar=completar)
