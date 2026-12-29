"""Avisar de los precios que se piden y de los que se resuelven (0228).

    alguien pide precios              → Costos, que los prepara, y Control de obra, que los autoriza
    Costos manda uno a autorizar      → Control de obra, si alguien lo está esperando
    Control de obra lo devuelve       → quien lo preparó, con lo que hay que corregir
    entra en vigor o se rechaza       → quien lo pidió

Quien hizo la acción no se avisa a sí mismo, y todo falla hacia adentro: un aviso perdido no deshace nada. El correo dice qué concepto
y para qué presupuesto, sin importes; el push solo dice a dónde ir, porque aparece en la pantalla de bloqueo (§12.4).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from html import escape
from typing import Any, Protocol
from uuid import UUID

from obractrl.application.eventos import (
    PrecioDevuelto,
    PrecioPorAutorizar,
    PreciosPedidos,
    PreciosResueltos,
)
from obractrl.application.puertos.notificaciones import (
    Aviso,
    Correo,
    EnviadorDeCorreo,
    EnviadorDePush,
)
from obractrl.application.puertos.repositorios import (
    RepositorioUsuarios,
    UnidadDeTrabajo,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = ["NotificarPrecios"]

_log = logging.getLogger(__name__)

_CABEN = 25
"""Cuántos conceptos se nombran en un correo; de los demás se dice cuántos son."""


class _LectorDePrecios(Protocol):
    async def solicitudes(self, estado: str | None) -> list[dict[str, Any]]: ...

    async def conceptos(self, ids: list[UUID]) -> dict[UUID, dict[str, Any]]: ...

    async def tomar_por_avisar(self) -> list[dict[str, Any]]: ...


class NotificarPrecios:
    def __init__(
        self, *, precios: _LectorDePrecios, usuarios: RepositorioUsuarios, correo: EnviadorDeCorreo, uow: UnidadDeTrabajo,
        push: EnviadorDePush | None = None,
    ) -> None:
        self._precios = precios
        self._usuarios = usuarios
        self._correo = correo
        self._uow = uow
        self._push = push

    async def pedidos(self, evento: PreciosPedidos) -> bool:
        pedidas = [s for s in await self._precios.solicitudes("pendiente") if s["id"] in evento.solicitudes]
        if not pedidas:
            return False
        n = len(pedidas)
        notas = list(dict.fromkeys(f"Nota: «{s['nota']}»" for s in pedidas if s["nota"]))
        return await self._avisar(
            await self._activos(Rol.COSTOS, Rol.CONTROL_OBRA), excepto=evento.usuario_id, tipo="precio_pedido",
            titulo=f"Precio pedido: {_corto(pedidas[0])}" if n == 1 else f"{n} precios pedidos",
            renglones=[
                f"{'Lo' if n == 1 else 'Los'} pidió {pedidas[0]['pedida_por'] or 'alguien'}{_para(s['hoja_folio'] and _hoja(s) for s in pedidas)}.",
                *_primeros([_concepto(s) for s in pedidas]), *_primeros(notas), "Se preparan en «Catálogo global», en «Precios pedidos».",
            ],
        )

    async def por_autorizar(self, evento: PrecioPorAutorizar) -> bool:
        esperan = [s for s in await self._precios.solicitudes("pendiente") if s["concepto_id"] == evento.concepto_id]
        if not esperan:
            return False
        return await self._avisar(
            await self._activos(Rol.CONTROL_OBRA), excepto=evento.usuario_id, tipo="precio_por_autorizar",
            titulo=f"Precio por autorizar: {_corto(esperan[0])}",
            renglones=[
                _concepto(esperan[0]),
                f"Lo espera {esperan[0]['pedida_por'] or 'alguien'}{_para(s['hoja_folio'] and _hoja(s) for s in esperan)}.",
                "Se autoriza en «Catálogo global».",
            ],
        )

    async def devuelto(self, evento: PrecioDevuelto) -> bool:
        concepto = (await self._precios.conceptos([evento.concepto_id])).get(evento.concepto_id)
        if evento.propuesta_por is None or concepto is None:
            return False
        return await self._avisar(
            [evento.propuesta_por], excepto=evento.usuario_id, tipo="precio_devuelto", titulo=f"Precio devuelto: {concepto['clave']}",
            renglones=[str(concepto["descripcion"]), f"Qué hay que corregir: {evento.nota}", "Se corrige en «Catálogo global»."],
        )

    async def resueltos(self, _: PreciosResueltos) -> bool:
        async with self._uow:
            tomadas = await self._precios.tomar_por_avisar()
            await self._uow.commit()
        de_quien: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
        for s in tomadas:
            if s["pedida_por"] is not None:
                de_quien[s["pedida_por"]].append(s)
        salio = False
        for persona, suyas in de_quien.items():
            # Lo que uno mismo resolvió ya lo sabe.
            suyas = [s for s in suyas if s["resuelta_por"] != persona]
            if suyas:
                salio = await self._respuesta(persona, suyas) or salio
        return salio

    async def _respuesta(self, persona: UUID, suyas: list[dict[str, Any]]) -> bool:
        listas = [s for s in suyas if s["estado"] == "atendida"]
        rechazadas = [s for s in suyas if s["estado"] != "atendida"]
        if len(suyas) == 1:
            titulo = f"{'Ya hay precio' if listas else 'Precio rechazado'}: {_corto(suyas[0])}"
        elif not rechazadas:
            titulo = f"Ya hay precio para {len(listas)} de los que pediste"
        else:
            titulo = f"Respuesta a {len(suyas)} precios que pediste"
        faltan = int(suyas[0]["le_faltan"])
        renglones = [
            *_primeros([f"Con precio: {_concepto(s)}{_para([s['hoja']])}" for s in listas]),
            *_primeros([f"Rechazado: {_concepto(s)}{_para([s['hoja']])}. {s['respuesta']}" for s in rechazadas]),
        ]
        if any(s["hoja"] for s in listas):
            renglones.append("Para tomarlos, usa «Actualizar precios» en el presupuesto.")
        if faltan:
            renglones.append("Otro que pediste sigue pendiente." if faltan == 1 else f"Otros {faltan} que pediste siguen pendientes.")
        return await self._avisar([persona], excepto=None, tipo="precio_resuelto", titulo=titulo, renglones=renglones)

    async def _activos(self, *roles: Rol) -> list[UUID]:
        return [f["id"] for rol in roles for f in await self._usuarios.listar(rol=rol.value) if str(f["estatus"]) == "activo"]

    async def _avisar(self, para: list[UUID], *, excepto: UUID | None, tipo: str, titulo: str, renglones: list[str]) -> bool:
        ids = [UUID(str(i)) for i in para if i != excepto]
        correos = tuple(str(f["email"]).strip() for f in await self._usuarios.correos_de(ids) if str(f.get("email") or "").strip())
        tokens = tuple(await self._usuarios.tokens_push_de(ids)) if self._push and ids else ()
        if not correos and not tokens:
            _log.warning("No hay a quién avisar de «%s»: nadie tiene correo ni dispositivo registrado.", tipo)
            return False
        salio_correo = bool(correos) and await self._correo.enviar(
            Correo(
                para=correos, asunto=titulo, html=f"<h2>{escape(titulo)}</h2>" + "".join(f"<p>{escape(r)}</p>" for r in renglones),
                texto="\n".join([titulo, *renglones]), etiquetas={"tipo": tipo},
            )
        )
        salio_push = 0
        if self._push is not None and tokens:
            salio_push = await self._push.enviar(Aviso(tokens=tokens, titulo=_EN_EL_TELEFONO[tipo], cuerpo="Ábrelo en ObraCtrl.", datos={"tipo": tipo}))
        return salio_correo or salio_push > 0


_EN_EL_TELEFONO = {
    "precio_pedido": "Hay precios pedidos",
    "precio_por_autorizar": "Hay un precio por autorizar",
    "precio_devuelto": "Te devolvieron un precio",
    "precio_resuelto": "Respuesta a los precios que pediste",
}


def _clave(s: dict[str, Any]) -> str | None:
    return s.get("concepto_clave") or s.get("clave")


def _corto(s: dict[str, Any]) -> str:
    return str(_clave(s) or s["descripcion"])[:80]


def _concepto(s: dict[str, Any]) -> str:
    return f"{_clave(s) or 'Fuera de catálogo'} · {s['descripcion']}"


def _hoja(s: dict[str, Any]) -> str:
    return f"{s['hoja_folio']} · {s['hoja_nombre']}"


def _para(hojas: Iterable[str | None]) -> str:
    distintas = list(dict.fromkeys(h for h in hojas if h))
    return f", para {', '.join(distintas)}" if distintas else ""


def _primeros(renglones: list[str]) -> list[str]:
    sobran = len(renglones) - _CABEN
    return [*renglones[:_CABEN], f"Y {sobran} más."] if sobran > 0 else renglones
