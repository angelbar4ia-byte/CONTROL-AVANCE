"""El precio por m² de construcción adicional de una obra (S5 de la solicitud de cambio; D-535; migración 0209).

Es lo que el cliente paga por cada m² de una ampliación, IVA incluido, y a veces se pacta más barato. Con él se cotiza de
**referencia** una ampliación que pidió el cliente; no cobra ni factura. Manda el pactado de la obra; sin él, el configurable
de la organización (`cotizacion_precio_m2`); sin él, el de lista (17,000). Lo fijan Control de obra y Costos; los demás
roles que ven la obra lo leen. Controlador delgado.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import PrecioM2DeLaObraDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.application.casos_uso.ampliacion_de_obra import ComandoFijarPrecioM2
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["precio-m2-de-la-obra"])

FIJA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.COSTOS))
CONSULTA = Depends(
    exigir_rol(Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)
)


class PrecioM2Peticion(BaseModel):
    precio_m2: Decimal = Field(gt=0, description="Pesos por m², IVA incluido.")
    nota: str | None = Field(default=None, max_length=300, description="Con quién y cómo se pactó.")


class PrecioM2Respuesta(BaseModel):
    obra_id: UUID
    precio_m2: Decimal = Field(description="El que vale hoy para cotizar de referencia una ampliación de esta obra.")
    origen: Literal["pactado", "organizacion", "lista"] = Field(
        description="`pactado` (de esta obra), `organizacion` (el configurable) o `lista` (el de lista, 17,000)."
    )
    nota: str | None = None
    fijado_por: UUID | None = None
    actualizado_en: datetime | None = None


@router.get(
    "/obras/{obra_id}/precio-m2",
    response_model=PrecioM2Respuesta,
    summary="El precio por m² de la obra",
    dependencies=[CONSULTA],
    responses={404: {"description": "La obra no existe o está fuera de tu alcance."}},
)
async def ver_precio_m2(obra_id: UUID, caso_uso: PrecioM2DeLaObraDep) -> PrecioM2Respuesta:
    return PrecioM2Respuesta(**await caso_uso.ver(obra_id))


@router.put(
    "/obras/{obra_id}/precio-m2",
    response_model=PrecioM2Respuesta,
    summary="Fijar el precio por m² pactado de la obra",
    dependencies=[FIJA],
    responses={404: {"description": "La obra no existe o está fuera de tu alcance."}},
)
async def fijar_precio_m2(
    obra_id: UUID, peticion: PrecioM2Peticion, ctx: ContextoActual, caso_uso: PrecioM2DeLaObraDep
) -> PrecioM2Respuesta:
    """Solo Control de obra y Costos. No cobra ni factura: es la referencia con la que se cotiza una ampliación del cliente."""
    return PrecioM2Respuesta(
        **await caso_uso.fijar(
            ComandoFijarPrecioM2(
                obra_id=obra_id,
                precio_m2=peticion.precio_m2,
                nota=peticion.nota,
                usuario_id=ctx.usuario_id,
                rol=Rol(ctx.rol),
            )
        )
    )


@router.delete(
    "/obras/{obra_id}/precio-m2",
    response_model=PrecioM2Respuesta,
    summary="Quitar el precio pactado: la obra vuelve al de la organización",
    dependencies=[FIJA],
    responses={404: {"description": "La obra no existe o está fuera de tu alcance."}},
)
async def quitar_precio_m2(
    obra_id: UUID, ctx: ContextoActual, caso_uso: PrecioM2DeLaObraDep
) -> PrecioM2Respuesta:
    return PrecioM2Respuesta(
        **await caso_uso.fijar(
            ComandoFijarPrecioM2(
                obra_id=obra_id, precio_m2=None, nota=None, usuario_id=ctx.usuario_id, rol=Rol(ctx.rol)
            )
        )
    )
