"""Casos de uso de la solicitud de cambio (SOV de obra, D-557 a D-559, D-660).

El residente solicita; Control de obra autoriza o rechaza. **Autorizar abre un
control de cambio por cada tipo de línea y los resuelve con
`ResolverControlDeCambio`** en la misma transacción: el efecto es el de siempre
(subir `cant_autorizada`, dar de alta, sustituir) y no se reescribe. Si uno de
los controles falla, ninguno queda aplicado ni la solicitud queda autorizada.

Rechazar solo cierra la solicitud con su nota: no abre controles ni toca la obra.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from obractrl.application.casos_uso.gestionar_control_cambio import (
    ComandoResolverCambio,
    ControlDeCambioNoResoluble,
    ResolverControlDeCambio,
)
from obractrl.domain.cuantificacion.solicitud_en_plano import total_pedido
from obractrl.domain.obras.control_cambio import TipoControlCambio
from obractrl.domain.obras.solicitud_de_cambio import (
    LineaDeSolicitud,
    SolicitudDeCambioDeObra,
    agrupar_por_tipo,
    validar_resolucion,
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


class SolicitarCambioDeObra:
    """`POST /obras/{id}/solicitudes-cambio` — el residente pide."""

    def __init__(self, *, solicitudes, uow) -> None:
        self._solicitudes = solicitudes
        self._uow = uow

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
                        }
                        for ln in solicitud.lineas
                    ],
                }
            )
            await self._uow.commit()
        return solicitud_id


class ResolverSolicitudDeCambio:
    """`POST /solicitudes-cambio/{id}/resolver` — Control decide."""

    def __init__(self, *, solicitudes, controles, resolver_control, uow) -> None:
        self._solicitudes = solicitudes
        self._controles = controles
        self._resolver_control: ResolverControlDeCambio = resolver_control
        self._uow = uow

    async def ejecutar(self, cmd: ComandoResolverSolicitud) -> dict[str, int]:
        resolucion = validar_resolucion(
            rol=cmd.rol,
            autorizada=cmd.autorizada,
            causa=cmd.causa,
            impacto=cmd.impacto,
            orden_cambio=cmd.orden_cambio,
            nota=cmd.nota,
        )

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

        efecto = {
            "controles_abiertos": 0,
            "actividades_afectadas": 0,
            "actividades_creadas": 0,
        }
        async with self._uow:
            resuelta = await self._solicitudes.resolver(
                cmd.solicitud_id,
                autorizada=resolucion.autorizada,
                usuario_id=cmd.usuario_id,
                causa=str(resolucion.causa) if resolucion.causa else None,
                impacto=resolucion.impacto,
                orden_cambio=resolucion.orden_cambio,
                nota=resolucion.nota,
                descuenta_ejecutado=cmd.descuenta_ejecutado,
            )
            if not resuelta:
                raise SolicitudNoResoluble(
                    f"La solicitud {cmd.solicitud_id} ya estaba resuelta."
                )

            if resolucion.autorizada:
                lineas = await self._con_el_techo_de_hoy(lineas)
                for tipo, grupo in agrupar_por_tipo(lineas):
                    resultado = await self._abrir_y_resolver(
                        solicitud, tipo, grupo, resolucion.orden_cambio, cmd
                    )
                    efecto["controles_abiertos"] += 1
                    efecto["actividades_afectadas"] += resultado["actividades_afectadas"]
                    efecto["actividades_creadas"] += resultado["actividades_creadas"]
            await self._uow.commit()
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
