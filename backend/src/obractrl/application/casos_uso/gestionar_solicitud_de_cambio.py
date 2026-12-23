"""Casos de uso de la solicitud de cambio (SOV de obra, D-557 a D-559, D-660).

El residente solicita; Control de obra autoriza o rechaza. **Autorizar abre un
control de cambio por cada tipo de línea y los resuelve con
`ResolverControlDeCambio`** en la misma transacción: el efecto es el de siempre
(subir `cant_autorizada`, dar de alta, sustituir) y no se reescribe. Si uno de
los controles falla, ninguno queda aplicado ni la solicitud queda autorizada.

Rechazar solo cierra la solicitud con su nota: no abre controles ni toca la obra.

## Autorización parcial (S2.5)

Control decide **cada línea**. Solo las autorizadas abren control de cambio; las
rechazadas quedan con su nota y sin efecto en la obra. El estatus de la solicitud
**sale de las líneas**: todas autorizadas, todas rechazadas o `parcial`. Causa,
impacto y orden de cambio son de la solicitud (una resolución cubre todas las
líneas autorizadas) y se exigen cuando hay algo autorizado. En lo fuera de
catálogo, Control fija el precio al autorizar la línea.

## Ampliación (S5)

Una línea `ampliacion` no abre control de cambio ni toca cantidades: al autorizarla se da de alta el **nivel o la etapa
nueva** de la misma obra (`DarDeAltaAmpliaciones`, en esta misma transacción) y, si la causa es la petición nueva del
cliente, la línea guarda su cotización de referencia al precio por m². Rechazarla no crea nada. Autorizar es de Control
de obra; el Super intendente puede rechazarla. Autorizar dos veces no duplica: la solicitud ya resuelta se rechaza con
404 y la línea que ya dio de alta su nivel o su etapa no lo repite.

## Ingeniería para compras (S4)

Al autorizar alguna línea se calcula la ingeniería de **lo adicional** (insumos y
requisición por proveedor en borrador) en la misma transacción; ver
`ingenieria_de_solicitud`. El delta de cada línea se congela con el techo de antes de
autorizar.

`autorizada` del comando es la decisión por defecto de las líneas que no se
nombran: así el camino de S1 (todo o nada) sigue siendo el mismo.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.ampliacion_de_obra import DarDeAltaAmpliaciones
from obractrl.application.casos_uso.gestionar_control_cambio import (
    ComandoResolverCambio,
    ControlDeCambioNoResoluble,
    ResolverControlDeCambio,
)
from obractrl.application.eventos import (
    PublicadorEventos,
    SolicitudDeCambioEnviada,
    SolicitudDeCambioResuelta,
)
from obractrl.domain.cuantificacion.solicitud_en_plano import total_pedido
from obractrl.domain.obras.ampliacion_de_obra import (
    es_ampliacion,
    exigir_que_pueda_ampliar,
)
from obractrl.domain.obras.control_cambio import ErrorDeControlDeCambio, TipoControlCambio
from obractrl.domain.obras.solicitud_de_cambio import (
    DecisionDeLinea,
    EstatusSolicitudCambio,
    LineaDeSolicitud,
    SolicitudDeCambioDeObra,
    agrupar_por_tipo,
    estatus_de_la_solicitud,
    exigir_que_resuelva,
    validar_decisiones,
    validar_resolucion_por_lineas,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "ComandoResolverSolicitud",
    "ComandoSolicitarCambioDeObra",
    "ResolverSolicitudDeCambio",
    "SolicitarCambioDeObra",
    "SolicitudNoResoluble",
]


class SolicitudNoResoluble(ControlDeCambioNoResoluble):
    """La solicitud no existe, está fuera de alcance, o ya se resolvió."""


@dataclass(frozen=True, slots=True)
class ComandoSolicitarCambioDeObra:
    obra_id: UUID
    motivo: str
    lineas: tuple[LineaDeSolicitud, ...]
    usuario_id: UUID
    rol: Rol
    nivel_id: UUID | None = None
    etapa_id: UUID | None = None
    causa_propuesta: str | None = None


@dataclass(frozen=True, slots=True)
class ComandoResolverSolicitud:
    solicitud_id: UUID
    usuario_id: UUID
    rol: Rol
    autorizada: bool
    causa: str | None = None
    impacto: str | None = None
    orden_cambio: str | None = None
    nota: str | None = None
    descuenta_ejecutado: bool = False
    lineas: tuple[DecisionDeLinea, ...] = ()
    """La decisión de cada línea; las que no se nombran toman `autorizada`."""


class SolicitarCambioDeObra:
    """`POST /obras/{id}/solicitudes-cambio` — el residente pide."""

    def __init__(
        self, *, solicitudes, uow, eventos: PublicadorEventos | None = None
    ) -> None:
        self._solicitudes = solicitudes
        self._uow = uow
        self._eventos = eventos

    async def ejecutar(self, cmd: ComandoSolicitarCambioDeObra) -> UUID:
        solicitud = SolicitudDeCambioDeObra.crear(
            obra_id=str(cmd.obra_id),
            motivo=cmd.motivo,
            lineas=cmd.lineas,
            rol=cmd.rol,
            nivel_id=str(cmd.nivel_id) if cmd.nivel_id else None,
            etapa_id=str(cmd.etapa_id) if cmd.etapa_id else None,
            causa_propuesta=cmd.causa_propuesta,
        )
        for ln in solicitud.lineas:
            if ln.ampliacion_nivel_id and not await self._solicitudes.nivel_existe(UUID(ln.ampliacion_nivel_id)):
                raise ErrorDeControlDeCambio(
                    "El nivel del que cuelga la etapa no existe o está fuera de tu alcance.",
                    campo="ampliacion_nivel_id",
                )
        async with self._uow:
            solicitud_id = await self._solicitudes.crear(
                {
                    "obra_id": cmd.obra_id,
                    "nivel_id": solicitud.nivel_id,
                    "etapa_id": solicitud.etapa_id,
                    "motivo": solicitud.motivo,
                    "causa_propuesta": (
                        str(solicitud.causa_propuesta)
                        if solicitud.causa_propuesta
                        else None
                    ),
                    "solicitado_por": cmd.usuario_id,
                    "lineas": [
                        {
                            "tipo": str(ln.tipo),
                            "actividad_id": ln.actividad_id,
                            "concepto_id": ln.concepto_id,
                            "descripcion": ln.descripcion,
                            "cantidad": ln.cantidad,
                            "unidad_id": ln.unidad_id,
                            "precio_unitario": ln.precio_unitario,
                            "sustituye_a": ln.sustituye_a,
                            "justificacion": ln.justificacion.strip(),
                            "adjunto_url": ln.adjunto_url,
                            "ampliacion_tipo": ln.ampliacion_tipo,
                            "ampliacion_nivel_id": ln.ampliacion_nivel_id,
                        }
                        for ln in solicitud.lineas
                    ],
                }
            )
            await self._uow.commit()
        if self._eventos is not None:
            await self._eventos.publicar(
                SolicitudDeCambioEnviada(
                    obra_id=cmd.obra_id, solicitud_id=solicitud_id, usuario_id=cmd.usuario_id
                )
            )
        return solicitud_id


class ResolverSolicitudDeCambio:
    """`POST /solicitudes-cambio/{id}/resolver` — Control decide."""

    def __init__(
        self, *, solicitudes, controles, resolver_control, ampliaciones, uow, ingenieria=None,
        eventos: PublicadorEventos | None = None,
    ) -> None:
        self._eventos = eventos
        self._solicitudes = solicitudes
        self._ingenieria = ingenieria
        self._controles = controles
        self._resolver_control: ResolverControlDeCambio = resolver_control
        self._ampliaciones: DarDeAltaAmpliaciones = ampliaciones
        self._uow = uow

    async def ejecutar(self, cmd: ComandoResolverSolicitud) -> dict[str, Any]:
        solicitud = await self._solicitudes.obtener(cmd.solicitud_id)
        if solicitud is None:
            raise SolicitudNoResoluble(
                f"La solicitud {cmd.solicitud_id} no existe o está fuera de tu "
                f"alcance."
            )
        if str(solicitud["estatus"]) == "borrador":
            raise SolicitudNoResoluble(
                f"La solicitud {cmd.solicitud_id} aún es un borrador: el residente no la ha enviado."
            )
        lineas = await self._solicitudes.lineas_de(cmd.solicitud_id)

        # Primero quien no puede resolver (rol), luego lo que falta en cada línea y,
        # al final, lo del encabezado.
        exigir_que_resuelva(cmd.rol)
        decisiones = validar_decisiones(
            lineas,
            por_defecto=cmd.autorizada,
            nota_general=cmd.nota,
            decisiones=cmd.lineas,
        )
        estatus = estatus_de_la_solicitud(decisiones)
        hay_autorizadas = estatus is not EstatusSolicitudCambio.RECHAZADA
        resolucion = validar_resolucion_por_lineas(
            rol=cmd.rol,
            hay_autorizadas=hay_autorizadas,
            causa=cmd.causa,
            impacto=cmd.impacto,
            orden_cambio=cmd.orden_cambio,
            nota=cmd.nota,
        )
        autorizadas = [d for d in decisiones if d.autorizada]
        ids_de_ampliacion = {str(ln["id"]) for ln in lineas if es_ampliacion(ln)}
        if any(d.linea_id in ids_de_ampliacion for d in autorizadas):
            # Antes de escribir nada: dar de alta un nivel en la obra es de Control de obra.
            exigir_que_pueda_ampliar(cmd.rol)

        efecto: dict[str, Any] = {
            "estatus": str(estatus),
            "controles_abiertos": 0,
            "actividades_afectadas": 0,
            "actividades_creadas": 0,
            "lineas_autorizadas": len(autorizadas),
            "lineas_rechazadas": len(decisiones) - len(autorizadas),
            "niveles_creados": 0,
            "etapas_creadas": 0,
        }
        async with self._uow:
            resuelta = await self._solicitudes.resolver(
                cmd.solicitud_id,
                estatus=str(estatus),
                usuario_id=cmd.usuario_id,
                causa=str(resolucion.causa) if resolucion.causa else None,
                impacto=resolucion.impacto,
                orden_cambio=resolucion.orden_cambio,
                nota=_nota_de_la_solicitud(estatus, resolucion.nota, decisiones),
                descuenta_ejecutado=cmd.descuenta_ejecutado,
            )
            if not resuelta:
                raise SolicitudNoResoluble(
                    f"La solicitud {cmd.solicitud_id} ya estaba resuelta."
                )
            await self._solicitudes.resolver_lineas(
                [
                    {
                        "linea_id": d.linea_id,
                        "autorizada": d.autorizada,
                        "nota": d.nota,
                        "precio_unitario": d.precio_unitario,
                    }
                    for d in decisiones
                ],
                usuario_id=cmd.usuario_id,
            )

            if autorizadas:
                precios = {d.linea_id: d.precio_unitario for d in autorizadas}
                a_aplicar = [
                    {**ln, "precio_unitario": precios[str(ln["id"])]}
                    if precios.get(str(ln["id"])) is not None
                    # Sin precio de Control, lo del catálogo toma el del catálogo: el
                    # estimado del residente es referencia, no precio pactado.
                    else {**ln, "precio_unitario": Decimal(0)}
                    if ln.get("concepto_id")
                    else ln
                    for ln in lineas
                    if str(ln["id"]) in precios and not es_ampliacion(ln)
                ]
                # Las ampliaciones autorizadas dan de alta su nivel o su etapa (no abren control de cambio).
                nuevas = [ln for ln in lineas if str(ln["id"]) in precios and es_ampliacion(ln)]
                if nuevas:
                    alta = await self._ampliaciones.aplicar(
                        obra_id=UUID(str(solicitud["obra_id"])),
                        lineas=nuevas,
                        causa=str(resolucion.causa) if resolucion.causa else None,
                        rol=cmd.rol,
                        usuario_id=cmd.usuario_id,
                    )
                    efecto["niveles_creados"] += alta["niveles_creados"]
                    efecto["etapas_creadas"] += alta["etapas_creadas"]
                a_aplicar = await self._con_el_techo_de_hoy(a_aplicar)
                # S4: el delta se congela con el techo de **antes** de autorizar.
                if self._ingenieria is not None:
                    await self._ingenieria.congelar_deltas(a_aplicar)
                for tipo, grupo in agrupar_por_tipo(a_aplicar):
                    resultado = await self._abrir_y_resolver(
                        solicitud, tipo, grupo, resolucion.orden_cambio, cmd
                    )
                    efecto["controles_abiertos"] += 1
                    efecto["actividades_afectadas"] += resultado["actividades_afectadas"]
                    efecto["actividades_creadas"] += resultado["actividades_creadas"]
                # S4: ingeniería de lo adicional (insumos y requisición en borrador),
                # en la misma transacción: si algo falla, nada queda autorizado.
                if self._ingenieria is not None:
                    await self._ingenieria.recalcular(cmd.solicitud_id)
            await self._uow.commit()
        if self._eventos is not None:
            await self._eventos.publicar(
                SolicitudDeCambioResuelta(
                    obra_id=UUID(str(solicitud["obra_id"])),
                    solicitud_id=cmd.solicitud_id,
                    usuario_id=cmd.usuario_id,
                )
            )
        return efecto

    async def _con_el_techo_de_hoy(self, lineas: list[dict]) -> list[dict]:
        """Las líneas del plano piden lo que se **agrega** (`cantidad_medida`); el total que se firma se calcula aquí, sobre el techo de este momento y no el de cuando se marcó:
        otra solicitud autorizada entre tanto no deja la cifra vieja. Las tecleadas traen su total y no se tocan."""
        resultado: list[dict] = []
        for linea in lineas:
            if linea.get("origen") != "plano" or linea.get("cantidad_medida") is None:
                resultado.append(linea)
                continue
            base = linea.get("cant_autorizada")
            if base is None:
                base = linea.get("cant_base")
            total = total_pedido(
                tipo=TipoControlCambio(str(linea["tipo"])),
                base_vigente=Decimal(str(base)) if base is not None else None,
                adicional=Decimal(str(linea["cantidad_medida"])),
            )
            await self._solicitudes.fijar_cantidad(linea["id"], total)
            resultado.append({**linea, "cantidad": total})
        return resultado

    async def _abrir_y_resolver(
        self,
        solicitud: dict,
        tipo: TipoControlCambio,
        lineas: list[dict],
        orden_cambio: str | None,
        cmd: ComandoResolverSolicitud,
    ) -> dict[str, int]:
        """Un control de cambio por tipo, autorizado con el caso de uso de siempre.

        El motivo del control es el de la solicitud; el de cada línea viaja en su
        descripción cuando la actividad aún no existe.
        """
        control_id = await self._controles.crear(
            {
                "obra_id": solicitud["obra_id"],
                "tipo": str(tipo),
                "nivel_id": solicitud.get("nivel_id"),
                "etapa_id": solicitud.get("etapa_id"),
                "motivo": solicitud["motivo"],
                "solicitado_por": solicitud["solicitado_por"],
                "solicitud_cambio_id": solicitud["id"],
                "lineas": [
                    {
                        "actividad_id": ln.get("actividad_id"),
                        "concepto_id": ln.get("concepto_id"),
                        "descripcion": ln.get("descripcion"),
                        "cantidad": ln["cantidad"],
                        "precio_unitario": ln.get("precio_unitario") or Decimal(0),
                        "sustituye_a": ln.get("sustituye_a"),
                    }
                    for ln in lineas
                ],
            }
        )
        return await self._resolver_control.resolver_en_transaccion(
            ComandoResolverCambio(
                control_id=control_id,
                usuario_id=cmd.usuario_id,
                rol=cmd.rol,
                autorizado=True,
                orden_cambio=orden_cambio,
                nota=cmd.nota,
                descuenta_ejecutado=(
                    cmd.descuenta_ejecutado if tipo is TipoControlCambio.SUSTITUCION else False
                ),
            )
        )


def _nota_de_la_solicitud(
    estatus: EstatusSolicitudCambio,
    nota: str | None,
    decisiones: tuple[DecisionDeLinea, ...],
) -> str | None:
    """La nota del encabezado. Una solicitud `rechazada` la exige (CHECK de la
    0198): si Control solo escribió el motivo de cada línea, se juntan; el motivo
    de cada una sigue en su línea, que es lo que el residente lee."""
    if nota:
        return nota
    if estatus is not EstatusSolicitudCambio.RECHAZADA:
        return None
    motivos: list[str] = []
    for d in decisiones:
        if d.nota and d.nota not in motivos:
            motivos.append(d.nota)
    return " · ".join(motivos) or None
