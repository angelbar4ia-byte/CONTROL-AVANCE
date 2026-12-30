"""Dónde se mide cada cosa de una obra, para la regla de `domain.cuantificacion.partidas_de_obra` (A1f). **Solo lee**, una vez por obra.

De un trazo, un espacio o una zona de losa sale su `Lugar` (planta, espacio, losa, etapa, altura y guía); con él, `resolver` dice en qué partida cuenta un
concepto o por qué no.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.parametrico import _a_partida
from obractrl.domain.cuantificacion.aportes import Aporte
from obractrl.domain.cuantificacion.donde_se_paran_las_salidas import (
    CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    NivelDePisoATecho,
    clave_corta_de_planta,
    nivel_de_cada_muro,
    nivel_del_elemento,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    ActividadSinNodo,
    Destino,
    Lugar,
    PartidasDeLaObra,
    SinPartida,
    destino_del_concepto,
    destino_en_varias_losas,
    grado_de_la_variante,
    sin_partida_de,
    variante_preferida,
)

__all__ = ["LugaresDeLaObra", "con_su_partida"]


def _uuid(v: Any) -> UUID | None:
    return UUID(str(v)) if v else None


class LugaresDeLaObra:
    def __init__(self, obra: PartidasDeLaObra, datos: Mapping[str, Any] | None = None) -> None:
        datos = datos or {}
        self.obra = obra
        self._plantas: Mapping[str, Mapping[str, Any]] = datos.get("plantas") or {}
        numeros = [(UUID(str(p["nivel_id"])), int(p["numero"])) for p in self._plantas.values() if p.get("numero") is not None]
        self._niveles_de_cimentacion = frozenset(n for n, numero in numeros if numero == 0)
        self._niveles_altos = frozenset(n for n, numero in numeros if numero >= 2)
        self.niveles: dict[str, NivelDePisoATecho] = {n.id: n for n in datos.get("niveles") or [] if n.id is not None}
        self._de_planta: dict[str, list[NivelDePisoATecho]] = {}
        for n in self.niveles.values():
            self._de_planta.setdefault(n.planta_id, []).append(n)
        self._trazos = {str(t["id"]): t for t in datos.get("trazos") or []}
        self._espacios = {str(e["id"]): e for e in datos.get("espacios") or []}
        self._muros = {str(m["trazo_id"]): m for m in datos.get("muros") or []}
        self._nivel_de_muro = nivel_de_cada_muro(list(self.niveles.values()), self._muros.values()) if self._muros else {}

    @classmethod
    async def de(cls, parametrico: Any | None, obra_id: UUID, *, solo_zonas: bool = False, cosa: UUID | tuple[str, ...] | None = None) -> LugaresDeLaObra:
        """Con ``cosa`` (una, o varias: los tramos de una línea) solo se lee dónde está (su trazo, el muro de su puerta o su espacio): el lugar de lo demás no se sabe."""
        if parametrico is None:
            return cls(PartidasDeLaObra())
        if cosa is not None:
            return await cls._armar(parametrico, obra_id, False, cosa)
        armados = getattr(parametrico, "lugares_armados", None)
        if armados is None:
            return await cls._armar(parametrico, obra_id, solo_zonas)
        armado: LugaresDeLaObra = await armados(obra_id, lambda: cls._armar(parametrico, obra_id, solo_zonas), solo_zonas=solo_zonas)
        return armado

    @classmethod
    async def _armar(cls, parametrico: Any, obra_id: UUID, solo_zonas: bool, cosa: UUID | tuple[str, ...] | None = None) -> LugaresDeLaObra:
        partidas = tuple(_a_partida(f) for f in await parametrico.partidas(obra_id))
        leer = getattr(parametrico, "lugares_de_zona" if solo_zonas else "lugares", None)
        if leer is None:  # un doble de pruebas sin más que el árbol: todas sus partidas tienen actividad
            return cls(PartidasDeLaObra(partidas=partidas, nodos_con_actividad=frozenset(p.id for p in partidas)))
        datos = await (leer(obra_id) if cosa is None else leer(obra_id, cosa))
        con_actividad, sin_nodo, actividades = set(), [], {}
        for f in datos["actividades"]:
            concepto = _uuid(f["concepto_id"])
            nodo = _uuid(f["prototipo_nodo_id"])
            actividades[UUID(str(f["id"]))] = (concepto, nodo)
            if nodo is not None:
                con_actividad.add(nodo)
            elif concepto is not None:
                sin_nodo.append(ActividadSinNodo(UUID(str(f["id"])), concepto, _uuid(f["nivel_id"]), str(f["nombre"]), str(f["nivel"]) if f["nivel"] else None))
        elegidas = {
            (str(f["concepto_id"]), str(f["planta_id"]) if f["planta_id"] else None, bool(f["fachada"])): UUID(str(f["nodo_id"])) for f in datos["elegidas"]
        }
        obra = PartidasDeLaObra(
            partidas=partidas, nodos_con_actividad=frozenset(con_actividad), sin_nodo=tuple(sin_nodo), elegidas=elegidas, actividades=actividades
        )
        return cls(obra, datos)

    # ── El lugar ─────────────────────────────────────────────────────────────────────────────────

    def _lugar(
        self, *, planta_id: Any = None, nivel: NivelDePisoATecho | None = None, espacio_id: Any = None, etapa_id: Any = None, guia: Any = None,
        cara: str | None = None, rama: bool = False,
    ) -> Lugar:
        planta_id = str(planta_id or (nivel.planta_id if nivel is not None else "")) or None
        planta = self._plantas.get(planta_id or "") or {}
        clave, nombre = str(planta.get("clave") or ""), str(planta.get("descripcion") or "")
        return Lugar(
            planta_id=planta_id if planta else None,
            nivel_de_planta=_uuid(planta.get("nivel_id")),
            nombres_de_planta=(clave_corta_de_planta(clave, nombre), nombre, clave) if planta else (),
            espacio_id=_uuid(espacio_id),
            rama_de_losa=_uuid(nivel.nodo_id) if rama and nivel is not None else None,
            etapa_id=_uuid(etapa_id),
            altura_m=nivel.altura_m if nivel is not None else None,
            guia=_uuid(guia),
            cara=cara,
            numero_de_planta=int(planta["numero"]) if planta.get("numero") is not None else None,
            niveles_de_cimentacion=self._niveles_de_cimentacion,
            niveles_altos=self._niveles_altos,
            nivel_de_la_cosa=nivel.id if nivel is not None else None,
        )

    def de_trazo(self, trazo_id: Any, *, espacio_id: Any = None, etapa_id: Any = None) -> Lugar:
        """Una pieza, un tramo o un área trazada: su nivel es el elegido al trazar, si no la losa donde cae y, si no, el único de su planta."""
        t = self._trazos.get(str(trazo_id)) or {}
        elegido = self.niveles.get(str(t.get("elegido") or ""))
        nivel = elegido
        if nivel is None:
            cubiertos = [self.niveles[str(c["zona_id"])] for c in t.get("cubiertos") or [] if str(c["zona_id"]) in self.niveles]
            if cubiertos:
                peso = {str(c["zona_id"]): float(c["peso"] or 0) for c in t["cubiertos"]}
                mayor = max(peso[n.id or ""] for n in cubiertos)
                cubiertos = [n for n in cubiertos if peso[n.id or ""] >= mayor - 1e-9]
            nivel, _ = nivel_del_elemento(cubiertos=cubiertos, de_su_planta=self._de_planta.get(str(t.get("planta_id")), []))
        return self._lugar(
            planta_id=t.get("planta_id"), nivel=nivel, espacio_id=espacio_id, etapa_id=etapa_id or t.get("etapa_id"), guia=t.get("guia")
        )

    def de_muro(self, trazo_id: Any, *, espacio_id: Any = None, etapa_id: Any = None) -> Lugar:
        """Lo que va en un muro (puertas y ventanas): el nivel del muro."""
        t = self._trazos.get(str(trazo_id)) or {}
        nivel, _ = self._nivel_de_muro.get(str(trazo_id), (None, None))
        return self._lugar(
            planta_id=t.get("planta_id"), nivel=nivel, espacio_id=espacio_id, etapa_id=etapa_id or t.get("etapa_id"), guia=t.get("guia")
        )

    def de_espacio(self, espacio_id: Any, *, cara: str | None = None) -> Lugar:
        e = self._espacios.get(str(espacio_id)) or {}
        return self._lugar(planta_id=e.get("planta_id"), nivel=self.niveles.get(str(e.get("zona_id") or "")), espacio_id=espacio_id, cara=cara)

    def de_zona(self, zona_id: Any, *, espacio_id: Any = None, rama: bool = False) -> Lugar:
        """Lo que se calcula en una zona de losa. Con ``rama``, además vale la rama del árbol de esa losa (lo que cuelga de ella)."""
        return self._lugar(nivel=self.niveles.get(str(zona_id)), espacio_id=espacio_id, rama=rama)

    def regla_de_zona(self, zona_id: Any, *, rama: bool = False) -> Callable[[UUID, str, UUID | None], tuple[Destino, SinPartida | None]]:
        """La regla para lo que se calcula en una zona: ``(concepto, clave, espacio)``."""
        return lambda concepto_id, clave, espacio_id: self.resolver(concepto_id, clave, self.de_zona(zona_id, espacio_id=espacio_id, rama=rama))

    def de_hoja(self, planta_id: Any) -> Lugar:
        """Lo que todavía no se traza en una hoja: su planta y, si solo tiene un nivel de piso a techo, ese."""
        nivel, _ = nivel_del_elemento(cubiertos=[], de_su_planta=self._de_planta.get(str(planta_id), []))
        return self._lugar(planta_id=planta_id, nivel=nivel)

    def de_domo(self, losa_trazo_id: Any, *, espacio_id: Any = None) -> Lugar:
        t = self._trazos.get(str(losa_trazo_id)) or {}
        return self.de_trazo(losa_trazo_id, espacio_id=espacio_id) if t else self._lugar(espacio_id=espacio_id)

    # ── La partida ───────────────────────────────────────────────────────────────────────────────

    def _donde_se_para(self, lugar: Lugar) -> list[Lugar]:
        """Dónde va la tubería de algo que está en ``lugar``: la losa o las losas donde arranca su nivel; en planta baja, la cimentación. Lo que se elige a mano
        y la salvedad de cimentación siguen siendo los de la planta de la cosa. Sin saber dónde arranca, no hay planta ni altura con qué buscar."""
        if lugar.numero_de_planta is None or lugar.numero_de_planta == 0:
            return [lugar]
        nivel = self.niveles.get(lugar.nivel_de_la_cosa or "")
        debajo = [self.niveles[i] for i in (nivel.arranca_en if nivel is not None else ()) if i in self.niveles]
        if debajo:
            salida = []
            for n in debajo:
                abajo = self._lugar(planta_id=n.planta_id, nivel=n)
                salida.append(replace(lugar, nivel_de_planta=abajo.nivel_de_planta, nombres_de_planta=abajo.nombres_de_planta, altura_m=abajo.altura_m))
            return salida
        if lugar.numero_de_planta == 1:  # debajo de la planta baja está la cimentación, aunque no se haya dado de alta su planta
            nivel_cim = next(iter(sorted(self._niveles_de_cimentacion, key=str)), None)
            return [replace(lugar, nivel_de_planta=nivel_cim, nombres_de_planta=("CIM", "CIMENTACION", "CIMENTACIÓN"), altura_m=None)]
        return [replace(lugar, nivel_de_planta=None, nombres_de_planta=(), altura_m=None)]

    def resolver(
        self, concepto_id: UUID, clave: str, lugar: Lugar, *, es_acero: bool = False, arranca: bool | None = None
    ) -> tuple[Destino, SinPartida | None]:
        """Con ``es_acero`` (el concepto que de un elemento solo toma acero, estribos y alambre), y en las tuberías de las salidas, se busca donde se para.
        ``arranca`` lo dice quien ya lo sabe (el elemento de un artefacto) y manda sobre lo anterior."""
        if (es_acero or clave in CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE) if arranca is None else arranca:
            destino = destino_en_varias_losas(self.obra, concepto_id, self._donde_se_para(lugar))
        else:
            destino = destino_del_concepto(self.obra, concepto_id, lugar)
        return destino, self._sin_partida(destino, clave, lugar)

    def resolver_en_todos(
        self, concepto_id: UUID, clave: str, lugares: Sequence[Lugar], *, arranca: bool
    ) -> tuple[Destino, SinPartida | None]:
        """Para lo que está repartido en varios lugares (los tramos de una línea): si todos dan la misma partida, esa; si no, es duda entre lo que dan."""
        donde = [x for lugar in lugares for x in (self._donde_se_para(lugar) if arranca else [lugar])]
        destino = destino_en_varias_losas(self.obra, concepto_id, list(dict.fromkeys(donde)))
        return destino, self._sin_partida(destino, clave, lugares[0])

    def _sin_partida(self, destino: Destino, clave: str, lugar: Lugar) -> SinPartida | None:
        planta = self._plantas.get(lugar.planta_id or "") or {}
        nombre = str(planta.get("descripcion") or "") or None
        return sin_partida_de(destino, clave, lugar, nombre)


async def regla_para_lo_calculado(
    parametrico: Any, obra_id: UUID, zona_id: Any, grupos: Sequence[Mapping[str, Any]], *, rama: bool = False, lugares: LugaresDeLaObra | None = None
) -> Callable[[UUID, str, UUID | None], tuple[Destino, SinPartida | None]] | None:
    """`regla_de_zona`, si la zona calculó algo. Una zona vacía no paga la lectura de la obra: se calculan todas tras cada gesto del plano."""
    if not any(g["conceptos"] for g in grupos):
        return None
    lugares = lugares or await LugaresDeLaObra.de(parametrico, obra_id, solo_zonas=True)
    return lugares.regla_de_zona(zona_id, rama=rama)


async def _destinos_de_las_variantes(
    parametrico: Any, lugares: LugaresDeLaObra, zona_id: Any, espacio_id: Any, claves: Sequence[str], conceptos: dict[str, Any]
) -> dict[str, Destino]:
    """En qué partida contaría cada variante de una salida puesta en esa zona y espacio, en el orden del catálogo. Las que no están en el catálogo de conceptos
    no salen. ``conceptos`` guarda lo ya buscado en el catálogo."""
    lugar = lugares.de_zona(zona_id, espacio_id=espacio_id)
    salida: dict[str, Destino] = {}
    for clave in claves:
        if clave not in conceptos:
            conceptos[clave] = await parametrico.concepto_por_clave(clave)
        if conceptos[clave] is not None:
            salida[clave] = lugares.resolver(UUID(str(conceptos[clave]["id"])), clave, lugar)[0]
    return salida


async def variante_del_presupuesto(
    parametrico: Any | None, obra_id: UUID, zona_id: Any, variantes: Sequence[tuple[str, str]], *, espacio_id: Any = None
) -> str | None:
    """La variante con partida donde va la salida y, si ninguna, la que cuenta en otro lado; `None` si ninguna cuenta (se queda la de siempre) o si no hay
    de dónde escoger."""
    if parametrico is None or len(variantes) < 2:
        return None
    lugares = await LugaresDeLaObra.de(parametrico, obra_id, solo_zonas=True)
    destinos = await _destinos_de_las_variantes(parametrico, lugares, zona_id, espacio_id, [c for c, _ in variantes], {})
    return variante_preferida(destinos)


async def lugares_para_las_variantes(
    parametrico: Any | None, obra_id: UUID, salidas: Sequence[tuple[str, Sequence[tuple[str, str]], Any]]
) -> LugaresDeLaObra | None:
    """Lo que se arma una vez para revisar las variantes de una zona; `None` (no se lee nada) si ninguna salida tiene de dónde escoger."""
    if parametrico is None or not any(len(variantes) > 1 for _, variantes, _ in salidas):
        return None
    return await LugaresDeLaObra.de(parametrico, obra_id, solo_zonas=True)


async def avisos_de_variante(
    parametrico: Any | None, lugares: LugaresDeLaObra | None, zona_id: Any, salidas: Sequence[tuple[str, Sequence[tuple[str, str]], Any]]
) -> list[str]:
    """De cada salida ``(variante guardada, variantes de su aparato, espacio)``: si otra de su aparato le queda mejor (`grado_de_la_variante`), se dice cuál.
    La guardada no se cambia. Las salidas iguales se revisan una sola vez."""
    if parametrico is None or lugares is None:
        return []
    avisos: dict[str, None] = {}
    conceptos: dict[str, Any] = {}
    distintas = dict.fromkeys((guardada, tuple(variantes), str(espacio) if espacio else None) for guardada, variantes, espacio in salidas)
    for guardada, variantes, espacio in distintas:
        if len(variantes) < 2:
            continue
        destinos = await _destinos_de_las_variantes(parametrico, lugares, zona_id, espacio, [c for c, _ in variantes], conceptos)
        otra = variante_preferida(destinos)
        if otra is None or grado_de_la_variante(destinos[otra]) >= grado_de_la_variante(destinos.get(guardada)):
            continue
        etiquetas = dict(variantes)
        destino = destinos[otra]
        ruta = destino.partida.ruta_nombres if destino.partida is not None else ()
        donde = f"en {ruta[1]}" if len(ruta) > 1 else "en el presupuesto"
        avisos[f"{guardada}, {etiquetas.get(guardada, '')}, no tiene partida aquí; {donde} está {otra}, {etiquetas[otra]}: cambia la variante."] = None
    return list(avisos)


def con_su_partida(lugares: LugaresDeLaObra, lugar: Lugar, piezas: Sequence[Aporte], cosa: str, cosa_id: UUID) -> list[Aporte]:
    """Los aportes de una pieza (su concepto por pieza y sus m² de subcontrato), cada uno en la partida que le toca. Los m² sin partida propia se van después
    con los de la pieza (`acompana_a`)."""
    salida: list[Aporte] = []
    partida_de_la_pieza: UUID | None = None
    for a in piezas:
        if a.concepto_id is None:
            continue
        destino, sin = lugares.resolver(a.concepto_id, a.concepto_clave or "", lugar)
        es_subcontrato = a.unidad != "pza"
        partida = destino.partida.id if destino.partida is not None else None
        if not es_subcontrato:
            partida_de_la_pieza = partida
        salida.append(
            replace(
                a, partida_id=partida, actividad_id=destino.actividad.id if destino.actividad is not None else None, sin_partida=sin, cosa=cosa,
                cosas=(cosa_id,), acompana_a=partida_de_la_pieza if es_subcontrato else None,
            )
        )
    return salida
