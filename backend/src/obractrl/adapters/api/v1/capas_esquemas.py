"""Los esquemas de una capa de acabado que comparten el catálogo, el artefacto y el muro (0224)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

CaraDeCapa = Literal["interior", "fachada"]
DibujoDeCapa = Literal["repello", "fina", "pintura", "piedra", "azulejo", "otro"]


class ConceptoDeCapaPeticion(BaseModel):
    concepto_id: UUID
    clave: str | None = Field(default=None, description="La resuelve el servidor; se ignora al guardar.")
    desde_m: Decimal = Field(default=Decimal(0), ge=0, le=100, description="Desde qué alto cuenta (dentro, desde el piso del nivel; fuera, desde la calle).")
    hasta_m: Decimal | None = Field(default=None, gt=0, le=100, description="Hasta qué alto; `null` = sin tope.")


class CapaPeticion(BaseModel):
    """Una capa de una cara. Lo que no se mande se copia de la capa del catálogo (`capa_id`); sus conceptos, los de esa cara."""

    uid: str | None = Field(default=None, max_length=40, description="Identifica la capa dentro del artefacto o del muro; se genera si falta.")
    capa_id: UUID | None = Field(default=None, description="La capa del catálogo de la que se copia.")
    nombre: str | None = Field(default=None, max_length=60)
    dibujo: DibujoDeCapa | None = Field(default=None, description="Solo para la vista.")
    sigue_bajo_azulejo: bool | None = Field(default=None, description="Si también va donde hay azulejo o recubrimiento (el repello sí).")
    conceptos: list[ConceptoDeCapaPeticion] | None = Field(default=None, max_length=12)


class ConceptoDeCapaGuardado(BaseModel):
    concepto_id: UUID
    clave: str
    desde_m: Decimal
    hasta_m: Decimal | None


class CapaGuardada(BaseModel):
    """La copia de una capa que lleva un artefacto o un muro: cambiar el catálogo no la cambia."""

    uid: str
    capa_id: UUID | None
    nombre: str
    dibujo: DibujoDeCapa
    sigue_bajo_azulejo: bool
    conceptos: list[ConceptoDeCapaGuardado]


class CapasDelArtefactoPeticion(BaseModel):
    """En una cara no se repite una capa del catálogo ni un mismo concepto en bandas que se traslapen."""

    interior: list[CapaPeticion] = Field(default_factory=list, max_length=12)
    fachada: list[CapaPeticion] = Field(default_factory=list, max_length=12)


class CapasDelArtefacto(BaseModel):
    interior: list[CapaGuardada]
    fachada: list[CapaGuardada]
