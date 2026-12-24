"""Los muros de concreto de una zona de losa: líneas del plano con espesor y parrilla editables, y su cálculo con la cadena de alturas de los muros.

La longitud y la altura de cada tramo salen de la **misma resolución que ya usan los muros** (`resolver_muro`: altura del trazo > zona de losa > altura base de la
plantilla > 3.00 m, partida en tramos donde cambia la zona de losa); los **vanos** restan (todos menos el castillo, como en la fachada y los muros de tabique). El cálculo
vive en el dominio (`muro_de_concreto`); aquí solo se arma su entrada desde la base. Solo Control de obra escribe (lo exige la API y también RLS). Sin doble conteo:
una línea mide un solo muro de concreto y cada muro cae en **un** espacio. Se paga con dos conceptos nuevos propuestos (EJ-850 y EJ-851): hasta que se autoricen y estén en
el catálogo no cuentan en ninguna partida (regla F7).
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
from obractrl.application.puertos.muro_de_concreto_de_zona import (
    RepositorioMurosDeConcretoDeZona,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.application.puertos.zonas_de_losa import RepositorioZonasDeLosa
from obractrl.domain.cuantificacion.espacios import resolver_matriz_por_espacio
from obractrl.domain.cuantificacion.fachada_por_bandas import (
    se_descuenta_de_la_fachada,
)
from obractrl.domain.cuantificacion.muro_de_concreto import (
    DEFECTOS,
    EntradaMuroDeConcreto,
    ErrorDeMuroDeConcreto,
    TramoDeMuroDeConcreto,
    calcular_muro_de_concreto,
    conceptos_nuevos,
    elemento_de_muro_de_concreto,
    validar_parametros,
)
from obractrl.domain.cuantificacion.partidas_de_obra import Partida
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["GestionarMurosDeConcreto", "GestionarPropuestasDeMuroDeConcreto", "MuroDeConcretoNoEncontrado"]

_PARAMETROS = tuple(DEFECTOS)


class MuroDeConcretoNoEncontrado(ElementoParametricoNoEncontrado):
    """El muro de concreto no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


def _numero(valor: Any) -> Any:
    return float(valor) if isinstance(valor, Decimal) else valor


