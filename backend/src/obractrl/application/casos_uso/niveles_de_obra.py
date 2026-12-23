"""Nivel de obra (fase 1.1 del reordenamiento, D-659 §10): el nivel del catálogo en una obra, con sus cotas, y la hoja de plano que apunta a él.

Solo **Control de obra** escribe niveles y asigna hojas (lo exige la API y también RLS); los demás roles que ven la obra leen. Las cotas son del nivel y no
de la hoja (un nivel tiene varias: arquitectónica, estructural, instalaciones): un solo dato. Asignar una hoja o quitar un nivel cambia el nivel que
heredan los trazos de la hoja y rehace las tomas de la obra (`SincronizarTomas`) en la misma transacción. Las reglas viven en ``domain.cuantificacion.niveles_de_obra``.

La altura que da el nivel a un muro bajo losa se lee en ``adapters.repos.cuantificacion_sql._altura_base_con_origen`` con la regla de ese módulo de dominio;
la zona de losa (fase 1.2: subdivisión del nivel, ver `zonas_de_losa`) conserva su prioridad sobre el nivel.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import PlanoNoEncontrado
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.parametrico import NivelNoEncontrado
from obractrl.application.puertos.niveles_de_obra import RepositorioNivelesDeObra
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.niveles_de_obra import (
    ErrorDeNivelDeObra,
    altura_libre,
    numero_de_azotea,
    validar_nivel_de_obra,
)

__all__ = ["GestionarNivelesDeObra", "NivelDeObraNoEncontrado"]


class NivelDeObraNoEncontrado(NivelNoEncontrado):
    """La obra no tiene ese nivel (o salió del alcance, RLS: indistinguibles a propósito, §12.4)."""


def _con_derivados(fila: dict[str, Any]) -> dict[str, Any]:
    return {**fila, "altura_libre_m": altura_libre(fila.get("altura_entrepiso_m"), fila.get("espesor_losa_m"))}


class GestionarNivelesDeObra:
    def __init__(self, *, niveles: RepositorioNivelesDeObra, uow: UnidadDeTrabajo, tomas: Any | None = None, usos: Any | None = None) -> None:
        self._niveles = niveles
        # Recalcula el uso de la losa de los niveles sin uso elegido al cambiar las plantas (D-662).
        self._usos = usos
        self._uow = uow
        # Con el sincronizador de tomas, lo que cambia el nivel de una hoja se refleja en las partidas dentro de la misma transacción.
        self._tomas = tomas

    async def _obra(self, obra_id: UUID) -> None:
        if not await self._niveles.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")

    @staticmethod
    def _exigir_que_edita(rol: str) -> None:
        if rol != "control_obra":
            raise ErrorDeNivelDeObra("Solo Control de obra edita los niveles de la obra.")

    async def _resincronizar(self, obra_id: UUID) -> None:
        if self._tomas is not None:
            await self._tomas.de_la_obra(obra_id)

    async def de_la_obra(self, obra_id: UUID) -> dict[str, Any]:
        """Los niveles de la obra y el número que le toca a la azotea (la última planta + 1) para sugerirlo al darla de alta."""
        await self._obra(obra_id)
        filas = [_con_derivados(f) for f in await self._niveles.niveles(obra_id)]
        return {
            "obra_id": obra_id,
            "niveles": filas,
            "numero_de_azotea_sugerido": numero_de_azotea(f["numero_de_nivel"] for f in filas if f["tipo"] == "planta"),
        }

    async def uno(self, obra_id: UUID, nivel_id: UUID) -> dict[str, Any]:
        await self._obra(obra_id)
        fila = await self._niveles.nivel(obra_id, nivel_id)
        if fila is None:
            raise NivelDeObraNoEncontrado(f"La obra {obra_id} no tiene el nivel {nivel_id}.")
        return _con_derivados(fila)

    async def guardar(
        self,
        obra_id: UUID,
        nivel_id: UUID,
        *,
        rol: str,
        autor_id: UUID,
        tipo: str,
        cota_piso_m: Any = None,
        altura_entrepiso_m: Any = None,
        espesor_losa_m: Any = None,
    ) -> dict[str, Any]:
        """Da de alta el nivel del catálogo en la obra o cambia sus cotas y su tipo (los tres campos viajan completos: `null` borra una cota)."""
        await self.escribir(
            obra_id, nivel_id, rol=rol, autor_id=autor_id, tipo=tipo, cota_piso_m=cota_piso_m, altura_entrepiso_m=altura_entrepiso_m, espesor_losa_m=espesor_losa_m, confirmar=True
        )
        return await self.uno(obra_id, nivel_id)

    async def escribir(
        self,
        obra_id: UUID,
        nivel_id: UUID,
        *,
        rol: str,
        autor_id: UUID,
        tipo: str,
        cota_piso_m: Any = None,
        altura_entrepiso_m: Any = None,
        espesor_losa_m: Any = None,
        confirmar: bool = False,
    ) -> None:
        """Lo de ``guardar`` sin dar la respuesta. Con ``confirmar=False`` no hace commit: lo usa quien da de alta la planta y el nivel en una sola transacción (el alta en un paso)."""
        self._exigir_que_edita(rol)
        await self._obra(obra_id)
        catalogo = await self._niveles.nivel_del_catalogo(nivel_id)
        if catalogo is None:
            raise NivelNoEncontrado(f"El nivel {nivel_id} no existe o está fuera de tu alcance.")
        actual = await self._niveles.nivel(obra_id, nivel_id)
        if tipo == "azotea" and actual is not None and actual["tipo"] != "azotea":
            raise ErrorDeNivelDeObra("Una planta o la cimentación de la obra no puede pasar a ser la azotea: la azotea es un nivel propio (la última planta + 1).")
        otras_plantas = [
            f["numero_de_nivel"] for f in await self._niveles.niveles(obra_id) if f["tipo"] == "planta" and str(f["nivel_id"]) != str(nivel_id)
        ]
        datos = validar_nivel_de_obra(
            tipo=tipo,
            numero_de_nivel=catalogo["numero_de_nivel"],
            numeros_de_plantas=otras_plantas,
            cota_piso_m=cota_piso_m,
            altura_entrepiso_m=altura_entrepiso_m,
            espesor_losa_m=espesor_losa_m,
        )
        # Las zonas heredan del nivel lo que no ajustan (fase 1.2): no se le puede quitar la cota de la que cuelgan.
        faltan = [
            z["nombre"] for z in await self._niveles.zonas_que_heredan(obra_id, nivel_id)
            if (z["hereda_altura"] and (datos["altura_entrepiso_m"] is None or datos["espesor_losa_m"] is None))
            or (z["hereda_espesor"] and datos["espesor_losa_m"] is None)
        ]
        if faltan:
            raise ErrorDeNivelDeObra(
                f"No se pueden dejar sin altura de entrepiso o sin espesor de losa: la zona {', '.join(faltan)} hereda esas cotas del nivel. Ajústalas en la zona primero."
            )
        async with self._uow:
            await self._niveles.guardar(obra_id, nivel_id, datos, autor_id=autor_id)
            # La azotea es siempre la última planta + 1 (no se captura): al agregar o cambiar una planta se recorre.
            # La azotea cambia de número con las plantas (sale de app.numero_de_planta): se rehacen las tomas, y los usos de losa sin elegir se recalculan.
            if self._usos is not None:
                await self._usos.recalcular(obra_id)
            if await self._niveles.la_obra_tiene_azotea(obra_id) is not None:
                await self._resincronizar(obra_id)
            if confirmar:
                await self._uow.commit()

    async def quitar(self, obra_id: UUID, nivel_id: UUID, *, rol: str) -> None:
        """Quita el nivel de la obra: sus hojas quedan sin nivel (no se borran), sus zonas se van con él, los elementos de esas zonas quedan sin nivel (no se borran) y se rehacen las tomas."""
        self._exigir_que_edita(rol)
        await self._obra(obra_id)
        async with self._uow:
            if not await self._niveles.quitar(obra_id, nivel_id):
                raise NivelDeObraNoEncontrado(f"La obra {obra_id} no tiene el nivel {nivel_id}.")
            if self._usos is not None:
                await self._usos.recalcular(obra_id)
            await self._niveles.la_obra_tiene_azotea(obra_id)  # quitar una planta baja la azotea
            await self._resincronizar(obra_id)
            await self._uow.commit()

    async def fijar_nivel_del_plano(self, plano_id: UUID, nivel_de_obra_id: UUID | None, *, rol: str) -> dict[str, Any]:
        """Asigna la hoja a un nivel de SU obra (o la deja sin nivel con `None`). Lo que se traza en ella hereda ese nivel cuando no tiene otro."""
        self._exigir_que_edita(rol)
        plano = await self._niveles.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        if nivel_de_obra_id is not None:
            nivel = await self._niveles.nivel_de_obra(nivel_de_obra_id)
            if nivel is None or str(nivel["obra_id"]) != str(plano["obra_id"]):
                raise NivelDeObraNoEncontrado(f"La obra de este plano no tiene el nivel de obra {nivel_de_obra_id}.")
        if str(plano["nivel_de_obra_id"] or "") != str(nivel_de_obra_id or "") and await self._niveles.zonas_de_la_hoja(plano_id):
            raise ErrorDeNivelDeObra("La hoja tiene zonas de losa, que son subdivisión de su nivel: bórralas antes de cambiar o quitar el nivel de la hoja.")
        cambia_de_planta = str(plano["nivel_de_obra_id"] or "") != str(nivel_de_obra_id or "")
        # El nivel elegido al trazar es de la planta de la hoja: al cambiar de planta, sus muros lo sueltan (también lo hace la base) y se dice cuántos fueron.
        sueltan = await self._niveles.muros_con_nivel_elegido(plano_id) if cambia_de_planta else 0
        async with self._uow:
            await self._niveles.fijar_nivel_del_plano(plano_id, nivel_de_obra_id)
            await self._resincronizar(UUID(str(plano["obra_id"])))
            await self._uow.commit()
        return {"plano_id": plano_id, "nivel_de_obra_id": nivel_de_obra_id, "muros_sin_nivel": sueltan}
