"""Casos de uso de la solicitud de cambio capturada sobre el plano (fase S2; D-660).

El residente marca sobre el plano en modo «Solicitud»; cada marca suma a una línea de su **borrador** (uno por residente y obra). Al terminar escribe el motivo y lo envía; desde
ahí es la solicitud de S1: Control de obra la autoriza o la rechaza con `ResolverSolicitudDeCambio`, y el efecto es el de siempre.

**Nada de aquí toca el proyecto.** Una marca no es un `trazo` ni tiene `enlace_cuantificacion`: no hay camino hasta `cant_base`, hasta `prototipo_nodo.cantidad` ni hasta
`aportes.py`. La solicitud guarda su propia cantidad medida en la línea (`cantidad_medida`: lo que se AGREGA) y el total que se pide (`cantidad`), y este se recalcula al
autorizar sobre el techo de ese momento.

Las reglas (qué medida cabe, qué total se pide, qué avisa una parte ya autorizada) viven en `domain.cuantificacion.solicitud_en_plano`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.eventos import PublicadorEventos, SolicitudDeCambioEnviada
from obractrl.application.puertos.solicitud_en_plano import RepositorioSolicitudEnPlano
from obractrl.domain.cuantificacion.solicitud_en_plano import (
    ObjetivoDeMarca,
    ResumenDeDiferencias,
    aviso_de_parte,
    cantidad_de_marca,
    diferencia_de_linea,
    resumir_diferencias,
    total_pedido,
    validar_marca,
    validar_para_enviar,
)
from obractrl.domain.desviacion.nueve_causas import CausaRaiz
from obractrl.domain.obras.ampliacion_de_obra import es_ampliacion
from obractrl.domain.obras.control_cambio import (
    ErrorDeControlDeCambio,
    TipoControlCambio,
    puede_solicitar,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "ActualizarBorradorDeSolicitud",
    "ComandoActualizarBorrador",
    "ComandoMarcarEnSolicitud",
    "ConsultarSolicitudEnPlano",
    "DescartarBorradorDeSolicitud",
    "EnviarBorradorDeSolicitud",
    "MarcarEnSolicitud",
    "QuitarMarcaDeSolicitud",
    "ResultadoDeMarca",
    "SolicitudEnPlanoNoEncontrada",
    "VistaDeSolicitud",
]


class SolicitudEnPlanoNoEncontrada(LookupError):
    """El plano, la actividad, la solicitud o la marca no existe o está fuera de tu alcance (§12.4)."""


@dataclass(frozen=True, slots=True)
class ComandoMarcarEnSolicitud:
    plano_id: UUID
    objetivo: ObjetivoDeMarca
    geometria_wkt: str
    medida: str
    factor: Decimal
    usuario_id: UUID
    rol: Rol
    fuente: str = "pdf"


@dataclass(frozen=True, slots=True)
class ResultadoDeMarca:
    solicitud_id: UUID
    linea_id: UUID
    marca_id: UUID
    cantidad_de_la_marca: Decimal
    cantidad_medida: Decimal
    """Lo que suman todas las marcas de la línea: lo que se agrega al proyecto."""
    total_pedido: Decimal


def _objetivo_a_dict(o: ObjetivoDeMarca) -> dict[str, Any]:
    return {
        "tipo": str(o.tipo),
        "actividad_id": o.actividad_id,
        "concepto_id": o.concepto_id,
        "descripcion": o.descripcion_limpia(),
        "unidad_id": o.unidad_id,
    }


async def _recalcular_linea(solicitudes: RepositorioSolicitudEnPlano, linea_id: UUID) -> tuple[Decimal, Decimal]:
    """Deja la línea con lo que suman sus marcas y el total que pide hoy. `(cantidad_medida, total)`."""
    suma = (await solicitudes.suma_de_la_linea(linea_id)).quantize(Decimal("0.000001"))
    base = await solicitudes.base_de_la_linea(linea_id)
    if base is None:  # pragma: no cover — la línea se acaba de escribir
        raise SolicitudEnPlanoNoEncontrada(f"La línea {linea_id} no existe.")
    total = total_pedido(
        tipo=TipoControlCambio(str(base["tipo"])),
        base_vigente=Decimal(str(base["base_vigente"])) if base["base_vigente"] is not None else None,
        adicional=suma,
    )
    await solicitudes.fijar_cantidades(linea_id, cantidad=total, cantidad_medida=suma)
    return suma, total


class MarcarEnSolicitud:
    """`POST /planos/{id}/marcas-de-solicitud` — una marca más del residente; abre el borrador y la línea si hacen falta."""

    def __init__(self, *, solicitudes: RepositorioSolicitudEnPlano, uow: Any) -> None:
        self._solicitudes = solicitudes
        self._uow = uow

    async def ejecutar(self, cmd: ComandoMarcarEnSolicitud) -> ResultadoDeMarca:
        objetivo = cmd.objetivo.validar()
        plano = await self._solicitudes.plano(cmd.plano_id)
        if plano is None:
            raise SolicitudEnPlanoNoEncontrada(f"El plano {cmd.plano_id} no existe o está fuera de tu alcance.")
        obra_id = UUID(str(plano["obra_id"]))
        info = await self._solicitudes.unidad_del_objetivo(_objetivo_a_dict(objetivo))
        if info is None:
            raise SolicitudEnPlanoNoEncontrada("Lo que pides (la actividad, el concepto o la unidad) no existe o está fuera de tu alcance.")
        if info["obra_id"] is not None and UUID(str(info["obra_id"])) != obra_id:
            raise ErrorDeControlDeCambio("Esa actividad es de otra obra: marca sobre un plano de su misma obra.", campo="actividad_id")

        medida = validar_marca(
            rol=cmd.rol,
            unidad=info["unidad_clave"],
            medida=cmd.medida,
            factor=cmd.factor,
            escala_calibrada=plano["escala_m_por_unidad"] is not None,
        )
        valor = await self._solicitudes.medir(plano_id=cmd.plano_id, geometria_wkt=cmd.geometria_wkt, medida=medida.value)
        cantidad = cantidad_de_marca(valor, cmd.factor)
        if cantidad <= 0:
            raise ErrorDeControlDeCambio("Esa marca no mide nada: dibújala de nuevo.", campo="geometria")

        async with self._uow:
            borrador = await self._solicitudes.borrador_de(obra_id, cmd.usuario_id)
            solicitud_id = UUID(str(borrador["id"])) if borrador else await self._solicitudes.abrir_borrador(obra_id, cmd.usuario_id)
            datos = _objetivo_a_dict(objetivo)
            linea = await self._solicitudes.linea_del_objetivo(solicitud_id, datos) if borrador else None
            linea_id = (
                UUID(str(linea["id"]))
                if linea
                else await self._solicitudes.crear_linea(solicitud_id, datos, cantidad=cantidad, cantidad_medida=cantidad)
            )
            marca_id = await self._solicitudes.agregar_marca(
                solicitud_id=solicitud_id,
                linea_id=linea_id,
                plano_id=cmd.plano_id,
                version_plano=int(plano["version"]),
                geometria_wkt=cmd.geometria_wkt,
                fuente=cmd.fuente,
                medida=medida.value,
                factor=cmd.factor,
                autor_id=cmd.usuario_id,
            )
            suma, total = await _recalcular_linea(self._solicitudes, linea_id)
            await self._uow.commit()
        return ResultadoDeMarca(solicitud_id, linea_id, marca_id, cantidad, suma, total)


class QuitarMarcaDeSolicitud:
    """`DELETE /marcas-de-solicitud/{id}` — deshace una marca de tu borrador; si era la última de su línea, la línea se va con ella."""

    def __init__(self, *, solicitudes: RepositorioSolicitudEnPlano, uow: Any) -> None:
        self._solicitudes = solicitudes
        self._uow = uow

    async def ejecutar(self, marca_id: UUID, *, usuario_id: UUID, rol: Rol) -> None:
        if not puede_solicitar(rol):
            raise ErrorDeControlDeCambio(f"Un {rol.value} no solicita cambios; lo hace el residente de la obra.", campo="rol")
        marca = await self._solicitudes.marca(marca_id)
        if marca is None:
            raise SolicitudEnPlanoNoEncontrada(f"La marca {marca_id} no existe o está fuera de tu alcance.")
        if marca["estatus"] != "borrador" or UUID(str(marca["solicitado_por"])) != usuario_id:
            raise ErrorDeControlDeCambio("Solo se deshacen las marcas de tu borrador: una solicitud ya enviada es lo que Control está leyendo.", campo="marca")
        linea_id = UUID(str(marca["linea_id"]))
        async with self._uow:
            await self._solicitudes.quitar_marca(marca_id)
            if (await self._solicitudes.suma_de_la_linea(linea_id)) > 0:
                await _recalcular_linea(self._solicitudes, linea_id)
            else:
                await self._solicitudes.quitar_linea(linea_id)
            await self._uow.commit()


@dataclass(frozen=True, slots=True)
class ComandoActualizarBorrador:
    solicitud_id: UUID
    usuario_id: UUID
    rol: Rol
    motivo: str | None = None
    causa_propuesta: str | None = None
    cambia_causa: bool = False
    lineas: tuple[tuple[UUID, str | None, Decimal | None], ...] = ()
    """`(linea_id, justificación, precio estimado)` de las líneas que cambian."""


async def _borrador_propio(solicitudes: RepositorioSolicitudEnPlano, solicitud_id: UUID, usuario_id: UUID, rol: Rol) -> dict[str, Any]:
    if not puede_solicitar(rol):
        raise ErrorDeControlDeCambio(f"Un {rol.value} no solicita cambios; lo hace el residente de la obra.", campo="rol")
    solicitud = await solicitudes.solicitud(solicitud_id)
    if solicitud is None:
        raise SolicitudEnPlanoNoEncontrada(f"La solicitud {solicitud_id} no existe o está fuera de tu alcance.")
    if solicitud["estatus"] != "borrador" or UUID(str(solicitud["solicitado_por"])) != usuario_id:
        raise ErrorDeControlDeCambio("Solo se edita tu borrador: una solicitud ya enviada es lo que Control está leyendo.", campo="solicitud")
    return solicitud


class ActualizarBorradorDeSolicitud:
    """`PATCH /solicitudes-cambio/{id}/borrador` — el motivo, la causa que propones y la justificación y el precio estimado de cada línea."""

    def __init__(self, *, solicitudes: RepositorioSolicitudEnPlano, uow: Any) -> None:
        self._solicitudes = solicitudes
        self._uow = uow

    async def ejecutar(self, cmd: ComandoActualizarBorrador) -> None:
        await _borrador_propio(self._solicitudes, cmd.solicitud_id, cmd.usuario_id, cmd.rol)
        causa = None
        if cmd.cambia_causa and cmd.causa_propuesta:
            try:
                causa = str(CausaRaiz(cmd.causa_propuesta.strip()))
            except ValueError as error:
                raise ErrorDeControlDeCambio(f"«{cmd.causa_propuesta}» no es una de las nueve causas.", campo="causa_propuesta") from error
        for _linea_id, _justificacion, precio in cmd.lineas:
            if precio is not None and precio < 0:
                raise ErrorDeControlDeCambio("El precio estimado no puede ser negativo.", campo="precio_unitario")
        async with self._uow:
            await self._solicitudes.cambiar_encabezado(
                cmd.solicitud_id,
                motivo=" ".join(cmd.motivo.split()) if cmd.motivo is not None else None,
                causa_propuesta=causa,
                cambia_causa=cmd.cambia_causa,
            )
            for linea_id, justificacion, precio in cmd.lineas:
                await self._solicitudes.cambiar_linea(
                    linea_id,
                    justificacion=justificacion.strip() if justificacion is not None else None,
                    precio_unitario=precio,
                )
            await self._uow.commit()


class EnviarBorradorDeSolicitud:
    """`POST /solicitudes-cambio/{id}/enviar` — el borrador pasa a Control de obra como una solicitud de S1."""

    def __init__(self, *, solicitudes: RepositorioSolicitudEnPlano, uow: Any, eventos: PublicadorEventos | None = None) -> None:
        self._solicitudes = solicitudes
        self._eventos = eventos
        self._uow = uow

    async def ejecutar(self, solicitud_id: UUID, *, usuario_id: UUID, rol: Rol) -> None:
        solicitud = await _borrador_propio(self._solicitudes, solicitud_id, usuario_id, rol)
        lineas = await self._solicitudes.lineas_del_borrador(solicitud_id)
        motivo = validar_para_enviar(motivo=solicitud["motivo"], lineas=lineas)
        async with self._uow:
            # El total de «más cantidad» se vuelve a leer sobre el techo de hoy: otra solicitud autorizada desde que se marcó no deja la cifra vieja.
            for linea in lineas:
                await _recalcular_linea(self._solicitudes, UUID(str(linea["id"])))
            if not await self._solicitudes.enviar(solicitud_id, motivo=motivo):
                raise ErrorDeControlDeCambio("La solicitud ya no es un borrador.", campo="solicitud")
            await self._uow.commit()
        if self._eventos is not None:
            await self._eventos.publicar(
                SolicitudDeCambioEnviada(obra_id=UUID(str(solicitud["obra_id"])), solicitud_id=solicitud_id, usuario_id=usuario_id)
            )


class DescartarBorradorDeSolicitud:
    """`DELETE /solicitudes-cambio/{id}/borrador` — tira el borrador con sus líneas y sus marcas. Nada del proyecto cambia: nunca cambió."""

    def __init__(self, *, solicitudes: RepositorioSolicitudEnPlano, uow: Any) -> None:
        self._solicitudes = solicitudes
        self._uow = uow

    async def ejecutar(self, solicitud_id: UUID, *, usuario_id: UUID, rol: Rol) -> None:
        await _borrador_propio(self._solicitudes, solicitud_id, usuario_id, rol)
        async with self._uow:
            await self._solicitudes.descartar(solicitud_id)
            await self._uow.commit()


@dataclass(frozen=True, slots=True)
class VistaDeSolicitud:
    """Lo que la pantalla necesita de una solicitud capturada sobre el plano: el encabezado, cada línea contra el proyecto y los avisos de las partes ya autorizadas."""

    solicitud: dict[str, Any]
    lineas: tuple[dict[str, Any], ...]
    resumen: ResumenDeDiferencias
    ubicaciones: tuple[dict[str, Any], ...]


class ConsultarSolicitudEnPlano:
    """Lee. Nunca escribe: la vista de diferencia es proyecto contra proyecto + solicitud."""

    def __init__(self, *, solicitudes: RepositorioSolicitudEnPlano) -> None:
        self._solicitudes = solicitudes

    async def borrador(self, obra_id: UUID, usuario_id: UUID) -> VistaDeSolicitud | None:
        solicitud = await self._solicitudes.borrador_de(obra_id, usuario_id)
        return await self._vista(solicitud) if solicitud else None

    async def de_la_solicitud(self, solicitud_id: UUID) -> VistaDeSolicitud:
        solicitud = await self._solicitudes.solicitud(solicitud_id)
        if solicitud is None:
            raise SolicitudEnPlanoNoEncontrada(f"La solicitud {solicitud_id} no existe o está fuera de tu alcance.")
        return await self._vista(solicitud)

    async def _vista(self, solicitud: dict[str, Any]) -> VistaDeSolicitud:
        solicitud_id = UUID(str(solicitud["id"]))
        lineas = await self._solicitudes.lineas_del_borrador(solicitud_id)
        estados = await self._solicitudes.estados_de_partes(UUID(str(solicitud["obra_id"])))
        renglones = []
        salida: list[dict[str, Any]] = []
        for linea in lineas:
            if es_ampliacion(linea):
                # Una ampliación (S5) no es una diferencia contra el proyecto: no cambia cantidades ni se marca en el plano.
                continue
            aviso = aviso_de_parte(linea["parte_nombre"], estados.get(linea["parte_clave"] or "", "cuantificando") if linea["parte_clave"] else None)
            precio = Decimal(str(linea["precio_actividad"] if linea["actividad_id"] else linea["precio_unitario"] or 0))
            agrega = Decimal(str(linea["cantidad_medida"] if linea["cantidad_medida"] is not None else linea["cantidad"]))
            renglon = diferencia_de_linea(
                linea_id=str(linea["id"]),
                tipo=TipoControlCambio(str(linea["tipo"])),
                descripcion=str(linea["nombre"] or linea["concepto_clave"] or ""),
                unidad=linea["unidad_clave"],
                cant_base=Decimal(str(linea["cant_base"])) if linea["cant_base"] is not None else None,
                cant_autorizada=Decimal(str(linea["cant_autorizada"])) if linea["cant_autorizada"] is not None else None,
                agrega=agrega,
                precio_unitario=precio,
                aviso=aviso,
            )
            renglones.append(renglon)
            salida.append({**linea, "renglon": renglon})
        return VistaDeSolicitud(
            solicitud=solicitud,
            lineas=tuple(salida),
            resumen=resumir_diferencias(renglones),
            ubicaciones=tuple(await self._solicitudes.marcas_de_la_solicitud(solicitud_id)),
        )
