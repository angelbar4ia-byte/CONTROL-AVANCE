"""Endpoints de la ingeniería para compras de una solicitud de cambio (S4, D-660).

Al autorizar una solicitud se calcula la ingeniería de **lo adicional**: la lista de
insumos y la requisición por proveedor (borrador, con folio por obra). Aquí se **lee**,
se **recalcula** y se **exporta a CSV o Excel** (el puente hacia el ERP externo, S6). Nada de
esto escribe en un ERP.

Controlador delgado (§12.11): las reglas viven en `domain.obras.ingenieria_de_solicitud`
y el cálculo en `application.casos_uso.ingenieria_de_solicitud`.

## Quién ve y quién calcula

Ven **Control de obra**, **Super intendente** y **Costos** (los roles que existen; no hay
un rol «Compras» en el código todavía). Recalculan Control de obra y el Super intendente,
que son quienes autorizan. RLS acota las obras y repite el rol (migración 0208).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    ConsultarIngenieriaDep,
    FijarProveedorDeInsumoDep,
    RecalcularIngenieriaDep,
)
from obractrl.adapters.api.dependencias import exigir_rol
from obractrl.adapters.export.csv_ingenieria import (
    CABECERA_INSUMOS,
    CABECERA_REQUISICIONES,
    CONTENT_TYPE_CSV,
    filas_de_insumos,
    filas_de_requisiciones,
    insumos_a_csv,
    nombre_base,
    nombre_de_archivo,
    requisiciones_a_csv,
)
from obractrl.adapters.export.entrega_erp import CONTENT_TYPE_XLSX, a_xlsx_de_filas
from obractrl.application.casos_uso.ingenieria_de_solicitud import (
    IngenieriaDeSolicitud,
    SolicitudSinIngenieria,
)
from obractrl.domain.obras.ingenieria_de_solicitud import folio_legible
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["ingenieria-de-solicitud"])

VE = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS))
CALCULA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE))


class InsumoAdicionalRespuesta(BaseModel):
    linea_id: UUID
    insumo_id: UUID | None = None
    insumo_clave: str
    descripcion: str
    unidad: str | None = None
    tipo: str = Field(description="`material`, `mano_obra`, `equipo`…")
    proveedor: str = Field(default="", description="Vacío = sin proveedor.")
    cantidad_adicional: Decimal = Field(description="El delta de la línea (lo que se agrega).")
    cantidad_por_unidad: Decimal = Field(description="Consumo por unidad del concepto.")
    cantidad: Decimal = Field(description="Lo que hace falta de este insumo para el delta.")
    costo_unitario: Decimal
    importe: Decimal
    orden: int = Field(default=0, description="Posición de la línea en la solicitud, desde 0.")


class RenglonDeRequisicionRespuesta(BaseModel):
    insumo_id: UUID | None = None
    insumo_clave: str
    descripcion: str
    unidad: str | None = None
    cantidad: Decimal
    costo_unitario: Decimal
    importe: Decimal


class RequisicionRespuesta(BaseModel):
    id: UUID
    folio: int
    folio_texto: str = Field(description="`REQ-0007`: el folio es por obra.")
    proveedor: str = Field(description="Vacío = grupo «sin proveedor».")
    estatus: str = Field(description="`borrador` o `anulada` (una línea dejó de estar autorizada).")
    orden_cambio: str | None = None
    importe: Decimal
    renglones: list[RenglonDeRequisicionRespuesta]


class LineaSinInsumosRespuesta(BaseModel):
    linea_id: UUID
    motivo: str = Field(
        description=(
            "`fuera_de_catalogo` (solo concepto e importe), `sin_composicion` (el concepto aún no tiene APU), "
            "`sin_cantidad` (lo pedido cabía en el techo) o `sin_delta` (autorizada antes de S4)."
        )
    )
    descripcion: str | None = None
    concepto_clave: str | None = None
    unidad: str | None = None
    cantidad_adicional: Decimal
    importe: Decimal = Field(description="Cantidad × precio de Control; solo fuera de catálogo.")


class IngenieriaDeSolicitudRespuesta(BaseModel):
    solicitud_id: UUID
    obra_id: UUID
    obra_clave: str
    estatus: str
    orden_cambio: str | None = None
    insumos: list[InsumoAdicionalRespuesta]
    requisiciones: list[RequisicionRespuesta]
    lineas_sin_insumos: list[LineaSinInsumosRespuesta]
    importe_insumos: Decimal = Field(description="Suma de los insumos de lo adicional.")
    importe_fuera_de_catalogo: Decimal = Field(
        description="Importe de lo fuera de catálogo, que no tiene insumos."
    )


class ProveedorPeticion(BaseModel):
    proveedor_sugerido: str | None = Field(
        default=None,
        max_length=200,
        description="El proveedor al que se pide este insumo; vacío o nulo lo quita.",
    )


class ProveedorRespuesta(BaseModel):
    insumo_id: UUID
    proveedor_sugerido: str | None = None
    actualizado_en: datetime


def _a_respuesta(ing: IngenieriaDeSolicitud) -> IngenieriaDeSolicitudRespuesta:
    requisiciones = [
        RequisicionRespuesta(
            id=r["id"],
            folio=r["folio"],
            folio_texto=folio_legible(int(r["folio"])),
            proveedor=r["proveedor"],
            estatus=r["estatus"],
            orden_cambio=r.get("orden_cambio"),
            importe=sum((Decimal(str(x["importe"])) for x in r["renglones"]), Decimal(0)),
            renglones=[RenglonDeRequisicionRespuesta(**x) for x in r["renglones"]],
        )
        for r in ing.requisiciones
    ]
    return IngenieriaDeSolicitudRespuesta(
        solicitud_id=ing.solicitud_id,
        obra_id=ing.obra_id,
        obra_clave=ing.obra_clave,
        estatus=ing.estatus,
        orden_cambio=ing.orden_cambio,
        insumos=[InsumoAdicionalRespuesta(**i) for i in ing.insumos],
        requisiciones=requisiciones,
        lineas_sin_insumos=[LineaSinInsumosRespuesta(**s) for s in ing.lineas_sin_insumos],
        importe_insumos=sum((Decimal(str(i["importe"])) for i in ing.insumos), Decimal(0)),
        importe_fuera_de_catalogo=sum(
            (Decimal(str(s["importe"])) for s in ing.lineas_sin_insumos), Decimal(0)
        ),
    )


def _no_existe(error: SolicitudSinIngenieria) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))


@router.get(
    "/solicitudes-cambio/{solicitud_id}/ingenieria",
    response_model=IngenieriaDeSolicitudRespuesta,
    summary="Ingeniería para compras de lo adicional de una solicitud",
    dependencies=[VE],
    responses={404: {"description": "No existe o está fuera de tu alcance (§12.4)."}},
)
async def ingenieria_de_la_solicitud(
    solicitud_id: UUID, caso_uso: ConsultarIngenieriaDep
) -> IngenieriaDeSolicitudRespuesta:
    """La lista de insumos del delta autorizado y la requisición por proveedor."""
    try:
        return _a_respuesta(await caso_uso.ejecutar(solicitud_id))
    except SolicitudSinIngenieria as error:
        raise _no_existe(error) from error


@router.post(
    "/solicitudes-cambio/{solicitud_id}/ingenieria/recalcular",
    response_model=IngenieriaDeSolicitudRespuesta,
    summary="Recalcular la ingeniería para compras",
    dependencies=[CALCULA],
    responses={404: {"description": "No existe, no la ves o aún no se resuelve."}},
)
async def recalcular_ingenieria(
    solicitud_id: UUID,
    recalcular: RecalcularIngenieriaDep,
    consultar: ConsultarIngenieriaDep,
) -> IngenieriaDeSolicitudRespuesta:
    """Vuelve a calcular con las líneas autorizadas **hoy** y el catálogo de hoy.

    Idempotente: reemplaza la lista y conserva los folios. Si una línea dejó de estar
    autorizada, sus insumos salen y una requisición sin materiales queda `anulada`.
    """
    try:
        await recalcular.ejecutar(solicitud_id)
        return _a_respuesta(await consultar.ejecutar(solicitud_id))
    except SolicitudSinIngenieria as error:
        raise _no_existe(error) from error


@router.get(
    "/solicitudes-cambio/{solicitud_id}/ingenieria/insumos.csv",
    summary="Lista de insumos de lo adicional (CSV)",
    dependencies=[VE],
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV de insumos"}},
)
async def insumos_en_csv(solicitud_id: UUID, caso_uso: ConsultarIngenieriaDep) -> Response:
    """Un renglón por insumo y línea; el puente hacia el ERP externo (S6)."""
    try:
        ing = await caso_uso.ejecutar(solicitud_id)
    except SolicitudSinIngenieria as error:
        raise _no_existe(error) from error
    cuerpo = insumos_a_csv(
        obra=ing.obra_clave,
        solicitud_id=str(ing.solicitud_id),
        orden_cambio=ing.orden_cambio,
        insumos=ing.insumos,
    )
    return _csv(cuerpo, nombre_de_archivo(ing.obra_clave, "insumos", str(ing.solicitud_id)))


@router.get(
    "/solicitudes-cambio/{solicitud_id}/ingenieria/requisiciones.csv",
    summary="Requisiciones por proveedor (CSV)",
    dependencies=[VE],
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV de requisiciones"}},
)
async def requisiciones_en_csv(
    solicitud_id: UUID, caso_uso: ConsultarIngenieriaDep
) -> Response:
    """Un renglón por insumo de cada requisición vigente (las anuladas no salen)."""
    try:
        ing = await caso_uso.ejecutar(solicitud_id)
    except SolicitudSinIngenieria as error:
        raise _no_existe(error) from error
    cuerpo = requisiciones_a_csv(
        obra=ing.obra_clave,
        solicitud_id=str(ing.solicitud_id),
        orden_cambio=ing.orden_cambio,
        requisiciones=ing.requisiciones,
    )
    return _csv(
        cuerpo, nombre_de_archivo(ing.obra_clave, "requisiciones", str(ing.solicitud_id))
    )


@router.get(
    "/solicitudes-cambio/{solicitud_id}/ingenieria/ingenieria.xlsx",
    summary="Ingeniería para compras de lo adicional (Excel)",
    dependencies=[VE],
    response_class=Response,
    responses={
        200: {
            "content": {CONTENT_TYPE_XLSX: {}},
            "description": "Un libro con las hojas «Insumos» y «Requisiciones»",
        }
    },
)
async def ingenieria_en_excel(solicitud_id: UUID, caso_uso: ConsultarIngenieriaDep) -> Response:
    """Un solo archivo con la lista de insumos y las requisiciones vigentes. Las mismas filas
    que los dos CSV; la lista de compras es solo descarga (no hay catálogo de proveedores ni
    rol de Compras todavía)."""
    try:
        ing = await caso_uso.ejecutar(solicitud_id)
    except SolicitudSinIngenieria as error:
        raise _no_existe(error) from error
    comunes = {
        "obra": ing.obra_clave,
        "solicitud_id": str(ing.solicitud_id),
        "orden_cambio": ing.orden_cambio,
    }
    cuerpo = a_xlsx_de_filas(
        {
            "Insumos": (CABECERA_INSUMOS, filas_de_insumos(insumos=ing.insumos, **comunes)),
            "Requisiciones": (
                CABECERA_REQUISICIONES,
                filas_de_requisiciones(requisiciones=ing.requisiciones, **comunes),
            ),
        }
    )
    nombre = nombre_base(ing.obra_clave, "compras", str(ing.solicitud_id)) + ".xlsx"
    return Response(
        content=cuerpo,
        media_type=CONTENT_TYPE_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


def _csv(cuerpo: str, nombre: str) -> Response:
    return Response(
        content=cuerpo.encode("utf-8"),
        media_type=CONTENT_TYPE_CSV,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.put(
    "/insumos/{insumo_id}/proveedor-sugerido",
    response_model=ProveedorRespuesta,
    summary="Fijar el proveedor sugerido de un insumo",
    dependencies=[CALCULA],
    responses={404: {"description": "No existe o no tienes permiso sobre el catálogo."}},
)
async def fijar_proveedor_sugerido(
    insumo_id: UUID,
    peticion: ProveedorPeticion,
    caso_uso: FijarProveedorDeInsumoDep,
) -> ProveedorRespuesta:
    """Agrupa las requisiciones futuras. Lo ya calculado cambia al recalcular, no solo."""
    texto = " ".join((peticion.proveedor_sugerido or "").split()) or None
    if not await caso_uso.ejecutar(insumo_id, texto):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"El insumo {insumo_id} no existe o no puedes editarlo.",
        )
    return ProveedorRespuesta(
        insumo_id=insumo_id, proveedor_sugerido=texto, actualizado_en=datetime.now().astimezone()
    )


__all__ = ["router"]
