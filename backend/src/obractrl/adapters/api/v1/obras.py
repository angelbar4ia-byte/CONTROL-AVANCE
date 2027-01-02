"""Endpoints de obra.

Spec §11.2 (Proyecto · Obra) · §7.2 · §11.3 workflow A.

Controladores delgados: validan el DTO, delegan en el caso de uso y mapean el
resultado. **Cero lógica de negocio aquí** (§12.11) — las invariantes viven en
`domain.obras.reglas` y la planeación del workflow A en
`domain.obras.generacion`.

Roles (§11.2): `GET /obras` y `GET /obras/{id}` son de todos —RLS acota el
alcance de cada rol (§4)—; el alta, la edición, la generación y el alta masiva
son de **Control de obra**, que es quien tiene "Creador de obra" en su
Configuración (§5.1).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    ActualizarObraDep,
    CrearObraDep,
    CrearObrasEnLoteDep,
    GenerarObraDesdePrototipoDep,
    IniciarObraDep,
    PrepararObraNuevaDep,
    RevertirGeneracionDeObraDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.api.idempotencia import Idempotencia
from obractrl.adapters.repos.obras_sql import RepositorioObrasSQL
from obractrl.application.casos_uso.generar_obra_desde_prototipo import (
    ComandoGenerarObra,
    ObraNoEncontrada,
)
from obractrl.application.casos_uso.gestionar_obra import (
    SIN_CAMBIO,
    ComandoActualizarObra,
    ComandoCrearObra,
    ComandoCrearObrasEnLote,
)
from obractrl.application.casos_uso.gestionar_programacion import (
    ComandoIniciarObra,
    JuntaDeArranque,
)
from obractrl.domain.obras.reglas import Obra
from obractrl.domain.shared.diccionario import EstatusObra, ModoPago, Rol

router = APIRouter(tags=["obras"])

CREADOR_DE_OBRA = Depends(exigir_rol(Rol.CONTROL_OBRA))
"""Alta, edición y generación de obras: Control de obra (§5.1, §11.2)."""

_NO_ENCONTRADA: dict[int | str, dict[str, Any]] = {
    404: {"description": "La obra no existe o está fuera de tu alcance."}
}
"""Los tres endpoints por id devuelven lo mismo cuando RLS no deja ver la obra."""


class CrearObraPeticion(BaseModel):
    """Alta de obra (§11.3 A.1)."""

    cluster_id: UUID
    clave: str = Field(min_length=1, description="CLUSTER + LOTE, p. ej. 'FRESNO 01' (§10.1).")
    prototipo_id: UUID | None = Field(
        default=None,
        description="Obligatorio salvo en urbanización (`es_urba`), §7.2.",
    )
    residente_id: UUID | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    m2: Decimal | None = None
    es_urba: bool = False


class CrearObrasEnLotePeticion(BaseModel):
    """Alta masiva (§11.2 `POST /obras/bulk`). O entran todas o no entra ninguna."""

    obras: list[CrearObraPeticion] = Field(min_length=1)


class ActualizarObraPeticion(BaseModel):
    """Edición parcial (§11.2 `PATCH /obras/{id}`).

    El `estatus` no se edita por aquí: lo deriva el avance y lo cierra el
    cierre de obra final (§6, §11.3 D). `cluster_id` tampoco: mover una obra
    de cluster la saca de su proyecto y con eso de su alcance.
    """

    clave: str | None = Field(default=None, min_length=1)
    residente_id: UUID | None = Field(
        default=None, description="Manda `null` para liberar la obra."
    )
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    m2: Decimal | None = None


class GenerarObraPeticion(BaseModel):
    """Workflow A (§11.3 A.2)."""

    modo_pago: ModoPago = Field(
        default=ModoPago.DESTAJO,
        description="Cómo se pagan las actividades generadas (§6).",
    )


class IniciarObraPeticion(BaseModel):
    """La junta de arranque (WORKFLOWS.md §8.1, D-537)."""

    fecha: date | None = Field(
        default=None,
        description=(
            "Día de la junta de arranque; sin él, hoy. Es el arranque del "
            "cronograma: si no es el planeado, el programa se recorre completo."
        ),
    )


class ObraRespuesta(BaseModel):
    id: UUID
    cluster_id: UUID
    prototipo_id: UUID | None
    clave: str
    residente_id: UUID | None
    estatus: str
    fecha_inicio: date | None
    fecha_fin: date | None
    avance_pct: Decimal
    m2: Decimal | None
    es_urba: bool

    @classmethod
    def desde_dominio(cls, obra_id: UUID, obra: Obra) -> ObraRespuesta:
        return cls(
            id=obra_id,
            cluster_id=UUID(obra.cluster_id),
            prototipo_id=UUID(obra.prototipo_id) if obra.prototipo_id else None,
            clave=str(obra.clave),
            residente_id=UUID(obra.residente_id) if obra.residente_id else None,
            estatus=obra.estatus.value,
            fecha_inicio=obra.fecha_inicio,
            fecha_fin=obra.fecha_fin,
            avance_pct=obra.avance.pct,
            m2=obra.m2,
            es_urba=obra.es_urba,
        )

    @classmethod
    def desde_fila(cls, fila: dict) -> ObraRespuesta:
        return cls(
            id=fila["id"],
            cluster_id=fila["cluster_id"],
            prototipo_id=fila["prototipo_id"],
            clave=fila["clave"],
            residente_id=fila["residente_id"],
            estatus=fila["estatus"],
            fecha_inicio=fila["fecha_inicio"],
            fecha_fin=fila["fecha_fin"],
            avance_pct=fila["avance_pct"],
            m2=fila["m2"],
            es_urba=fila["es_urba"],
        )


class ObraCreadaRespuesta(ObraRespuesta):
    """La obra recién creada y lo que se hizo por ella: sus partidas se generan solas (D-626)."""

    actividades_generadas: int = Field(default=0, description="Partidas que se generaron del prototipo al crear la obra.")
    motivo_sin_generar: str | None = Field(
        default=None, description="Por qué no se generaron (la obra se creó igual): sin árbol, o falta un costo vigente."
    )


class FechaConservadaRespuesta(BaseModel):
    """Una actividad que no sigue a la obra: su fecha cambia con una reprogramación."""

    actividad_id: UUID
    descripcion: str | None
    nivel_descripcion: str | None
    etapa_descripcion: str | None
    contratista: str | None
    motivo: str = Field(description="`asignada` a un contratista · `iniciada`: ya empezó.")
    fecha_inicio: date | None = Field(
        description="La capturada, que se queda. Vacía = solo tiene capturado el término."
    )
    fecha_termino: date | None
    inicio_con_la_obra: date | None = Field(
        description="La que le tocaría si siguiera a la obra."
    )
    termino_con_la_obra: date | None
    antes_de_la_junta: bool = Field(description="Empezaría antes de que arranque la obra.")


class ProgramaRecorridoRespuesta(BaseModel):
    """Qué le hace la junta de arranque al programa de la obra."""

    arranque_anterior: date | None = Field(
        description=(
            "El que tenía la obra. Vacío = no tenía, y sin él no hay desde dónde recorrer "
            "las fechas capturadas: se quedan como están."
        )
    )
    dias: int = Field(
        description="Días laborables que se recorre el programa; negativo si se adelanta."
    )
    recorridas: int = Field(description="Cuántas actividades cambian de fecha.")
    conservan: list[FechaConservadaRespuesta]
    esperan: int = Field(
        description=(
            "Cuántas van detrás de una que conserva su fecha y no se mueven: se recorren "
            "cuando esa se reprograme."
        )
    )

    @classmethod
    def desde_dominio(cls, junta: JuntaDeArranque) -> ProgramaRecorridoRespuesta:
        conservan = []
        for c in junta.programa.conservan:
            fila = junta.actividades[c.actividad_id]
            conservan.append(
                FechaConservadaRespuesta(
                    actividad_id=UUID(c.actividad_id),
                    descripcion=fila["descripcion"],
                    nivel_descripcion=fila["nivel_descripcion"],
                    etapa_descripcion=fila["etapa_descripcion"],
                    contratista=fila["contratista_nombre"],
                    motivo=c.motivo.value,
                    fecha_inicio=c.fecha_inicio,
                    fecha_termino=c.fecha_termino,
                    inicio_con_la_obra=c.inicio_con_la_obra,
                    termino_con_la_obra=c.termino_con_la_obra,
                    antes_de_la_junta=c.antes_del_arranque,
                )
            )
        return cls(
            arranque_anterior=junta.arranque_anterior,
            dias=junta.programa.dias,
            recorridas=len(junta.programa.recorridas),
            conservan=conservan,
            esperan=len(junta.programa.esperan),
        )


class ObraIniciadaRespuesta(ObraRespuesta):
    """La obra ya iniciada y cómo se recorrió su programa."""

    programa: ProgramaRecorridoRespuesta


class ObraGeneradaRespuesta(BaseModel):
    """Resultado del workflow A: qué se creó y sobre qué programa (§11.3 A)."""

    obra_id: UUID
    programa_obra_id: UUID
    n_actividades: int


@router.get(
    "/obras",
    response_model=list[ObraRespuesta],
    summary="Obras dentro del alcance del rol",
)
async def listar_obras(
    sesion: SesionRLS,
    proyecto_id: Annotated[UUID | None, Query(description="Acota al proyecto.")] = None,
    cluster_id: Annotated[UUID | None, Query(description="Acota al cluster.")] = None,
    residente_id: Annotated[
        UUID | None, Query(description="Obras de un residente (§4).")
    ] = None,
    prototipo_id: Annotated[
        UUID | None,
        Query(description="Obras construidas con el mismo modelo de casa (§7.2)."),
    ] = None,
    estatus: Annotated[
        EstatusObra | None, Query(description="Filtra por estatus de obra (§8.2).")
    ] = None,
) -> list[ObraRespuesta]:
    """Todos los roles, cada uno con su alcance (§4).

    Lectura simple sin orquestación de dominio —como `GET /cierres`
    (`adapters/api/v1/cierres.py`)— así que consulta el repo directo: RLS ya
    acota el alcance (§12.4).
    """
    filas = await RepositorioObrasSQL(sesion).listar(
        proyecto_id=proyecto_id,
        cluster_id=cluster_id,
        residente_id=residente_id,
        prototipo_id=prototipo_id,
        estatus=estatus.value if estatus else None,
    )
    return [ObraRespuesta.desde_fila(fila) for fila in filas]


@router.get(
    "/obras/{obra_id}",
    response_model=ObraRespuesta,
    summary="Detalle de una obra",
    responses=_NO_ENCONTRADA,
)
async def obtener_obra(obra_id: UUID, sesion: SesionRLS) -> ObraRespuesta:
    """Todos los roles, por alcance (§11.2)."""
    fila = await RepositorioObrasSQL(sesion).obtener(obra_id)
    if fila is None:
        # RLS hace indistinguible "no existe" de "no la puedes ver" (§12.4):
        # el 404 sale del manejador de `ObraNoEncontrada` en `main.py`.
        raise ObraNoEncontrada(f"Obra {obra_id} no encontrada en tu alcance.")
    return ObraRespuesta.desde_fila(fila)


@router.post(
    "/obras",
    response_model=ObraCreadaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Alta de obra",
    dependencies=[CREADOR_DE_OBRA],
    responses={422: {"description": "Datos de obra inválidos (§7.2)."}},
)
async def crear_obra(
    peticion: CrearObraPeticion, caso_uso: CrearObraDep, preparar: PrepararObraNuevaDep
) -> ObraCreadaRespuesta:
    """Control de obra crea la obra (cluster, prototipo, residente) (§11.3 A.1)."""
    creada = await caso_uso.ejecutar(
        ComandoCrearObra(
            cluster_id=peticion.cluster_id,
            clave=peticion.clave,
            prototipo_id=peticion.prototipo_id,
            residente_id=peticion.residente_id,
            fecha_inicio=peticion.fecha_inicio,
            fecha_fin=peticion.fecha_fin,
            m2=peticion.m2,
            es_urba=peticion.es_urba,
        )
    )
    hecho = await preparar.ejecutar(creada.id, "prototipo")
    return ObraCreadaRespuesta(**ObraRespuesta.desde_dominio(creada.id, creada.obra).model_dump(), **hecho)


@router.post(
    "/obras/bulk",
    response_model=list[ObraCreadaRespuesta],
    status_code=status.HTTP_201_CREATED,
    summary="Alta masiva de obras",
    dependencies=[CREADOR_DE_OBRA, Idempotencia],
    responses={422: {"description": "Alguna obra del lote es inválida (§7.2)."}},
)
async def crear_obras_en_lote(
    peticion: CrearObrasEnLotePeticion, caso_uso: CrearObrasEnLoteDep, preparar: PrepararObraNuevaDep
) -> list[ObraCreadaRespuesta]:
    """Da de alta el lote completo en una transacción (§11.2)."""
    creadas = await caso_uso.ejecutar(
        ComandoCrearObrasEnLote(
            obras=[
                ComandoCrearObra(
                    cluster_id=una.cluster_id,
                    clave=una.clave,
                    prototipo_id=una.prototipo_id,
                    residente_id=una.residente_id,
                    fecha_inicio=una.fecha_inicio,
                    fecha_fin=una.fecha_fin,
                    m2=una.m2,
                    es_urba=una.es_urba,
                )
                for una in peticion.obras
            ]
        )
    )
    respuesta = []
    for obra_id, obra in zip(creadas.ids, creadas.obras, strict=True):
        hecho = await preparar.ejecutar(obra_id, "prototipo")
        respuesta.append(ObraCreadaRespuesta(**ObraRespuesta.desde_dominio(obra_id, obra).model_dump(), **hecho))
    return respuesta


@router.patch(
    "/obras/{obra_id}",
    response_model=ObraRespuesta,
    summary="Editar una obra",
    dependencies=[CREADOR_DE_OBRA],
    responses={
        **_NO_ENCONTRADA,
        409: {"description": "La obra está entregada y congelada (§11.3 D)."},
        422: {"description": "Datos de obra inválidos (§7.2)."},
    },
)
async def actualizar_obra(
    obra_id: UUID,
    peticion: ActualizarObraPeticion,
    caso_uso: ActualizarObraDep,
) -> ObraRespuesta:
    """Control de obra edita clave, residente, fechas y superficie (§11.2)."""
    # `exclude_unset` distingue "no mandaron residente_id" de "mándalo a null":
    # sin esa distinción no habría forma de liberar una obra de su residente.
    enviados = peticion.model_dump(exclude_unset=True)
    obra = await caso_uso.ejecutar(
        ComandoActualizarObra(
            obra_id=obra_id,
            clave=peticion.clave,
            residente_id=enviados.get("residente_id", SIN_CAMBIO),
            fecha_inicio=peticion.fecha_inicio,
            fecha_fin=peticion.fecha_fin,
            m2=peticion.m2,
        )
    )
    return ObraRespuesta.desde_dominio(obra_id, obra)


@router.delete(
    "/obras/{obra_id}/actividades",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deshacer la generación: borra actividades y programa",
    dependencies=[CREADOR_DE_OBRA],
    responses={
        **_NO_ENCONTRADA,
        409: {
            "description": (
                "La obra ya tiene ejecución capturada —avance, estimación, "
                "revisión o cierre—: deshacer borraría trabajo real (§11.3 A.2)."
            )
        },
    },
)
async def revertir_generacion(
    obra_id: UUID, caso_uso: RevertirGeneracionDeObraDep
) -> None:
    """Deshace el workflow A y **solo eso**: la obra se queda con su clave, su
    cluster y su prototipo, lista para volver a generarse con otro modo de pago.

    Generar es la única operación que escribe cientos de renglones de un botón,
    con un parámetro que se elige antes de ver el resultado; equivocarse ahí no
    debería costar reiniciar la organización, que era lo único que había.
    """
    await caso_uso.ejecutar(obra_id)


@router.post(
    "/obras/{obra_id}/generar",
    response_model=ObraGeneradaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Generar actividades y programa desde el prototipo",
    dependencies=[CREADOR_DE_OBRA, Idempotencia],
    responses={
        **_NO_ENCONTRADA,
        409: {
            "description": (
                "La obra no se puede generar: es urbanización sin prototipo, "
                "ya tiene actividades, está congelada, o al prototipo le falta "
                "el CPU vigente de algún concepto (§11.3 A.2)."
            )
        },
    },
)
async def generar_obra(
    obra_id: UUID,
    peticion: GenerarObraPeticion,
    caso_uso: GenerarObraDesdePrototipoDep,
) -> ObraGeneradaRespuesta:
    """Workflow A: recorre el árbol del prototipo, crea las actividades con su
    CPU vigente e instancia el `ProgramaObra` (§11.3 A.2)."""
    generada = await caso_uso.ejecutar(
        ComandoGenerarObra(obra_id=obra_id, modo_pago=peticion.modo_pago)
    )
    return ObraGeneradaRespuesta(
        obra_id=generada.obra_id,
        programa_obra_id=generada.programa_obra_id,
        n_actividades=generada.n_actividades,
    )


_DE_LA_JUNTA: dict[int | str, dict[str, Any]] = {
    **_NO_ENCONTRADA,
    409: {"description": "Solo una obra `pendiente` se inicia."},
    422: {"description": "La fecha de la junta es posterior al fin de la obra."},
}


def _comando_de_la_junta(
    obra_id: UUID, peticion: IniciarObraPeticion, ctx: ContextoActual
) -> ComandoIniciarObra:
    return ComandoIniciarObra(
        obra_id=obra_id, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, fecha=peticion.fecha
    )


@router.post(
    "/obras/{obra_id}/iniciar",
    response_model=ObraIniciadaRespuesta,
    summary="Junta de arranque: marcar la obra como iniciada",
    dependencies=[CREADOR_DE_OBRA, Idempotencia],
    responses=_DE_LA_JUNTA,
)
async def iniciar_obra(
    obra_id: UUID,
    peticion: IniciarObraPeticion,
    caso_uso: IniciarObraDep,
    ctx: ContextoActual,
) -> ObraIniciadaRespuesta:
    """Control de obra declara la junta de arranque (`marcar_obra_iniciada`,
    D-537): la obra pasa a `iniciada` y su programa arranca ese día, que es el que
    dispara las fechas contractuales.

    Si no es el planeado, el programa se recorre completo, con sus fechas capturadas.
    Las de las asignadas a un contratista y las que ya empezaron se quedan: cambian con
    una reprogramación. Cada cambio queda en la bitácora del programa."""
    junta = await caso_uso.ejecutar(_comando_de_la_junta(obra_id, peticion, ctx))
    return ObraIniciadaRespuesta(
        **ObraRespuesta.desde_dominio(obra_id, junta.obra).model_dump(),
        programa=ProgramaRecorridoRespuesta.desde_dominio(junta),
    )


@router.post(
    "/obras/{obra_id}/iniciar/previa",
    response_model=ProgramaRecorridoRespuesta,
    summary="Cómo quedaría el programa si la junta de arranque fuera ese día",
    dependencies=[CREADOR_DE_OBRA],
    responses=_DE_LA_JUNTA,
)
async def previa_de_la_junta_de_arranque(
    obra_id: UUID,
    peticion: IniciarObraPeticion,
    caso_uso: IniciarObraDep,
    ctx: ContextoActual,
) -> ProgramaRecorridoRespuesta:
    """El mismo cálculo que `iniciar`, sin escribir nada."""
    return ProgramaRecorridoRespuesta.desde_dominio(
        await caso_uso.simular(_comando_de_la_junta(obra_id, peticion, ctx))
    )
