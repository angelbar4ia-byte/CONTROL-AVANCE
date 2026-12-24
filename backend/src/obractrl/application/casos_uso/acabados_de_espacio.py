"""Los acabados de un tipo de espacio como partidas (migración 0188; decisión del usuario del 2026-12-13).

`MedidorDeAcabados` junta lo que el dominio necesita (`domain.cuantificacion.acabados_de_espacio`): por cada espacio con acabados que apuntan a un concepto, su área, las subzonas de
su piso y las caras de muro que le dan, medidas a paño con la altura y los vanos de cada tramo. El dominio dice qué cantidad es cada acabado y aquí se resuelve en qué partida del árbol
cae. `TomasDeAcabados` las vuelve `Aporte`s: la escritura sigue siendo solo de la función de aportes (`SincronizarTomas` → `aplicar_aportes`); nada se escribe aquí.
"""

from __future__ import annotations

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
    largo_de_cara_m,
    lineas_de_acabado,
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
        """Las caras de tramo que dan a cada espacio de `pedidos` (los que tienen concepto de muro o de azulejo), medidas a paño."""
        caras: dict[UUID, list[CaraDeMuro]] = {e: [] for e in pedidos}
        tramos = await self._repo.tramos_con_caras(obra_id)
        # Las caras que ya miden las capas de su muro (lado `a` es la izquierda del sentido del trazo).
        con_capas: set[tuple[UUID, str]] = set()
        if self._capas_de_muro is not None and tramos:
            suyos = None
            if solo_sus_muros:
                suyos = {str(t["trazo_id"]) for t in tramos if any(t[c] is not None and UUID(str(t[c])) in pedidos for c in ("espacio_izq_id", "espacio_der_id"))}
            for muro in await self._capas_de_muro.muros(obra_id, de_trazos=suyos):
                con_capas.update((muro.trazo_id, {"a": "izq", "b": "der"}[lado]) for lado, medido in muro.lados.items() if medido.capas)
        for t in tramos:
            trazo_id = UUID(str(t["trazo_id"]))
            lados: dict[UUID, list[str]] = {}
            for lado, cual in (("izq", t["espacio_izq_id"]), ("der", t["espacio_der_id"])):
                if cual is not None and UUID(str(cual)) in pedidos:
                    lados.setdefault(UUID(str(cual)), []).append(lado)
            for espacio_id, de_lados in lados.items():
                # Un muro suelto da con sus dos caras al mismo cuarto: las que miden sus capas van aparte de las que no.
                grupos = [[x for x in de_lados if ((trazo_id, x) in con_capas) is tiene] for tiene in (True, False)]
                grupos = [g for g in grupos if g]
                for grupo in grupos:
                    cara = await self._cara(trazo_id, t, pedidos[espacio_id], grupo, solo_lado=grupo[0] if len(grupos) > 1 else None)
                    caras[espacio_id].append(replace(cara, con_capas=(trazo_id, grupo[0]) in con_capas))
        return caras

    async def _cara(
        self, trazo_id: UUID, t: dict[str, Any], espacio: dict[str, Any], lados: list[str], *, solo_lado: str | None = None
    ) -> CaraDeMuro:
        escala = t["escala"]
        if escala is None or float(escala) <= 0:
            return CaraDeMuro(trazo_id, None, None, error="el plano de uno de sus muros no tiene escala calibrada")
        if espacio["pano"] is None:
            return CaraDeMuro(trazo_id, None, None, error="el espacio no tiene contorno a paño")
        escala_f = float(escala)
        g = float(t["grosor_m"] or 0) / escala_f
        izq, der = {"izquierda": (g, 0.0), "derecha": (0.0, g)}.get(str(t["alineacion"]), (g / 2.0, g / 2.0))
        distancias = [izq if lado == "izq" else der for lado in lados]
        a, b = (float(t["ax"]), float(t["ay"])), (float(t["bx"]), float(t["by"]))
        largo = largo_de_cara_m([espacio["pano"], *espacio["huecos_pano"]], a, b, distancias, escala_f, solo_lado=solo_lado)
        if largo <= 0:
            largo_eje = Decimal(str(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 * escala_f))
            if largo_eje < _LARGO_MINIMO_M:
                return CaraDeMuro(trazo_id, Decimal(0), Decimal(0))
            return CaraDeMuro(trazo_id, None, None, error="la cara de uno de sus muros no coincide con el contorno del espacio (vuelve a confirmar el recinto)")
        try:
            altura = await altura_del_muro(self._trazos, trazo_id)
        except ErrorDeCuantificacion as e:
            return CaraDeMuro(trazo_id, None, None, error=f"no se pudo medir la altura de uno de sus muros ({e})")
        vanos = tuple(
            Vano(Decimal(str(v["ancho_m"])), Decimal(str(v["alto_m"])), Decimal(str(v.get("antepecho_m") or 0)), int(v["piezas"]))
            for v in await self._trazos.vanos_de_trazo(trazo_id)
            if v["tipo"] != "castillo"
        )
        return CaraDeMuro(trazo_id, largo, altura, vanos)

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
