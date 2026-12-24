"""Las zapatas corridas de una zona de losa: líneas del plano con ancho, peralte y desplante (cotas); concreto, acero y cimbra por geometría; excavación y relleno incluidos.

La longitud sale de la línea del plano y de su escala **al calcular**; el desplante (el fondo de la zapata), tecleado o de un **punto de nivel exterior** del plano (si el punto
cambia, la zapata cambia), con la misma lógica de cotas que el cimiento de la Fase 4b; el terreno arranca en el piso de la zona salvo que se teclee. El cálculo vive en el dominio
(`zapata_corrida`); aquí solo se arma su entrada desde la base. Solo Control de obra escribe (lo exige la API y también RLS). **Sin doble conteo**: una línea mide una sola zapata
corrida y **no** puede medir además un muro de cimentación (un solo cimiento por línea, Q107: lo exige también la base); cada zapata cae en **un** espacio. Se paga con un concepto
nuevo propuesto (EJ-860): hasta que se autorice y esté en el catálogo no cuenta en ninguna partida (regla F7).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import TrazoNoEncontrado
from obractrl.application.casos_uso.elementos_parametricos import (
    ElementoParametricoNoEncontrado,
)
from obractrl.application.casos_uso.lugares_de_obra import regla_para_lo_calculado
from obractrl.application.casos_uso.matriz_de_losa import (
    CONSERVAR_ESPACIO,
    _largo_de_linea_m,
)
from obractrl.application.casos_uso.propuestas_de_losa import (
    GestionarPropuestasDeLosa,
)
from obractrl.application.casos_uso.zonas_de_losa import ZonaDeLosaNoEncontrada
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.application.puertos.zapata_corrida_de_zona import (
    RepositorioZapatasCorridasDeZona,
)
from obractrl.application.puertos.zonas_de_losa import RepositorioZonasDeLosa
from obractrl.domain.cuantificacion.espacios import resolver_matriz_por_espacio
from obractrl.domain.cuantificacion.partidas_de_obra import Partida
from obractrl.domain.cuantificacion.zapata_corrida import (
    DEFECTOS,
    EntradaZapataCorrida,
    ErrorDeZapataCorrida,
    calcular_zapata_corrida,
    concepto_nuevo_de,
    elemento_de_zapata_corrida,
    validar_parametros,
)

__all__ = ["GestionarPropuestasDeZapataCorrida", "GestionarZapatasCorridas", "ZapataCorridaNoEncontrada"]

_PARAMETROS = tuple(DEFECTOS)
_COTAS = ("cota_desplante_m", "cota_terreno_m")


class ZapataCorridaNoEncontrada(ElementoParametricoNoEncontrado):
    """La zapata corrida no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


def _numero(valor: Any) -> Any:
    return float(valor) if isinstance(valor, Decimal) else valor


