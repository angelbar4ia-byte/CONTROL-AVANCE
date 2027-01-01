"""Alineación declarada de dos hojas del mismo nivel (ruteo de recorridos entre hojas; migración 0197).

La persona marca dos puntos homólogos en la hoja de instalaciones y en una hoja base del mismo nivel (por defecto la de arquitectura); aquí se calcula la semejanza
(`domain/cuantificacion/alineacion_de_hojas.py`), se muestra su error y SOLO si cuadra con las escalas calibradas se confirma. Una alineación confirmada hace que el autotrazo de las
instalaciones lea los muros de la hoja base (`autotrazo_de_instalaciones.py`); cada vez que se confirma, se cambia o se borra, los recorridos automáticos de la hoja se rehacen
(los que están a mano no se tocan). Se invalida sola si cambia la versión o la escala de cualquiera de las dos hojas (el repositorio compara lo guardado contra lo que las hojas tienen hoy y entrega `vigente`).

No escribe cantidades: las escribe `aportes.py` desde los recorridos ya trazados.
"""

from __future__ import annotations

import math
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.autotrazo_de_instalaciones import (
    AutotrazoDeInstalaciones,
)
from obractrl.application.casos_uso.cuantificar import PlanoNoEncontrado
from obractrl.application.puertos.alineacion_de_hojas import (
    RepositorioAlineacionDeHojas,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.alineacion_de_hojas import (
    DISTANCIA_MAXIMA_AL_MURO_M,
    DISTANCIA_MINIMA_M,
    TOLERANCIA_DE_ESCALA,
    TOLERANCIA_DE_RESIDUO_M,
    ErrorDeAlineacion,
    evaluar,
    hoja_base_sugerida,
)

__all__ = ["AlineacionNoEncontrada", "GestionarAlineacionDeHojas"]

TOLERANCIAS = {
    "escala": TOLERANCIA_DE_ESCALA,
    "residuo_m": TOLERANCIA_DE_RESIDUO_M,
    "distancia_minima_m": DISTANCIA_MINIMA_M,
    "distancia_maxima_al_muro_m": DISTANCIA_MAXIMA_AL_MURO_M,
}


class AlineacionNoEncontrada(PlanoNoEncontrado):
    """La hoja no tiene alineación (o no existe o salió del alcance: indistinguibles a propósito, §12.4)."""


def _fila_publica(f: dict[str, Any]) -> dict[str, Any]:
    return {
        "plano_id": f["plano_id"],
        "plano_base_id": f["plano_base_id"],
        "plano_base_nombre": f["plano_base_nombre"],
        "puntos_hoja": [[f["a1_x"], f["a1_y"]], [f["a2_x"], f["a2_y"]]],
        "puntos_base": [[f["b1_x"], f["b1_y"]], [f["b2_x"], f["b2_y"]]],
        "escala": f["escala"],
        "giro_grados": math.degrees(f["giro_rad"]),
        "tx": f["tx"],
        "ty": f["ty"],
        "distancia_hoja_m": f["distancia_hoja_m"],
        "distancia_base_m": f["distancia_base_m"],
        "residuo_m": f["residuo_m"],
        "discrepancia_de_escala": f["discrepancia_de_escala"],
        "version_plano": f["version_plano"],
        "version_base": f["version_base"],
        "escala_plano_m_por_unidad": f["escala_plano_m_por_unidad"],
        "escala_base_m_por_unidad": f["escala_base_m_por_unidad"],
        "confirmada_por": f["confirmada_por"],
        "confirmada_en": f["confirmada_en"],
        "vigente": f["vigente"],
        "motivo_de_invalidez": f["motivo_de_invalidez"],
        "texto_de_invalidez": f["texto_de_invalidez"],
    }


def _punto(p: Any) -> tuple[float, float]:
    return (float(p[0]), float(p[1]))


class GestionarAlineacionDeHojas:
    def __init__(self, *, alineaciones: RepositorioAlineacionDeHojas, uow: UnidadDeTrabajo, autotrazo: AutotrazoDeInstalaciones) -> None:
        self._alineaciones = alineaciones
        self._uow = uow
        self._autotrazo = autotrazo

    async def _hoja(self, plano_id: UUID) -> dict[str, Any]:
        h = await self._alineaciones.hoja(plano_id)
        if h is None:
            raise PlanoNoEncontrado(f"La hoja {plano_id} no existe o no está en tu alcance.")
        return h

    _SIN_SUGERIDA = "No hay una hoja base evidente en este nivel: elige con cuál se alinea."
    _NO_HAY = "La hoja {} no tiene alineación."

    def _sugerida(self, hoja: dict[str, Any], candidatas: list[dict[str, Any]]) -> str | None:
        return hoja_base_sugerida([(str(c["id"]), c["nombre"]) for c in candidatas])

    def _exigir_niveles(self, hoja: dict[str, Any], base: dict[str, Any]) -> None:
        if base["nivel_de_obra_id"] != hoja["nivel_de_obra_id"]:
            raise ErrorDeAlineacion("La hoja base debe ser del mismo nivel que la hoja de instalaciones.")

    async def _rehacer(self, plano_id: UUID, *, autor_id: UUID) -> None:
        await self._autotrazo.retrazar_hoja(plano_id, autor_id=autor_id)

    async def de_la_hoja(self, plano_id: UUID) -> dict[str, Any]:
        """La alineación de la hoja (con su vigencia) y lo que la pantalla necesita para proponer otra: las hojas candidatas del mismo nivel y la sugerida."""
        hoja = await self._hoja(plano_id)
        fila = await self._alineaciones.de_la_hoja(plano_id)
        candidatas = await self._alineaciones.candidatas(plano_id)
        return {
            "alineacion": _fila_publica(fila) if fila else None,
            "candidatas": [
                {"id": c["id"], "nombre": c["nombre"], "version": c["version"], "escala_m_por_unidad": c["escala_m_por_unidad"]} for c in candidatas
            ],
            "hoja_base_sugerida": self._sugerida(hoja, candidatas),
            "tolerancias": TOLERANCIAS,
        }

    async def proponer_o_confirmar(
        self,
        plano_id: UUID,
        *,
        plano_base_id: UUID | None,
        puntos_hoja: list[tuple[float, float]],
        puntos_base: list[tuple[float, float]],
        confirmar: bool,
        autor_id: UUID,
    ) -> dict[str, Any]:
        """Calcula el ajuste de las dos hojas con los dos pares de puntos. Sin `confirmar` solo lo devuelve (con su error y por qué no sería aceptable); con `confirmar` lo guarda
        si es aceptable (y rehace los recorridos automáticos de la hoja) o lanza `ErrorDeAlineacion` con los motivos."""
        hoja = await self._hoja(plano_id)
        if hoja["nivel_de_obra_id"] is None:
            raise ErrorDeAlineacion("La hoja no tiene nivel asignado: asígnale su nivel antes de alinearla con otra hoja.")
        candidatas = await self._alineaciones.candidatas(plano_id)
        base_id = plano_base_id
        if base_id is None:
            sugerida = self._sugerida(hoja, candidatas)
            if sugerida is None:
                raise ErrorDeAlineacion(self._SIN_SUGERIDA)
            base_id = UUID(sugerida)
        if base_id == plano_id:
            raise ErrorDeAlineacion("La hoja base debe ser otra hoja.")
        base = await self._hoja(base_id)
        if base["obra_id"] != hoja["obra_id"]:
            raise ErrorDeAlineacion("La hoja base debe ser de la misma obra.")
        self._exigir_niveles(hoja, base)
        if len(puntos_hoja) != 2 or len(puntos_base) != 2:
            raise ErrorDeAlineacion("La alineación necesita exactamente dos puntos en cada hoja.")
        a1, a2 = _punto(puntos_hoja[0]), _punto(puntos_hoja[1])
        b1, b2 = _punto(puntos_base[0]), _punto(puntos_base[1])
        ev = evaluar(a1, a2, b1, b2, escala_hoja_m_por_unidad=hoja["escala_m_por_unidad"], escala_base_m_por_unidad=base["escala_m_por_unidad"])
        propuesta: dict[str, Any] = {
            "plano_id": plano_id,
            "plano_base_id": base_id,
            "plano_base_nombre": base["nombre"],
            "aceptable": ev.aceptable,
            "rechazos": list(ev.rechazos),
            "ajuste": None,
            "confirmada": False,
            "alineacion": None,
        }
        if ev.ajuste is not None:
            aj = ev.ajuste
            propuesta["ajuste"] = {
                "escala": aj.semejanza.escala,
                "giro_grados": aj.semejanza.giro_grados,
                "tx": aj.semejanza.tx,
                "ty": aj.semejanza.ty,
                "distancia_hoja_m": aj.distancia_hoja_m,
                "distancia_base_m": aj.distancia_base_m,
                "residuo_m": aj.residuo_m,
                "discrepancia_de_escala": aj.discrepancia_de_escala,
            }
        if not confirmar:
            return propuesta
        if not ev.aceptable or ev.ajuste is None:
            raise ErrorDeAlineacion("La alineación no se puede confirmar: " + " ".join(ev.rechazos))
        aj = ev.ajuste
        async with self._uow:
            await self._alineaciones.guardar(
                plano_id=plano_id,
                plano_base_id=base_id,
                puntos_hoja=(a1, a2),
                puntos_base=(b1, b2),
                ajuste={
                    "escala": aj.semejanza.escala,
                    "giro_rad": aj.semejanza.giro_rad,
                    "tx": aj.semejanza.tx,
                    "ty": aj.semejanza.ty,
                    "distancia_hoja_m": aj.distancia_hoja_m,
                    "distancia_base_m": aj.distancia_base_m,
                    "residuo_m": aj.residuo_m,
                    "discrepancia_de_escala": aj.discrepancia_de_escala,
                },
                autor_id=autor_id,
            )
            await self._rehacer(plano_id, autor_id=autor_id)
            await self._uow.commit()
        fila = await self._alineaciones.de_la_hoja(plano_id)
        assert fila is not None
        propuesta["confirmada"] = True
        propuesta["alineacion"] = _fila_publica(fila)
        return propuesta

    async def borrar(self, plano_id: UUID, *, autor_id: UUID) -> None:
        """Quita la alineación de la hoja: sus recorridos automáticos vuelven a rutearse por los muros de su propia hoja (o con un codo)."""
        await self._hoja(plano_id)
        async with self._uow:
            if not await self._alineaciones.borrar(plano_id):
                raise AlineacionNoEncontrada(self._NO_HAY.format(plano_id))
            await self._rehacer(plano_id, autor_id=autor_id)
            await self._uow.commit()
