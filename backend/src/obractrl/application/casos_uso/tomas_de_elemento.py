"""Lo que un concepto toma de un elemento paramétrico escribe la cantidad medida de su matriz (D-639, D-630).

Un elemento colocado en el plano (castillo K-1…) trae su receta; cada concepto que sale de él toma una parte y declara en
qué unidad se cuenta. Esa toma, sumada en toda la obra, es la **cantidad medida de la matriz** del concepto dentro de
cada actividad que la tiene (`actividad_matriz`, origen `elemento`). Lo trazado directo sobre la matriz manda sobre lo
tomado (D-584 regla 2: no hay doble conteo), y si la matriz es la que cuenta para el concepto (D-636) la cantidad de la
actividad se rehace con ella.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application import lecturas_recordadas
from obractrl.application.casos_uso.aportes_de_artefactos import (
    aportes_de_artefactos,
    conceptos_del_vano,
)
from obractrl.application.casos_uso.castillos_de_la_red import (
    HojaParaApoyos,
    apoyos_del_tramo,
)
from obractrl.application.casos_uso.conceptos_de_lo_colocado import (
    ancho_de_castillo,
    conceptos_de_lo_colocado,
    nivel_para_conceptos,
    por_espacio,
)
from obractrl.application.casos_uso.cuantificar import (
    _recalcular_nodo,
    altura_del_muro,
    area_de_muro,
)
from obractrl.application.casos_uso.lo_que_sube_un_castillo import (
    lo_que_sube_cada_castillo,
)
from obractrl.application.casos_uso.lugares_de_obra import LugaresDeLaObra, con_su_partida
from obractrl.application.casos_uso.parametrico import vigentes_de_obra
from obractrl.application.lecturas_recordadas import recordando_lecturas
from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    AvisoDeToma,
    FuenteDeAporte,
    aportes_de_pieza,
)
from obractrl.domain.cuantificacion.cadenas_del_muro import (
    apoyos_de_castillos,
    vanos_de_muro,
)
from obractrl.domain.cuantificacion.carpinteria import area_de_pieza_m2
from obractrl.domain.cuantificacion.colocacion_de_plantilla import (
    colocar_plantilla,
    m2_de_castillos_estimados,
    sembrados_por_tipo,
)
from obractrl.domain.cuantificacion.conceptos_de_elemento import (
    partes_sin_concepto,
    ranura_de,
)
from obractrl.domain.cuantificacion.elementos_parametricos import (
    MATERIALES_DE_UN_ELEMENTO,
    lados_por_defecto,
    normalizar_parametros,
    receta,
    toma_por_unidad,
)
from obractrl.domain.cuantificacion.rastro import MotivoSinSumar, Omision
from obractrl.domain.cuantificacion.reglas import (
    ErrorDeCuantificacion,
    TipoNodoCuantificacion,
)

__all__ = ["SincronizarTomas", "filas_de_toma", "totales_de_trazos"]

_TOTALES = {
    "concreto": ("concreto_m3", "m³"),
    "acero": ("acero_kg", "kg"),
    "estribos": ("estribos_kg", "kg"),
    "alambre": ("alambre_kg", "kg"),
    "cimbra": ("cimbra_m2", "m²"),
}


def totales_de_trazos(elementos: dict[Any, dict[str, Any]], trazos: list[dict[str, Any]]) -> dict[Any, dict[str, Any]]:
    """Lo que llevan en total los elementos colocados en esos trazos: la receta de una muestra × lo que aporta cada uno."""
    por_elemento: dict[Any, dict[str, Any]] = {}
    for trazo in trazos:
        e = elementos.get(trazo["elemento_parametrico_id"])
        if e is None:
            continue
        p = normalizar_parametros(e["tipo"], dict(e["parametros"] or {}))
        r = receta(e["tipo"], p)
        q = float(trazo["cantidad"])
        lados = trazo["lados_cimbra"] or lados_por_defecto(e["tipo"], p)
        m2_por_muestra = r["cimbra_m2"].get(lados, 0.0)
        t = por_elemento.setdefault(
            e["id"],
            {
                "elemento_id": e["id"], "clave": e["clave"], "nombre": e["nombre"], "tipo": e["tipo"],
                "unidad": r["unidad"], "colocados": 0, "cantidad": 0.0, "concreto_m3": 0.0, "acero_kg": 0.0,
                "estribos_kg": 0.0, "alambre_kg": 0.0, "cimbra_m2": 0.0, "cimbra_por_lados": {},
            },
        )
        t["colocados"] += 1
        t["cantidad"] += q
        t["concreto_m3"] += r["concreto"] * q
        t["acero_kg"] += r["acero_kg"] * q
        t["estribos_kg"] += r["estribos_kg"] * q
        t["alambre_kg"] += r["alambre_kg"] * q
        t["cimbra_m2"] += m2_por_muestra * q
        t["cimbra_por_lados"][lados] = t["cimbra_por_lados"].get(lados, 0.0) + m2_por_muestra * q
    return por_elemento


def filas_de_toma(
    elementos: dict[Any, dict[str, Any]], totales: dict[Any, dict[str, Any]], vinculos: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Por cada concepto que toma de un elemento colocado: su cantidad en la unidad del concepto y lo que toma."""
    filas: list[dict[str, Any]] = []
    for f in vinculos:
        t = totales.get(f["elemento_id"])
        e = elementos.get(f["elemento_id"])
        if t is None or e is None:
            continue
        toma = {m: bool(v) for m, v in dict(f["toma"] or {}).items() if m in MATERIALES_DE_UN_ELEMENTO}
        u = toma_por_unidad(e["tipo"], dict(e["parametros"] or {}), f["unidad"], toma)
        en_ml = e["tipo"] == "castillo" and f["unidad"] == "ml"
        cantidad = t["colocados"] * u["cantidad_por_muestra"] if en_ml else t["cantidad"]
        filas.append(
            {
                "elemento_id": f["elemento_id"],
                "concepto_id": f["concepto_id"],
                "clave": f["clave"],
                "descripcion": f["descripcion"],
                "unidad": f["unidad"],
                "cantidad": cantidad,
                "materiales": {m: {"cantidad": t[campo], "unidad": un} for m, (campo, un) in _TOTALES.items() if toma.get(m)},
            }
        )
    return filas


