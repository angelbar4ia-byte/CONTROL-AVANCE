"""Los acabados de un tipo de espacio como partidas (migración 0188; decisión del usuario del 2026-12-13).

`MedidorDeAcabados` junta lo que el dominio necesita (`domain.cuantificacion.acabados_de_espacio`): por cada espacio con acabados que apuntan a un concepto, su área, las subzonas de
su piso y las caras de muro que le dan, medidas a paño con la altura y los vanos de cada tramo. El dominio dice qué cantidad es cada acabado y aquí se resuelve en qué partida del árbol
cae. `TomasDeAcabados` las vuelve `Aporte`s: la escritura sigue siendo solo de la función de aportes (`SincronizarTomas` → `aplicar_aportes`); nada se escribe aquí.
"""

from __future__ import annotations

import math
from dataclasses import replace
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import altura_del_muro
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.lugares_de_obra import LugaresDeLaObra
from obractrl.application.puertos.acabados_de_espacio import RepositorioAcabadosDeEspacio
from obractrl.domain.cuantificacion.acabados_de_espacio import (
    CaraDeMuro,
    LineaDeAcabado,
    Vano,
    intervalos_por_lado,
    largo_de_intervalos,
    lineas_de_acabado,
    vanos_frente_a,
)
from obractrl.domain.cuantificacion.aportes import Aporte, aporte_de_acabado
from obractrl.domain.cuantificacion.partidas_de_obra import MotivoSinPartida
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["GestionarAcabadosDeEspacio", "MedidorDeAcabados", "TomasDeAcabados"]

_LARGO_MINIMO_M = Decimal("0.10")
"""Un tramo más corto que esto no avisa si su cara no coincide con el contorno: es un resto, no un muro."""


def _con_acabados(espacio: dict[str, Any], subzonas: list[dict[str, Any]]) -> bool:
    t = espacio["tipo_efectivo"]
    return any(t.get(a) is not None for a in ("piso", "plafon", "muro", "azulejo")) or any(s["concepto"] is not None for s in subzonas)


