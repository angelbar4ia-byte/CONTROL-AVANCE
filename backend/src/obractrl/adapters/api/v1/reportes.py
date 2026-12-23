"""Endpoints de reportes: encolar, consultar y descargar.

Spec §11.2 ("`GET /estimaciones/{id}/export` (xlsx, **job**) — (C, SI)";
"**Reportes** — … (job), por alcance · `GET /reportes/{id}` (estado/descarga)")
· §11.3 E.5 · §12.2 (Arq + Redis) · §12.8.

**Por qué encolar y no generar en línea.** El §11.2 marca los dos reportes
como *job*. Generar un `.xlsx` con openpyxl —o peor, un PDF con WeasyPrint— es
CPU pura dentro del event loop: en el plan chico de Render (§12.8) un reporte
grande deja a todos los demás esperando. Encolar devuelve en milisegundos y el
worker (`obractrl/trabajador.py`) hace el trabajo.

**Dos endpoints donde el §11.2 escribe uno.** El spec dice `GET /reportes/{id}`
(estado/descarga). Aquí son `GET /reportes/{id}` —JSON con el estado— y
`GET /reportes/{id}/descargar` —el archivo—. El motivo es de contrato, no de
diseño: un endpoint que a veces responde JSON y a veces binario no se puede
declarar en OpenAPI con un solo `response_model`, y Orval genera los hooks
desde ese esquema (§12.2). El estado trae el enlace de descarga, así que el
cliente sigue el mismo camino que describe el spec.

`GET /estimaciones/{id}/export` **encola**, aunque sea un GET: así lo nombra el
§11.2. No es idempotente en sentido estricto —dos llamadas dejan dos trabajos—
pero tampoco muta nada del dominio: el archivo se genera de lo que ya está en
la base.

## `POST /reportes/{tipo}`: la puerta genérica (Fase 16)

El §11.2 pide, además de los dos reportes que cuelgan de su recurso, uno
**por alcance**: `POST /reportes/{tipo}`. Los tipos, sus roles y sus
parámetros viven en `adapters/export/catalogo.py`, no aquí: agregar un reporte
tiene que ser un renglón de tabla, no una rama más en este archivo.

Las rutas específicas **siguen existiendo** y no se marcan como obsoletas: el
§11.2 las nombra por su nombre y la web ya las usa (§12.12, contrato
aditivo). Lo que agrega el genérico es la única forma de pedir un reporte cuyo
sujeto es el alcance del usuario y no una entidad — `avance` — y una puerta
uniforme para un tablero que pide "el reporte X" sin saber qué recurso hay
detrás.

**`POST /reportes/{tipo}` y `GET /reportes/{id}` comparten jerarquía**, y así
lo escribe el §11.2. En OpenAPI eso son dos *path items* que solo difieren en
el nombre del parámetro; en el ruteo no hay ambigüedad posible porque los
métodos son distintos, y Orval genera los dos hooks sin quejarse. Se deja
igual al spec a propósito: renombrar una de las dos rutas para que el
documento quedara más ortodoxo rompería el contrato que la web ya usa
(§12.12) a cambio de nada que un cliente note.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import ColaDeTrabajosDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.export.catalogo import CATALOGO, TipoDeReporte, tipo_de_reporte
from obractrl.adapters.export.trabajos import EXPORTAR_ESTIMACION_XLSX
from obractrl.domain.shared.diccionario import Rol, TipoInsumo, TipoSemana
from obractrl.infrastructure.jobs.cola import (
    EstadoTrabajo,
    ResultadoTrabajo,
    TrabajoEncolado,
)

router = APIRouter(tags=["reportes"])

BASE_REPORTES = "/reportes"


class TrabajoRespuesta(BaseModel):
    """Identificador con el que se sigue un reporte encolado (§11.2)."""

    id: str = Field(description="Identificador del reporte; se consulta en /reportes/{id}.")
    estatus: str = Field(
        description=(
            "en_cola | en_proceso | listo | fallido. Mientras no sea `listo`, "
            "la descarga responde 409."
        )
    )
    consulta: str = Field(description="Ruta donde consultar el estado.")
    descarga: str = Field(description="Ruta de descarga, válida cuando esté `listo`.")

    @classmethod
    def desde(cls, encolado: TrabajoEncolado) -> TrabajoRespuesta:
        return cls(
            id=encolado.id,
            estatus=encolado.estatus,
            consulta=f"{BASE_REPORTES}/{encolado.id}",
            descarga=f"{BASE_REPORTES}/{encolado.id}/descargar",
        )

    @classmethod
    def desde_resultado(cls, resultado: ResultadoTrabajo) -> TrabajoRespuesta:
        return cls(
            id=resultado.id,
            estatus=resultado.estatus,
            consulta=f"{BASE_REPORTES}/{resultado.id}",
            descarga=f"{BASE_REPORTES}/{resultado.id}/descargar",
        )


class EstadoReporteRespuesta(TrabajoRespuesta):
    """Estado del reporte y, si terminó, cómo se llama el archivo."""

    listo: bool
    nombre_archivo: str | None = None
    content_type: str | None = None
    error: str | None = Field(
        default=None,
        description=(
            "Clase del fallo del worker. El detalle queda en el log del "
            "servidor, no en la respuesta (§12.4)."
        ),
    )

    @classmethod
    def desde_resultado(cls, resultado: ResultadoTrabajo) -> EstadoReporteRespuesta:
        archivo = _archivo_de(resultado)
        return cls(
            id=resultado.id,
            estatus=resultado.estatus,
            consulta=f"{BASE_REPORTES}/{resultado.id}",
            descarga=f"{BASE_REPORTES}/{resultado.id}/descargar",
            listo=resultado.listo,
            nombre_archivo=archivo.get("nombre") if archivo else None,
            content_type=archivo.get("content_type") if archivo else None,
            error=resultado.error,
        )


def _archivo_de(resultado: ResultadoTrabajo) -> dict | None:
    """El `dict` que devolvió el trabajo, si terminó bien.

    Se comprueba la forma en vez de confiar: el resultado viaja deserializado
    desde Redis, y un worker de una versión anterior pudo devolver otra cosa.
    """
    if not resultado.listo or not isinstance(resultado.valor, dict):
        return None
    return resultado.valor if "contenido" in resultado.valor else None


class ParametrosReporte(BaseModel):
    """Lo que puede necesitar un reporte del catálogo.

    Un solo modelo con todo opcional en vez de uno por tipo: el borde valida
    contra `TipoDeReporte.requiere`, que es la lista que de verdad manda, y
    así agregar un reporte no agrega un DTO. Lo que se pierde —que OpenAPI no
    diga *para este tipo, este campo es obligatorio*— se compensa con
    `GET /reportes/tipos`, que publica la tabla.

    **Ningún campo de alcance.** No hay `usuario_id` ni `org_id`: el alcance
    sale del token y lo aplica RLS (§12.4). `proyecto_id` y `cluster_id` son
    foco dentro de lo visible, no permiso.
    """

    obra_id: UUID | None = Field(default=None, description="Para `expediente`.")
    estimacion_id: UUID | None = Field(default=None, description="Para `estimacion`.")
    proyecto_id: UUID | None = Field(
        default=None, description="Acota `avance` a un proyecto visible."
    )
    cluster_id: UUID | None = Field(
        default=None, description="Acota `avance` a un cluster visible."
    )

    # --- `insumos-programados` (§7.3, §7.5) ---
    desde: date | None = Field(
        default=None, description="Primer día del rango. Obligatorio para insumos."
    )
    hasta: date | None = Field(
        default=None, description="Último día del rango. Obligatorio para insumos."
    )
    granularidad: str | None = Field(
        default=None,
        pattern="^(semana|mes)$",
        description="Una columna por semana o por mes; por default, semana.",
    )
    residente_id: UUID | None = Field(
        default=None, description="Acota a las obras de un residente (§4)."
    )
    supervisor_id: UUID | None = Field(
        default=None, description="Acota a las obras de los residentes de un supervisor."
    )
    prototipo_id: UUID | None = Field(
        default=None,
        description="Simula sobre el programa base y el presupuesto del prototipo.",
    )
    n_casas: int | None = Field(
        default=None, ge=1, description="Cuántas casas simular; solo con `prototipo_id`."
    )
    dias_anticipacion: int | None = Field(
        default=None,
        ge=0,
        description="Con cuántos días de anticipación se necesita el material.",
    )
    tipo: list[TipoInsumo] | None = Field(
        default=None, description="Filtra insumos por tipo; sin él, los cuatro."
    )
    tipo_semana: TipoSemana | None = Field(
        default=None, description="Con qué semana se arman las columnas (§3.1)."
    )
    solo_pendiente: bool | None = Field(
        default=None, description="Solo lo que falta por ejecutar a hoy."
    )


class TipoDeReporteRespuesta(BaseModel):
    """Un renglón del catálogo, para que el cliente arme su menú."""

    tipo: str
    descripcion: str
    formato: str
    roles: list[str] = Field(
        description="Vacío = cualquier rol autenticado; el alcance lo pone RLS."
    )
    requiere: list[str]

    @classmethod
    def desde(cls, tipo: TipoDeReporte) -> TipoDeReporteRespuesta:
        return cls(
            tipo=tipo.clave,
            descripcion=tipo.descripcion,
            formato=tipo.formato,
            roles=[rol.value for rol in tipo.roles],
            requiere=list(tipo.requiere),
        )


@router.get(
    f"{BASE_REPORTES}/tipos",
    response_model=list[TipoDeReporteRespuesta],
    summary="Reportes que se pueden pedir",
)
async def tipos_de_reporte() -> list[TipoDeReporteRespuesta]:
    """El catálogo, para que el menú de reportes no sea una lista escrita a
    mano en el front que se desincroniza al agregar el cuarto."""
    return [TipoDeReporteRespuesta.desde(tipo) for tipo in CATALOGO.values()]


@router.post(
    f"{BASE_REPORTES}/{{tipo}}",
    response_model=TrabajoRespuesta,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Encolar un reporte por alcance (§11.2)",
    responses={
        403: {"description": "Tu rol no puede pedir este reporte."},
        404: {"description": "No existe un reporte con ese tipo."},
        422: {"description": "Falta un parámetro que ese tipo exige."},
        503: {"description": "La cola de trabajos no está disponible (§12.8)."},
    },
)
async def encolar_reporte(
    tipo: str,
    peticion: ParametrosReporte,
    ctx: ContextoActual,
    cola: ColaDeTrabajosDep,
) -> TrabajoRespuesta:
    """Encola el reporte del catálogo y devuelve su identificador.

    El orden de las validaciones importa: primero **existe**, luego **puedes**,
    luego **está completo**. Al revés, un 422 por parámetro faltante le
    confirmaría a alguien sin permiso que ese tipo de reporte existe.

    El rol se comprueba aquí y no con `exigir_rol` porque depende del `{tipo}`
    de la ruta, que la dependencia no ve. El 403 es el mismo que produciría la
    ruta específica equivalente — el genérico no es un rodeo para saltarse una
    guarda.
    """
    definicion = tipo_de_reporte(tipo)

    if not definicion.permite(ctx.rol):
        permitidos = ", ".join(sorted(rol.value for rol in definicion.roles))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"El rol {ctx.rol!r} no puede pedir el reporte '{tipo}'. "
                f"Roles permitidos: {permitidos}."
            ),
        )

    argumentos = peticion.model_dump(exclude_none=True)
    faltantes = [campo for campo in definicion.requiere if campo not in argumentos]
    if faltantes:
        raise HTTPException(
            # 422 literal y no `status.HTTP_422_UNPROCESSABLE_ENTITY`: esa
            # constante está deprecada en la versión de Starlette que fija
            # `constraints.txt` y su reemplazo no existe en versiones
            # anteriores. El número no se va a mover.
            status_code=422,
            detail=(
                f"El reporte '{tipo}' exige {', '.join(faltantes)}."
            ),
        )

    encolado = await cola.encolar(
        definicion.trabajo,
        org_id=str(ctx.org_id),
        usuario_id=str(ctx.usuario_id),
        rol=ctx.rol,
        # Solo lo que ese trabajo entiende: mandarle `estimacion_id` al job de
        # avance sería un `TypeError` dentro del worker, o sea un reporte
        # `fallido` sin explicación para quien lo pidió.
        **{
            campo: _a_payload(valor)
            for campo, valor in argumentos.items()
            if campo in _PARAMETROS_ACEPTADOS[tipo]
        },
    )
    return TrabajoRespuesta.desde(encolado)


def _a_payload(valor: object) -> object:
    """Deja el argumento listo para viajar a Redis como JSON.

    `UUID` y `date` no son serializables y van como texto; **un número se
    queda número**. Antes se convertía todo con `str()` porque todos los
    parámetros eran ids, y el primero que no lo fue —`n_casas`— habría llegado
    al worker como `"40"` para reventar al multiplicarlo por una cantidad. La
    firma del trabajo dice `int` y esto es lo que la hace cierta.
    """
    if isinstance(valor, UUID | date | StrEnum):
        return str(valor)
    if isinstance(valor, list):
        return [_a_payload(v) for v in valor]
    return valor


_PARAMETROS_ACEPTADOS: dict[str, frozenset[str]] = {
    "avance": frozenset({"proyecto_id", "cluster_id"}),
    "estimacion": frozenset({"estimacion_id"}),
    "expediente": frozenset({"obra_id"}),
    "insumos-programados": frozenset(
        {
            "desde",
            "hasta",
            "granularidad",
            "obra_id",
            "residente_id",
            "supervisor_id",
            "prototipo_id",
            "n_casas",
            "dias_anticipacion",
            "tipo",
            "tipo_semana",
            "solo_pendiente",
        }
    ),
}
"""Qué argumentos acepta el job de cada tipo.

