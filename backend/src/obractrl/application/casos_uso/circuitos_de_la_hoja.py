"""Armar los circuitos de una hoja (0243): se **lee** todo de una vez (las mismas consultas haya una salida o cien), se **piensa** sin tocar nada (`domain/cuantificacion/circuitos_electricos`)
y se **escribe** solo lo que cambió.

Todo gesto que toca la eléctrica arma la hoja una vez, dentro de su transacción y antes de la única sincronización de la obra: aquí no se confirma ni se sincroniza. Lo ajustado a mano
(un recorrido `manual`, un circuito `a_mano`) no se toca; una hoja guardada antes se queda como está hasta que alguien cambie algo eléctrico en ella.
"""

from __future__ import annotations

import json
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.recorridos_de_muebles import (
    ElementoConSalida,
    LectorDeMuebles,
)
from obractrl.application.puertos.circuitos_electricos import (
    RepositorioCircuitosElectricos,
)
from obractrl.domain.cuantificacion import circuitos_electricos as ce
from obractrl.domain.cuantificacion import instalacion_electrica as ele
from obractrl.domain.cuantificacion.recorrido_automatico import (
    perfil_de,
    wkt_de_linea,
)

__all__ = ["Armado", "CircuitosDeLaHoja", "Deseo", "HojaElectrica", "SalidaDeLaHoja", "entradas_de_los_recorridos"]

_ORIGEN = perfil_de("SAL-ELE")

Punto = tuple[float, float]


@dataclass(frozen=True)
class SalidaDeLaHoja:
    """Una salida eléctrica de la hoja: la suelta o el elemento de un mueble (`id`: «colocado:uid»)."""

    id: str
    aparato: str
    nombre: str
    punto: Punto
    zona_id: str
    espacio_id: str | None
    trazo_id: Any
    fuente: str
    tubos: tuple[dict[str, Any], ...]
    clase: str | None
    colocado_id: Any = None
    uid: str | None = None
    variante: str | None = None
    concepto: str | None = None


@dataclass
class HojaElectrica:
    plano_id: UUID
    obra_id: UUID
    version: int
    escala: float | None
    salidas: dict[str, SalidaDeLaHoja]
    origenes: list[ce.Origen]
    recorridos: list[dict[str, Any]]
    circuitos: list[dict[str, Any]]
    ocupados: list[int]
    losas: list[list[Punto]]
    espacios: dict[str, str] = field(default_factory=dict)
    """``id → nombre``."""
    sin_zona: list[tuple[str, str]] = field(default_factory=list)
    """``(id, nombre)`` de las salidas de muebles que caen fuera de toda zona de losa: no llevan recorrido ni circuito."""


@dataclass
class Deseo:
    """Cómo debe quedar la hoja y lo que hay que escribir para eso."""

    plan: ce.Plan
    borrar: list[dict[str, Any]] = field(default_factory=list)
    lineas: list[tuple[dict[str, Any], list[Punto]]] = field(default_factory=list)
    volver_automaticos: list[dict[str, Any]] = field(default_factory=list)
    cableado: list[tuple[dict[str, Any], str, str | None, str | None]] = field(default_factory=list)
    espacios: list[tuple[dict[str, Any], str | None]] = field(default_factory=list)
    nuevos: list[tuple[SalidaDeLaHoja, str, list[Punto], ce.Circuito]] = field(default_factory=list)
    circuitos_nuevos: list[tuple[UUID, ce.Circuito]] = field(default_factory=list)
    circuitos_cambiados: list[tuple[UUID, ce.Circuito]] = field(default_factory=list)
    miembros_que_salen: list[UUID] = field(default_factory=list)
    miembros_que_entran: list[tuple[UUID, str]] = field(default_factory=list)
    recorridos: dict[str, list[Any]] = field(default_factory=dict)
    avisos: dict[str, str] = field(default_factory=dict)

    def hay_cambios(self) -> bool:
        return any(
            (
                self.borrar, self.lineas, self.volver_automaticos, self.cableado, self.espacios, self.nuevos, self.circuitos_nuevos, self.circuitos_cambiados,
                self.miembros_que_salen, self.miembros_que_entran, self.plan.sobran,
            )
        )