class GestionarPropuestasDeZapataCorrida(GestionarPropuestasDeLosa):
    """Las propuestas del concepto nuevo de la zapata corrida (EJ-860): el mismo ciclo y la misma tabla que la losa (`propuesta_de_estructura`, 0131)."""

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        if not elemento_de_zapata_corrida(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de zapata corrida «{elemento_clave}» en la biblioteca.")
        return list(await self._flujo.del_elemento(elemento_clave))

    async def proponer_concepto_de_zapata_corrida(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """El concepto nuevo por metro (regla F7), con clave provisional, sin destajo ni precio, con la excavación y el relleno de la zanja incluidos. Idempotente."""
        if not elemento_de_zapata_corrida(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de zapata corrida «{elemento_clave}» en la biblioteca.")
        return await self.proponer([concepto_nuevo_de()], usuario_id=usuario_id, rol=rol)


class GestionarZapatasCorridas:
    def __init__(
        self,
        *,
        zonas: RepositorioZonasDeLosa,
        zapatas: RepositorioZapatasCorridasDeZona,
        cimientos: Any,
        propuestas: GestionarPropuestasDeZapataCorrida,
        uow: UnidadDeTrabajo,
        parametrico: Any | None = None,
        sincronizador: Any | None = None,
    ) -> None:
        # Con el sincronizador de tomas, una zapata que se agrega, cambia o quita rehace lo que paga en las partidas (0143).
        self._sincronizador = sincronizador
        # Con el repositorio del Paramétrico (0143), el cálculo dice en qué partida del árbol se mide lo de cada espacio.
        self._parametrico = parametrico
        self._zonas = zonas
        self._zapatas = zapatas
        # El repositorio de los muros de cimentación (0146): una línea sirve a un solo cimiento.
        self._cimientos = cimientos
        self._propuestas = propuestas
        self._uow = uow

    async def _zona(self, zona_id: UUID) -> dict[str, Any]:
        z = await self._zonas.zona(zona_id)
        if z is None:
            raise ZonaDeLosaNoEncontrada(f"La zona de losa {zona_id} no existe o no está en tu alcance.")
        return z

    async def _escala(self, plano_id: UUID) -> tuple[float, bool, UUID]:
        plano = await self._zonas.plano(plano_id)
        if plano is None:
            raise ZonaDeLosaNoEncontrada(f"El plano {plano_id} no existe o no está en tu alcance.")
        definida = plano["escala_m_por_unidad"] is not None
        return (float(plano["escala_m_por_unidad"]) if definida else 1.0), definida, plano["obra_id"]

    async def _resincronizar(self, plano_id: UUID) -> None:
        if self._sincronizador is None:
            return
        _, _, obra_id = await self._escala(plano_id)
        await self._sincronizador.de_la_obra(obra_id)

    @staticmethod
    def _fila(f: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": f["id"], "zona_id": f["zona_id"], "elemento_clave": f["elemento_clave"], "trazo_id": f["trazo_id"], "punto_nivel_id": f.get("punto_nivel_id"),
            "espacio_id": f.get("espacio_id"), **{c: _numero(f.get(c)) for c in (*_PARAMETROS, *_COTAS)},
        }

    async def zapatas(self, zona_id: UUID) -> list[dict[str, Any]]:
        await self._zona(zona_id)
        return [self._fila(f) for f in await self._zapatas.de_la_zona(zona_id)]

    async def _datos(
        self, zona: dict[str, Any], *, elemento_clave: str, trazo_id: UUID, cota_desplante_m: float | None, punto_nivel_id: UUID | None, cota_terreno_m: float | None,
        espacio_id: UUID | None, propio: UUID | None = None, **parametros: Any,
    ) -> dict[str, Any]:
        if not elemento_de_zapata_corrida(elemento_clave):
            raise ErrorDeZapataCorrida(f"«{elemento_clave}» no es una zapata corrida de la biblioteca (ZAP-CORRIDA).")
        validados = validar_parametros(parametros)
        if cota_desplante_m is None and punto_nivel_id is None and not (zona.get("tipo_de_nivel") == "cimentacion" and zona.get("cota_del_nivel_m") is not None):
            raise ErrorDeZapataCorrida("Falta la cota de desplante: teclea una o elige un punto de nivel exterior del plano.")
        for que, cota in (("desplante", cota_desplante_m), ("terreno", cota_terreno_m)):
            if cota is not None and not -30.0 <= cota <= 100.0:
                raise ErrorDeZapataCorrida(f"La cota de {que} va de -30 a 100 m.")
        escala, _, obra_id = await self._escala(zona["plano_id"])
        if punto_nivel_id is not None:
            puntos = {UUID(str(p["id"])) for p in await self._zonas.puntos_de_nivel(zona["plano_id"])}
            if punto_nivel_id not in puntos:
                raise ErrorDeZapataCorrida("El punto de nivel no existe en este plano: marca un punto de nivel exterior con su cota.")
        if espacio_id is not None and not await self._zapatas.espacio_existe(obra_id, espacio_id):
            raise ErrorDeZapataCorrida("El espacio no existe en esta obra.")
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if trazo["tipo"] != "LINESTRING" or trazo["hueco_de"] is not None:
            raise ErrorDeZapataCorrida("Solo una línea del plano (no un hueco, un polígono ni un punto) puede dar la longitud de la zapata corrida.")
        if trazo["plano_id"] != zona["plano_id"]:
            raise ErrorDeZapataCorrida("La línea es de otro plano que la zona.")
        if _largo_de_linea_m(trazo["geojson"], escala) < 0.001:
            raise ErrorDeZapataCorrida("La línea no tiene largo.")
        ya = await self._zapatas.con_la_linea(trazo_id)
        if ya is not None and ya != propio:
            raise ErrorDeZapataCorrida("Esa línea ya mide otra zapata corrida: se contaría dos veces.")
        if await self._cimientos.con_la_linea(trazo_id) is not None:
            raise ErrorDeZapataCorrida("Esa línea ya mide un muro de cimentación: una línea mide un solo cimiento (zapata corrida o muro de piedra).")
        return {
            "elemento_clave": elemento_clave, "trazo_id": trazo_id, "cota_desplante_m": cota_desplante_m, "punto_nivel_id": punto_nivel_id, "cota_terreno_m": cota_terreno_m,
            "espacio_id": espacio_id, **validados,
        }

    async def agregar(self, zona_id: UUID, *, autor_id: UUID, **campos: Any) -> dict[str, Any]:
        zona = await self._zona(zona_id)
        datos = await self._datos(zona, **campos)
        async with self._uow:
            nuevo = await self._zapatas.agregar(zona_id=zona_id, datos=datos, autor_id=autor_id)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()
        return await self._zapata(nuevo)

    async def _zapata(self, zapata_id: UUID) -> dict[str, Any]:
        f = await self._zapatas.uno(zapata_id)
        if f is None:
            raise ZapataCorridaNoEncontrada(f"La zapata corrida {zapata_id} no existe o no está en tu alcance.")
        return self._fila(f)

    async def cambiar(self, zapata_id: UUID, *, espacio_id: Any = CONSERVAR_ESPACIO, **campos: Any) -> dict[str, Any]:
        f = await self._zapatas.uno(zapata_id)
        if f is None:
            raise ZapataCorridaNoEncontrada(f"La zapata corrida {zapata_id} no existe o no está en tu alcance.")
        if espacio_id is CONSERVAR_ESPACIO:
            espacio_id = f.get("espacio_id")
        zona = await self._zona(f["zona_id"])
        datos = await self._datos(zona, espacio_id=espacio_id, propio=zapata_id, **campos)
        async with self._uow:
            await self._zapatas.actualizar(zapata_id, datos)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()
        return await self._zapata(zapata_id)

    async def quitar(self, zapata_id: UUID) -> None:
        f = await self._zapatas.uno(zapata_id)
        if f is None:
            raise ZapataCorridaNoEncontrada(f"La zapata corrida {zapata_id} no existe o no está en tu alcance.")
        zona = await self._zona(f["zona_id"])
        async with self._uow:
            await self._zapatas.eliminar(zapata_id)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()

    async def calculo(self, zona_id: UUID) -> dict[str, Any]:
        """Las zapatas de la zona con las cotas de la zona y los puntos de nivel del plano, la longitud de su línea, el estado de su concepto y lo que paga cada espacio. Una zapata con
        un dato que no vale se devuelve con su `error` y sin cálculo."""
        zona = await self._zona(zona_id)
        plano_id = zona["plano_id"]
        escala, escala_definida, obra_id = await self._escala(plano_id)
        puntos = {UUID(str(p["id"])): float(p["cota_m"]) for p in await self._zonas.puntos_de_nivel(plano_id)}
        calculados: list[dict[str, Any]] = []
        en_cimentacion = zona.get("tipo_de_nivel") == "cimentacion"
        for f in await self._zapatas.de_la_zona(zona_id):
            if f.get("cota_desplante_m") is not None:
                desplante, origen_d = float(f["cota_desplante_m"]), "explicita"
            elif f.get("punto_nivel_id") is not None and UUID(str(f["punto_nivel_id"])) in puntos:
                desplante, origen_d = puntos[UUID(str(f["punto_nivel_id"]))], "punto_de_nivel"
            elif en_cimentacion and zona.get("cota_del_nivel_m") is not None:
                desplante, origen_d = float(zona["cota_del_nivel_m"]), "nivel_de_cimentacion"
            else:
                desplante, origen_d = None, "sin_cota"
            # En el nivel de cimentación la excavación arranca, por omisión, en el piso de planta baja (fase 2.5), no en el piso de la zona.
            piso_del_terreno = float(zona["cota_piso_pb_m"]) if en_cimentacion and zona.get("cota_piso_pb_m") is not None else float(zona["cota_piso_m"])
            terreno, origen_t = (float(f["cota_terreno_m"]), "explicita") if f.get("cota_terreno_m") is not None else (piso_del_terreno, "piso_de_la_zona")
            longitud = max(_largo_de_linea_m(f["geojson"], escala) - float(f.get("recorte_m") or 0), 0.0) if f.get("geojson") else 0.0
            item: dict[str, Any] = {
                "id": f["id"], "trazo_id": f["trazo_id"], "punto_nivel_id": f.get("punto_nivel_id"), "espacio_id": f.get("espacio_id"),
                "origen_de_cotas": {"desplante": origen_d, "terreno": origen_t}, "longitud_m": longitud, "error": None, "calculo": None,
            }
            if desplante is None:
                item["error"] = "El punto de nivel del desplante ya no existe y no hay cota tecleada: teclea la cota de desplante."
                calculados.append(item)
                continue
            try:
                r = calcular_zapata_corrida(
                    EntradaZapataCorrida(
                        longitud_m=longitud, cota_desplante_m=desplante, cota_terreno_m=terreno, espacio_id=str(f["espacio_id"]) if f.get("espacio_id") else None,
                        **{c: _numero(f[c]) for c in _PARAMETROS},
                    )
                )
            except ErrorDeZapataCorrida as e:
                item["error"] = str(e)
                calculados.append(item)
                continue
            if not escala_definida:
                r["advertencias"].insert(0, "El plano no tiene escala calibrada: se toma 1 unidad de plano = 1 m para la longitud.")
            for c in r["conceptos"]:
                c["propuesta"] = await self._propuestas.estado_de(c["concepto"]["clave"]) if c["concepto"]["provisional"] else None
            item["calculo"] = r
            calculados.append(item)
        validas = [c["calculo"] for c in calculados if c["calculo"] is not None]
        por_espacio = await self._por_espacio(obra_id, zona_id, _juntar_por_espacio(validas))
        return {
            "zona": {"id": zona["id"], "plano_id": plano_id, "nombre": zona["nombre"], "nivel": zona["nivel"], "cota_piso_m": float(zona["cota_piso_m"])},
            "escala_definida": escala_definida,
            "zapatas": calculados,
            "totales": _totales(validas),
            "por_espacio": por_espacio,
            "advertencias": [f"Una zapata corrida no se puede calcular: {c['error']}" for c in calculados if c["error"]],
        }

    async def _por_espacio(self, obra_id: UUID, zona_id: UUID, grupos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nombres: dict[UUID, str] = {}
        partidas: list[Partida] = []
        concepto_id_de: dict[str, UUID] = {}
        if self._parametrico is not None:
            nombres = {UUID(str(e["id"])): e["nombre"] for e in (await self._parametrico.capas(obra_id)).get("espacios", [])}
            partidas = [
                Partida(
                    id=f["id"], concepto_id=f["concepto_id"], nivel_id=f["nivel_id"], etapa_id=f["etapa_id"], nombre=f["nombre"],
                    orden=f["orden"], espacio_id=f.get("espacio_id"),
                )
                for f in await self._parametrico.partidas(obra_id)
            ]
            for clave in sorted({c["concepto"]["clave"] for g in grupos for c in g["conceptos"]}):
                concepto = await self._parametrico.concepto_por_clave(clave)
                if concepto is not None:
                    concepto_id_de[clave] = UUID(str(concepto["id"]))
        regla = await regla_para_lo_calculado(self._parametrico, obra_id, zona_id, grupos)
        return resolver_matriz_por_espacio(grupos, partidas=partidas, concepto_id_de=concepto_id_de, nombres=nombres, regla=regla)

    async def proponer_conceptos(self, zona_id: UUID, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Propone el concepto nuevo de la zapata corrida si la zona tiene alguna. Idempotente: lo ya propuesto o autorizado se omite."""
        await self._zona(zona_id)
        if not await self._zapatas.de_la_zona(zona_id):
            return {"creadas": [], "omitidas": []}
        return await self._propuestas.proponer([concepto_nuevo_de()], usuario_id=usuario_id, rol=rol)


def _juntar_por_espacio(calculados: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un grupo por espacio con las cantidades sumadas; cada zapata cae en un solo espacio, así que la suma de los grupos es la de las zapatas (sin doble conteo)."""
    grupos: dict[str | None, dict[str, Any]] = {}
    for r in calculados:
        for g in r["por_espacio"]:
            suyo = grupos.setdefault(g["espacio_id"], {"espacio_id": g["espacio_id"], "conceptos": {}})
            for c in g["conceptos"]:
                previo = suyo["conceptos"].get(c["concepto"]["clave"])
                if previo is None:
                    suyo["conceptos"][c["concepto"]["clave"]] = {**c, "propuesta": next((x.get("propuesta") for x in r["conceptos"] if x["parte"] == c["parte"]), None)}
                else:
                    previo["cantidad"] += c["cantidad"]
    orden = sorted(grupos, key=lambda e: (e is not None, str(e)))
    return [{**grupos[e], "conceptos": list(grupos[e]["conceptos"].values())} for e in orden]


def _totales(calculados: list[dict[str, Any]]) -> dict[str, Any]:
    conceptos: dict[str, dict[str, Any]] = {}
    for r in calculados:
        for c in r["conceptos"]:
            clave = c["concepto"]["clave"]
            previo = conceptos.get(clave)
            if previo is None:
                conceptos[clave] = {"concepto": c["concepto"], "unidad": c["unidad"], "cantidad": c["cantidad"], "propuesta": c.get("propuesta")}
            else:
                previo["cantidad"] += c["cantidad"]
    return {
        "longitud_m": sum(r["longitud_m"] for r in calculados),
        "concreto_m3": sum(r["volumenes"]["concreto_m3"] for r in calculados),
        "excavacion_m3": sum(r["volumenes"]["excavacion_m3"] for r in calculados),
        "relleno_m3": sum(r["volumenes"]["relleno_m3"] for r in calculados),
        "cimbra_m2": sum(r["volumenes"]["cimbra_m2"] for r in calculados),
        "conceptos": list(conceptos.values()),
    }
