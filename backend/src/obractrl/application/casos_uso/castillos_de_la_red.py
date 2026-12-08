"""Castillos de la red de muros (fase 2.2 del reordenamiento del Cuantificador, D-659 §6): colocarlos por reglas, ajustarlos uno por uno y restar su ancho del largo del muro.

Las reglas de colocación y el resultado determinista viven en el dominio (`domain.cuantificacion.castillos_de_la_red`); aquí se orquesta:

- **`rehacer_castillos`** deja los castillos de una hoja como dicen sus reglas, sin tocar lo manual (los movidos, los quitados y los agregados a mano sobreviven), y anota a qué
  tramo se carga cada uno (`cargo_tramo_id`). Lo llama la red de muros (`GestionarRedDeMuros`) en el mismo momento en que rehace los recortes (alta o baja de un tramo, mover o unir
  nodos, adoptar, partir un tramo) y la devuelve con los tramos cuyo largo medido cambió, para que quien llama recalcule lo que alimentan.
- **`GestionarCastillosDeLaRed`** son las acciones de quien cuantifica: ver los castillos de la hoja, ajustar las reglas, colocar un castillo (en un nodo, a una distancia de un
  tramo, o partiendo el tramo en ese punto para formar una T), moverlo, quitarlo (uno de regla se anota como quitado; uno manual se borra) y restaurarlo.

La cantidad la escribe la función de aportes de siempre (`_recalcular_nodo` → `domain.cuantificacion.aportes`): los castillos no escriben cantidades por su cuenta. La mampostería la
resta `app.cantidad_conversion` (el ancho de los castillos cargados al tramo); los conceptos de cada castillo (K-1, K-9…) los toma `SincronizarTomas`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.castillos_por_reglas import (
    ancho_del_elemento,
    guardado_de,
    reglas_de,
    rehacer_castillos,
)
from obractrl.application.casos_uso.cuantificar import (
    GobiernoDeCuantificacionInvalido,
    PlanoNoEncontrado,
    ResultadoDeRecalculo,
    _avisar_reaperturas,
)
from obractrl.application.casos_uso.red_de_muros import (
    GestionarRedDeMuros,
    NodoNoEncontrado,
    red_de_dominio,
)
from obractrl.application.puertos.castillos_de_la_red import RepositorioCastillosDeRed
from obractrl.application.puertos.red_de_muros import RepositorioRedDeMuros
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ELEMENTO_POR_DEFECTO,
    ORIGEN_MANUAL,
    ORIGEN_REGLA,
    ErrorDeCastillo,
    ReglasDeCastillos,
    apoyos_de_tramo,
)
from obractrl.domain.cuantificacion.red_de_muros import RedDeMuros
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "CastilloNoEncontrado",
    "GestionarCastillosDeLaRed",
    "ResultadoDeCastillos",
    "apoyos_del_tramo",
]

_ROLES_QUE_AJUSTAN_REGLAS = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE)


class CastilloNoEncontrado(LookupError):
    """El castillo no existe o salió del alcance (RLS: indistinguibles a propósito, §12.4)."""


async def apoyos_del_tramo(repo: RepositorioCastillosDeRed, red: RepositorioRedDeMuros, trazo_id: UUID) -> list[tuple[Decimal, Decimal]] | None:
    """Los castillos reales que apoyan la cadena CE2 de un tramo de la red: `(centro_m, ancho_m)` desde su nodo inicial. `None` si el trazo no es un tramo."""
    tramo = await red.tramo(trazo_id)
    if tramo is None:
        return None
    plano = await red.plano(UUID(str(tramo["plano_id"])))
    escala = float(plano["escala_m_por_unidad"]) if plano and plano.get("escala_m_por_unidad") is not None else 1.0
    dominio = red_de_dominio(await red.red(UUID(str(tramo["plano_id"])), int(tramo["version_plano"])))
    return apoyos_de_tramo(dominio, str(trazo_id), [guardado_de(f) for f in await repo.del_tramo_y_sus_nodos(trazo_id)], escala)


@dataclass
class ResultadoDeCastillos:
    """Lo que dejó una acción sobre los castillos: los tramos cuyo largo medido cambió y lo que recalculó."""

    tramos: list[UUID] = field(default_factory=list)
    recalculos: tuple[ResultadoDeRecalculo, ...] = ()
    castillo_id: UUID | None = None
    avisos: list[str] = field(default_factory=list)


class GestionarCastillosDeLaRed:
    def __init__(self, *, red: GestionarRedDeMuros, castillos: RepositorioCastillosDeRed, red_repo: RepositorioRedDeMuros, uow: UnidadDeTrabajo) -> None:
        self._gestion = red
        self._castillos = castillos
        self._red = red_repo
        self._uow = uow

    # ── Lectura ─────────────────────────────────────────────────────────────────────────────────────────

    async def _plano(self, plano_id: UUID) -> dict[str, Any]:
        plano = await self._red.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        return plano

    @staticmethod
    def _escala(plano: dict[str, Any]) -> float:
        e = plano.get("escala_m_por_unidad")
        return float(e) if e is not None else 1.0

    async def de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        """Las reglas de la hoja, el castillo con que se colocan y cada castillo con su lugar (nodo o tramo y distancia), su punto en el plano, su ancho, su origen y el tramo al que
        se carga. Un castillo de regla quitado viene con `suprimido`: la interfaz lo muestra tenue y permite restaurarlo."""
        plano = await self._plano(plano_id)
        escala = self._escala(plano)
        datos = await self._red.red(plano_id, version_plano)
        dominio = red_de_dominio(datos)
        reglas = reglas_de(await self._castillos.reglas(plano_id))
        elemento = await self._castillos.elemento(reglas.elemento_ref)
        avisos: list[str] = []
        if elemento is None:
            avisos.append(f"El castillo {reglas.elemento_ref} no está en la biblioteca de elementos: las reglas no colocan nada hasta que exista (carga la semilla o elige otro).")
        filas = []
        for f in await self._castillos.de_la_hoja(plano_id, version_plano):
            x = y = None
            tramo_id = str(f["tramo_id"]) if f["tramo_id"] else None
            if f["nodo_id"] and str(f["nodo_id"]) in dominio.nodos:
                n = dominio.nodos[str(f["nodo_id"])]
                x, y = n.x, n.y
            elif tramo_id and tramo_id in dominio.tramos:
                t = dominio.tramos[tramo_id]
                a, b = dominio.nodos[t.nodo_ini], dominio.nodos[t.nodo_fin]
                largo = dominio.largo_m(t, escala)
                k = min(max(float(f["distancia_m"]) / largo, 0.0), 1.0) if largo > 0 else 0.0
                x, y = a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k
            filas.append({**f, "x": x, "y": y})
        return {
            "plano_id": plano_id, "version_plano": version_plano, "reglas": reglas, "elemento": ({"clave": elemento["clave"], "nombre": elemento["nombre"], "ancho_m": ancho_del_elemento(elemento)} if elemento else None),
            "castillos": filas, "avisos": avisos,
        }

    # ── Acciones ────────────────────────────────────────────────────────────────────────────────────────

    async def _terminar(
        self, plano_id: UUID, version_plano: int, plano: dict[str, Any], cambiados: list[UUID], *, rol: Rol, usuario_id: UUID, detectada_en: datetime, castillo_id: UUID | None = None,
    ) -> ResultadoDeCastillos:
        """Recalcula lo que cambió (los tramos cuyo ancho cargado cambió) y rehace las tomas de la obra, en la transacción abierta."""
        await self._gestion.exigir_gobierno_de_vecinos(cambiados, rol)
        recalculos = await self._gestion.recalcular(await self._gestion.nodos_de_cuantificacion(cambiados), detectada_en, tomas_de_obra=UUID(str(plano["obra_id"])))
        return ResultadoDeCastillos(tramos=cambiados, recalculos=recalculos, castillo_id=castillo_id)

    async def _dominio(self, plano_id: UUID, version_plano: int) -> tuple[RedDeMuros, list[dict[str, Any]]]:
        datos = await self._red.red(plano_id, version_plano)
        return red_de_dominio(datos), datos["tramos"]

    def _exigir_que_toca(self, tramos: list[dict[str, Any]], rol: Rol, usuario_id: UUID) -> None:
        self._gestion._exigir_que_toca(tramos, rol, usuario_id)

    async def guardar_reglas(
        self, plano_id: UUID, version_plano: int, reglas: ReglasDeCastillos, *, rol: Rol, usuario_id: UUID, detectada_en: datetime
    ) -> ResultadoDeCastillos:
        """Ajusta las reglas de la hoja y rehace sus castillos: los de regla que nadie tocó aparecen, se mueven o desaparecen; los movidos, los quitados y los manuales se quedan."""
        if rol not in _ROLES_QUE_AJUSTAN_REGLAS:
            permitidos = ", ".join(r.value for r in _ROLES_QUE_AJUSTAN_REGLAS)
            raise GobiernoDeCuantificacionInvalido(f"Ajustar las reglas de los castillos de una hoja cambia las cantidades de todos sus muros: eso exige {permitidos}.")
        reglas.validar()
        plano = await self._plano(plano_id)
        dominio, _ = await self._dominio(plano_id, version_plano)
        async with self._uow:
            await self._castillos.guardar_reglas(
                plano_id,
                {
                    "extremos": reglas.extremos, "esquinas": reglas.esquinas, "tes": reglas.tes, "cruces": reglas.cruces, "jambas": reglas.jambas,
                    "separacion_max_m": reglas.separacion_max_m, "elemento_ref": reglas.elemento_ref.strip(),
                },
            )
            cambiados = await rehacer_castillos(self._castillos, plano_id, version_plano, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version_plano, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en)
            await self._uow.commit()
        await _avisar_reaperturas(self._gestion._eventos, r.recalculos, usuario_id)
        if await self._castillos.elemento(reglas.elemento_ref) is None:
            r.avisos.append(f"El castillo {reglas.elemento_ref} no está en la biblioteca de elementos: las reglas no colocan nada.")
        return r

    async def _ancho_y_ref(self, elemento_ref: str | None, plano_id: UUID) -> tuple[str, Decimal]:
        ref = (elemento_ref or reglas_de(await self._castillos.reglas(plano_id)).elemento_ref or ELEMENTO_POR_DEFECTO).strip()
        elemento = await self._castillos.elemento(ref)
        if elemento is None:
            raise ErrorDeCastillo(f"El castillo {ref} no está en la biblioteca de elementos.")
        if str(elemento["tipo"]) != "castillo":
            raise ErrorDeCastillo(f"El elemento {ref} no es un castillo.")
        return str(elemento["clave"]), ancho_del_elemento(elemento)

    async def _exigir_fuera_de_los_vanos(self, tramo_id: UUID, distancia_m: Decimal, ancho_m: Decimal, *, que: str) -> None:
        """Un castillo (o el nodo de un corte) no cae sobre un vano del tramo (fase 2.3): ahí no hay muro. El mensaje dice cuál vano es."""
        for v in await self._red.vanos_del_tramo(tramo_id):
            if v.get("tipo") == "castillo" or v.get("posicion_m") is None:
                continue
            mitad = Decimal(str(v["ancho_m"])) / 2
            centro = Decimal(str(v["posicion_m"]))
            if distancia_m - ancho_m / 2 < centro + mitad - Decimal("0.0005") and distancia_m + ancho_m / 2 > centro - mitad + Decimal("0.0005"):
                raise ErrorDeCastillo(f"{que} cae sobre el vano {v['clave']} (de {centro - mitad:.2f} a {centro + mitad:.2f} m del nodo inicial): córrelo o mueve el vano.")

    async def colocar(
        self, plano_id: UUID, version_plano: int, *, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None, elemento_ref: str | None,
        partir: bool, rol: Rol, usuario_id: UUID, detectada_en: datetime,
    ) -> ResultadoDeCastillos:
        """Agrega un castillo a mano: en un nodo, o a una distancia del nodo inicial de un tramo. Con `partir`, el tramo se parte en ese punto (nace un nodo) y el castillo queda en
        el nodo nuevo: así se puede formar una T."""
        if (nodo_id is None) == (tramo_id is None):
            raise ErrorDeCastillo("Un castillo se coloca en un nodo o sobre un tramo (a una distancia), no en los dos ni en ninguno.")
        if tramo_id is not None and distancia_m is None:
            raise ErrorDeCastillo("Un castillo sobre un tramo lleva su distancia al nodo inicial.")
        plano = await self._plano(plano_id)
        ref, ancho = await self._ancho_y_ref(elemento_ref, plano_id)
        dominio, tramos = await self._dominio(plano_id, version_plano)
        if nodo_id is not None:
            if str(nodo_id) not in dominio.nodos:
                raise NodoNoEncontrado(f"El nodo {nodo_id} no existe en esta hoja y versión del plano.")
            propios = [t for t in tramos if str(nodo_id) in (str(t["nodo_ini_id"]), str(t["nodo_fin_id"]))]
        else:
            assert tramo_id is not None and distancia_m is not None
            if str(tramo_id) not in dominio.tramos:
                raise NodoNoEncontrado(f"El tramo {tramo_id} no está en la red de esta hoja y versión del plano.")
            largo = Decimal(str(dominio.largo_m(dominio.tramos[str(tramo_id)], self._escala(plano))))
            if distancia_m < 0 or distancia_m > largo:
                raise ErrorDeCastillo(f"La distancia debe estar entre 0 y {largo:.3f} m (el largo del tramo).")
            await self._exigir_fuera_de_los_vanos(tramo_id, distancia_m, ancho, que="El castillo" if not partir else "El corte")
            propios = [t for t in tramos if str(t["trazo_id"]) == str(tramo_id)]
        self._exigir_que_toca(propios, rol, usuario_id)
        if partir:
            if tramo_id is None or distancia_m is None:
                raise ErrorDeCastillo("Solo se parte un tramo: indica el tramo y la distancia.")
            partido = await self._gestion.partir_tramo(
                tramo_id, distancia_m, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo=(ref, ancho)
            )
            return ResultadoDeCastillos(tramos=partido.tramos, recalculos=partido.recalculos, castillo_id=partido.castillo_id, avisos=partido.avisos)
        nuevo = uuid4()
        async with self._uow:
            await self._castillos.crear(
                nuevo, plano_id=plano_id, version_plano=version_plano, nodo_id=nodo_id, tramo_id=tramo_id, distancia_m=distancia_m.quantize(Decimal("0.001")) if distancia_m is not None else None,
                elemento_ref=ref, ancho_m=ancho, origen=ORIGEN_MANUAL,
            )
            cambiados = await rehacer_castillos(self._castillos, plano_id, version_plano, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version_plano, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=nuevo)
            await self._uow.commit()
        await _avisar_reaperturas(self._gestion._eventos, r.recalculos, usuario_id)
        return r

    async def _del_castillo(self, castillo_id: UUID) -> tuple[dict[str, Any], dict[str, Any]]:
        c = await self._castillos.uno(castillo_id)
        if c is None:
            raise CastilloNoEncontrado(f"El castillo {castillo_id} no existe o no está en tu alcance.")
        return c, await self._plano(UUID(str(c["plano_id"])))

    async def _exigir_sus_tramos(self, c: dict[str, Any], dominio: RedDeMuros, tramos: list[dict[str, Any]], rol: Rol, usuario_id: UUID) -> None:
        """Quien mueve o quita un castillo toca el tramo de que cuelga (o los del nodo) y el tramo al que se carga."""
        ids = {str(c["tramo_id"])} if c["tramo_id"] else {str(t.id) for t in dominio.tramos_en(str(c["nodo_id"]))}
        if c.get("cargo_tramo_id"):
            ids.add(str(c["cargo_tramo_id"]))
        self._exigir_que_toca([t for t in tramos if str(t["trazo_id"]) in ids], rol, usuario_id)

    async def mover(
        self, castillo_id: UUID, *, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None, rol: Rol, usuario_id: UUID, detectada_en: datetime
    ) -> ResultadoDeCastillos:
        """Mueve un castillo: a otro nodo, o a otra distancia (de este tramo o de otro). Uno de regla queda `movido`: las reglas ya no lo tocan; uno manual simplemente se mueve."""
        if (nodo_id is None) == (tramo_id is None):
            raise ErrorDeCastillo("Un castillo se mueve a un nodo o a una distancia de un tramo, no a los dos ni a ninguno.")
        if tramo_id is not None and distancia_m is None:
            raise ErrorDeCastillo("Un castillo sobre un tramo lleva su distancia al nodo inicial.")
        c, plano = await self._del_castillo(castillo_id)
        plano_id, version = UUID(str(c["plano_id"])), int(c["version_plano"])
        dominio, tramos = await self._dominio(plano_id, version)
        if nodo_id is not None and str(nodo_id) not in dominio.nodos:
            raise NodoNoEncontrado(f"El nodo {nodo_id} no existe en esta hoja y versión del plano.")
        if tramo_id is not None:
            if str(tramo_id) not in dominio.tramos:
                raise NodoNoEncontrado(f"El tramo {tramo_id} no está en la red de esta hoja y versión del plano.")
            largo = Decimal(str(dominio.largo_m(dominio.tramos[str(tramo_id)], self._escala(plano))))
            assert distancia_m is not None
            if distancia_m < 0 or distancia_m > largo:
                raise ErrorDeCastillo(f"La distancia debe estar entre 0 y {largo:.3f} m (el largo del tramo).")
            await self._exigir_fuera_de_los_vanos(tramo_id, distancia_m, Decimal(str(c.get("ancho_m") or "0.15")), que="El castillo")
        await self._exigir_sus_tramos(c, dominio, tramos, rol, usuario_id)
        async with self._uow:
            await self._castillos.poner_donde(
                castillo_id, nodo_id=nodo_id, tramo_id=tramo_id, distancia_m=distancia_m.quantize(Decimal("0.001")) if distancia_m is not None else None,
                movido=True if c["origen"] == ORIGEN_REGLA else None,
            )
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=castillo_id)
            await self._uow.commit()
        await _avisar_reaperturas(self._gestion._eventos, r.recalculos, usuario_id)
        return r

    async def quitar(self, castillo_id: UUID, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeCastillos:
        """Quita un castillo: uno de regla se anota como quitado (la regla no lo vuelve a poner; se puede restaurar); uno manual se borra."""
        c, plano = await self._del_castillo(castillo_id)
        plano_id, version = UUID(str(c["plano_id"])), int(c["version_plano"])
        dominio, tramos = await self._dominio(plano_id, version)
        await self._exigir_sus_tramos(c, dominio, tramos, rol, usuario_id)
        async with self._uow:
            if c["origen"] == ORIGEN_REGLA:
                await self._castillos.fijar_estado(castillo_id, suprimido=True, movido=False)
            else:
                await self._castillos.borrar([castillo_id])
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=castillo_id)
            await self._uow.commit()
        await _avisar_reaperturas(self._gestion._eventos, r.recalculos, usuario_id)
        return r

    async def restaurar(self, castillo_id: UUID, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeCastillos:
        """Devuelve un castillo de regla a lo que dice la regla: lo quitado vuelve y lo movido regresa a su lugar. En uno manual no hay nada que restaurar."""
        c, plano = await self._del_castillo(castillo_id)
        if c["origen"] != ORIGEN_REGLA:
            raise ErrorDeCastillo("Un castillo manual no tiene regla a la que volver: muévelo o quítalo.")
        plano_id, version = UUID(str(c["plano_id"])), int(c["version_plano"])
        dominio, tramos = await self._dominio(plano_id, version)
        await self._exigir_sus_tramos(c, dominio, tramos, rol, usuario_id)
        async with self._uow:
            await self._castillos.fijar_estado(castillo_id, suprimido=False, movido=False)
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=castillo_id)
            await self._uow.commit()
        await _avisar_reaperturas(self._gestion._eventos, r.recalculos, usuario_id)
        return r