class GestionarPropuestasDeMuroDeConcreto(GestionarPropuestasDeLosa):
    """Las propuestas de los dos conceptos nuevos del muro de concreto (EJ-850 y EJ-851): el mismo ciclo y la misma tabla que la losa (`propuesta_de_estructura`, 0131)."""

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        if not elemento_de_muro_de_concreto(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de muro de concreto «{elemento_clave}» en la biblioteca.")
        return list(await self._flujo.del_elemento(elemento_clave))

    async def proponer_conceptos_de_muro_de_concreto(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Los dos conceptos nuevos (regla F7), con clave provisional, sin destajo ni precio: el concreto (EJ-850, m³) y el acero con cimbra (EJ-851, m²). Idempotente."""
        if not elemento_de_muro_de_concreto(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de muro de concreto «{elemento_clave}» en la biblioteca.")
        return await self.proponer(conceptos_nuevos(), usuario_id=usuario_id, rol=rol)


class GestionarMurosDeConcreto:
    def __init__(
        self,
        *,
        zonas: RepositorioZonasDeLosa,
        muros: RepositorioMurosDeConcretoDeZona,
        resolutor: Any,
        trazos: Any,
        propuestas: GestionarPropuestasDeMuroDeConcreto,
        uow: UnidadDeTrabajo,
        parametrico: Any | None = None,
        sincronizador: Any | None = None,
    ) -> None:
        # Con el sincronizador de tomas, un muro que se agrega, cambia o quita rehace lo que paga en las partidas (0143).
        self._sincronizador = sincronizador
        # Con el repositorio del Paramétrico (0143), el cálculo dice en qué partida del árbol se mide lo de cada espacio.
        self._parametrico = parametrico
        self._zonas = zonas
        self._muros = muros
        self._resolutor = resolutor
        self._trazos = trazos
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
            "id": f["id"], "zona_id": f["zona_id"], "elemento_clave": f["elemento_clave"], "trazo_id": f["trazo_id"], "espacio_id": f.get("espacio_id"),
            **{c: _numero(f[c]) for c in _PARAMETROS},
        }

    async def muros(self, zona_id: UUID) -> list[dict[str, Any]]:
        await self._zona(zona_id)
        return [self._fila(f) for f in await self._muros.de_la_zona(zona_id)]

    async def _datos(
        self, zona: dict[str, Any], *, elemento_clave: str, trazo_id: UUID, espacio_id: UUID | None, propio: UUID | None = None, **parametros: Any
    ) -> dict[str, Any]:
        if not elemento_de_muro_de_concreto(elemento_clave):
            raise ErrorDeMuroDeConcreto(f"«{elemento_clave}» no es un muro de concreto de la biblioteca (MUR-CONCRETO).")
        validados = validar_parametros(parametros)
        escala, _, obra_id = await self._escala(zona["plano_id"])
        if espacio_id is not None and not await self._muros.espacio_existe(obra_id, espacio_id):
            raise ErrorDeMuroDeConcreto("El espacio no existe en esta obra.")
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if trazo["tipo"] != "LINESTRING" or trazo["hueco_de"] is not None:
            raise ErrorDeMuroDeConcreto("Solo una línea del plano (no un hueco, un polígono ni un punto) puede dar el largo del muro de concreto.")
        if trazo["plano_id"] != zona["plano_id"]:
            raise ErrorDeMuroDeConcreto("La línea es de otro plano que la zona.")
        if _largo_de_linea_m(trazo["geojson"], escala) < 0.001:
            raise ErrorDeMuroDeConcreto("La línea no tiene largo.")
        ya = await self._muros.con_la_linea(trazo_id)
        if ya is not None and ya != propio:
            raise ErrorDeMuroDeConcreto("Esa línea ya mide otro muro de concreto: se contaría dos veces.")
        return {"elemento_clave": elemento_clave, "trazo_id": trazo_id, "espacio_id": espacio_id, **validados}

    async def agregar(self, zona_id: UUID, *, autor_id: UUID, **campos: Any) -> dict[str, Any]:
        zona = await self._zona(zona_id)
        datos = await self._datos(zona, **campos)
        async with self._uow:
            nuevo = await self._muros.agregar(zona_id=zona_id, datos=datos, autor_id=autor_id)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()
        return await self._muro(nuevo)

    async def _muro(self, muro_id: UUID) -> dict[str, Any]:
        f = await self._muros.uno(muro_id)
        if f is None:
            raise MuroDeConcretoNoEncontrado(f"El muro de concreto {muro_id} no existe o no está en tu alcance.")
        return self._fila(f)

    async def cambiar(self, muro_id: UUID, *, espacio_id: Any = CONSERVAR_ESPACIO, **campos: Any) -> dict[str, Any]:
        f = await self._muros.uno(muro_id)
        if f is None:
            raise MuroDeConcretoNoEncontrado(f"El muro de concreto {muro_id} no existe o no está en tu alcance.")
        if espacio_id is CONSERVAR_ESPACIO:
            espacio_id = f.get("espacio_id")
        zona = await self._zona(f["zona_id"])
        datos = await self._datos(zona, espacio_id=espacio_id, propio=muro_id, **campos)
        async with self._uow:
            await self._muros.actualizar(muro_id, datos)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()
        return await self._muro(muro_id)

    async def quitar(self, muro_id: UUID) -> None:
        f = await self._muros.uno(muro_id)
        if f is None:
            raise MuroDeConcretoNoEncontrado(f"El muro de concreto {muro_id} no existe o no está en tu alcance.")
        zona = await self._zona(f["zona_id"])
        async with self._uow:
            await self._muros.eliminar(muro_id)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()

    async def _tramos(self, trazo_id: UUID) -> tuple[list[TramoDeMuroDeConcreto], list[dict[str, Any]], list[str]]:
        """Los tramos del muro con su altura (cadena de alturas de los muros) y los m² de vanos que restan en cada uno (todos menos el castillo)."""
        datos = await self._resolutor.resolver_muro(trazo_id)
        r = datos["resolucion"]
        vanos = [v for v in await self._trazos.vanos_de_trazo(trazo_id) if se_descuenta_de_la_fachada(v.get("tipo"))]
        tramos: list[TramoDeMuroDeConcreto] = []
        origenes: list[dict[str, Any]] = []
        for t in r.tramos:
            m2 = sum(
                (
                    Decimal(str(v["ancho_m"])) * Decimal(str(v["alto_m"])) * int(v.get("piezas") or 1)
                    for v in vanos
                    if t.desde_m - Decimal("0.000001") <= Decimal(str(v["posicion_m"] or 0)) < t.hasta_m - Decimal("0.000001")
                ),
                Decimal(0),
            )
            tramos.append(TramoDeMuroDeConcreto(longitud_m=float(t.longitud_m), altura_m=float(t.altura_media_m), vanos_m2=float(m2)))
            origenes.append({"desde_m": float(t.desde_m), "hasta_m": float(t.hasta_m), "origen_de_altura": t.origen_de_altura})
        return tramos, origenes, [str(a) for a in r.advertencias]

    async def calculo(self, zona_id: UUID) -> dict[str, Any]:
        """Los muros de concreto de la zona con la altura y los vanos de su línea, el estado de sus conceptos y lo que paga cada espacio. Un muro con un dato que
        no vale se devuelve con su `error` y sin cálculo."""
        zona = await self._zona(zona_id)
        plano_id = zona["plano_id"]
        _, escala_definida, obra_id = await self._escala(plano_id)
        calculados: list[dict[str, Any]] = []
        for f in await self._muros.de_la_zona(zona_id):
            item: dict[str, Any] = {
                "id": f["id"], "trazo_id": f["trazo_id"], "espacio_id": f.get("espacio_id"), "origen_de_altura": [], "error": None, "calculo": None,
            }
            try:
                tramos, origenes, avisos = await self._tramos(UUID(str(f["trazo_id"])))
                item["origen_de_altura"] = origenes
                r = calcular_muro_de_concreto(
                    EntradaMuroDeConcreto(
                        tramos=tuple(tramos), espacio_id=str(f["espacio_id"]) if f.get("espacio_id") else None, **{c: _numero(f[c]) for c in _PARAMETROS}
                    )
                )
            except (ErrorDeMuroDeConcreto, ErrorDeCuantificacion) as e:
                item["error"] = str(e)
                calculados.append(item)
                continue
            r["advertencias"] = [*avisos, *r["advertencias"]]
            if await self._trazos.plantilla_de_muro(UUID(str(f["trazo_id"]))) is not None:
                r["advertencias"].append(
                    "La línea tiene una plantilla de muro de mampostería: si también se mide como muro de tabique o sillar, la mampostería se cuenta junto con el concreto."
                )
            if not escala_definida:
                r["advertencias"].insert(0, "El plano no tiene escala calibrada: se toma 1 unidad de plano = 1 m para el largo.")
            for c in r["conceptos"]:
                c["propuesta"] = await self._propuestas.estado_de(c["concepto"]["clave"]) if c["concepto"]["provisional"] else None
            item["calculo"] = r
            calculados.append(item)
        validas = [c["calculo"] for c in calculados if c["calculo"] is not None]
        por_espacio = await self._por_espacio(obra_id, zona_id, _juntar_por_espacio(validas))
        return {
            "zona": {"id": zona["id"], "plano_id": plano_id, "nombre": zona["nombre"], "nivel": zona["nivel"], "cota_piso_m": float(zona["cota_piso_m"])},
            "escala_definida": escala_definida,
            "muros": calculados,
            "totales": _totales(validas),
            "por_espacio": por_espacio,
            "advertencias": [f"Un muro de concreto no se puede calcular: {c['error']}" for c in calculados if c["error"]],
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
        """Propone los dos conceptos nuevos del muro de concreto si la zona tiene alguno. Idempotente: lo ya propuesto o autorizado se omite."""
        await self._zona(zona_id)
        if not await self._muros.de_la_zona(zona_id):
            return {"creadas": [], "omitidas": []}
        return await self._propuestas.proponer(conceptos_nuevos(), usuario_id=usuario_id, rol=rol)


def _juntar_por_espacio(calculados: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un grupo por espacio con las cantidades sumadas por concepto; cada muro cae en un solo espacio, así que la suma de los grupos es la de los muros (sin doble conteo)."""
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
        "area_neta_m2": sum(r["area_neta_m2"] for r in calculados),
        "volumen_m3": sum(r["volumen_m3"] for r in calculados),
        "conceptos": list(conceptos.values()),
    }
