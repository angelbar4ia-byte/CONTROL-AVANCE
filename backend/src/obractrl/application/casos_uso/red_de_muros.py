"""Red de muros por nodos (fase 2.1 del reordenamiento del Cuantificador, D-659 §6): trazar tramos que comparten nodos, mover un nodo, unir nodos y adoptar a la red los muros de dos vértices.

Un **tramo** es un trazo de dos vértices con grosor (su id es el del trazo: de él cuelgan los enlaces, los vanos y, en las fases siguientes, los castillos, los recintos y la
cimentación) y los **nodos** son compartidos. Las reglas de quién pasa y quién llega en un nodo viven en el dominio (`domain.cuantificacion.red_de_muros`); aquí se orquesta:

- **`preparar_tramo`** (solo lectura) resuelve los dos extremos —un nodo existente, el nodo más cercano a menos de 5 cm, o uno nuevo— y valida el tramo con el dominio. Lo usa
  `RegistrarTrazoConEnlaces` para que el tramo nazca por el mismo camino que cualquier muro (altura de la cadena trazo > losa > nivel > artefacto > herramienta, plantilla, enlaces).
- **`dar_de_alta`** y **`al_quitar`** escriben los nodos y el tramo y dejan en cada tramo lo que recorta en cada extremo (`muro_tramo.recorte_*_m`); devuelven los tramos VECINOS
  cuyo recorte cambió, para que quien llama recalcule lo que alimentan.
- **`GestionarRedDeMuros.mover_nodo` / `unir_nodos` / `adoptar`** son acciones propias: ajustan la geometría de los tramos, rehacen los recortes y recalculan las cantidades
  de todo lo que cambió (los nodos de cuantificación de sus enlaces) y las tomas de la obra, en una sola transacción. Después se reevalúa la altura de cada tramo movido contra
  las losas (la cadena de alturas), porque al cambiar de lugar puede caer bajo otra losa.

La cantidad la escribe la función de aportes de siempre (`_recalcular_nodo` → `domain.cuantificacion.aportes`): la red no escribe cantidades por su cuenta.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.castillos_por_reglas import (
    guardado_de,
    rehacer_castillos,
)
from obractrl.application.casos_uso.cuantificar import (
    GobiernoDeCuantificacionInvalido,
    PlanoNoEncontrado,
    ResultadoDeRecalculo,
    TrazoNoEncontrado,
    _recalcular_nodo,
)
from obractrl.application.puertos.castillos_de_la_red import RepositorioCastillosDeRed
from obractrl.application.puertos.cuantificacion import (
    RepositorioEnlacesCuantificacion,
    RepositorioMatrices,
    RepositorioTrazos,
)
from obractrl.application.puertos.red_de_muros import RepositorioRedDeMuros
from obractrl.application.puertos.repositorios import (
    RepositorioActividades,
    RepositorioDesviaciones,
    RepositorioPrototipoNodo,
    UnidadDeTrabajo,
)
from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ORIGEN_MANUAL,
    partir_logicos,
    punto_de_corte,
    repartir_al_partir,
)
from obractrl.domain.cuantificacion.red_de_muros import (
    LARGO_MINIMO_M,
    TOLERANCIA_DE_ENGANCHE_M,
    ErrorDeRedDeMuros,
    Nodo,
    RedDeMuros,
    Tramo,
)
from obractrl.domain.cuantificacion.vanos_en_tramo import (
    ObstaculoCastillo,
    ObstaculoVano,
)
from obractrl.domain.shared.diccionario import Rol, TipoNodoCuantificacion

__all__ = [
    "GestionarRedDeMuros",
    "NodoNoEncontrado",
    "PlanDeTramo",
    "PuntoDeRed",
    "red_de_dominio",
]

_ROLES_QUE_TOCAN_PROTOTIPO = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE)
_ROLES_QUE_ADOPTAN = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE)


class NodoNoEncontrado(LookupError):
    """El nodo no existe o salió del alcance (RLS: indistinguibles a propósito, §12.4)."""


@dataclass(frozen=True, slots=True)
class PuntoDeRed:
    """Un extremo de un tramo: un nodo ya existente (`nodo_id`) o un punto del plano `(x, y)`, que engancha al nodo más cercano si hay uno a menos de 5 cm."""

    nodo_id: UUID | None = None
    x: float | None = None
    y: float | None = None


@dataclass(frozen=True, slots=True)
class _Extremo:
    nodo_id: UUID
    x: float
    y: float
    nuevo: bool


@dataclass(frozen=True, slots=True)
class PlanDeTramo:
    plano_id: UUID
    version_plano: int
    ini: _Extremo
    fin: _Extremo
    geometria_wkt: str


@dataclass
class ResultadoDeRed:
    """Lo que dejó una acción de la red: los tramos cuya geometría o recorte cambiaron y lo que recalculó."""

    tramos: list[UUID] = field(default_factory=list)
    recalculos: tuple[ResultadoDeRecalculo, ...] = ()
    alturas_reevaluadas: int = 0
    nodo_id: UUID | None = None
    omitidos: list[dict[str, Any]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    nuevo_trazo_id: UUID | None = None
    castillo_id: UUID | None = None


def red_de_dominio(datos: dict[str, Any]) -> RedDeMuros:
    """La red de una hoja (lo que devuelve `RepositorioRedDeMuros.red`) como red de dominio."""
    nodos = {str(n["id"]): Nodo(str(n["id"]), float(n["x"]), float(n["y"])) for n in datos["nodos"]}
    tramos = {
        str(t["trazo_id"]): Tramo(str(t["trazo_id"]), str(t["nodo_ini_id"]), str(t["nodo_fin_id"]), Decimal(str(t["grosor_m"])), int(t["orden"]))
        for t in datos["tramos"]
    }
    return RedDeMuros(nodos=nodos, tramos=tramos)


def _escala(plano: dict[str, Any]) -> float:
    e = plano.get("escala_m_por_unidad")
    return float(e) if e is not None else 1.0


def _wkt(ini: _Extremo, fin: _Extremo) -> str:
    return f"LINESTRING({ini.x!r} {ini.y!r}, {fin.x!r} {fin.y!r})"


async def _escribir_recortes(red: RepositorioRedDeMuros, plano_id: UUID, version_plano: int, nodos: set[str]) -> list[UUID]:
    """Rehace lo que recorta cada tramo que toca alguno de los `nodos` (las reglas son del dominio) y devuelve los tramos cuyo recorte CAMBIÓ."""
    datos = await red.red(plano_id, version_plano)
    guardados = {str(t["trazo_id"]): (Decimal(str(t["recorte_ini_m"])), Decimal(str(t["recorte_fin_m"]))) for t in datos["tramos"]}
    nuevos = red_de_dominio(datos).recortes(nodos)
    cambiados = {k: v for k, v in nuevos.items() if guardados.get(k) != v}
    if cambiados:
        await red.fijar_recortes({UUID(k): v for k, v in cambiados.items()})
    return [UUID(k) for k in cambiados]


class GestionarRedDeMuros:
    def __init__(
        self,
        *,
        red: RepositorioRedDeMuros,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
        tomas: Any | None = None,
        reevaluar_altura: Callable[[UUID, Rol, UUID, datetime], Awaitable[bool]] | None = None,
        castillos: RepositorioCastillosDeRed | None = None,
        recintos: Callable[[UUID, int], Awaitable[Any]] | None = None,
    ) -> None:
        self._red = red
        self._trazos = trazos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        self._tomas = tomas
        # Re-aplica la cadena de alturas (losa, nivel, artefacto) a un tramo que cambió de lugar; devuelve si cambió algo.
        self._reevaluar_altura = reevaluar_altura
        # Fase 2.2: los castillos de la red cuelgan de los nodos y los tramos; cada vez que la red cambia se dejan como dicen sus reglas.
        self._castillos = castillos
        # Fase 2.4: tras cada cambio de la red, los recintos confirmados y las caras de los tramos se rehacen (en la misma transacción).
        self._recintos = recintos

    async def _recintos_al_dia(self, plano_id: UUID, version_plano: int) -> None:
        if self._recintos is not None:
            await self._recintos(plano_id, version_plano)

    async def _rehacer(self, plano_id: UUID, version_plano: int, nodos: set[str]) -> list[UUID]:
        """Rehace los recortes de los `nodos`, deja los castillos de la hoja como dicen sus reglas y rehace los recintos. Devuelve los tramos cuyo recorte o cuyo ancho cargado cambió."""
        cambiados = await _escribir_recortes(self._red, plano_id, version_plano, nodos)
        # Un tramo que se acortó deja fuera a los vanos que ya no caben donde estaban: se corren al lugar más cercano (antes de colocar las jambas, que cuelgan de ellos).
        cambiados = list(dict.fromkeys([*cambiados, *await self._red.ajustar_vanos_al_largo(plano_id, version_plano)]))
        if self._castillos is not None:
            plano = await self._plano(plano_id)
            dominio = red_de_dominio(await self._red.red(plano_id, version_plano))
            extra = await rehacer_castillos(self._castillos, plano_id, version_plano, dominio, _escala(plano))
            cambiados = list(dict.fromkeys([*cambiados, *extra]))
        await self._recintos_al_dia(plano_id, version_plano)
        return cambiados

    # ── Lectura ─────────────────────────────────────────────────────────────────────────────────────────

    async def _plano(self, plano_id: UUID) -> dict[str, Any]:
        plano = await self._red.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        return plano

    async def de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        """La red de la hoja: cada nodo con su tipo (extremo, paso, esquina, T, cruce), cuántos tramos le llegan y qué línea pasa por él; cada tramo con su largo de
        nodo a nodo, lo que recorta en cada extremo y su largo medido (el de la cantidad: de nodo a nodo menos los recortes)."""
        plano = await self._plano(plano_id)
        escala = _escala(plano)
        datos = await self._red.red(plano_id, version_plano)
        dominio = red_de_dominio(datos)
        guardados = {str(t["trazo_id"]): t for t in datos["tramos"]}
        nodos = []
        for n in dominio.nodos.values():
            pasan = [t.id for t in dominio.linea_que_pasa(n.id)]
            nodos.append(
                {
                    "id": UUID(n.id), "x": n.x, "y": n.y, "tipo": dominio.tipo_de_nodo(n.id).value, "n_tramos": dominio.grado(n.id),
                    "tramos": [UUID(t.id) for t in dominio.tramos_en(n.id)], "pasan": [UUID(i) for i in pasan],
                }
            )
        tramos = []
        for t in dominio.tramos.values():
            g = guardados[t.id]
            largo = dominio.largo_m(t, escala)
            ini, fin = Decimal(str(g["recorte_ini_m"])), Decimal(str(g["recorte_fin_m"]))
            tramos.append(
                {
                    "trazo_id": UUID(t.id), "nodo_ini_id": UUID(t.nodo_ini), "nodo_fin_id": UUID(t.nodo_fin), "grosor_m": t.grosor_m, "orden": t.orden,
                    "largo_m": largo, "recorte_ini_m": ini, "recorte_fin_m": fin, "largo_medido_m": max(largo - float(ini + fin), 0.0),
                }
            )
        return {"plano_id": plano_id, "version_plano": version_plano, "nodos": nodos, "tramos": tramos}

    async def es_tramo(self, trazo_id: UUID) -> bool:
        return await self._red.tramo(trazo_id) is not None

    async def contexto_de_vanos(self, trazo_id: UUID, *, sin_vano: UUID | None = None) -> dict[str, Any] | None:
        """Lo que hace falta para saber dónde cabe un vano en el tramo (fase 2.3): su largo de nodo a nodo, lo que recorta en cada extremo, los castillos que lo ocupan (los de sus dos
        nodos y los suyos, menos los quitados y menos las jambas de `sin_vano`) y los demás vanos. `None` si el trazo no es un tramo de la red."""
        tramo = await self._red.tramo(trazo_id)
        if tramo is None:
            return None
        plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
        escala = _escala(await self._plano(plano_id))
        datos = await self._red.red(plano_id, version)
        dominio = red_de_dominio(datos)
        propio = dominio.tramos[str(trazo_id)]
        largo = Decimal(str(dominio.largo_m(propio, escala))).quantize(Decimal("0.001"))
        fila = next(t for t in datos["tramos"] if str(t["trazo_id"]) == str(trazo_id))
        castillos: list[ObstaculoCastillo] = []
        if self._castillos is not None:
            for f in await self._castillos.del_tramo_y_sus_nodos(trazo_id):
                if sin_vano is not None and f.get("vano_id") is not None and str(f["vano_id"]) == str(sin_vano):
                    continue
                ancho = Decimal(str(f["ancho_m"]))
                if f["tramo_id"] is not None and str(f["tramo_id"]) == str(trazo_id) and f["distancia_m"] is not None:
                    movible = f["origen"] == "regla" and f["regla"] == "separacion" and not f["movido"]
                    castillos.append(ObstaculoCastillo(Decimal(str(f["distancia_m"])), ancho, False, movible))
                elif f["nodo_id"] is not None:
                    en_ini = str(f["nodo_id"]) == str(tramo["nodo_ini_id"])
                    castillos.append(ObstaculoCastillo(Decimal(0) if en_ini else largo, ancho, True))
        vanos = [
            ObstaculoVano(str(v["id"]), str(v["clave"]), Decimal(str(v["posicion_m"])), Decimal(str(v["ancho_m"])))
            for v in await self._red.vanos_del_tramo(trazo_id)
            if v["tipo"] != "castillo" and v["posicion_m"] is not None and (sin_vano is None or str(v["id"]) != str(sin_vano))
        ]
        return {
            "largo_m": largo, "recorte_ini_m": Decimal(str(fila["recorte_ini_m"])), "recorte_fin_m": Decimal(str(fila["recorte_fin_m"])),
            "castillos": castillos, "vanos": vanos, "plano_id": plano_id, "version_plano": version,
        }

    async def rehacer_castillos_del_tramo(self, trazo_id: UUID) -> list[UUID]:
        """Tras poner, mover o quitar un vano: deja los castillos de la hoja como dicen sus reglas (las jambas cuelgan de los vanos y la separación los rodea). Devuelve los tramos
        cuyo ancho cargado cambió. Dentro de la transacción de quien llama."""
        tramo = await self._red.tramo(trazo_id)
        if tramo is None or self._castillos is None:
            return []
        plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
        plano = await self._plano(plano_id)
        dominio = red_de_dominio(await self._red.red(plano_id, version))
        return await rehacer_castillos(self._castillos, plano_id, version, dominio, _escala(plano))

    async def reescalar_lo_colocado(self, plano_id: UUID, factor: Decimal) -> None:
        """La escala de la hoja cambió: los vanos y los castillos puestos o movidos a mano se quedan en su lugar del dibujo. Antes de reponer los castillos por regla."""
        await self._red.reescalar_lo_colocado(plano_id, factor)

    async def reponer_castillos_de_la_hoja(self, plano_id: UUID) -> list[UUID]:
        """Cambió algo de lo que depende la separación (la escala): deja los castillos de cada versión de la hoja como dicen sus reglas, con la misma cuenta que al
        guardarlas. Los movidos, quitados y hechos a mano se conservan. Devuelve los tramos cuyo ancho cargado cambió. Dentro de la transacción de quien llama."""
        if self._castillos is None:
            return []
        plano = await self._plano(plano_id)
        cambiados: list[UUID] = []
        for version in await self._red.versiones_con_red(plano_id):
            dominio = red_de_dominio(await self._red.red(plano_id, version))
            cambiados.extend(await rehacer_castillos(self._castillos, plano_id, version, dominio, _escala(plano)))
        return cambiados

    async def reponer_castillos_de_la_obra(self, obra_id: UUID, detectada_en: datetime) -> None:
        """Cambió la separación de la obra: repone los castillos de todas sus hojas y recalcula lo que miden los tramos que cambiaron. Las tomas las rehace quien llama."""
        cambiados: list[UUID] = []
        for plano_id in await self._red.hojas_con_red(obra_id):
            cambiados.extend(await self.reponer_castillos_de_la_hoja(plano_id))
        await self.recalcular(await self.nodos_de_cuantificacion(cambiados), detectada_en)

    async def castillos_que_carga(self, trazo_id: UUID) -> list[dict[str, Any]] | None:
        """Los castillos de la planta que carga este muro, por tipo: `[{ref, piezas}]`. `None` si el trazo no es un tramo de la red (sus castillos no están en la planta)."""
        tramo = await self._red.tramo(trazo_id)
        if tramo is None or self._castillos is None:
            return None
        cuenta: dict[str, int] = {}
        for c in await self._castillos.de_la_hoja(UUID(str(tramo["plano_id"])), int(tramo["version_plano"])):
            if not c["suprimido"] and c.get("cargo_tramo_id") and str(c["cargo_tramo_id"]) == str(trazo_id):
                cuenta[str(c["elemento_ref"])] = cuenta.get(str(c["elemento_ref"]), 0) + 1
        return [{"ref": k, "piezas": v} for k, v in sorted(cuenta.items())]

    async def tramo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """`{trazo_id, plano_id, version_plano, nodo_ini_id, nodo_fin_id}` si el trazo es un tramo de la red."""
        return await self._red.tramo(trazo_id)

    # ── Alta de un tramo (la usa RegistrarTrazoConEnlaces) ──────────────────────────────────────────────

    async def preparar_tramo(self, plano_id: UUID, version_plano: int, ini: PuntoDeRed, fin: PuntoDeRed, grosor_m: Decimal | None) -> PlanDeTramo:
        """Resuelve los extremos del tramo (solo lectura) y lo valida con el dominio: grosor, largo mínimo, nodos distintos y ningún tramo repetido."""
        if grosor_m is None or grosor_m <= 0:
            raise ErrorDeRedDeMuros("Un tramo de muro lleva grosor (lo da el muro activo).")
        plano = await self._plano(plano_id)
        escala = _escala(plano)
        dominio = red_de_dominio(await self._red.red(plano_id, version_plano))
        tolerancia = TOLERANCIA_DE_ENGANCHE_M / escala if escala > 0 else 0.0

        def resolver(p: PuntoDeRed) -> _Extremo:
            nonlocal dominio
            if p.nodo_id is not None:
                n = dominio.nodos.get(str(p.nodo_id))
                if n is None:
                    raise ErrorDeRedDeMuros("Ese nodo no existe en esta hoja y versión del plano.")
                return _Extremo(UUID(n.id), n.x, n.y, False)
            if p.x is None or p.y is None or not (math.isfinite(p.x) and math.isfinite(p.y)):
                raise ErrorDeRedDeMuros("Un extremo del tramo es un nodo o un punto del plano.")
            cercano = dominio.nodo_cercano(p.x, p.y, tolerancia)
            if cercano is not None:
                return _Extremo(UUID(cercano.id), cercano.x, cercano.y, False)
            nuevo = uuid4()
            dominio = dominio.con_nodo(Nodo(str(nuevo), p.x, p.y))
            return _Extremo(nuevo, p.x, p.y, True)

        a, b = resolver(ini), resolver(fin)
        orden = max((t.orden for t in dominio.tramos.values()), default=0) + 1
        dominio.con_tramo(Tramo("nuevo", str(a.nodo_id), str(b.nodo_id), grosor_m, orden), escala)  # valida; levanta ErrorDeRedDeMuros
        return PlanDeTramo(plano_id, version_plano, a, b, _wkt(a, b))

    async def dar_de_alta(self, trazo_id: UUID, plan: PlanDeTramo) -> list[UUID]:
        """Dentro de la transacción del alta del trazo: crea los nodos nuevos y el tramo, y deja los recortes. Devuelve los tramos vecinos cuyo recorte cambió."""
        for e in (plan.ini, plan.fin):
            if e.nuevo:
                await self._red.crear_nodo(e.nodo_id, plano_id=plan.plano_id, version_plano=plan.version_plano, x=e.x, y=e.y)
        await self._red.crear_tramo(trazo_id, plano_id=plan.plano_id, nodo_ini_id=plan.ini.nodo_id, nodo_fin_id=plan.fin.nodo_id)
        cambiados = await self._rehacer(plan.plano_id, plan.version_plano, {str(plan.ini.nodo_id), str(plan.fin.nodo_id)})
        return [t for t in cambiados if t != trazo_id]

    async def antes_de_quitar(self, trazo_id: UUID) -> dict[str, Any] | None:
        """El tramo que se va a borrar (para saber sus nodos), o `None` si el trazo no es un tramo."""
        return await self._red.tramo(trazo_id)

    async def al_quitar(self, tramo: dict[str, Any]) -> list[UUID]:
        """Dentro de la transacción, DESPUÉS de borrar el trazo (el tramo cayó en cascada): quita los nodos que se quedaron sin tramos y rehace los recortes de los vecinos."""
        plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
        await self._red.quitar_nodos_sin_tramos(plano_id, version)
        return await self._rehacer(plano_id, version, {str(tramo["nodo_ini_id"]), str(tramo["nodo_fin_id"])})

    # ── Cantidades que dependen de la red ───────────────────────────────────────────────────────────────

    async def exigir_gobierno_de_vecinos(self, trazo_ids: list[UUID], rol: Rol) -> None:
        """Cambiar un tramo cambia lo que miden sus vecinos: si alguno alimenta un `prototipo_nodo`, el rol debe poder tocarlo (como al medir contra él)."""
        if rol in _ROLES_QUE_TOCAN_PROTOTIPO:
            return
        for t in trazo_ids:
            if any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in await self._enlaces.nodos_vigentes_de_trazo(t)):
                permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
                raise GobiernoDeCuantificacionInvalido(
                    f"Un tramo vecino alimenta la cantidad de un prototipo_nodo y este cambio la modifica: eso exige {permitidos}; el rol {rol.value!r} no puede."
                )

    async def nodos_de_cuantificacion(self, trazo_ids: list[UUID]) -> dict[tuple[TipoNodoCuantificacion, UUID | None, UUID | None, UUID | None], None]:
        """Los nodos de cuantificación (actividad, prototipo_nodo o matriz) que alimentan los enlaces vigentes de los tramos, sin repetir."""
        nodos: dict[tuple[TipoNodoCuantificacion, UUID | None, UUID | None, UUID | None], None] = {}
        for t in trazo_ids:
            for n in await self._enlaces.nodos_vigentes_de_trazo(t):
                nodos[(TipoNodoCuantificacion(str(n["tipo_nodo"])), n["actividad_id"], n["prototipo_nodo_id"], n.get("matriz_concepto_id"))] = None
        return nodos

    async def recalcular(
        self, nodos: dict[tuple[TipoNodoCuantificacion, UUID | None, UUID | None, UUID | None], None], detectada_en: datetime, *, tomas_de_obra: UUID | None = None
    ) -> tuple[ResultadoDeRecalculo, ...]:
        """Recalcula la cantidad de cada nodo de cuantificación tocado (la función única de aportes) y, si se pide, rehace las tomas de la obra."""
        recalculos = tuple(
            [
                await _recalcular_nodo(
                    tipo_nodo=tipo_nodo, actividad_id=actividad_id, prototipo_nodo_id=prototipo_nodo_id, matriz_concepto_id=matriz_concepto_id,
                    enlaces=self._enlaces, actividades=self._actividades, prototipo_nodos=self._prototipo_nodos, desviaciones=self._desviaciones,
                    detectada_en=detectada_en, matrices=self._matrices,
                )
                for (tipo_nodo, actividad_id, prototipo_nodo_id, matriz_concepto_id) in nodos
            ]
        )
        if tomas_de_obra is not None and self._tomas is not None:
            await self._tomas.de_la_obra(tomas_de_obra)
        return recalculos

    # ── Acciones sobre la red ───────────────────────────────────────────────────────────────────────────

    def _exigir_que_toca(self, tramos: list[dict[str, Any]], rol: Rol, usuario_id: UUID) -> None:
        """El mismo gobierno que mover o borrar un trazo: Control de obra y Super intendente tocan cualquiera; los demás, solo un trazo suyo sin aprobar."""
        if rol in _ROLES_QUE_TOCAN_PROTOTIPO:
            return
        for t in tramos:
            if t.get("autor_id") != usuario_id or t.get("aprobado_por") is not None:
                raise GobiernoDeCuantificacionInvalido(
                    "Solo puedes mover un nodo cuyos tramos sean todos tuyos y no estén aprobados; Control de obra y Super intendente tocan cualquiera."
                )

    async def mover_nodo(self, nodo_id: UUID, x: float, y: float, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeRed:
        """Mueve un nodo: todos los tramos que llegan a él se ajustan, se rehacen los recortes (el ángulo de las uniones cambia) y se recalculan las cantidades de todo lo que
        cambió, en una sola transacción. Después se reevalúa la altura de cada tramo movido (la losa bajo la que cae puede ser otra)."""
        nodo = await self._red.nodo(nodo_id)
        if nodo is None:
            raise NodoNoEncontrado(f"El nodo {nodo_id} no existe o no está en tu alcance.")
        plano_id, version = UUID(str(nodo["plano_id"])), int(nodo["version_plano"])
        plano = await self._plano(plano_id)
        datos = await self._red.red(plano_id, version)
        dominio = red_de_dominio(datos)
        propios = [t for t in datos["tramos"] if str(nodo_id) in (str(t["nodo_ini_id"]), str(t["nodo_fin_id"]))]
        self._exigir_que_toca(propios, rol, usuario_id)
        dominio.mover_nodo(str(nodo_id), x, y, _escala(plano))  # valida; levanta ErrorDeRedDeMuros
        ids = [UUID(str(t["trazo_id"])) for t in propios]
        vecinos_de_nodo = {str(nodo_id)} | {n for t in propios for n in (str(t["nodo_ini_id"]), str(t["nodo_fin_id"]))}
        await self.exigir_gobierno_de_vecinos(ids, rol)

        async with self._uow:
            await self._red.fijar_nodo(nodo_id, x, y)
            await self._red.ajustar_trazos_del_nodo(nodo_id)
            cambiados = await self._rehacer(plano_id, version, vecinos_de_nodo)
            afectados = list(dict.fromkeys([*ids, *cambiados]))
            await self.exigir_gobierno_de_vecinos(afectados, rol)
            recalculos = await self.recalcular(await self.nodos_de_cuantificacion(afectados), detectada_en, tomas_de_obra=UUID(str(plano["obra_id"])))
            await self._uow.commit()
        reevaluadas = await self._reevaluar_alturas(ids, rol, usuario_id, detectada_en)
        return ResultadoDeRed(tramos=afectados, recalculos=recalculos, alturas_reevaluadas=reevaluadas, nodo_id=nodo_id)

    async def _reevaluar_alturas(self, tramos: list[UUID], rol: Rol, usuario_id: UUID, detectada_en: datetime) -> int:
        if self._reevaluar_altura is None:
            return 0
        n = 0
        for t in tramos:
            if await self._reevaluar_altura(t, rol, usuario_id, detectada_en):
                n += 1
        return n

    async def unir_nodos(self, conservado: UUID, absorbido: UUID, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeRed:
        """Junta dos nodos en uno (los tramos del absorbido pasan al conservado, que se queda donde está): sirve para cerrar un anillo o enganchar lo que quedó casi tocando."""
        a, b = await self._red.nodo(conservado), await self._red.nodo(absorbido)
        if a is None or b is None:
            raise NodoNoEncontrado("Uno de los nodos no existe o no está en tu alcance.")
        if (a["plano_id"], a["version_plano"]) != (b["plano_id"], b["version_plano"]):
            raise ErrorDeRedDeMuros("Los dos nodos deben ser de la misma hoja y versión del plano.")
        plano_id, version = UUID(str(a["plano_id"])), int(a["version_plano"])
        plano = await self._plano(plano_id)
        datos = await self._red.red(plano_id, version)
        dominio = red_de_dominio(datos)
        tramos = [t for t in datos["tramos"] if {str(conservado), str(absorbido)} & {str(t["nodo_ini_id"]), str(t["nodo_fin_id"])}]
        self._exigir_que_toca(tramos, rol, usuario_id)
        dominio.unir_nodos(str(conservado), str(absorbido), _escala(plano))  # valida
        ids = [UUID(str(t["trazo_id"])) for t in tramos]
        await self.exigir_gobierno_de_vecinos(ids, rol)
        vecinos = {n for t in tramos for n in (str(t["nodo_ini_id"]), str(t["nodo_fin_id"]))} - {str(absorbido)}
        async with self._uow:
            await self._red.pasar_tramos_de_nodo(de=absorbido, a=conservado)
            if self._castillos is not None:
                await self._castillos.pasar_de_nodo(de=absorbido, a=conservado)
            cambiados = await self._rehacer(plano_id, version, vecinos)
            afectados = list(dict.fromkeys([*ids, *cambiados]))
            recalculos = await self.recalcular(await self.nodos_de_cuantificacion(afectados), detectada_en, tomas_de_obra=UUID(str(plano["obra_id"])))
            await self._uow.commit()
        reevaluadas = await self._reevaluar_alturas(ids, rol, usuario_id, detectada_en)
        return ResultadoDeRed(tramos=afectados, recalculos=recalculos, alturas_reevaluadas=reevaluadas, nodo_id=conservado)

    async def partir_tramo(
        self, trazo_id: UUID, distancia_m: Decimal, *, rol: Rol, usuario_id: UUID, detectada_en: datetime, castillo: tuple[str, Decimal] | None = None,
    ) -> ResultadoDeRed:
        """Parte un tramo en un punto de su largo (a `distancia_m` del nodo inicial): nace un nodo y un tramo nuevo (copia del trazo: mismo grosor, altura, plantilla y tomas) y el
        trazo original llega hasta el nodo. Así se puede formar una T. Lo que cuelga del tramo se queda coherente: los enlaces se copian con sus tramos lógicos cortados, los
        vanos pasan al tramo donde caen (el corte no puede caer dentro de uno) y los castillos siguen su lugar. Con `castillo = (clave, ancho)` deja un castillo manual en el nodo."""
        tramo = await self._red.tramo(trazo_id)
        if tramo is None:
            raise NodoNoEncontrado(f"El tramo {trazo_id} no existe o no está en tu alcance.")
        plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
        plano = await self._plano(plano_id)
        escala = _escala(plano)
        datos = await self._red.red(plano_id, version)
        dominio = red_de_dominio(datos)
        propios = [t for t in datos["tramos"] if str(t["trazo_id"]) == str(trazo_id)]
        self._exigir_que_toca(propios, rol, usuario_id)
        corte = punto_de_corte(dominio, str(trazo_id), distancia_m, escala, minimo_m=LARGO_MINIMO_M)  # levanta ErrorDeCastillo (es un ErrorDeRedDeMuros)
        d = corte.distancia_m
        if await self._red.revestimientos_de(trazo_id):
            raise ErrorDeRedDeMuros("Este muro tiene revestimientos ligados: quítalos antes de partirlo (cambiarían de muro).")
        vanos = await self._red.vanos_del_tramo(trazo_id)
        pasan_vanos: list[tuple[UUID, Decimal]] = []
        for v in vanos:
            centro = Decimal(str(v["posicion_m"])) if v["posicion_m"] is not None else None
            if centro is None:
                continue
            medio = Decimal(str(v["ancho_m"])) / 2
            if centro - medio < d < centro + medio:
                raise ErrorDeRedDeMuros("El corte cae dentro de un vano: elige un punto fuera de puertas y ventanas.")
            if centro >= d:
                pasan_vanos.append((UUID(str(v["id"])), (centro - d).quantize(Decimal("0.001"))))
        await self.exigir_gobierno_de_vecinos([trazo_id], rol)

        nodo_id, nuevo_id = uuid4(), uuid4()
        castillo_id: UUID | None = None
        async with self._uow:
            await self._red.crear_nodo(nodo_id, plano_id=plano_id, version_plano=version, x=corte.x, y=corte.y)
            await self._red.partir_tramo(
                trazo_id, nuevo_trazo_id=nuevo_id, nodo_id=nodo_id, nodo_fin_id=UUID(str(tramo["nodo_fin_id"])), plano_id=plano_id
            )
            await self._red.pasar_vanos(pasan_vanos, nuevo_id)
            for e in await self._red.copiar_enlaces(trazo_id, nuevo_id):
                conv = e["conversion"]
                if isinstance(conv, dict) and conv.get("tramos"):
                    antes, despues = partir_logicos(conv["tramos"], d)
                    await self._red.fijar_conversion(e["id_de"], {**conv, "tramos": antes})
                    await self._red.fijar_conversion(e["id_a"], {**conv, "tramos": despues})
            if self._castillos is not None:
                guardados = [c for c in await self._castillos.de_la_hoja(plano_id, version) if c["tramo_id"] and str(c["tramo_id"]) == str(trazo_id)]
                _, pasan = repartir_al_partir([guardado_de(c) for c in guardados], d)
                for cid, dist in pasan:
                    await self._castillos.poner_donde(UUID(cid), nodo_id=None, tramo_id=nuevo_id, distancia_m=dist)
                if castillo is not None:
                    castillo_id = uuid4()
                    ref, ancho = castillo
                    await self._castillos.crear(
                        castillo_id, plano_id=plano_id, version_plano=version, nodo_id=nodo_id, tramo_id=None, distancia_m=None, elemento_ref=ref, ancho_m=ancho, origen=ORIGEN_MANUAL,
                    )
            cambiados = await self._rehacer(plano_id, version, {str(tramo["nodo_ini_id"]), str(nodo_id), str(tramo["nodo_fin_id"])})
            afectados = list(dict.fromkeys([trazo_id, nuevo_id, *cambiados]))
            recalculos = await self.recalcular(await self.nodos_de_cuantificacion(afectados), detectada_en, tomas_de_obra=UUID(str(plano["obra_id"])))
            await self._uow.commit()
        return ResultadoDeRed(tramos=afectados, recalculos=recalculos, nodo_id=nodo_id, nuevo_trazo_id=nuevo_id, castillo_id=castillo_id)

    async def adoptar(self, plano_id: UUID, version_plano: int, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeRed:
        """Pasa a la red los muros de DOS vértices de la hoja (el mismo trazo y el mismo id: no se pierde nada de lo que cuelga de él); los de varios vértices se quedan como
        «muro legado» y se avisan (partirlos arrastraría vanos, enlaces y revestimientos de un trazo a varios: se rehacen con «Trazar muro»). Los extremos que caen a menos de 5 cm
        se vuelven un solo nodo (el trazo se ajusta a él) y las uniones capturadas a mano de esos muros se quitan: en la red las da el nodo (los números cambian por eso)."""
        if rol not in _ROLES_QUE_ADOPTAN:
            permitidos = ", ".join(r.value for r in _ROLES_QUE_ADOPTAN)
            raise GobiernoDeCuantificacionInvalido(f"Pasar los muros de una hoja a la red cambia sus cantidades: eso exige {permitidos}.")
        plano = await self._plano(plano_id)
        escala = _escala(plano)
        tolerancia = TOLERANCIA_DE_ENGANCHE_M / escala if escala > 0 else 0.0
        pendientes = await self._red.muros_por_adoptar(plano_id, version_plano)
        dominio = red_de_dominio(await self._red.red(plano_id, version_plano))
        orden = max((t.orden for t in dominio.tramos.values()), default=0)
        planes: list[tuple[UUID, PlanDeTramo, dict[str, Any]]] = []
        omitidos: list[dict[str, Any]] = [
            {"trazo_id": m["trazo_id"], "motivo": f"Es un muro de {m['vertices']} vértices: se queda como muro legado (se rehace con «Trazar muro»)."}
            for m in pendientes["legados"]
        ]
        for m in pendientes["adoptables"]:
            if await self._red.castillos_sembrados(UUID(str(m["trazo_id"]))):
                omitidos.append({"trazo_id": m["trazo_id"], "motivo": "Tiene castillos sembrados a mano como vanos: se quedan como muro legado (los castillos de la red los da su tabla)."})
                continue
            ext: list[_Extremo] = []
            for px, py in ((float(m["x1"]), float(m["y1"])), (float(m["x2"]), float(m["y2"]))):
                cercano = dominio.nodo_cercano(px, py, tolerancia)
                if cercano is not None:
                    ext.append(_Extremo(UUID(cercano.id), cercano.x, cercano.y, False))
                else:
                    nuevo = uuid4()
                    dominio = dominio.con_nodo(Nodo(str(nuevo), px, py))
                    ext.append(_Extremo(nuevo, px, py, True))
            orden += 1
            try:
                dominio = dominio.con_tramo(Tramo(str(m["trazo_id"]), str(ext[0].nodo_id), str(ext[1].nodo_id), Decimal(str(m["grosor_m"])), orden), escala)
            except ErrorDeRedDeMuros as e:
                omitidos.append({"trazo_id": m["trazo_id"], "motivo": str(e)})
                continue
            planes.append((UUID(str(m["trazo_id"])), PlanDeTramo(plano_id, version_plano, ext[0], ext[1], _wkt(ext[0], ext[1])), m))

        adoptados = [t for t, _, _ in planes]
        await self.exigir_gobierno_de_vecinos(adoptados, rol)
        async with self._uow:
            for trazo_id, plan, _ in planes:
                for e in (plan.ini, plan.fin):
                    if e.nuevo:
                        await self._red.crear_nodo(e.nodo_id, plano_id=plano_id, version_plano=version_plano, x=e.x, y=e.y)
                await self._red.quitar_uniones_del_trazo(trazo_id)
                await self._red.crear_tramo(trazo_id, plano_id=plano_id, nodo_ini_id=plan.ini.nodo_id, nodo_fin_id=plan.fin.nodo_id)
            cambiados = await self._rehacer(plano_id, version_plano, {str(n.id) for n in dominio.nodos.values()})
            afectados = list(dict.fromkeys([*adoptados, *cambiados]))
            recalculos = await self.recalcular(await self.nodos_de_cuantificacion(afectados), detectada_en, tomas_de_obra=UUID(str(plano["obra_id"])))
            await self._uow.commit()
        return ResultadoDeRed(tramos=afectados, recalculos=recalculos, omitidos=omitidos)

    async def mover_grupo(
        self, tramo_ids: list[UUID], *, dx: Decimal, dy: Decimal, grados: Decimal, pivote: tuple[Decimal, Decimal] | None
    ) -> tuple[Decimal, Decimal] | None:
        """Mueve o gira un grupo de tramos como un cuerpo rígido (los nodos que comparten se mueven una vez). Dentro de la transacción de quien llama. Solo vale si el grupo es
        cerrado: todos los tramos que tocan esos nodos están en el grupo (si no, los demás se estirarían: se mueve el nodo). Un movimiento rígido no cambia ningún largo ni recorte."""
        tramos = []
        for t in tramo_ids:
            fila = await self._red.tramo(t)
            if fila is None:
                raise TrazoNoEncontrado(f"El trazo {t} no es un tramo de la red.")
            tramos.append(fila)
        plano_id, version = UUID(str(tramos[0]["plano_id"])), int(tramos[0]["version_plano"])
        if any((UUID(str(f["plano_id"])), int(f["version_plano"])) != (plano_id, version) for f in tramos):
            raise ErrorDeRedDeMuros("Los tramos deben ser de la misma hoja y versión del plano.")
        datos = await self._red.red(plano_id, version)
        dominio = red_de_dominio(datos)
        en_grupo = {str(t) for t in tramo_ids}
        nodos = {n for f in tramos for n in (str(f["nodo_ini_id"]), str(f["nodo_fin_id"]))}
        for n in nodos:
            if any(t.id not in en_grupo for t in dominio.tramos_en(n)):
                raise ErrorDeRedDeMuros(
                    "Estos tramos comparten un nodo con otros que no están seleccionados: selecciónalos todos o mueve el nodo (un nodo ajusta todos los tramos que llegan a él)."
                )
        centro = pivote
        if grados != 0 and centro is None:
            xs = [dominio.nodos[n].x for n in nodos]
            ys = [dominio.nodos[n].y for n in nodos]
            centro = (Decimal(str((min(xs) + max(xs)) / 2)), Decimal(str((min(ys) + max(ys)) / 2)))
        angulo = math.radians(float(grados))
        c, s = math.cos(angulo), math.sin(angulo)
        for n in sorted(nodos):
            o = dominio.nodos[n]
            if grados == 0:
                nx, ny = o.x + float(dx), o.y + float(dy)
            else:
                assert centro is not None
                px, py = float(centro[0]), float(centro[1])
                nx, ny = px + (o.x - px) * c - (o.y - py) * s, py + (o.x - px) * s + (o.y - py) * c
            await self._red.fijar_nodo(UUID(n), nx, ny)
        for n in sorted(nodos):
            await self._red.ajustar_trazos_del_nodo(UUID(n))
        await self._recintos_al_dia(plano_id, version)
        return centro if grados != 0 else None
