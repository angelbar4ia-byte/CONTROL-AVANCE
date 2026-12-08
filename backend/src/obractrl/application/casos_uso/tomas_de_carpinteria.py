"""Lo que pagan el cancel de baño y el domo, escrito en la partida del árbol donde se mide (fase 2.6).

Cada pieza suma, por la función de aportes, **su pieza** (`pza`) al concepto por pieza de su tipo y **sus m²** (ancho × alto; en el domo, ancho × largo) a la matriz de subcontrato por m² de
su tipo: las dos salen de la MISMA pieza. Nada se escribe aquí. Una pieza cuyo concepto aún no se autoriza (o que no está en el árbol de la obra) simplemente no aporta a ese lado; el mismo
comportamiento que el de las ventanas de la fase 2.3. El cancel de baño va en la partida de su espacio; el domo, en la de la losa donde cae (su espacio) o en la de su nivel.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.parametrico import _a_partida
from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    FuenteDeAporte,
    aportes_de_pieza,
)
from obractrl.domain.cuantificacion.carpinteria import (
    area_de_pieza_m2,
    es_unidad_de_m2,
    longitud_de_linea_m,
)
from obractrl.domain.cuantificacion.partidas_de_obra import Contexto, partida_en_capa
from obractrl.domain.cuantificacion.vanos_en_tramo import unidad_de_pieza

__all__ = ["TomasDeCarpinteria"]


class TomasDeCarpinteria:
    def __init__(self, *, carpinteria: Any, parametrico: Any | None) -> None:
        self._repo = carpinteria
        self._parametrico = parametrico

    async def aportes_de_la_obra(self, obra_id: UUID) -> list[Aporte]:
        if self._parametrico is None:
            return []
        piezas: list[tuple[FuenteDeAporte, dict[str, Any], Decimal, str]] = []
        for c in await self._repo.canceles_de_la_obra(obra_id):
            if c["escala_m_por_unidad"] is None:
                continue  # sin escala calibrada no se sabe cuánto mide la línea
            ancho = longitud_de_linea_m((c["x1"], c["y1"]), (c["x2"], c["y2"]), Decimal(str(c["escala_m_por_unidad"])))
            piezas.append((FuenteDeAporte.CANCEL_DE_BANO, c, area_de_pieza_m2(ancho, Decimal(str(c["alto_m"]))), f"El cancel de baño {c['clave']}"))
        for d in await self._repo.domos_de_la_obra(obra_id):
            piezas.append((FuenteDeAporte.DOMO, d, area_de_pieza_m2(Decimal(str(d["ancho_m"])), Decimal(str(d["largo_m"]))), f"El domo {d['clave']}"))
        if not piezas:
            return []
        partidas = [_a_partida(f) for f in await self._parametrico.partidas(obra_id)]
        salida: list[Aporte] = []
        for fuente, f, m2, nombre in piezas:
            concepto_ok = f["concepto_id"] is not None and unidad_de_pieza(f.get("concepto_unidad"))
            subcontrato_ok = f.get("subcontrato_id") is not None and es_unidad_de_m2(f.get("subcontrato_unidad"))
            if not concepto_ok and not subcontrato_ok:
                continue
            concepto_id = UUID(str(f["concepto_id"])) if concepto_ok else None
            subcontrato_id = UUID(str(f["subcontrato_id"])) if subcontrato_ok else None
            espacio = UUID(str(f["espacio_id"])) if f.get("espacio_id") else None
            nivel = UUID(str(f["nivel_id"])) if f.get("nivel_id") else None
            ctx = Contexto(nivel, None, espacio)
            partida = partida_en_capa(partidas, concepto_id, ctx) if concepto_id is not None else None
            partida_sub = partida_en_capa(partidas, subcontrato_id, ctx) if subcontrato_id is not None else None
            salida.extend(
                aportes_de_pieza(
                    fuente=fuente, origen_id=UUID(str(f["id"])), nombre=nombre, concepto_id=concepto_id, concepto_clave=str(f["concepto_clave"]) if concepto_ok else None, piezas=1,
                    subcontrato_id=subcontrato_id, subcontrato_clave=str(f["subcontrato_clave"]) if subcontrato_ok else None, m2=m2,
                    partida_id=partida.id if partida is not None else None, partida_de_subcontrato_id=partida_sub.id if partida_sub is not None else None, espacio_id=espacio, nivel_id=nivel,
                )
            )
        return salida