Va aquí y no en el catálogo porque es la firma de la función del worker, no
una propiedad del reporte: `requiere` dice qué **exige** el tipo, esto dice
qué **entiende** su trabajo. Coinciden hoy salvo en `avance`, cuyos dos
parámetros son opcionales."""


@router.get(
    "/estimaciones/{estimacion_id}/export",
    response_model=TrabajoRespuesta,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Exportar una estimación a Excel (job)",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE))],
    responses={
        503: {"description": "La cola de trabajos no está disponible (§12.8)."},
    },
)
async def exportar_estimacion(
    estimacion_id: UUID, ctx: ContextoActual, cola: ColaDeTrabajosDep
) -> TrabajoRespuesta:
    """Encola el `.xlsx` de la estimación (§11.2, roles C y SI).

    La estimación **no se lee aquí**: si no existe o está fuera del alcance,
    el trabajo falla en el worker con el mismo `EstimacionNoEncontrada` y el
    estado sale `fallido`. Comprobarlo antes solo duplicaría la consulta —y
    el alcance del worker es el mismo, porque el contexto RLS viaja con el
    trabajo (`adapters/export/trabajos.py`).
    """
    encolado = await cola.encolar(
        EXPORTAR_ESTIMACION_XLSX,
        org_id=str(ctx.org_id),
        usuario_id=str(ctx.usuario_id),
        rol=ctx.rol,
        estimacion_id=str(estimacion_id),
    )
    return TrabajoRespuesta.desde(encolado)


@router.get(
    f"{BASE_REPORTES}/{{reporte_id}}",
    response_model=EstadoReporteRespuesta,
    summary="Estado de un reporte encolado",
    responses={
        404: {"description": "El reporte no existe o su resultado ya expiró."},
        503: {"description": "La cola de trabajos no está disponible (§12.8)."},
    },
)
async def estado_de_reporte(
    reporte_id: str, cola: ColaDeTrabajosDep
) -> EstadoReporteRespuesta:
    """§11.2 `GET /reportes/{id}` (estado). La descarga va aparte; ver el
    encabezado del módulo."""
    return EstadoReporteRespuesta.desde_resultado(await cola.consultar(reporte_id))


@router.get(
    f"{BASE_REPORTES}/{{reporte_id}}/descargar",
    summary="Descargar un reporte terminado",
    response_class=Response,
    responses={
        200: {"description": "El archivo generado (.xlsx o .pdf)."},
        404: {"description": "El reporte no existe o su resultado ya expiró."},
        409: {"description": "El reporte todavía no está listo, o falló."},
        503: {"description": "La cola de trabajos no está disponible (§12.8)."},
    },
)
async def descargar_reporte(reporte_id: str, cola: ColaDeTrabajosDep) -> Response:
    """§11.2 `GET /reportes/{id}` (descarga)."""
    resultado = await cola.consultar(reporte_id)
    archivo = _archivo_de(resultado)

    if archivo is None:
        detalle = (
            f"El reporte {reporte_id} falló en el worker ({resultado.error})."
            if resultado.estatus == EstadoTrabajo.FALLIDO
            else f"El reporte {reporte_id} todavía no está listo ({resultado.estatus})."
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detalle)

    nombre = str(archivo.get("nombre") or f"{reporte_id}.bin")
    return Response(
        content=archivo["contenido"],
        media_type=str(archivo.get("content_type") or "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
