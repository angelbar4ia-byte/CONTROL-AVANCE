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

import math
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.castillos_por_reglas import (
    ancho_del_elemento,
    guardado_de,
    planes_de_la_hoja,
    reglas_de,
    rehacer_castillos,
)
from obractrl.application.casos_uso.cuantificar import (
    GobiernoDeCuantificacionInvalido,
    PlanoNoEncontrado,
    ResultadoDeRecalculo,
)
from obractrl.application.casos_uso.lo_que_sube_un_castillo import (
    lo_que_sube_cada_castillo,
)
from obractrl.application.casos_uso.red_de_muros import (
    GestionarRedDeMuros,
    NodoNoEncontrado,
    red_de_dominio,
)
from obractrl.application.lecturas_recordadas import recordando_lecturas
from obractrl.application.puertos.castillos_de_la_red import RepositorioCastillosDeRed
from obractrl.application.puertos.red_de_muros import RepositorioRedDeMuros
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ELEMENTO_POR_DEFECTO,
    ORIGEN_MANUAL,
    ORIGEN_REGLA,
    ErrorDeCastillo,
    ReglasDeCastillos,
    VanoParaJamba,
    apoyos_de_tramo,
    punto_del_castillo,
    red_en_memoria,
    separaciones_excedidas,
    tramo_de_cargo,
)
from obractrl.domain.cuantificacion.red_de_muros import RedDeMuros
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "CastilloNoEncontrado",
    "GestionarCastillosDeLaRed",
    "HojaParaApoyos",
    "ResultadoDeCastillos",
    "apoyos_del_tramo",
    "leer_la_hoja_para_apoyos",
]

_ROLES_QUE_AJUSTAN_REGLAS = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE)


class CastilloNoEncontrado(LookupError):
    """El castillo no existe o salió del alcance (RLS: indistinguibles a propósito, §12.4)."""


@dataclass(frozen=True)
class HojaParaApoyos:
    """Lo que se lee de una hoja para saber qué castillos apoyan un tramo: la misma lectura sirve a todos los muros de la hoja."""

    dominio: RedDeMuros
    guardados: list[Any]
    escala: float
    memoria: Any


async def leer_la_hoja_para_apoyos(repo: RepositorioCastillosDeRed, red: RepositorioRedDeMuros, plano_id: UUID, version_plano: int) -> HojaParaApoyos:
    """La red, los planes, la red en memoria y los castillos de una hoja (lo que no depende del tramo)."""
    plano = await red.plano(plano_id)
    escala = float(plano["escala_m_por_unidad"]) if plano and plano.get("escala_m_por_unidad") is not None else 1.0
    dominio = red_de_dominio(await red.red(plano_id, version_plano))
    hoja = await planes_de_la_hoja(repo, plano_id, version_plano, dominio)
    memoria = red_en_memoria(dominio, escala, hoja.planes, hoja.anchos, hoja.anchos.get(hoja.reglas.elemento_ref, Decimal("0.15")))
    # Una sola consulta: los castillos de la hoja; el dominio escoge los de los lugares de las puntas y los que caen sobre el muro.
    guardados = [guardado_de(f) for f in await repo.de_la_hoja(plano_id, version_plano)]
    return HojaParaApoyos(dominio=dominio, guardados=guardados, escala=escala, memoria=memoria)


async def apoyos_del_tramo(
    repo: RepositorioCastillosDeRed,
    red: RepositorioRedDeMuros,
    trazo_id: UUID,
    hojas: dict[tuple[str, int], HojaParaApoyos] | None = None,
) -> list[tuple[Decimal, Decimal]] | None:
    """Los castillos reales que apoyan la cadena CE2 de un tramo de la red: `(centro_m, ancho_m)` desde su nodo inicial. `None` si el trazo no es un tramo.
    Con `hojas`, lo que se lee de cada hoja se guarda ahí y se usa para todos sus tramos (una vez por hoja, no por muro)."""
    tramo = await red.tramo(trazo_id)
    if tramo is None:
        return None
    plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
    clave = (str(plano_id), version)
    hoja = hojas.get(clave) if hojas is not None else None
    if hoja is None:
        hoja = await leer_la_hoja_para_apoyos(repo, red, plano_id, version)
        if hojas is not None:
            hojas[clave] = hoja
    return apoyos_de_tramo(hoja.dominio, str(trazo_id), hoja.guardados, hoja.escala, hoja.memoria)


