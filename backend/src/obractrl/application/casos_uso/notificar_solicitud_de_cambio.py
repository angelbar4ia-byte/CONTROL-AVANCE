"""Casos de uso: avisar de una solicitud de cambio (D-557 a D-559).

Dos avisos, los dos **después** de commitear y con el mismo molde que
`notificar_reprogramacion`: todo falla hacia adentro, porque un aviso perdido no deshace una
solicitud enviada ni una autorización ya aplicada en la obra.

    el residente la envía   → control de obra (alguien tiene que resolverla)
    control la resuelve     → el residente y el supervisor de la obra

Quien hizo la acción no se avisa a sí mismo. El correo lleva el motivo, la orden de cambio y
el porqué de lo rechazado, sin importes; el push solo dice qué obra y a dónde ir, porque
aparece en la pantalla de bloqueo (§12.4).
"""

from __future__ import annotations

import logging
from html import escape
from typing import Any, Protocol
from uuid import UUID

from obractrl.application.eventos import (
    SolicitudDeCambioEnviada,
    SolicitudDeCambioResuelta,
)
from obractrl.application.puertos.notificaciones import (
    Aviso,
    Correo,
    EnviadorDeCorreo,
    EnviadorDePush,
)
from obractrl.application.puertos.repositorios import (
    RepositorioObras,
    RepositorioUsuarios,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = ["NotificarSolicitudDeCambio"]

_log = logging.getLogger(__name__)

_RESULTADO = {
    "autorizada": "autorizada",
    "parcial": "autorizada en parte",
    "rechazada": "rechazada",
}


class _LectorDeSolicitudes(Protocol):
    async def obtener(self, solicitud_id: UUID) -> dict[str, Any] | None: ...

    async def lineas_de(self, solicitud_id: UUID) -> list[dict[str, Any]]: ...


class NotificarSolicitudDeCambio:
    def __init__(
        self,
        *,
        solicitudes: _LectorDeSolicitudes,
        obras: RepositorioObras,
        usuarios: RepositorioUsuarios,
        correo: EnviadorDeCorreo,
        push: EnviadorDePush | None = None,
    ) -> None:
        self._solicitudes = solicitudes
        self._obras = obras
        self._usuarios = usuarios
        self._correo = correo
        self._push = push

    async def enviada(self, evento: SolicitudDeCambioEnviada) -> bool:
        return await self._avisar(
            evento.obra_id,
            evento.solicitud_id,
            roles={Rol.CONTROL_OBRA},
            excepto=evento.usuario_id,
            tipo="solicitud_cambio_enviada",
        )

    async def resuelta(self, evento: SolicitudDeCambioResuelta) -> bool:
        return await self._avisar(
            evento.obra_id,
            evento.solicitud_id,
            roles={Rol.RESIDENTE, Rol.SUPERVISOR},
            excepto=evento.usuario_id,
            tipo="solicitud_cambio_resuelta",
        )

    async def _avisar(
        self,
        obra_id: UUID,
        solicitud_id: UUID,
        *,
        roles: set[Rol],
        excepto: UUID,
        tipo: str,
    ) -> bool:
        solicitud = await self._solicitudes.obtener(solicitud_id)
        if solicitud is None:
            _log.warning(
                "No se avisó la solicitud de cambio %s: ya no está en el alcance.",
                solicitud_id,
            )
            return False
        obra = await self._obras.obtener(obra_id) or {}
        clave = str(obra.get("clave") or "(obra sin clave)")
        pedidos = {rol.value for rol in roles}
        destinatarios = [
            fila
            for fila in await self._usuarios.de_la_obra(obra_id)
            if str(fila["rol"]) in pedidos and str(fila["id"]) != str(excepto)
        ]
        correos = tuple(
            str(fila["email"]).strip()
            for fila in destinatarios
            if str(fila.get("email") or "").strip()
        )
        ids = [UUID(str(fila["id"])) for fila in destinatarios]
        tokens = tuple(await self._usuarios.tokens_push_de(ids)) if self._push and ids else ()
        if not correos and not tokens:
            _log.warning(
                "No hay a quién avisar de la solicitud de cambio %s: nadie tiene correo "
                "ni dispositivo registrado.",
                solicitud_id,
            )
            return False

        lineas = await self._solicitudes.lineas_de(solicitud_id)
        titulo, renglones = _contenido(tipo, solicitud, lineas)
        salio_correo = bool(correos) and await self._correo.enviar(
            Correo(
                para=correos,
                asunto=f"{titulo} · {clave}",
                html=f"<h2>{escape(titulo)} · {escape(clave)}</h2>"
                + "".join(f"<p>{escape(r)}</p>" for r in renglones),
                texto=f"{titulo} · {clave}\n" + "\n".join(renglones),
                etiquetas={"tipo": tipo},
            )
        )
        salio_push = False
        if self._push is not None and tokens:
            salio_push = (
                await self._push.enviar(
                    Aviso(
                        tokens=tokens,
                        titulo=titulo,
                        cuerpo=f"Obra {clave}. Ábrela en «Solicitud de cambio».",
                        datos={"tipo": tipo, "solicitud_id": str(solicitud_id)},
                    )
                )
            ) > 0
        return salio_correo or salio_push


def _contenido(
    tipo: str, solicitud: dict[str, Any], lineas: list[dict[str, Any]]
) -> tuple[str, list[str]]:
    renglones = [f"Motivo: {solicitud['motivo']}"]
    if tipo == "solicitud_cambio_enviada":
        renglones.append(f"Líneas por resolver: {len(lineas)}.")
        return "Solicitud de cambio por resolver", renglones

    resultado = _RESULTADO.get(str(solicitud["estatus"]), str(solicitud["estatus"]))
    if solicitud.get("orden_cambio"):
        renglones.append(f"Orden de cambio: {solicitud['orden_cambio']}")
    if solicitud.get("impacto"):
        renglones.append(f"Impacto: {solicitud['impacto']}")
    for linea in lineas:
        nombre = linea.get("descripcion") or linea.get("actividad_descripcion") or "(línea)"
        if str(linea.get("estatus")) == "rechazada":
            motivo = linea.get("nota_resolucion") or solicitud.get("nota_resolucion") or ""
            renglones.append(f"Rechazada: {nombre}. {motivo}".rstrip())
        else:
            renglones.append(f"Autorizada: {nombre}.")
    return f"Solicitud de cambio {resultado}", renglones