class MedidorDeAcabados:
    def __init__(self, *, repo: RepositorioAcabadosDeEspacio, trazos: Any, parametrico: Any | None, capas_de_muro: Any | None = None) -> None:
        self._capas_de_muro = capas_de_muro
        self._repo = repo
        self._trazos = trazos
        self._parametrico = parametrico

    async def _caras(self, obra_id: UUID, pedidos: dict[UUID, dict[str, Any]], *, solo_sus_muros: bool = False) -> dict[UUID, list[CaraDeMuro]]:
        """Las caras de muro que cada espacio de `pedidos` (los que tienen concepto de muro o de azulejo) tiene enfrente, medidas a paño: salen de su contorno contra todos los
        muros de la red de su hoja y versión, y no de a qué cuarto quedó ligado cada lado (un muro de una pieza pasa por varios y solo guarda uno)."""
        caras: dict[UUID, list[CaraDeMuro]] = {e: [] for e in pedidos}
        por_hoja: dict[tuple[str, int], list[UUID]] = {}
        for espacio_id, e in pedidos.items():
            # Uno dibujado a mano no sigue a la red, y uno que se abrió conserva un contorno viejo: ninguno tiene caras que medir.
            if e["contorno_origen"] == "red" and e["recinto_cerrado"]:
                por_hoja.setdefault((str(e["plano_id"]), int(e["version_plano"])), []).append(espacio_id)
        if not por_hoja:
            return caras
        enfrente: list[tuple[UUID, UUID, str, dict[str, Any], list[tuple[float, float]], str | None]] = []
        for t in await self._repo.tramos_con_caras(obra_id):
            for espacio_id in por_hoja.get((str(t["plano_id"]), int(t["version_plano"])), []):
                for lado, intervalos, error in self._enfrente(t, espacio_id, pedidos[espacio_id]):
                    enfrente.append((espacio_id, UUID(str(t["trazo_id"])), lado, t, intervalos, error))
        # Las caras que ya miden las capas de su muro (lado `a` es la izquierda del sentido del trazo).
        con_capas: set[tuple[UUID, str]] = set()
        if self._capas_de_muro is not None and enfrente:
            suyos = {str(trazo_id) for _, trazo_id, _, _, _, _ in enfrente} if solo_sus_muros else None
            for muro in await self._capas_de_muro.muros(obra_id, de_trazos=suyos):
                con_capas.update((muro.trazo_id, {"a": "izq", "b": "der"}[lado]) for lado, medido in muro.lados.items() if medido.capas)
        medidos: dict[UUID, tuple[Decimal | None, tuple[Vano, ...], str | None]] = {}
        for espacio_id, trazo_id, lado, t, intervalos, error in enfrente:
            if error is not None:
                cara = CaraDeMuro(trazo_id, None, None, error=error)
            elif not intervalos:
                cara = CaraDeMuro(trazo_id, Decimal(0), Decimal(0))
            else:
                if trazo_id not in medidos:
                    medidos[trazo_id] = await self._altura_y_vanos(trazo_id)
                altura, vanos, sin_altura = medidos[trazo_id]
                if sin_altura is not None:
                    cara = CaraDeMuro(trazo_id, None, None, error=sin_altura)
                else:
                    largo_muro = math.hypot(float(t["bx"]) - float(t["ax"]), float(t["by"]) - float(t["ay"])) * float(t["escala"])
                    cara = CaraDeMuro(trazo_id, largo_de_intervalos(intervalos), altura, vanos_frente_a(vanos, intervalos, largo_muro))
            caras[espacio_id].append(replace(cara, con_capas=(trazo_id, lado) in con_capas))
        return caras

    @staticmethod
    def _enfrente(t: dict[str, Any], espacio_id: UUID, espacio: dict[str, Any]) -> list[tuple[str, list[tuple[float, float]], str | None]]:
        """`(lado, intervalos, error)` de cada lado de un muro que cuenta para el espacio. Un lado ligado a él que no coincide con su contorno detiene la cuenta."""
        escala = t["escala"]
        if escala is None or float(escala) <= 0:
            return [("izq", [], "el plano de uno de sus muros no tiene escala calibrada")]
        if espacio["pano"] is None:
            return [("izq", [], "el espacio no tiene contorno a paño")]
        escala_f = float(escala)
        a, b = (float(t["ax"]), float(t["ay"])), (float(t["bx"]), float(t["by"]))
        por_lado = intervalos_por_lado(
            [espacio["pano"], *espacio["huecos_pano"]], a, b, grosor_m=float(t["grosor_m"] or 0), alineacion=str(t["alineacion"]), escala=escala_f
        )
        salida: list[tuple[str, list[tuple[float, float]], str | None]] = []
        for lado, intervalos in por_lado.items():
            if largo_de_intervalos(intervalos) > 0:
                salida.append((lado, intervalos, None))
                continue
            ligado = t[f"espacio_{lado}_id"]
            if ligado is None or UUID(str(ligado)) != espacio_id:
                continue
            if Decimal(str(math.dist(a, b) * escala_f)) < _LARGO_MINIMO_M:
                salida.append((lado, [], None))
            else:
                salida.append((lado, [], "la cara de uno de sus muros no coincide con el contorno del espacio (vuelve a confirmar el recinto)"))
        return salida

    async def _altura_y_vanos(self, trazo_id: UUID) -> tuple[Decimal | None, tuple[Vano, ...], str | None]:
        """`(altura, vanos, error)` de un muro."""
        try:
            altura = await altura_del_muro(self._trazos, trazo_id)
        except ErrorDeCuantificacion as e:
            return None, (), f"no se pudo medir la altura de uno de sus muros ({e})"
        vanos = tuple(
            Vano(
                Decimal(str(v["ancho_m"])), Decimal(str(v["alto_m"])), Decimal(str(v.get("antepecho_m") or 0)), int(v["piezas"]),
                Decimal(str(v["posicion_m"])) if v.get("posicion_m") is not None else None,
            )
            for v in await self._trazos.vanos_de_trazo(trazo_id)
            if v["tipo"] != "castillo"
        )
        return altura, vanos, None

    async def lineas(self, obra_id: UUID, solo: UUID | None = None) -> list[dict[str, Any]]:
        """Todas las líneas de acabado de la obra (o solo las del espacio ``solo``), cada una con su partida del árbol y si cuenta. Una línea que no cuenta trae
        su aviso."""
        espacios = [e for e in await self._repo.espacios(obra_id) if solo is None or str(e["id"]) == str(solo)]
        if not espacios:
            return []
        subzonas = await self._repo.subzonas(obra_id)
        con_acabados = [e for e in espacios if _con_acabados(e, subzonas.get(UUID(str(e["id"])), []))]
        if not con_acabados:
            return []
        pedidos = {UUID(str(e["id"])): e for e in con_acabados if e["tipo_efectivo"]["muro"] is not None or e["tipo_efectivo"]["azulejo"] is not None}
        caras = await self._caras(obra_id, pedidos, solo_sus_muros=solo is not None) if pedidos else {}
        lugares = await LugaresDeLaObra.de(self._parametrico, obra_id, cosa=solo)
        salida: list[dict[str, Any]] = []
        for e in con_acabados:
            espacio_id = UUID(str(e["id"]))
            lineas = lineas_de_acabado(
                espacio_id=espacio_id, nombre=e["nombre"], tipo=e["tipo_efectivo"], area_m2=Decimal(str(e["area_m2"])) if e["area_m2"] is not None else None,
                subzonas=subzonas.get(espacio_id, []), caras=caras.get(espacio_id, []),
            )
            for ln in lineas:
                salida.append(self._resolver(ln, e, lugares))
        return salida

    @staticmethod
    def _resolver(ln: LineaDeAcabado, espacio: dict[str, Any], lugares: LugaresDeLaObra) -> dict[str, Any]:
        estado, aviso = ln.estado, ln.aviso
        partida = actividad = sin = None
        if ln.concepto_id is not None:
            cara = "interior" if ln.acabado.value in ("muro", "azulejo") else None
            destino, sin = lugares.resolver(ln.concepto_id, str(ln.concepto_clave or ""), lugares.de_espacio(ln.espacio_id, cara=cara))
            partida, actividad = destino.partida, destino.actividad
        if estado != "cuenta":
            sin = None
        elif sin is not None:
            estado = "elige_su_partida" if sin.motivo is MotivoSinPartida.ELIGE else "falta_partida"
            aviso = sin.texto
            sin = replace(sin, retenido=True)
        return {
            "espacio_id": ln.espacio_id, "espacio_nombre": espacio["nombre"], "nivel_id": espacio["nivel_id"], "acabado": ln.acabado.value, "rotulo": ln.rotulo,
            "origen_id": ln.origen_id, "concepto_id": ln.concepto_id, "concepto_clave": ln.concepto_clave, "cantidad": ln.cantidad, "unidad": ln.unidad,
            "estado": estado, "cuenta": estado == "cuenta", "aviso": aviso,
            "partida_id": partida.id if estado == "cuenta" and partida is not None else None,
            "partida_nombre": (partida.nombre if partida is not None else actividad.nombre if actividad is not None else None) if estado == "cuenta" else None,
            "actividad_id": actividad.id if estado == "cuenta" and actividad is not None else None,
            "sin_partida": sin,
        }