@dataclass
class Armado:
    """Lo que quedó al armar una hoja."""

    hoja: HojaElectrica
    plan: ce.Plan
    recorridos: dict[str, list[Any]]
    avisos: dict[str, str]
    mensaje: str | None = None
    """«Se armaron los circuitos de esta hoja: N.», la primera vez que se arma una hoja que ya tenía recorridos."""

    def circuito_de(self, salida_id: str) -> dict[str, Any] | None:
        c = self.plan.de_la_salida(salida_id)
        return None if c is None else {"numero": c.numero, "nombre": ce.REGLAS[c.clase].nombre}

    def aviso_de(self, salida_id: str) -> str | None:
        return " ".join(t for t in (self.mensaje, self.avisos.get(salida_id)) if t) or None


def _misma(a: Sequence[float], b: Sequence[float]) -> bool:
    return math.isclose(a[0], b[0], abs_tol=1e-6) and math.isclose(a[1], b[1], abs_tol=1e-6)


def _puntos(r: dict[str, Any]) -> list[Punto]:
    g = r.get("geojson")
    return [(float(x), float(y)) for x, y, *_ in g["coordinates"]] if g and g.get("type") == "LineString" else []


def _lado(linea: Sequence[Punto], escala_m_por_unidad: float | None) -> int | None:
    """De qué lado va una línea ya trazada si es nuestro arco entre sus puntas, comparado punto por punto; `None` si es otra cosa (una ruta vieja por muros con los mismos
    puntos, o un arco que al recalibrar ya va derecho)."""
    for lado in (1, -1):
        nuestro = ce.arco(linea[0], linea[-1], lado, escala_m_por_unidad)
        if len(nuestro) == len(linea) and all(math.dist(p, q) <= 1e-5 for p, q in zip(nuestro, linea, strict=True)):
            return lado
    return None


def _datos_de(c: ce.Circuito) -> dict[str, Any]:
    return {"numero": c.numero, "clase": c.clase, "polos": c.polos, "amperes": c.amperes, "calibre": c.calibre, "tierra": c.tierra, "a_mano": c.a_mano}


def entradas_de_los_recorridos(hoja: HojaElectrica, numeros: Mapping[str, int]) -> list[tuple[str, int, ele.EntradaDeRecorrido]]:
    """``(id, circuito, entrada)`` de cada recorrido que alimenta alguna salida de un circuito (``numeros``: salida → número), ya repartido el excedente de cada circuito. De
    aquí salen los metros del cuadro **y** los del presupuesto. El recorrido comparte lo que le sobra solo si todas sus salidas son del mismo circuito; si no, se mide solo
    (sin `circuito` en su entrada) y el cuadro lo apunta en el de la primera. Sin escala no hay nada que medir."""
    if hoja.escala is None:
        return []
    filas: dict[str, dict[str, Any]] = {}
    conectadas: dict[str, dict[str, None]] = {}
    for r in hoja.recorridos:
        recorrido_id = str(r["id"])
        filas[recorrido_id] = r
        salidas = [f"{r['colocado_id']}:{r['elemento_uid']}"] if r["colocado_id"] else [str(s) for s in r["conectadas"]]
        conectadas.setdefault(recorrido_id, {}).update(dict.fromkeys(salidas))
    ids: list[tuple[str, int]] = []
    entradas: list[ele.EntradaDeRecorrido] = []
    for recorrido_id, r in filas.items():
        salidas_suyas = [hoja.salidas[s] for s in conectadas[recorrido_id] if s in hoja.salidas]
        de_cuales = [numeros.get(s.id) for s in salidas_suyas]
        numero = next((n for n in de_cuales if n is not None), None)
        puntos = _puntos(r)
        if numero is None or len(puntos) < 2:
            continue
        ids.append((recorrido_id, numero))
        entradas.append(
            ele.EntradaDeRecorrido(
                elemento_clave=r["elemento_clave"], largo_m=sum(math.dist(a, b) for a, b in pairwise(puntos)) * hoja.escala,
                tipo_de_ducto=r["tipo_de_ducto"], diametro=r["diametro"], calibre=r["calibre"], conductores=r["conductores"], subida_m=float(r["subida_m"] or 0),
                tierra=r["tierra"], circuito=f"C{numero}" if all(n == numero for n in de_cuales) else None,
                conectadas=tuple(
                    ele.Conectada(salida_id=s.id, aparato=s.aparato, variante=s.variante, concepto=s.concepto, tubo=s.tubos) for s in salidas_suyas
                ),
            )
        )
    return [(i, n, e) for (i, n), e in zip(ids, ele.repartir_por_circuito(entradas), strict=True)]


