"""Una sola cuenta de lo que sube cada castillo de la red y del nivel al que pertenece (D-662). La usan las tomas (piezas, metros y acero del rastro), la tabla del panel del muro y los
avisos: ninguna lo calcula por su cuenta. Las reglas están en `domain.cuantificacion.castillos_por_nivel`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import altura_del_muro
from obractrl.application.lecturas_recordadas import leer_de_una_vez
from obractrl.domain.cuantificacion.castillos_por_nivel import (
    UbicacionDeCastillo,
    alto_en,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    AceroDelNivel,
    NivelDePisoATecho,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["LoQueSube", "lo_que_sube_cada_castillo"]


@dataclass(frozen=True)
class LoQueSube:
    """Lo que sube un castillo, su nivel y dónde se busca su acero. ``alto_m`` es ``None`` si el muro no tiene altura."""

    alto_m: Decimal | None
    nivel: NivelDePisoATecho | None = None
    acero: AceroDelNivel | None = None


async def lo_que_sube_cada_castillo(
    *, castillos: Any, trazos: Any, obra_id: UUID, filas: Sequence[Mapping[str, Any]], plano_id: UUID | None = None
) -> dict[str, LoQueSube]:
    """``castillo_id`` → lo que sube. ``filas`` son los castillos (con ``castillo_id`` o ``id`` y el tramo al que se cargan: ``trazo_id`` o ``cargo_tramo_id``)."""
    if not filas:
        return {}
    ubicaciones: Mapping[str, UbicacionDeCastillo] = await castillos.ubicar(obra_id, plano_id)
    # Los muros donde puede subir un castillo se leen juntos (con la memoria de lectura abierta), antes de preguntar uno por uno.
    await leer_de_una_vez(
        trazos, "leer_muros_de_una_vez",
        [t.trazo_id for u in ubicaciones.values() for t in u.cuentan] + [c for f in filas if (c := f.get("trazo_id") or f.get("cargo_tramo_id"))],
    )
    unicos: dict[str, Decimal | None] = {}
    conversiones: dict[str, dict[str, Any] | None] = {}

    async def alto_unico(trazo_id: str) -> Decimal | None:
        if trazo_id not in unicos:
            try:
                unicos[trazo_id] = Decimal(str(await altura_del_muro(trazos, UUID(trazo_id))))
            except ErrorDeCuantificacion:
                unicos[trazo_id] = None
            conversiones[trazo_id] = await trazos.conversion_de_altura(UUID(trazo_id))
        return unicos[trazo_id]

    salida: dict[str, LoQueSube] = {}
    for f in filas:
        cid = str(f.get("castillo_id") or f["id"])
        cargo = f.get("trazo_id") or f.get("cargo_tramo_id")
        u = ubicaciones.get(cid)
        # Sin lugar conocido (no se pudo ubicar el punto) cuenta como siempre: el alto del muro al que se carga.
        tramos = [(t.trazo_id, t.posicion_m) for t in u.cuentan] if u is not None and u.cuentan else ([(str(cargo), 0.0)] if cargo else [])
        altos: list[Decimal] = []
        for trazo_id, posicion in tramos:
            base = await alto_unico(trazo_id)
            if base is not None:
                altos.append(alto_en(conversiones[trazo_id], posicion, base))
        salida[cid] = LoQueSube(max(altos) if altos else None, u.nivel if u else None, u.acero if u else None)
    return salida