def _uuid(valor: Any) -> UUID | None:
    return UUID(str(valor)) if valor else None


_PARTES = ("acero", "concreto", "cimbra")


def _nombre_de_la_parte(instancia: dict[str, Any]) -> str:
    return f"{'Cadena' if instancia.get('metros') is not None else 'Castillo'} {instancia.get('ref') or ''}".strip()


def _medida_de_la_instancia(instancia: dict[str, Any], unidad: str | None = None) -> tuple[Decimal, str]:
    """Cuánto es lo colocado, para decirlo cuando no suma: en la unidad del concepto si la admite y, si no, en la natural (metros la cadena, piezas el castillo)."""
    if instancia.get("metros") is not None:
        return Decimal(str(instancia["metros"])), "ml"
    piezas = Decimal(str(instancia["piezas"]))
    if unidad == "ml" and instancia.get("alto_m") is not None:
        return piezas * Decimal(str(instancia["alto_m"])), "ml"
    return piezas, "pza"


_ESTADOS = {
    "falta_partida": MotivoSinSumar.FALTA_PARTIDA,
    "propuesto": MotivoSinSumar.CONCEPTO_EN_SOLICITUD,
    "unidad_no_admitida": MotivoSinSumar.UNIDAD_NO_ADMITIDA,
}


def _aporte_de_lo_colocado(instancia: dict[str, Any], c: Any) -> Aporte:
    """El aporte de un concepto que paga lo colocado en un muro: de un espacio si el muro está en uno (o compartido), y si no, del elemento."""
    return Aporte(
        fuente=FuenteDeAporte.ESPACIO if c.espacio_id is not None else FuenteDeAporte.ELEMENTO,
        concepto_id=c.concepto_id, cantidad=c.cantidad, unidad=c.unidad, partida_id=c.partida_id,
        origen_id=UUID(str(instancia["elemento_id"])) if instancia.get("elemento_id") else None, espacio_id=c.espacio_id,
        # El nivel del muro (fase 1.2): si su partida no tiene actividades, el aporte se ubica por él y no en todas las actividades del concepto.
        nivel_id=UUID(str(instancia["nivel_id"])) if instancia.get("nivel_id") else None,
        trazo_id=_uuid(instancia.get("trazo_id")), plantilla_id=_uuid(instancia.get("plantilla_id")), elemento_uid=instancia.get("uid") or instancia.get("elemento_uid"),
        concepto_clave=c.clave,
    )


def _cuenta_por_si_mismo(trazo: dict[str, Any]) -> bool:
    """Trazos sin elemento ni plantilla que aun así cambian lo medido de otros: la losa, el punto de nivel exterior y el revestimiento de un muro."""
    return bool(trazo.get("es_losa") or trazo.get("es_nivel_exterior") or trazo.get("es_revestimiento"))