class CircuitosDeLaHoja:
    def __init__(
        self, *, circuitos: RepositorioCircuitosElectricos, instalaciones: Any, origenes: Any, zonas: Any, muebles: Any, lector: LectorDeMuebles,
    ) -> None:
        self._circuitos = circuitos
        self._instalaciones = instalaciones
        self._origenes = origenes
        self._zonas = zonas
        self._muebles = muebles
        self._lector = lector

    # ── qué hojas toca un gesto ──
    async def hojas_electricas(self, *, colocados: Sequence[Any] = (), trazos: Sequence[Any] = ()) -> set[UUID]:
        """Las hojas donde esos puestos o trazos son salidas eléctricas o centros de carga. Se pide antes de quitarlos y después de ponerlos."""
        hojas: set[UUID] = await self._circuitos.hojas_de_trazos(trazos)
        ids = list(colocados)
        if trazos:
            ids += await self._muebles.colocados_de_los_trazos(trazos)
        if ids:
            puestos, elementos, _ = await self._lector.elementos(ids)
            con_salida = {str(c) for c, suyos in elementos.items() if any(e.elemento_clave == "SAL-ELE" for e in suyos)}
            hojas |= {UUID(str(p["plano_id"])) for p in puestos if str(p["id"]) in con_salida}
        return hojas

    async def salidas_del_recorrido(self, recorrido_id: UUID) -> set[str]:
        """Las salidas (sueltas o de mueble) que alimenta un recorrido."""
        enlaces = await self._muebles.de_recorridos([recorrido_id])
        if enlaces:
            return {f"{e['colocado_id']}:{e['elemento_uid']}" for e in enlaces}
        fila = await self._instalaciones.uno(recorrido_id)
        return {str(s) for s in (fila or {}).get("conectadas") or []}

    # ── leer ──
    async def arcos_de_circuito(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        return await self._circuitos.arcos_de_circuito(trazo_ids)

    async def hay_puntos_electricos(self, trazo_ids: Sequence[UUID]) -> bool:
        return await self._circuitos.hay_puntos_electricos(trazo_ids)

    async def leer(self, plano_id: UUID) -> HojaElectrica | None:
        plano = await self._circuitos.hoja(plano_id)
        if plano is None:
            return None
        obra_id, version = UUID(str(plano["obra_id"])), int(plano["version"])
        escala = float(plano["escala_m_por_unidad"]) if plano["escala_m_por_unidad"] else None
        espacios = await self._circuitos.espacios(obra_id)
        cocinas = {i for i, e in espacios.items() if e["tipo"] == "cocina"}
        sin_zona: list[tuple[str, str]] = []
        salidas: dict[str, SalidaDeLaHoja] = {}
        for f in await self._circuitos.salidas(plano_id, version):
            espacio = str(f["espacio_id"]) if f["espacio_id"] else None
            try:
                tubos = tuple(
                    ele.tubo_de_salida(f["aparato"], variante=f["variante"], tipo=f["tipo"], con_cableado=f["con_cableado"], con_mecanismo=f["con_mecanismo"])
                )
            except ele.ErrorDeInstalacionElectrica:
                tubos = ()
            salidas[str(f["id"])] = SalidaDeLaHoja(
                id=str(f["id"]), aparato=f["aparato"], nombre=_nombre(f["aparato"]), punto=_punto(f["geojson"]), zona_id=str(f["zona_id"]),
                espacio_id=espacio, trazo_id=f["trazo_id"], fuente=f["fuente"], tubos=tubos, variante=f["variante"], concepto=f["variante"],
                clase=ce.clase_de(f["aparato"], f["tipo"], en_cocina=espacio in cocinas),
            )
        puestos = await self._circuitos.puestos(plano_id, version)
        if puestos:
            fuentes = {str(p["id"]): p["fuente"] for p in puestos}
            _, elementos, _ = await self._lector.elementos([p["id"] for p in puestos])
            for suyos in elementos.values():
                sin_zona.extend((e.salida_id, _nombre(e.aparato)) for e in suyos if e.elemento_clave == "SAL-ELE" and e.zona_id is None)
                electricos = [e for e in suyos if e.elemento_clave == "SAL-ELE" and e.zona_id is not None]
                for e in electricos:
                    salidas[e.salida_id] = self._de_mueble(e, electricos, fuentes[str(e.colocado_id)], cocinas)
        origenes = [
            ce.Origen(str(o["id"]), *_punto(o["geojson"])) for o in await self._origenes.de_la_hoja(plano_id, "electrica") if o.get("geojson")
        ]
        losas = [
            [(float(x), float(y)) for x, y, *_ in g["coordinates"][0][:-1]]
            for fila in await self._zonas.losas(plano_id)
            if not fila.get("sin_losa") and (g := _geojson(fila.get("geojson"))) is not None and g.get("type") == "Polygon"
        ]
        return HojaElectrica(
            plano_id=plano_id, obra_id=obra_id, version=version, escala=escala, salidas=salidas, origenes=origenes,
            recorridos=await self._circuitos.recorridos(plano_id, version), circuitos=await self._circuitos.circuitos(plano_id, version),
            ocupados=await self._circuitos.numeros_de_otras_hojas(obra_id, plano_id, version), losas=losas,
            espacios={i: e["nombre"] for i, e in espacios.items()}, sin_zona=sin_zona,
        )

    @staticmethod
    def _de_mueble(e: ElementoConSalida, del_mueble: Sequence[ElementoConSalida], fuente: str, cocinas: set[str]) -> SalidaDeLaHoja:
        espacio = str(e.espacio_id) if e.espacio_id else None
        aparte = any(o is not e and o.aparato == "contacto" for o in del_mueble)
        return SalidaDeLaHoja(
            id=e.salida_id, aparato=e.aparato, nombre=_nombre(e.aparato), punto=_punto(e.geojson), zona_id=str(e.zona_id), espacio_id=espacio,
            trazo_id=e.trazo_id, fuente=fuente, tubos=e.tubos, variante=e.variante, concepto=e.concepto,
            clase=ce.clase_de(e.aparato, en_cocina=espacio in cocinas, tubos=e.tubos, con_contacto_aparte=aparte), colocado_id=e.colocado_id, uid=e.uid,
        )

    async def repartos(self, plano_id: UUID) -> dict[str, ele.EntradaDeRecorrido]:
        """``recorrido → con qué se mide``, con la hoja **entera**: lo que a una salida le sobra lo aprovechan las de su manguera aunque estén en otra zona o en otro espacio.
        Una hoja sin circuitos (guardada antes) o sin escala no reparte nada y no se lee más."""
        plano = await self._circuitos.hoja(plano_id)
        if plano is None or not plano["escala_m_por_unidad"] or not await self._circuitos.circuitos(plano_id, int(plano["version"])):
            return {}
        hoja = await self.leer(plano_id)
        if hoja is None:
            return {}
        numeros = {m["salida"]: c["numero"] for c in hoja.circuitos for m in c["miembros"]}
        return {i: e for i, _, e in entradas_de_los_recorridos(hoja, numeros)}

    # ── pensar ──
    def pensar(
        self, hoja: HojaElectrica, *, de_nuevo: bool = False, voltear: Collection[str] = (), forzar: Collection[str] = (),
    ) -> Deseo:
        """``voltear``: salidas cuyo arco pasa al otro lado. ``forzar``: salidas cuyos recorridos ajustados a mano vuelven a ser automáticos."""
        cajas = [
            ce.Caja(s.id, s.punto[0], s.punto[1], s.clase, foco=ce.es_foco(s.aparato), espacio=s.espacio_id) for s in hoja.salidas.values() if s.clase is not None
        ]
        guardados = [
            ce.Circuito(
                str(c["id"]), c["numero"], c["clase"], tuple(m["salida"] for m in c["miembros"]), c["polos"], c["amperes"], c["calibre"], c["tierra"], c["a_mano"]
            )
            for c in hoja.circuitos
        ]
        plan = ce.planear(cajas, hoja.origenes, guardados, escala_m_por_unidad=hoja.escala, ocupados=hoja.ocupados, de_nuevo=de_nuevo)
        deseo = Deseo(plan=plan)
        self._pensar_circuitos(hoja, deseo)
        self._pensar_recorridos(hoja, deseo, set(voltear), set(forzar))
        return deseo

    @staticmethod
    def _pensar_circuitos(hoja: HojaElectrica, deseo: Deseo) -> None:
        guardados = {str(c["id"]): c for c in hoja.circuitos}
        ids: dict[int, UUID] = {}
        circuitos: list[ce.Circuito] = []
        for c in deseo.plan.circuitos:
            if c.id is None:
                nuevo = uuid4()
                deseo.circuitos_nuevos.append((nuevo, c))
                c = replace(c, id=str(nuevo))
            else:
                previo = guardados[c.id]
                if any(previo[k] != v for k, v in _datos_de(c).items()):
                    deseo.circuitos_cambiados.append((UUID(c.id), c))
            ids[c.numero] = UUID(str(c.id))
            circuitos.append(c)
        deseo.plan = replace(deseo.plan, circuitos=tuple(circuitos))
        quedan = {(ids[c.numero], s) for c in circuitos for s in c.salidas}
        hay: set[tuple[UUID, str]] = set()
        for fila in hoja.circuitos:
            if str(fila["id"]) in deseo.plan.sobran:
                continue
            for m in fila["miembros"]:
                llave = (UUID(str(fila["id"])), m["salida"])
                if llave in quedan:
                    hay.add(llave)
                else:
                    deseo.miembros_que_salen.append(m["fila_id"])
        deseo.miembros_que_entran = [(ids[c.numero], s) for c in circuitos for s in c.salidas if (ids[c.numero], s) not in hay]

    def _pensar_recorridos(self, hoja: HojaElectrica, deseo: Deseo, voltear: set[str], forzar: set[str]) -> None:
        # De cada salida, sus recorridos por clave. Uno ajustado a mano ocupa su lugar y no se toca.
        automaticos: dict[str, dict[str, dict[str, Any]]] = {}
        a_mano: set[tuple[str, str]] = set()
        puestos: list[list[Punto]] = []
        for r in hoja.recorridos:
            suyas = [f"{r['colocado_id']}:{r['elemento_uid']}"] if r["colocado_id"] else [str(s) for s in r["conectadas"]]
            if r["trazado"] == "auto" and len(suyas) == 1:
                automaticos.setdefault(suyas[0], {})[r["elemento_clave"]] = r
                continue
            if len(suyas) == 1 and suyas[0] in forzar:
                automaticos.setdefault(suyas[0], {})[r["elemento_clave"]] = r
                deseo.volver_automaticos.append(r)
                continue
            a_mano.update((s, r["elemento_clave"]) for s in suyas)
            for s in suyas:
                deseo.recorridos.setdefault(s, []).append(r["id"])
            puestos.append(_puntos(r))

        puntos = {s.id: s.punto for s in hoja.salidas.values()}
        origenes = {o.id: (o.x, o.y) for o in hoja.origenes}
        queridos: dict[str, tuple[ce.Circuito, list[Punto]]] = {}
        todos = list(puntos.values())
        for c in sorted(deseo.plan.circuitos, key=lambda c: c.numero):
            for sid in c.salidas:
                padre = deseo.plan.cuelga.get(sid)
                if padre is None:
                    continue
                a, b = puntos[sid], puntos.get(padre) or origenes[padre]
                previa = next(
                    (
                        linea
                        for r in automaticos.get(sid, {}).values()
                        if len(linea := _puntos(r)) >= 2 and _misma(linea[0], a) and _misma(linea[-1], b)
                    ),
                    None,
                )
                linea = self._linea(hoja, a, b, previa, sid in voltear, todos, puestos)
                if not linea:
                    sobre = "su origen" if padre in origenes else "la salida de la que cuelga"
                    deseo.avisos[sid] = f"La salida está sobre {sobre}: no necesita recorrido."
                    continue
                puestos.append(linea)
                queridos[sid] = (c, linea)

        if not hoja.origenes:
            assert _ORIGEN is not None
            for sid, salida in hoja.salidas.items():
                if salida.clase is not None:
                    cosa = "el mueble" if salida.colocado_id else "la salida"
                    deseo.avisos[sid] = f"Falta marcar {_ORIGEN.origen} en esta hoja: {cosa} no trae recorrido. Marca ese origen y el recorrido se traza solo."

        for sid, salida in hoja.salidas.items():
            if ce.lleva_recorrido_por_muros(salida.aparato):
                continue
            suyos = dict(automaticos.get(sid, {}))
            circuito, linea = queridos.get(sid, (None, []))
            claves = () if circuito is None else (("REC-DUC", "REC-CAB") if circuito.calibre else ("REC-DUC",))
            for clave in claves:
                if (sid, clave) in a_mano:
                    continue
                previo = suyos.pop(clave) if clave in suyos else None
                assert circuito is not None
                if previo is None:
                    deseo.nuevos.append((salida, clave, linea, circuito))
                    continue
                deseo.recorridos.setdefault(sid, []).append(previo["id"])
                actual = _puntos(previo)
                if len(actual) != len(linea) or not all(_misma(p, q) for p, q in zip(actual, linea, strict=True)):
                    deseo.lineas.append((previo, linea))
                espacio = str(previo["espacio_id"]) if previo["espacio_id"] else None
                if clave == "REC-CAB":
                    assert circuito.calibre is not None
                    if (previo["calibre"], previo["tierra"], espacio) != (circuito.calibre, circuito.tierra, salida.espacio_id):
                        deseo.cableado.append((previo, circuito.calibre, circuito.tierra, salida.espacio_id))
                elif espacio != salida.espacio_id:
                    deseo.espacios.append((previo, salida.espacio_id))
            deseo.borrar.extend(suyos.values())

    @staticmethod
    def _linea(
        hoja: HojaElectrica, a: Punto, b: Punto, previa: list[Punto] | None, voltear: bool, salidas: list[Punto], puestos: list[list[Punto]]
    ) -> list[Punto]:
        """El arco de una salida. El que ya está trazado entre las mismas puntas conserva su lado (así se queda el que alguien volteó)."""
        lado = _lado(previa, hoja.escala) if previa else None
        if lado is None:
            elegida = ce.elegir_lado(a, b, escala_m_por_unidad=hoja.escala, losas=hoja.losas, salidas=salidas, puestos=puestos)
            if not voltear or len(elegida) <= 2:
                return elegida
            lado = _lado(elegida, hoja.escala) or 1
        elif not voltear and previa:
            return previa
        return ce.arco(a, b, -lado if voltear else lado, hoja.escala)

    # ── escribir ──
    async def armar(
        self, plano_id: UUID, *, autor_id: UUID, de_nuevo: bool = False, voltear: Collection[str] = (), forzar: Collection[str] = (),
    ) -> Armado | None:
        """Deja la hoja como la piden las reglas y lo hecho a mano. No confirma ni sincroniza: lo hace quien llama, una vez."""
        plano = await self._circuitos.hoja(plano_id)
        if plano is None:
            return None
        await self._circuitos.bloquear(UUID(str(plano["obra_id"])))
        hoja = await self.leer(plano_id)
        if hoja is None:
            return None
        deseo = self.pensar(hoja, de_nuevo=de_nuevo, voltear=voltear, forzar=forzar)
        await self._escribir(hoja, deseo, autor_id=autor_id)
        mensaje = None
        if not hoja.circuitos and deseo.plan.circuitos and any(r["trazado"] == "auto" for r in hoja.recorridos):
            mensaje = f"Se armaron los circuitos de esta hoja: {len(deseo.plan.circuitos)}."
        return Armado(hoja=hoja, plan=deseo.plan, recorridos=deseo.recorridos, avisos=deseo.avisos, mensaje=mensaje)

    async def _escribir(self, hoja: HojaElectrica, deseo: Deseo, *, autor_id: UUID) -> None:
        for r in deseo.borrar:
            await self._instalaciones.eliminar(r["id"])
            await self._origenes.borrar_trazo(r["trazo_id"])
        for r in deseo.volver_automaticos:
            await self._instalaciones.fijar_trazado(r["id"], "auto")
        for r, linea in deseo.lineas:
            await self._origenes.reemplazar_linea(r["trazo_id"], wkt_de_linea(linea))
        for r, calibre, tierra, espacio in deseo.cableado:
            await self._circuitos.cambiar_cableado(r["id"], calibre=calibre, tierra=tierra, espacio_id=UUID(espacio) if espacio else None)
        for r, espacio in deseo.espacios:
            await self._instalaciones.fijar_espacio(r["id"], UUID(espacio) if espacio else None)
        for salida, clave, linea, circuito in deseo.nuevos:
            deseo.recorridos.setdefault(salida.id, []).append(await self._trazar(hoja, salida, clave, linea, circuito, autor_id=autor_id))
        await self._circuitos.borrar_circuitos([UUID(i) for i in deseo.plan.sobran])
        await self._circuitos.quitar_miembros(deseo.miembros_que_salen)
        for circuito_id, c in deseo.circuitos_cambiados:
            await self._circuitos.cambiar_circuito(circuito_id, _datos_de(c))
        for circuito_id, c in deseo.circuitos_nuevos:
            await self._circuitos.agregar_circuito(circuito_id=circuito_id, obra_id=hoja.obra_id, plano_id=hoja.plano_id, version=hoja.version, datos=_datos_de(c))
        await self._circuitos.agregar_miembros(deseo.miembros_que_entran)

    async def _trazar(
        self, hoja: HojaElectrica, salida: SalidaDeLaHoja, clave: str, linea: list[Punto], circuito: ce.Circuito, *, autor_id: UUID
    ) -> UUID:
        trazo_id = await self._origenes.crear_linea(
            plano_id=hoja.plano_id, version_plano=hoja.version, fuente=salida.fuente, geometria_wkt=wkt_de_linea(linea), autor_id=autor_id
        )
        cable = clave == "REC-CAB"
        ducto = ele.ducto_de_los_tubos(salida.tubos)
        parametros = (
            ele.normalizar_recorrido(clave, calibre=circuito.calibre)
            if cable
            else ele.normalizar_recorrido(clave, tipo_de_ducto=ducto.get("tipo_de_ducto"), diametro=ducto.get("diametro"))
        )
        nuevo: UUID = await self._instalaciones.agregar(
            zona_id=UUID(salida.zona_id), autor_id=autor_id,
            datos={
                **parametros, "elemento_clave": clave, "trazo_id": trazo_id, "espacio_id": salida.espacio_id, "trazado": "auto",
                "tierra": circuito.tierra if cable else None,
            },
        )
        if salida.colocado_id is None:
            await self._instalaciones.conectar(nuevo, [UUID(salida.id)])
        else:
            await self._muebles.conectar(
                obra_id=hoja.obra_id, colocado_id=salida.colocado_id, elemento_uid=salida.uid, familia="cable" if cable else "ducto",
                elemento_clave="SAL-ELE", recorrido_id=nuevo,
            )
        return nuevo


def _geojson(valor: Any) -> dict[str, Any] | None:
    if isinstance(valor, str):
        leido: dict[str, Any] = json.loads(valor)
        return leido
    ya: dict[str, Any] | None = valor
    return ya


def _punto(geojson: Any) -> Punto:
    g = _geojson(geojson)
    assert g is not None
    x, y, *_ = g["coordinates"]
    return float(x), float(y)


def _nombre(aparato: str) -> str:
    ficha = ele.APARATOS.get(aparato)
    return ficha["nombre"] if ficha else aparato