class TomasDeAcabados:
    """Lo que pagan los acabados de los espacios, como `Aporte`s: cada línea que cuenta suma sus m² a su concepto en la partida de su espacio."""

    def __init__(self, *, medidor: MedidorDeAcabados) -> None:
        self._medidor = medidor

    async def aportes_de_la_obra(self, obra_id: UUID, solo: UUID | None = None) -> list[Aporte]:
        salida: list[Aporte] = []
        for ln in await self._medidor.lineas(obra_id, solo=solo):
            if not ln["cuenta"] and ln["sin_partida"] is None:
                continue
            aporte = aporte_de_acabado(
                    origen_id=UUID(str(ln["origen_id"])), espacio_id=UUID(str(ln["espacio_id"])), concepto_id=UUID(str(ln["concepto_id"])), concepto_clave=ln["concepto_clave"],
                    cantidad=ln["cantidad"], partida_id=ln["partida_id"], nombre=f"{ln['rotulo']} de {ln['espacio_nombre']}",
                    nivel_id=UUID(str(ln["nivel_id"])) if ln["nivel_id"] else None,
                )
            salida.append(
                replace(aporte, actividad_id=ln["actividad_id"], sin_partida=ln["sin_partida"], cosa="acabado", cosas=(UUID(str(ln["espacio_id"])),))
            )
        return salida


class GestionarAcabadosDeEspacio:
    """Lee lo que generan los acabados de los espacios de una obra: qué cuenta, en qué partida y qué no cuenta y por qué."""

    def __init__(self, *, repo: RepositorioAcabadosDeEspacio, medidor: MedidorDeAcabados) -> None:
        self._repo = repo
        self._medidor = medidor

    async def de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        if not await self._repo.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")
        return await self._medidor.lineas(obra_id)