@dataclass
class ResultadoDeCastillos:
    """Lo que dejó una acción sobre los castillos: los tramos cuyo largo medido cambió y lo que recalculó."""

    tramos: list[UUID] = field(default_factory=list)
    recalculos: tuple[ResultadoDeRecalculo, ...] = ()
    castillo_id: UUID | None = None
    avisos: list[str] = field(default_factory=list)
    mensaje: str | None = None


class GestionarCastillosDeLaRed:
    def __init__(self, *, red: GestionarRedDeMuros, castillos: RepositorioCastillosDeRed, red_repo: RepositorioRedDeMuros, uow: UnidadDeTrabajo, trazos: Any | None = None) -> None:
        self._trazos = trazos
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
        """La tabla del panel (ver `_de_la_hoja`). Solo lee: lo que se repite se lee una vez."""
        with recordando_lecturas(self._castillos):
            return await self._de_la_hoja(plano_id, version_plano)

    async def _de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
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
        hoja = await planes_de_la_hoja(self._castillos, plano_id, version_plano, dominio)
        avisos.extend(a for a in hoja.avisos if a not in avisos)
        filas = []
        guardados = await self._castillos.de_la_hoja(plano_id, version_plano)
        # Lo que sube cada castillo es lo que sube en su lugar (la misma cuenta de las tomas): no el alto del muro al que se carga.
        sube = (
            await lo_que_sube_cada_castillo(castillos=self._castillos, trazos=self._trazos, obra_id=UUID(str(plano["obra_id"])), filas=[f for f in guardados if f.get("cargo_tramo_id")], plano_id=plano_id)
            if self._trazos is not None
            else {}
        )
        memoria = red_en_memoria(dominio, escala, hoja.planes, hoja.anchos, hoja.anchos.get(reglas.elemento_ref, Decimal("0.15"))) if any(f["suprimido"] for f in guardados) else None
        for f in guardados:
            fuente = "a_mano"
            cargo = str(f["cargo_tramo_id"]) if f.get("cargo_tramo_id") else None
            if f["origen"] == ORIGEN_REGLA:
                de = cargo or tramo_de_cargo(
                    dominio, nodo_id=str(f["nodo_id"]) if f["nodo_id"] else None, tramo_id=str(f["tramo_id"]) if f["tramo_id"] else None,
                    escala=escala, ref=str(f["elemento_ref"]), planes=hoja.planes, memoria=memoria,
                )
                if f["suprimido"]:
                    cargo = de  # el muro que lo cargaría: en su panel se ve quitado y se restaura
                fuente = "artefacto" if de is not None and hoja.planes.get(de) is not None and hoja.planes[de].con_artefacto else "hoja"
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
            lo = sube.get(str(f["id"]))
            nivel = lo.nivel if lo is not None else None
            filas.append(
                {
                    **f, "cargo_tramo_id": UUID(cargo) if cargo else None, "x": x, "y": y, "fuente": fuente, "alto_m": lo.alto_m if lo is not None else None,
                    "nivel_numero": nivel.numero if nivel is not None else None, "nivel_etiqueta": nivel.etiqueta if nivel is not None else None,
                }
            )
        vanos = [
            VanoParaJamba(str(v["id"]), str(v["tramo_id"]), Decimal(str(v["posicion_m"])), Decimal(str(v["ancho_m"])), bool(v.get("con_jambas")))
            for v in await self._castillos.vanos_de_los_tramos(plano_id, version_plano)
        ]
        separaciones = [
            {"tramo_ids": [UUID(t) for t in tramos_], "distancia_m": distancia, "pide_m": pide, "aviso": f"Hay {distancia:.2f} m entre dos castillos y el artefacto pide {pide:.2f}."}
            for tramos_, distancia, pide in separaciones_excedidas(dominio, hoja.planes, escala, [guardado_de(f) for f in guardados], vanos, anchos=hoja.anchos)
        ]
        pedidos = [
            {"tramo_id": UUID(t), "con_artefacto": p.con_artefacto, "pide": p.pide, "nodo_ref": p.nodo_ref, "inter_ref": p.inter_ref, "inter_sep_m": p.inter_sep_m}
            for t, p in sorted(hoja.planes.items())
            if t in dominio.tramos
        ]
        return {
            "pedidos": pedidos,
            "separaciones": separaciones,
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
        if await self._castillos.elemento(reglas.elemento_ref) is None:
            r.avisos.append(f"El castillo {reglas.elemento_ref} no está en la biblioteca de elementos: las reglas no colocan nada.")
        return r

    async def _ancho_y_ref(self, elemento_ref: str | None, plano_id: UUID, *, por_defecto: str | None = None) -> tuple[str, Decimal]:
        ref = (elemento_ref or por_defecto or reglas_de(await self._castillos.reglas(plano_id)).elemento_ref or ELEMENTO_POR_DEFECTO).strip()
        elemento = await self._castillos.elemento(ref)
        if elemento is None:
            raise ErrorDeCastillo(f"El castillo {ref} no está en la biblioteca de elementos.")
        if str(elemento["tipo"]) != "castillo":
            raise ErrorDeCastillo(f"El elemento {ref} no es un castillo.")
        return str(elemento["clave"]), ancho_del_elemento(elemento)

    async def _tipo_del_artefacto(self, plano_id: UUID, version_plano: int, dominio: RedDeMuros, *, nodo_id: UUID | None, tramo_id: UUID | None) -> str | None:
        """El tipo de castillo que pide el artefacto donde se va a colocar uno: el del tramo, o el del nodo (el del tramo que lo carga). `None` = no hay artefacto que lo pida (vale el de la hoja)."""
        hoja = await planes_de_la_hoja(self._castillos, plano_id, version_plano, dominio)
        if tramo_id is not None:
            plan = hoja.planes.get(str(tramo_id))
            return (plan.inter_ref or plan.nodo_ref) if plan is not None and plan.con_artefacto and plan.pide else None
        cargo = tramo_de_cargo(dominio, nodo_id=str(nodo_id), escala=self._escala(await self._plano(plano_id)))
        candidatos = ([dominio.tramos[cargo]] if cargo is not None and cargo in dominio.tramos else []) + [t for t in dominio.tramos_en(str(nodo_id)) if t.id != cargo]
        return next((hoja.planes[t.id].nodo_ref for t in candidatos if hoja.planes[t.id].con_artefacto and hoja.planes[t.id].pide and hoja.planes[t.id].nodo_ref), None)

    async def _exigir_fuera_de_los_vanos(self, tramo_id: UUID, distancia_m: Decimal, ancho_m: Decimal, *, que: str) -> None:
        """Un castillo (o el nodo de un corte) no cae sobre un vano del tramo (fase 2.3): ahí no hay muro. El mensaje dice cuál vano es."""
        for v in await self._red.vanos_del_tramo(tramo_id):
            if v.get("tipo") == "castillo" or v.get("posicion_m") is None:
                continue
            mitad = Decimal(str(v["ancho_m"])) / 2
            centro = Decimal(str(v["posicion_m"]))
            if distancia_m - ancho_m / 2 < centro + mitad - Decimal("0.0005") and distancia_m + ancho_m / 2 > centro - mitad + Decimal("0.0005"):
                raise ErrorDeCastillo(f"{que} cae sobre el vano {v['clave']} (de {centro - mitad:.2f} a {centro + mitad:.2f} m del nodo inicial): córrelo o mueve el vano.")

    async def _exigir_lugar_libre(
        self, plano_id: UUID, version_plano: int, dominio: RedDeMuros, escala: float, *, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None, ancho_m: Decimal,
        excluir: UUID | None = None,
    ) -> None:
        """Un castillo por lugar: no se coloca ni se mueve uno encima de otro que se ve (el quitado no cuenta)."""
        aqui = punto_del_castillo(dominio, str(nodo_id) if nodo_id else None, str(tramo_id) if tramo_id else None, distancia_m, escala)
        if aqui is None:
            return
        for f in await self._castillos.de_la_hoja(plano_id, version_plano):
            if f["suprimido"] or (excluir is not None and str(f["id"]) == str(excluir)):
                continue
            otro = punto_del_castillo(dominio, str(f["nodo_id"]) if f["nodo_id"] else None, str(f["tramo_id"]) if f["tramo_id"] else None, Decimal(str(f["distancia_m"])) if f["distancia_m"] is not None else None, escala)
            if otro is not None and math.hypot(aqui[0] - otro[0], aqui[1] - otro[1]) < float((ancho_m + Decimal(str(f["ancho_m"]))) / 2 - Decimal("0.0005")):
                raise ErrorDeCastillo(f"Ahí ya hay un castillo {f['elemento_ref']}: cámbiale el tipo o muévelo.")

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
        dominio, tramos = await self._dominio(plano_id, version_plano)
        # Sin elegir el tipo, el castillo nuevo es del tipo que pide el artefacto del tramo (y, si no hay artefacto, el de la hoja).
        ref, ancho = await self._ancho_y_ref(
            elemento_ref, plano_id, por_defecto=await self._tipo_del_artefacto(plano_id, version_plano, dominio, nodo_id=nodo_id, tramo_id=tramo_id)
        )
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
        if not partir:
            await self._exigir_lugar_libre(plano_id, version_plano, dominio, self._escala(plano), nodo_id=nodo_id, tramo_id=tramo_id, distancia_m=distancia_m, ancho_m=ancho)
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
        self, castillo_id: UUID, *, nodo_id: UUID | None = None, tramo_id: UUID | None = None, distancia_m: Decimal | None = None, elemento_ref: str | None = None,
        rol: Rol, usuario_id: UUID, detectada_en: datetime,
    ) -> ResultadoDeCastillos:
        """Mueve un castillo (a otro nodo, o a otra distancia de este tramo o de otro), le cambia el tipo (`elemento_ref`), o las dos cosas.

        Uno de regla que se mueve queda `movido` y uno cuyo tipo se cambia queda con el tipo a mano: las reglas y el artefacto ya no lo tocan hasta restaurarlo. Uno manual simplemente
        cambia. Es del muro: no crea versión del artefacto ni toca otros muros."""
        hay_lugar = nodo_id is not None or tramo_id is not None
        if not hay_lugar and elemento_ref is None:
            raise ErrorDeCastillo("Di a dónde se mueve el castillo (un nodo, o un tramo con su distancia) o qué tipo de castillo es.")
        if hay_lugar and (nodo_id is None) == (tramo_id is None):
            raise ErrorDeCastillo("Un castillo se mueve a un nodo o a una distancia de un tramo, no a los dos ni a ninguno.")
        if tramo_id is not None and distancia_m is None:
            raise ErrorDeCastillo("Un castillo sobre un tramo lleva su distancia al nodo inicial.")
        c, plano = await self._del_castillo(castillo_id)
        plano_id, version = UUID(str(c["plano_id"])), int(c["version_plano"])
        dominio, tramos = await self._dominio(plano_id, version)
        nuevo: tuple[str, Decimal] | None = None
        if elemento_ref is not None:
            nuevo = await self._ancho_y_ref(elemento_ref, plano_id)
        if nodo_id is not None and str(nodo_id) not in dominio.nodos:
            raise NodoNoEncontrado(f"El nodo {nodo_id} no existe en esta hoja y versión del plano.")
        if tramo_id is not None:
            if str(tramo_id) not in dominio.tramos:
                raise NodoNoEncontrado(f"El tramo {tramo_id} no está en la red de esta hoja y versión del plano.")
            largo = Decimal(str(dominio.largo_m(dominio.tramos[str(tramo_id)], self._escala(plano))))
            assert distancia_m is not None
            if distancia_m < 0 or distancia_m > largo:
                raise ErrorDeCastillo(f"La distancia debe estar entre 0 y {largo:.3f} m (el largo del tramo).")
            ancho = nuevo[1] if nuevo is not None else Decimal(str(c.get("ancho_m") or "0.15"))
            await self._exigir_fuera_de_los_vanos(tramo_id, distancia_m, ancho, que="El castillo")
        await self._exigir_sus_tramos(c, dominio, tramos, rol, usuario_id)
        if hay_lugar:
            await self._exigir_lugar_libre(
                plano_id, version, dominio, self._escala(plano), nodo_id=nodo_id, tramo_id=tramo_id, distancia_m=distancia_m,
                ancho_m=nuevo[1] if nuevo is not None else Decimal(str(c.get("ancho_m") or "0.15")), excluir=castillo_id,
            )
        async with self._uow:
            if hay_lugar:
                await self._castillos.poner_donde(
                    castillo_id, nodo_id=nodo_id, tramo_id=tramo_id, distancia_m=distancia_m.quantize(Decimal("0.001")) if distancia_m is not None else None,
                    movido=True if c["origen"] == ORIGEN_REGLA else None,
                )
            if nuevo is not None:
                await self._castillos.fijar_elemento(castillo_id, elemento_ref=nuevo[0], ancho_m=nuevo[1], tipo_a_mano=True if c["origen"] == ORIGEN_REGLA else None)
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=castillo_id)
            await self._uow.commit()
        return r

    async def quitar(self, castillo_id: UUID, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeCastillos:
        """Quita un castillo: uno de regla se anota como quitado (la regla no lo vuelve a poner; se puede restaurar); uno manual se borra."""
        c, plano = await self._del_castillo(castillo_id)
        plano_id, version = UUID(str(c["plano_id"])), int(c["version_plano"])
        dominio, tramos = await self._dominio(plano_id, version)
        await self._exigir_sus_tramos(c, dominio, tramos, rol, usuario_id)
        async with self._uow:
            if c["origen"] == ORIGEN_REGLA:
                # Uno que se movió sigue «movido»: así su lugar de origen sigue siendo suyo y la regla no pone otro ahí.
                await self._castillos.fijar_estado(castillo_id, suprimido=True, movido=bool(c["movido"]))
            else:
                await self._castillos.borrar([castillo_id])
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=castillo_id)
            await self._uow.commit()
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
            await self._castillos.fijar_estado(castillo_id, suprimido=False, movido=False, tipo_a_mano=False)
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, castillo_id=castillo_id)
            await self._uow.commit()
        return r

    async def restaurar_del_muro(self, trazo_id: UUID, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> ResultadoDeCastillos:
        """«Restaurar los del artefacto»: todos los castillos de regla que carga este muro vuelven a lo que dicen su artefacto y la hoja (lugar, tipo y los quitados). Los que se
        agregaron a mano se quedan (no vienen del artefacto); los de otros muros no se tocan."""
        tramo = await self._red.tramo(trazo_id)
        if tramo is None:
            raise NodoNoEncontrado(f"El tramo {trazo_id} no existe o no está en tu alcance.")
        plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
        plano = await self._plano(plano_id)
        dominio, tramos = await self._dominio(plano_id, version)
        self._exigir_que_toca([t for t in tramos if str(t["trazo_id"]) == str(trazo_id)], rol, usuario_id)
        hoja = await planes_de_la_hoja(self._castillos, plano_id, version, dominio)
        escala = self._escala(plano)
        memoria = red_en_memoria(dominio, escala, hoja.planes, hoja.anchos, hoja.anchos.get(hoja.reglas.elemento_ref, Decimal("0.15")))
        async with self._uow:
            for c in await self._castillos.de_la_hoja(plano_id, version):
                if c["origen"] != ORIGEN_REGLA:
                    continue
                carga = tramo_de_cargo(
                    dominio, nodo_id=str(c["nodo_id"]) if c["nodo_id"] else None, tramo_id=str(c["tramo_id"]) if c["tramo_id"] else None,
                    escala=escala, ref=str(c["elemento_ref"]), planes=hoja.planes, memoria=memoria,
                )
                if carga != str(trazo_id):
                    continue
                if c["suprimido"] or c["movido"] or c.get("tipo_a_mano"):
                    await self._castillos.fijar_estado(UUID(str(c["id"])), suprimido=False, movido=False, tipo_a_mano=False)
            cambiados = await rehacer_castillos(self._castillos, plano_id, version, dominio, self._escala(plano))
            r = await self._terminar(plano_id, version, plano, cambiados, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en)
            propios = [
                c for c in await self._castillos.de_la_hoja(plano_id, version)
                if not c["suprimido"]
                and str(c.get("cargo_tramo_id")) == str(trazo_id)
            ]
            del_artefacto = sum(1 for c in propios if c["origen"] == ORIGEN_REGLA)
            a_mano = len(propios) - del_artefacto
            r.mensaje = f"Volvieron los {del_artefacto} del artefacto." + (f" Queda {a_mano} puesto a mano." if a_mano == 1 else f" Quedan {a_mano} puestos a mano." if a_mano else "")
            await self._uow.commit()
        return r
