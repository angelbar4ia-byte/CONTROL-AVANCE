"""Casos de uso de la ampliación de construcción (S5 de la solicitud de cambio, D-660).

- `DarDeAltaAmpliaciones`: al **autorizar** una línea de ampliación da de alta el nivel o la etapa nuevos en la obra. No
  abre su propia transacción: corre dentro de la de `ResolverSolicitudDeCambio`, así que si algo falla no queda nada
  (ni la solicitud autorizada ni un nivel a medias). **No toca cantidades** (`cant_base`, `cant_autorizada`).
- `GestionarPrecioM2DeLaObra`: el precio por m² pactado de la obra, con el que se cotiza de referencia una ampliación
  pedida por el cliente (D-535). Lo fijan Control de obra y Costos.
- `GestionarPrecioM2DeLaOrganizacion`: el precio por m² de toda la organización (`cotizacion_precio_m2`, 0213), el que
  vale en las obras sin precio pactado. Lo ven y lo fijan Control de obra y Costos.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cotizacion_al_cliente import CLAVE_PRECIO_M2
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.obras.ampliacion_de_obra import (
    PrecioM2,
    TipoDeAmpliacion,
    clave_de_ampliacion,
    cotizacion_de_referencia,
    exigir_que_pueda_ampliar,
    precio_m2_vigente,
    prefijo_de_clave,
    validar_ampliacion,
    validar_precio_m2,
)
from obractrl.domain.obras.control_cambio import ErrorDeControlDeCambio
from obractrl.domain.partes.cotizacion import PRECIO_M2_POR_DEFECTO
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "ComandoFijarPrecioM2",
    "DarDeAltaAmpliaciones",
    "GestionarPrecioM2DeLaObra",
    "GestionarPrecioM2DeLaOrganizacion",
]


class DarDeAltaAmpliaciones:
    """Da de alta lo que las líneas de ampliación autorizadas pidieron. Corre dentro de la transacción de quien llama."""

    def __init__(self, *, ampliaciones: Any, tomas: Any | None = None) -> None:
        self._ampliaciones = ampliaciones
        # Con el sincronizador de tomas, recorrer la azotea rehace las tomas de la obra (como al editar un nivel).
        self._tomas = tomas

    async def precio_de(self, obra_id: UUID) -> PrecioM2:
        pactado = await self._ampliaciones.precio_pactado(obra_id)
        return precio_m2_vigente(
            pactado=Decimal(str(pactado["precio_m2"])) if pactado else None,
            de_la_organizacion=await self._ampliaciones.precio_de_la_organizacion(),
        )

    async def aplicar(
        self,
        *,
        obra_id: UUID,
        lineas: list[dict[str, Any]],
        causa: str | None,
        rol: Rol,
        usuario_id: UUID,
    ) -> dict[str, int]:
        """Un nivel o una etapa por cada línea que aún no dio de alta el suyo. Autorizar dos veces no duplica nada.

        `lineas` son las líneas de ampliación autorizadas (filas de `solicitud_cambio_linea`). `causa` es la que
        confirmó Control: si es la petición nueva del cliente, cada línea guarda su cotización de referencia.
        """
        if not lineas:
            return {"niveles_creados": 0, "etapas_creadas": 0}
        exigir_que_pueda_ampliar(rol)
        obra = await self._ampliaciones.obra(obra_id)
        if obra is None:
            raise ObraNoEncontrada(f"Obra {obra_id} no encontrada en tu alcance.")

        precio = await self.precio_de(obra_id)
        niveles = etapas = 0
        azotea_cambio = False
        for linea in lineas:
            if linea.get("nivel_creado_id") or linea.get("etapa_creada_id"):
                continue  # ya se dio de alta: idempotente
            pedida = validar_ampliacion(
                tipo=linea.get("ampliacion_tipo"),
                nombre=linea.get("descripcion"),
                m2_estimados=Decimal(str(linea["cantidad"])),
                nivel_id=str(linea["ampliacion_nivel_id"]) if linea.get("ampliacion_nivel_id") else None,
            )
            nivel_creado: UUID | None = None
            etapa_creada: UUID | None = None
            if pedida.tipo is TipoDeAmpliacion.NIVEL:
                numero = await self._ampliaciones.numero_de_la_planta_nueva(obra_id)
                if numero is None:
                    raise ErrorDeControlDeCambio(
                        "La obra ya tiene el máximo de niveles: no cabe otra planta.", campo="ampliacion_tipo"
                    )
                prefijo = prefijo_de_clave(str(obra["clave"]), pedida.tipo)
                clave = clave_de_ampliacion(
                    str(obra["clave"]), pedida.tipo, await self._ampliaciones.consecutivo_libre("nivel", prefijo)
                )
                nivel_creado = await self._ampliaciones.crear_nivel(
                    clave=clave, descripcion=pedida.nombre, numero_de_nivel=numero
                )
                await self._ampliaciones.poner_nivel_en_la_obra(obra_id, nivel_creado, autor_id=usuario_id)
                if await self._ampliaciones.asignar_numero_de_azotea(obra_id) is not None:
                    azotea_cambio = True
                niveles += 1
            else:
                padre = await self._ampliaciones.nivel_del_catalogo(UUID(str(pedida.nivel_id)))
                if padre is None:
                    raise ErrorDeControlDeCambio(
                        "El nivel del que cuelga la etapa no existe o está fuera de tu alcance.",
                        campo="ampliacion_nivel_id",
                    )
                prefijo = prefijo_de_clave(str(obra["clave"]), pedida.tipo)
                clave = clave_de_ampliacion(
                    str(obra["clave"]),
                    pedida.tipo,
                    await self._ampliaciones.consecutivo_libre("etapa_constructiva", prefijo),
                )
                etapa_creada = await self._ampliaciones.crear_etapa(
                    nivel_id=UUID(str(pedida.nivel_id)), clave=clave, descripcion=pedida.nombre
                )
                etapas += 1

            cotizacion = cotizacion_de_referencia(causa=causa, m2=pedida.m2_estimados, precio_m2=precio.precio)
            await self._ampliaciones.anotar_lo_creado(
                UUID(str(linea["id"])),
                nivel_id=nivel_creado,
                etapa_id=etapa_creada,
                precio_m2=precio.precio if cotizacion is not None else None,
                cotizacion=cotizacion,
            )
        if azotea_cambio and self._tomas is not None:
            await self._tomas.de_la_obra(obra_id)
        return {"niveles_creados": niveles, "etapas_creadas": etapas}


@dataclass(frozen=True, slots=True)
class ComandoFijarPrecioM2:
    obra_id: UUID
    precio_m2: Decimal | None
    """`None` quita el pactado: la obra vuelve al configurable de la organización."""
    nota: str | None
    usuario_id: UUID
    rol: Rol


class GestionarPrecioM2DeLaObra:
    """`GET/PUT/DELETE /obras/{id}/precio-m2`: el precio por m² que se pactó con el cliente de esta obra (D-535)."""

    def __init__(self, *, ampliaciones: Any, uow: UnidadDeTrabajo) -> None:
        self._ampliaciones = ampliaciones
        self._uow = uow

    async def _obra(self, obra_id: UUID) -> dict[str, Any]:
        obra = await self._ampliaciones.obra(obra_id)
        if obra is None:
            raise ObraNoEncontrada(f"Obra {obra_id} no encontrada en tu alcance.")
        return obra

    async def ver(self, obra_id: UUID) -> dict[str, Any]:
        await self._obra(obra_id)
        pactado = await self._ampliaciones.precio_pactado(obra_id)
        vigente = precio_m2_vigente(
            pactado=Decimal(str(pactado["precio_m2"])) if pactado else None,
            de_la_organizacion=await self._ampliaciones.precio_de_la_organizacion(),
        )
        return {
            "obra_id": obra_id,
            "precio_m2": vigente.precio,
            "origen": str(vigente.origen),
            "nota": pactado["nota"] if pactado else None,
            "fijado_por": pactado["fijado_por"] if pactado else None,
            "fijado_por_nombre": pactado.get("fijado_por_nombre") if pactado else None,
            "actualizado_en": pactado["updated_at"] if pactado else None,
        }

    async def fijar(self, cmd: ComandoFijarPrecioM2) -> dict[str, Any]:
        if cmd.rol not in (Rol.CONTROL_OBRA, Rol.COSTOS):
            raise ErrorDeControlDeCambio(
                f"Un {cmd.rol.value} no fija el precio por m² de la obra; lo hacen Control de obra y Costos.",
                campo="rol",
            )
        await self._obra(cmd.obra_id)
        async with self._uow:
            if cmd.precio_m2 is None:
                await self._ampliaciones.quitar_precio_pactado(cmd.obra_id)
            else:
                await self._ampliaciones.fijar_precio_pactado(
                    cmd.obra_id,
                    validar_precio_m2(cmd.precio_m2),
                    " ".join((cmd.nota or "").split()) or None,
                    usuario_id=cmd.usuario_id,
                )
            await self._uow.commit()
        return await self.ver(cmd.obra_id)


class GestionarPrecioM2DeLaOrganizacion:
    """`GET/PUT /configuracion/precio-m2-de-la-organizacion`: el valor de toda la organización (0213).

    Se guarda en `configuracion` (clave `cotizacion_precio_m2`, la misma que ya leen la cotización al cliente y la
    ampliación): no hay tabla nueva. Sin él manda el valor de lista.
    """

    def __init__(self, *, ampliaciones: Any, configuracion: Any, uow: UnidadDeTrabajo) -> None:
        self._ampliaciones = ampliaciones
        self._config = configuracion
        self._uow = uow

    async def ver(self) -> dict[str, Any]:
        valor = await self._ampliaciones.precio_de_la_organizacion()
        configurado = valor is not None and valor > 0
        vigente = precio_m2_vigente(pactado=None, de_la_organizacion=valor)
        return {
            "precio_m2": vigente.precio,
            "configurado": configurado,
            "precio_de_lista": PRECIO_M2_POR_DEFECTO,
        }

    async def fijar(self, *, precio_m2: Decimal, rol: Rol) -> dict[str, Any]:
        if rol not in (Rol.CONTROL_OBRA, Rol.COSTOS):
            raise ErrorDeControlDeCambio(
                f"Un {rol.value} no fija el precio por m² de la organización; lo hacen Control de obra y Costos.",
                campo="rol",
            )
        if precio_m2 != validar_precio_m2(precio_m2):
            raise ErrorDeControlDeCambio(
                "El precio por m² de la organización lleva máximo dos decimales.", campo="precio_m2"
            )
        async with self._uow:
            # A jsonb como número: `str(0.16)` es exacto al leerlo (ver `RepositorioConfiguracionSQL.decimal`).
            await self._config.fijar(CLAVE_PRECIO_M2, float(precio_m2))
            await self._uow.commit()
        return await self.ver()