class SincronizarTomas:
    def __init__(
        self,
        *,
        elementos: Any,
        matrices: Any,
        enlaces: Any,
        actividades: Any,
        prototipo_nodos: Any,
        desviaciones: Any,
        parametrico: Any | None = None,
        trazos: Any | None = None,
        losas: Any | None = None,
        rellenos: Any | None = None,
        escaleras: Any | None = None,
        cimientos: Any | None = None,
        muros_de_concreto: Any | None = None,
        zapatas_corridas: Any | None = None,
        instalaciones: Any | None = None,
        instalaciones_electricas: Any | None = None,
        instalaciones_de_gas: Any | None = None,
        castillos_de_la_red: Any | None = None,
        red: Any | None = None,
        cadenas_de_desplante: Any | None = None,
        carpinteria: Any | None = None,
        acabados: Any | None = None,
        capas_de_muro: Any | None = None,
        artefactos: Any | None = None,
    ) -> None:
        # Los artefactos generales colocados (0231): sus conceptos, cada uno en su partida.
        self._artefactos = artefactos
        # Las capas de acabado de los muros (0224): sus m² por cara, en la partida de cada concepto.
        self._capas_de_muro = capas_de_muro
        # Con las zonas de losa (0143), lo que paga la matriz de cada espacio se escribe en la partida de ese espacio.
        self._losas = losas
        # Con los rellenos de las zonas (0144), lo que paga el relleno de cada espacio se escribe en la partida de ese espacio igual que la losa.
        self._rellenos = rellenos
        # Con las escaleras de las zonas (0145), lo que paga la escalera de cada espacio se escribe en la partida de ese espacio igual que la losa.
        self._escaleras = escaleras
        # Con los cimientos de las zonas (0146), lo que paga el cimiento de cada espacio se escribe en la partida de ese espacio igual que la losa.
        self._cimientos = cimientos
        # Con los muros de concreto de las zonas (0151), lo que paga cada muro (concreto y acero con cimbra, conceptos propuestos) se escribe en la partida de su espacio.
        self._muros_de_concreto = muros_de_concreto
        # Con las zapatas corridas de las zonas (0152), lo que paga cada zapata (concepto propuesto por metro) se escribe en la partida de su espacio.
        self._zapatas_corridas = zapatas_corridas
        # Con las cadenas de desplante de la cimentación en red (fase 2.5), lo que paga cada tramo de ese tipo (BAP-01100 / BAP-03010, por metro) se escribe en la partida de su espacio.
        self._cadenas_de_desplante = cadenas_de_desplante
        # Con el cancel de baño y el domo (fase 2.6), lo que paga cada pieza (su pieza y sus m² de subcontrato) se escribe en la partida de su espacio o de su nivel.
        self._carpinteria = carpinteria
        # Con los acabados de los espacios (0188), lo que paga cada acabado con concepto elegido (piso, plafón, muro, azulejo) se escribe en la partida de su espacio.
        self._acabados = acabados
        # Con las salidas y recorridos hidrosanitarios de las zonas (0153), lo que paga cada uno (conceptos del catálogo y exceso de tubería) se escribe en la partida de su espacio.
        self._instalaciones = instalaciones
        # Con las salidas y recorridos eléctricos de las zonas (0156), igual: lo que paga cada uno se escribe en la partida de su espacio.
        self._instalaciones_electricas = instalaciones_electricas
        # Con las salidas y recorridos de gas de las zonas (0155), igual: lo que paga cada uno se escribe en la partida de su espacio.
        self._instalaciones_de_gas = instalaciones_de_gas
        # Con el repositorio del Paramétrico, los castillos colocados desde la plantilla de un muro también alimentan conceptos (Ola 4C).
        self._parametrico = parametrico
        # Con los castillos de la red (fase 2.2), los tramos de la red toman sus castillos de la tabla (y sus apoyos de la CE2), no de la plantilla.
        self._castillos_de_red = castillos_de_la_red
        self._red = red
        # Con el de trazos, lo que trae la plantilla de un muro (cadenas y castillos estimados) alimenta conceptos sin colocarse en el plano.
        self._trazos = trazos
        self._elementos = elementos
        self._matrices = matrices
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones

    async def avisos_de_la_obra(self, obra_id: UUID) -> list[AvisoDeToma]:
        """Lo que NO cuenta por ambiguo (un elemento sin nivel ni espacio cuyo concepto está en varias actividades), dicho por el dominio con las actividades candidatas:
        es la misma decisión con que `de_la_obra` decide no escribirlo."""
        return await self._matrices.avisos_de_aportes(obra_id, await self.aportes_de_la_obra(obra_id), await self._partidas_de_espacio(obra_id))

    async def _partidas_de_espacio(self, obra_id: UUID) -> set[UUID]:
        """Las partidas del árbol que están dentro de un espacio (0143): lo que cae en ellas se escribe en ESA partida y no en todas las que tienen el concepto."""
        if self._parametrico is None:
            return set()
        return {UUID(str(f["id"])) for f in await self._parametrico.partidas(obra_id) if f.get("espacio_id")}

    async def muros_con_plantilla(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los muros de la obra que eligieron un artefacto, con su plantilla (la versión elegida), hoja y nivel."""
        if self._parametrico is None or self._trazos is None:
            return []
        return await self._elementos.trazos_con_plantilla_de_la_obra(obra_id)

    async def partidas_de_espacio(self, obra_id: UUID) -> set[UUID]:
        return await self._partidas_de_espacio(obra_id)

    async def aportes_de_la_obra(self, obra_id: UUID, omisiones: list[Omision] | None = None, capas: list[Any] | None = None) -> list[Aporte]:
        """Los aportes de la obra (ver `_aportes_de_la_obra`). Rehacerlos solo lee: lo que se repite (niveles, capas, partidas, la altura de cada muro) se lee una vez."""
        with recordando_lecturas(self._elementos):
            return await self._aportes_de_la_obra(obra_id, omisiones, capas)

    async def aportes_de_una_cosa(self, obra_id: UUID, cosa_id: UUID) -> list[Aporte]:
        """Los aportes de una sola cosa del plano (una pieza, tramo o área trazada; una puerta o ventana; un espacio; un cancel o domo): solo se lee y se calcula su
        fuente, con su lugar. Es lo mismo que saldría de `aportes_de_la_obra` para ella, sin las cantidades que se suman con las de otras."""
        aportes: list[Aporte]
        with recordando_lecturas(self._elementos):
            suyos = [t for t in await self._elementos.trazos_de_la_obra(obra_id) if str(t["id"]) == str(cosa_id)]
            if suyos:
                elementos = {e["id"]: e for e in await self._elementos.listar_todos()}
                vinculos = await self._elementos.de_todos_los_elementos()
                return await self._tomas_de_elementos_colocados(obra_id, elementos, vinculos, solo=(cosa_id, suyos))
            suyos_de_artefacto = await self._tomas_de_artefactos(obra_id, solo=cosa_id)
            vanos = await self._tomas_de_vanos(obra_id, solo=cosa_id)
            if vanos or suyos_de_artefacto:
                return [*vanos, *suyos_de_artefacto]
            for fuente in (self._acabados, self._carpinteria):
                if fuente is not None and (aportes := list(await fuente.aportes_de_la_obra(obra_id, solo=cosa_id))):
                    return aportes
            return []

    async def plan_de_una_cosa(self, obra_id: UUID, aportes: list[Aporte]) -> Any:
        """Cómo se escribirían esos aportes: lo que no tiene partida propia puede entrar en la matriz de otra actividad."""
        return await self._matrices.planear_aportes(obra_id, aportes, await self._partidas_de_espacio(obra_id))

    async def _aportes_de_la_obra(self, obra_id: UUID, omisiones: list[Omision] | None = None, capas: list[Any] | None = None) -> list[Aporte]:
        """Todo lo que se toma de lo colocado en la obra, como `Aporte`s (fase 0.4), en el orden en que se suman:

        1. Los elementos colocados en el plano (sin partida: la toma es general).
        2. Los castillos colocados desde la plantilla de un muro y lo que trae la plantilla sin colocarse (cadenas y castillos estimados): traen su partida
           (la de su nivel y etapa, o la de su espacio).
        3. Las fuentes por zona: losa, relleno, escalera, cimiento, muro de concreto, zapata corrida, cadena de desplante de la cimentación, cancel de baño y domo, los acabados del tipo de espacio (0188) e instalaciones (hidrosanitaria, gas y eléctrica).

        A dónde va cada aporte (partida de espacio, enrutada o general) lo decide `repartir_aportes`, en el dominio."""
        elementos = {e["id"]: e for e in await self._elementos.listar_todos()}
        vinculos = await self._elementos.de_todos_los_elementos()
        aportes = await self._tomas_de_elementos_colocados(obra_id, elementos, vinculos)
        muros = await self.muros_con_plantilla(obra_id)
        plantilla_de = {f["trazo_id"]: f.get("plantilla_id") for f in muros}
        aportes.extend([
            *await self._tomas_de_castillos_colocados(obra_id, plantilla_de, omisiones), *await self._tomas_de_castillos_de_la_red(obra_id, plantilla_de, omisiones),
            *await self._tomas_de_plantillas(obra_id, muros, omisiones), *await self._tomas_de_vanos(obra_id),
            *await self._tomas_de_artefactos(obra_id),
        ])
        for fuente in (self._losas, self._rellenos, self._escaleras, self._cimientos, self._muros_de_concreto, self._zapatas_corridas, self._cadenas_de_desplante, self._carpinteria, self._acabados, self._instalaciones, self._instalaciones_de_gas, self._instalaciones_electricas):
            if fuente is not None:
                aportes.extend(await fuente.aportes_de_la_obra(obra_id))
        if self._capas_de_muro is not None:
            aportes.extend(await self._capas_de_muro.aportes_de_la_obra(obra_id, omisiones, capas))
        return aportes

    async def _tomas_de_elementos_colocados(
        self, obra_id: UUID, elementos: dict[Any, dict[str, Any]], vinculos: list[dict[str, Any]],
        solo: tuple[UUID, list[dict[str, Any]]] | None = None,
    ) -> list[Aporte]:
        """Lo que toman los conceptos de los elementos colocados en el plano. Cada trazo dice dónde está y la regla dice en qué partida cuenta cada concepto
        (A1f); se suman juntos los que comparten nivel, espacio y partida. Con ``solo`` (la cosa y sus trazos) se mira solo esa."""
        cosa, trazos = solo if solo is not None else (None, await self._elementos.trazos_de_la_obra(obra_id))
        colocados = {str(t["elemento_parametrico_id"]) for t in trazos} & {str(v["elemento_id"]) for v in vinculos}
        if not colocados:
            return []
        lugares = await LugaresDeLaObra.de(self._parametrico, obra_id, cosa=cosa)
        grupos: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
        for vinculo in vinculos:
            concepto_id = UUID(str(vinculo["concepto_id"]))
            # El acero de un castillo o columna suelto va en la losa donde arranca, como el de los del muro (D-662): lo decide la toma.
            es_acero = ranura_de(dict(vinculo["toma"] or {})) == "acero"
            for trazo in trazos:
                if trazo["elemento_parametrico_id"] != vinculo["elemento_id"]:
                    continue
                destino, sin = None, None
                if self._parametrico is not None:
                    destino, sin = lugares.resolver(
                        concepto_id, str(vinculo["clave"]), lugares.de_trazo(trazo.get("id"), espacio_id=trazo.get("espacio_id")), es_acero=es_acero
                    )
                partida = destino.partida.id if destino is not None and destino.partida is not None else None
                actividad = destino.actividad.id if destino is not None and destino.actividad is not None else None
                llave = (trazo.get("nivel_id"), trazo.get("espacio_id"), vinculo["elemento_id"], concepto_id, partida, actividad, sin)
                grupos.setdefault(llave, []).append(trazo)
        aportes: list[Aporte] = []
        for (nivel_id, espacio_id, elemento_id, concepto_id, partida, actividad, sin), del_grupo in grupos.items():
            suyos = [v for v in vinculos if v["elemento_id"] == elemento_id and UUID(str(v["concepto_id"])) == concepto_id]
            for f in filas_de_toma(elementos, totales_de_trazos(elementos, del_grupo), suyos):
                tipo = str(elementos[elemento_id]["tipo"])
                aportes.append(
                    Aporte(
                        fuente=FuenteDeAporte.ESPACIO if espacio_id is not None else FuenteDeAporte.ELEMENTO, concepto_id=concepto_id,
                        cantidad=Decimal(str(f["cantidad"])), unidad=f["unidad"], origen_id=UUID(str(elemento_id)),
                        partida_id=partida, actividad_id=actividad, espacio_id=UUID(str(espacio_id)) if espacio_id is not None else None,
                        nivel_id=UUID(str(nivel_id)) if nivel_id is not None else None,
                        origen_nombre=str(elementos[elemento_id]["nombre"]), concepto_clave=str(f["clave"]),
                        trazo_id=_uuid(del_grupo[0].get("id")), sin_partida=sin, cosa={"lineal": "tramo", "losa": "área"}.get(tipo, "pieza"),
                        cosas=tuple(x for t in del_grupo if (x := _uuid(t.get("id"))) is not None),
                    )
                )
        return aportes

    async def _aportes_de_instancias(self, obra_id: UUID, instancias: Any, omisiones: list[Omision] | None) -> list[Aporte]:
        """Los aportes de lo colocado en muros. Con `omisiones`, además anota lo que no cuenta (concepto sin partida, en solicitud, de otra unidad o que falta)."""
        # Import aquí: `conceptos_de_elemento` llega a este módulo y un import arriba cerraría el círculo.
        from obractrl.application.casos_uso.conceptos_de_elemento import _concepto

        salida: list[Aporte] = []
        cache: dict[Any, list[Any]] = {}
        for instancia, conceptos, _avisos in await conceptos_de_lo_colocado(
            elementos=self._elementos, parametrico=self._parametrico, obra_id=obra_id, instancias=instancias
        ):
            salida.extend(_aporte_de_lo_colocado(instancia, c) for c in conceptos if c.cuenta and c.concepto_id is not None)
            if omisiones is None:
                continue
            trazo_id, parte = _uuid(instancia.get("trazo_id")), _nombre_de_la_parte(instancia)
            for c in conceptos:
                if c.cuenta:
                    continue
                cantidad, unidad = _medida_de_la_instancia(instancia, c.unidad)
                if c.estado == "falta_partida":
                    cantidad, unidad = c.cantidad, c.unidad
                omisiones.append(Omision(_ESTADOS[c.estado], parte, c.aviso or "", trazo_id, c.concepto_id, c.clave, cantidad, unidad))
            eid = instancia["elemento_id"]
            if eid not in cache:
                cache[eid] = [_concepto(f) for f in await self._elementos.conceptos_por_contexto(eid)]
            sin = partes_sin_concepto(
                cache[eid], nivel=nivel_para_conceptos(instancia.get("numero_de_nivel")), ubicacion=instancia.get("ubicacion"),
                alto_m=Decimal(str(instancia["alto_m"])) if instancia.get("alto_m") is not None else None,
            )
            if sin:
                cantidad, unidad = _medida_de_la_instancia(instancia)
                omisiones.append(
                    Omision(
                        MotivoSinSumar.SIN_CONCEPTO, parte, f"Ningún concepto de {instancia.get('ref')} paga {', '.join(sin)} en este nivel y ubicación.",
                        trazo_id, None, None, cantidad, unidad,
                    )
                )
        return salida

    async def _tomas_de_plantillas(self, obra_id: UUID, filas: list[dict[str, Any]], omisiones: list[Omision] | None = None) -> list[Aporte]:
        """Lo que toman los conceptos de lo que trae la plantilla de cada muro de la obra **sin colocarse en el plano**: las cadenas (el largo
        del muro, en ml) y los castillos estimados del muro confinado (sus piezas por la regla de la plantilla). Los castillos ubicados salen
        de lo colocado (`_tomas_de_castillos_colocados`), así que no se cuentan dos veces. Si el concepto no cuenta (propuesto, sin partida
        en el árbol, unidad no admitida) avisa en el reporte de lo colocado y no suma. Un muro cuya plantilla no cabe se omite aquí; el
        reporte de su colocación dice por qué.

        B7 (ampliada en el primer artefacto muro, F3): la rehace la sincronización de las tomas de la obra (`de_la_obra`, igual que el resto de las
        tomas), que se dispara al elegir o cambiar la plantilla, al colocar o quitar sus castillos, al reemplazar el enlace del muro (aplicar una
        conversión o altura, cambiar de nivel), al fijar su nivel y su etapa, al mover o girar el muro, al registrar un muro con plantilla y al pedirla
        (`POST /obras/{id}/tomas/sincronizar`)."""
        if self._parametrico is None or self._trazos is None or not filas:
            return []
        grupos = await self.instancias_de_plantillas(obra_id, filas, omisiones)
        return await self._aportes_de_instancias(obra_id, grupos, omisiones)

    async def instancias_de_plantillas(self, obra_id: UUID, filas: list[dict[str, Any]], omisiones: list[Omision] | None = None) -> list[dict[str, Any]]:
        """Las cadenas y los castillos estimados que trae la plantilla de cada muro de ``filas`` (lo de `muros_con_plantilla`), con sus piezas o sus metros: lo
        que se paga (`_tomas_de_plantillas`) y lo que listan las láminas constructivas. Solo lee."""
        if self._parametrico is None or self._trazos is None or not filas:
            return []
        await lecturas_recordadas.leer_de_una_vez(self._trazos, "leer_muros_de_una_vez", [f["trazo_id"] for f in filas])
        await lecturas_recordadas.leer_de_una_vez(self._red, "leer_tramos_de_una_vez", [f["trazo_id"] for f in filas if f.get("es_tramo")])
        catalogo = {str(e["clave"]): e for e in await self._elementos.listar_todos()}
        vigentes = await vigentes_de_obra(self._parametrico, obra_id)
        separacion = vigentes.get("separacion_castillos")
        grupos: list[dict[str, Any]] = []
        hojas: dict[tuple[str, int], HojaParaApoyos] = {}  # lo que se lee de cada hoja para los apoyos, una vez por hoja y no por muro
        for f in filas:
            # En un tramo de la red los castillos vienen de su tabla (`_tomas_de_castillos_de_la_red`): de la plantilla solo se toman las cadenas.
            en_red = bool(f.get("es_tramo")) and self._castillos_de_red is not None
            elementos = [
                e for e in (f["elementos"] or [])
                if e.get("clase") == "cadena" or (e.get("clase") == "castillo" and e.get("modo") == "estimado" and not en_red)
            ]
            if not elementos:
                continue
            largo = None
            try:
                largo = await self._trazos.largo_del_eje(f["trazo_id"])
                altura = await altura_del_muro(self._trazos, f["trazo_id"])
                neta = (await area_de_muro(self._trazos, f["trazo_id"], largo, altura))[2]
                vanos_guardados = await self._trazos.vanos_de_trazo(f["trazo_id"])
                aberturas, apoyos = vanos_de_muro(vanos_guardados)
                if en_red:
                    # La CE2 sobre un vano de más de 2.00 m llega de cara externa a cara externa de los castillos que lo apoyan, y esos son los de la tabla.
                    reales = await apoyos_del_tramo(self._castillos_de_red, self._red, UUID(str(f["trazo_id"])), hojas)
                    apoyos = apoyos_de_castillos(reales or [])
                colocacion = colocar_plantilla(
                    elementos, largo_m=largo, altura_m=altura,
                    anchos_m={str(e["ref"]): ancho_de_castillo(catalogo[str(e["ref"])]) for e in f["elementos"] or [] if e.get("clase") == "castillo" and str(e.get("ref")) in catalogo},
                    separacion_m=separacion.valor if separacion is not None else None, area_m2=neta,
                    sembrados=sembrados_por_tipo(vanos_guardados, f["elementos"] or []), vanos=aberturas, apoyos=apoyos,
                )
            except ErrorDeCuantificacion as error:
                if omisiones is not None:
                    omisiones.append(
                        Omision(
                            MotivoSinSumar.PLANTILLA_NO_CABE, "Cadenas y castillos del artefacto", str(error), _uuid(f["trazo_id"]), cantidad=largo,
                            unidad="ml" if largo is not None else None,
                        )
                    )
                continue
            for i in colocacion.instancias:
                el = catalogo.get(i.ref)
                if (i.clase == "castillo" and i.piezas_exactas <= 0) or (i.clase == "cadena" and i.metros <= 0):
                    continue
                if el is None:
                    if omisiones is not None:
                        castillo = i.clase == "castillo"
                        omisiones.append(
                            Omision(
                                MotivoSinSumar.ELEMENTO_FUERA_DEL_CATALOGO, f"{'Castillo' if castillo else 'Cadena'} {i.ref}",
                                f"El artefacto pide {i.ref} y ese elemento ya no está en el catálogo.", _uuid(f["trazo_id"]),
                                cantidad=i.piezas_exactas if castillo else i.metros, unidad="pza" if castillo else "ml",
                            )
                        )
                    continue
                grupos.append(
                    {
                        "elemento_id": el["id"], "ref": i.ref, "uid": i.uid, "clase": i.clase, "numero_de_nivel": f.get("numero_de_nivel"),
                        "nivel_id": f.get("nivel_id"), "etapa_id": f.get("etapa_id"), "ubicacion": f.get("ubicacion"),
                        "espacio_id": f.get("espacio_id"), "espacio_comparte_id": f.get("espacio_comparte_id"),
                        "espacio_reparto_pct": f.get("espacio_reparto_pct"), "trazo_id": f["trazo_id"], "plantilla_id": f.get("plantilla_id"),
                        "z_m": i.z_m, "posicion": i.posicion,
                        **({"alto_m": i.alto_m, "piezas": i.piezas_exactas} if i.clase == "castillo" else {"alto_m": None, "piezas": 1, "metros": i.metros}),
                    }
                )
        return grupos

    async def _tomas_de_vanos(self, obra_id: UUID, solo: UUID | None = None) -> list[Aporte]:
        """Lo que toman los conceptos por pieza de las puertas y ventanas colocadas sobre los tramos de la red (fase 2.3): cada vano aporta sus piezas, en pza, al concepto de su tipo
        (o al suyo, si lo cambió), en la partida de su espacio o de su nivel. Es el MISMO camino de los demás aportes: nada se escribe aquí. Un vano sin concepto o con un concepto que no
        se mide en pza no cuenta (la pantalla de vanos dice por qué)."""
        if self._parametrico is None or self._trazos is None:
            return []
        filas = [f for f in await self._trazos.vanos_de_la_obra(obra_id) if solo is None or str(f["vano_id"]) == str(solo)]
        if not filas:
            return []
        lugares = await LugaresDeLaObra.de(self._parametrico, obra_id, cosa=solo)
        salida: list[Aporte] = []
        for f in filas:
            concepto_id, subcontrato_id = conceptos_del_vano(f)
            concepto_ok, subcontrato_ok = concepto_id is not None, subcontrato_id is not None
            if not concepto_ok and not subcontrato_ok:
                continue
            m2 = area_de_pieza_m2(f["ancho_m"], f["alto_m"], f["piezas"])
            for parte in por_espacio({**f, "piezas": f["piezas"], "metros": m2}):
                espacio = UUID(str(parte["espacio_id"])) if parte.get("espacio_id") else None
                nivel = UUID(str(f["nivel_id"])) if f.get("nivel_id") else None
                etapa = UUID(str(f["etapa_id"])) if f.get("etapa_id") else None
                lugar = lugares.de_muro(f.get("trazo_id"), espacio_id=espacio, etapa_id=etapa)
                piezas = aportes_de_pieza(
                    fuente=FuenteDeAporte.VANO, origen_id=UUID(str(f["vano_id"])), nombre=f"El vano {f['clave']}", concepto_id=concepto_id,
                    concepto_clave=str(f["concepto_clave"]) if concepto_ok else None, piezas=parte["piezas"], subcontrato_id=subcontrato_id,
                    subcontrato_clave=str(f["subcontrato_clave"]) if subcontrato_ok else None, m2=parte["metros"], espacio_id=espacio, nivel_id=nivel,
                )
                salida.extend(
                    replace(a, trazo_id=_uuid(f.get("trazo_id"))) for a in con_su_partida(lugares, lugar, piezas, str(f["tipo"]), UUID(str(f["vano_id"])))
                )
        return salida

    async def _tomas_de_artefactos(self, obra_id: UUID, solo: UUID | None = None) -> list[Aporte]:
        if self._artefactos is None or self._parametrico is None:
            return []
        return await aportes_de_artefactos(self._artefactos, self._parametrico, obra_id, trazos=self._trazos, solo=solo, medidor=self._capas_de_muro)

    async def lineas_de_los_colocados(self, obra_id: UUID, colocados: Sequence[Any]) -> dict[str, list[dict[str, Any]]]:
        """Por colocado, lo que mide y cuenta la línea de la que es tramo (I2). Solo lee."""
        lineas: dict[str, list[dict[str, Any]]] = {}
        if self._artefactos is not None and self._parametrico is not None:
            await aportes_de_artefactos(self._artefactos, self._parametrico, obra_id, trazos=self._trazos, ids=colocados, de_las_lineas=lineas)
        return lineas

    async def lo_de_sus_vanos(self, obra_id: UUID, colocados: Sequence[Any]) -> dict[str, dict[str, Any]]:
        """De cada colocado sobre una puerta o ventana: a qué caras da, lo que mide cada elemento y, en ``ya_contados``, lo que no suma porque su puerta o ventana
        ya lo cuenta. ``colocados``: solo los que están sobre una; los demás nunca lo necesitan. Solo lee."""
        vanos: dict[str, dict[str, Any]] = {}
        ya: dict[str, dict[str, str]] = {}
        if self._artefactos is not None and self._parametrico is not None:
            with recordando_lecturas(self._elementos):
                await aportes_de_artefactos(
                    self._artefactos, self._parametrico, obra_id, trazos=self._trazos, ids=colocados, ya_contados=ya, medidor=self._capas_de_muro,
                    de_los_vanos=vanos,
                )
        return {i: {**v, "ya_contados": ya.get(i, {})} for i, v in vanos.items()}

    async def _tomas_de_castillos_de_la_red(
        self, obra_id: UUID, plantilla_de: dict[Any, Any], omisiones: list[Omision] | None = None
    ) -> list[Aporte]:
        """Lo que toman los conceptos de los castillos de la red (tabla `muro_castillo`, fase 2.2): por cada tramo al que se cargan y alto, el concepto lo eligen el nivel, la
        ubicación y el alto entre los conceptos del elemento, igual que con los castillos de la plantilla. Un castillo quitado no cuenta."""
        if self._parametrico is None or self._castillos_de_red is None or self._trazos is None:
            return []
        filas = await self._castillos_de_red.de_la_obra(obra_id)
        if not filas:
            return []
        grupos: dict[tuple[Any, ...], dict[str, Any]] = {}
        # Cada castillo sube lo que sube en su lugar y se paga en la losa donde arranca su nivel (D-662): una sola cuenta, la misma de la tabla del panel.
        sube = await lo_que_sube_cada_castillo(castillos=self._castillos_de_red, trazos=self._trazos, obra_id=obra_id, filas=filas)
        for f in filas:
            lo = sube[str(f["castillo_id"])]
            alto = lo.alto_m
            if alto is None or alto <= 0:
                if omisiones is not None:
                    omisiones.append(
                        Omision(
                            MotivoSinSumar.CASTILLO_SIN_ALTURA, f"Castillo {f['ref']}", "El muro no tiene altura: no se sabe cuánto sube el castillo.",
                            _uuid(f["trazo_id"]), cantidad=Decimal(1), unidad="pza",
                        )
                    )
                continue
            acero = lo.acero
            g = grupos.setdefault(
                (f["trazo_id"], f["elemento_id"], alto, acero.nodos if acero else None, acero.motivo if acero else None),
                {**f, "alto_m": alto, "piezas": 0, "plantilla_id": plantilla_de.get(f["trazo_id"]), "acero": acero},
            )
            g["piezas"] += 1
        return await self._aportes_de_instancias(obra_id, grupos.values(), omisiones)

    async def _tomas_de_castillos_colocados(
        self, obra_id: UUID, plantilla_de: dict[Any, Any], omisiones: list[Omision] | None = None
    ) -> list[Aporte]:
        """Lo que toman los conceptos de los castillos colocados desde la plantilla de un muro (0135): por cada muro y alto, el concepto lo
        eligen el nivel, la ubicación y el alto (2A) entre los conceptos del elemento. Si la partida no está en el árbol de la
        obra, avisa (en el reporte de lo colocado) y no cuenta. Sin castillos colocados no hay nada."""
        if self._parametrico is None:
            return []
        filas = await self._elementos.instancias_de_la_obra(obra_id)
        if not filas:
            return []
        grupos: dict[tuple[Any, ...], dict[str, Any]] = {}
        for f in filas:
            clave = (f["trazo_id"], f["elemento_id"], Decimal(str(f["alto_m"])))
            g = grupos.setdefault(clave, {**f, "piezas": 0, "plantilla_id": plantilla_de.get(f["trazo_id"])})
            g["piezas"] += int(f["piezas"])
        return await self._aportes_de_instancias(obra_id, grupos.values(), omisiones)

    async def recalcular_enlaces_del_trazo(self, trazo_id: UUID) -> None:
        """Rehace los nodos que mide el enlace de un trazo (H3): al marcarlo como elemento su enlace directo deja de sumar (el elemento manda) y al quitarle la
        marca vuelve a sumar."""
        for n in await self._enlaces.nodos_vigentes_de_trazo(trazo_id):
            await _recalcular_nodo(
                tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                actividad_id=n["actividad_id"],
                prototipo_nodo_id=n["prototipo_nodo_id"],
                matriz_concepto_id=n.get("matriz_concepto_id"),
                enlaces=self._enlaces,
                actividades=self._actividades,
                prototipo_nodos=self._prototipo_nodos,
                desviaciones=self._desviaciones,
                detectada_en=datetime.now(UTC),
                matrices=self._matrices,
            )

    async def obra_del_trazo(self, trazo_id: UUID) -> UUID | None:
        """La obra del trazo, o `None` si no se ve."""
        trazo = await self._elementos.contexto_de_trazo(trazo_id)
        return UUID(str(trazo["obra_id"])) if trazo is not None else None

    async def de_la_obra_del_trazo(self, trazo_id: UUID) -> None:
        """Rehace las tomas de la obra del trazo (dentro de la transacción de quien llama). Para cuando cambian los castillos de un muro."""
        obra = await self.obra_del_trazo(trazo_id)
        if obra is not None:
            await self.de_la_obra(obra)

    async def de_la_obra(self, obra_id: UUID) -> None:
        """Rehace las cantidades medidas de las matrices que toman de elementos. Se llama dentro de la transacción."""
        await self._actualizar_descuentos(obra_id)
        a_recalcular = await self._matrices.aplicar_aportes(obra_id, await self.aportes_de_la_obra(obra_id), await self._partidas_de_espacio(obra_id))
        for actividad_id in a_recalcular:
            await _recalcular_nodo(
                tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD,
                actividad_id=actividad_id,
                prototipo_nodo_id=None,
                enlaces=self._enlaces,
                actividades=self._actividades,
                prototipo_nodos=self._prototipo_nodos,
                desviaciones=self._desviaciones,
                detectada_en=datetime.now(UTC),
                matrices=self._matrices,
            )

    async def _actualizar_descuentos(self, obra_id: UUID) -> None:
        """Los castillos ESTIMADOS de un muro confinado restan de su mampostería (muro neto): lo que ocupan por cara (ancho × alto × piezas) se guarda en el trazo
        (`muro_castillos_m2`, 0154) y `app.cantidad_conversion` lo resta como un vano más. Se rehace con cada sincronización: al cambiar la plantilla, los vanos, la
        altura… Lo que cambia recalcula los nodos que el muro alimenta. Un muro que ya no es confinado (o ya no tiene plantilla) vuelve a 0."""
        if self._trazos is None or self._parametrico is None:
            return
        # Primero se calculan todos (solo se lee: lo que se repite se lee una vez) y después se escribe, con la memoria ya cerrada.
        with recordando_lecturas(self._elementos):
            nuevos = await self._descuentos_que_cambian(obra_id)
        for trazo_id, m2 in nuevos:
            await self._elementos.fijar_castillos_del_muro(trazo_id, m2)
        for trazo_id, _ in nuevos:
            for n in await self._enlaces.nodos_vigentes_de_trazo(trazo_id):
                await _recalcular_nodo(
                    tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                    actividad_id=n["actividad_id"],
                    prototipo_nodo_id=n["prototipo_nodo_id"],
                    matriz_concepto_id=n.get("matriz_concepto_id"),
                    enlaces=self._enlaces,
                    actividades=self._actividades,
                    prototipo_nodos=self._prototipo_nodos,
                    desviaciones=self._desviaciones,
                    detectada_en=datetime.now(UTC),
                    matrices=self._matrices,
                )

    async def _descuentos_que_cambian(self, obra_id: UUID) -> list[tuple[UUID, Decimal]]:
        """Los muros cuyo descuento de castillos estimados cambió, con sus m² nuevos. Solo lee."""
        if self._trazos is None or self._parametrico is None:
            return []
        catalogo = {str(e["clave"]): e for e in await self._elementos.listar_todos()}
        vigentes = await vigentes_de_obra(self._parametrico, obra_id)
        separacion = vigentes.get("separacion_castillos")
        cambiados: list[tuple[UUID, Decimal]] = []
        vistos: set[Any] = set()
        filas = await self._elementos.trazos_con_plantilla_de_la_obra(obra_id)
        await lecturas_recordadas.leer_de_una_vez(
            self._trazos, "leer_muros_de_una_vez",
            [f["trazo_id"] for f in filas if f.get("tipo_de_plantilla") == "confinado" and not (f.get("es_tramo") and self._castillos_de_red is not None)],
        )
        for f in filas:
            vistos.add(f["trazo_id"])
            nuevo = Decimal(0)
            elementos = f["elementos"] or []
            # En un tramo de la red el castillo ya descuenta su ancho del largo medido (tabla `muro_castillo`): no se resta además como m² de plantilla.
            if not (f.get("es_tramo") and self._castillos_de_red is not None):
                anchos = {
                    str(e["ref"]): ancho_de_castillo(catalogo[str(e["ref"])])
                    for e in elementos
                    if e.get("clase") == "castillo" and e.get("modo") == "estimado" and str(e.get("ref")) in catalogo
                }
                try:
                    if f.get("tipo_de_plantilla") == "confinado" and anchos:
                        largo = await self._trazos.largo_del_eje(f["trazo_id"])
                        altura = await altura_del_muro(self._trazos, f["trazo_id"])
                        neta = (await area_de_muro(self._trazos, f["trazo_id"], largo, altura))[2]
                        nuevo = m2_de_castillos_estimados(
                            elementos, tipo_de_muro=f.get("tipo_de_plantilla"), anchos_m=anchos, largo_m=largo, altura_m=altura,
                            separacion_m=separacion.valor if separacion is not None else None, area_m2=neta,
                            sembrados=sembrados_por_tipo(await self._trazos.vanos_de_trazo(f["trazo_id"]), elementos),
                        )
                except ErrorDeCuantificacion:
                    continue
            nuevo = nuevo.quantize(Decimal("0.000001"))
            if abs(nuevo - Decimal(str(f.get("muro_castillos_m2") or 0))) > Decimal("0.0000005"):
                cambiados.append((f["trazo_id"], nuevo))
        for f in await self._elementos.trazos_con_descuento_de_castillos(obra_id):
            if f["trazo_id"] not in vistos:
                cambiados.append((f["trazo_id"], Decimal(0)))
        return cambiados

    async def del_trazo_si_aplica(self, trazo_id: UUID) -> UUID | None:
        """Rehace las tomas de la obra del trazo si es un muro con plantilla o un elemento (dentro de la transacción de quien llama): para cuando cambia lo que
        el muro mide (la altura, la conversión, el enlace, el nivel, la geometría). Devuelve la obra que rehizo (`None` si no aplicaba) para que quien llama no la repita."""
        obra = await self.obra_si_es_elemento(trazo_id)
        if obra is not None:
            await self.de_la_obra(obra)
        return obra

    async def del_trazo_con_artefacto(self, trazo_id: UUID) -> None:
        """Rehace la obra si el trazo lleva un artefacto o cuenta por sí mismo (losa, punto de nivel exterior, revestimiento): su largo, su área o su lugar
        cambiaron (dentro de la transacción de quien llama)."""
        if self._artefactos is not None and (puesto := await self._artefactos.colocado_en(trazo_id=trazo_id)) is not None:
            await self.de_la_obra(UUID(str(puesto["obra_id"])))
        elif (trazo := await self._elementos.trazo_de(trazo_id)) is not None and _cuenta_por_si_mismo(trazo):
            await self.de_la_obra(await self._elementos.obra_del_trazo(trazo_id))

    async def del_plano(self, plano_id: UUID) -> None:
        """Se le cambió la escala a la hoja: cambia lo que mide todo lo trazado en ella, lleve artefactos o no."""
        if (obra := await self._elementos.obra_del_plano_con_trazos(plano_id)) is not None:
            await self.de_la_obra(obra)

    async def obra_si_es_elemento(self, trazo_id: UUID) -> UUID | None:
        """La obra del trazo, si lo que toma depende de él: un elemento, una losa (dice qué da a fachada), un punto de nivel exterior, un revestimiento, un muro
        con plantilla o un tramo de la red (aunque no tenga artefacto, lleva los castillos de la regla de la hoja y esos suman). Es lo que se rehace al trazarlo,
        moverlo, cambiarle la altura o borrarlo. Un muro suelto sin plantilla no lleva castillos: `None`."""
        trazo = await self._elementos.trazo_de(trazo_id)
        if trazo is None or (
            trazo["elemento_parametrico_id"] is None and not trazo.get("muro_plantilla_id") and not trazo.get("es_tramo") and not trazo.get("con_artefacto")
            and not _cuenta_por_si_mismo(trazo)
        ):
            return None
        return await self._elementos.obra_del_trazo(trazo_id)

    async def obra_si_se_borra(self, trazo_id: UUID) -> UUID | None:
        """La obra que hay que rehacer al borrar el trazo: además de lo de ``obra_si_es_elemento``, el punto de una salida y la línea de un recorrido (su instalación se va con él)."""
        trazo = await self._elementos.trazo_de(trazo_id)
        if trazo is not None and trazo.get("con_instalacion"):
            obra: UUID = await self._elementos.obra_del_trazo(trazo_id)
            return obra
        return await self.obra_si_es_elemento(trazo_id)

    async def de_las_obras_con(self, elemento_id: UUID | None) -> None:
        for obra_id in await self._elementos.obras_con_el_elemento(elemento_id):
            await self.de_la_obra(obra_id)
