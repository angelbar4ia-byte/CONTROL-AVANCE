"""Lo que miden las capas de acabado de los muros de una obra (0224, A1e). **Solo lee.**

Junta lo que cada hoja sabe (la red de muros, las losas y sus vacíos, los niveles, los vanos, los revestimientos y el azulejo de los espacios) y se lo
da a las reglas puras de `domain.cuantificacion.capas_de_muro`. De aquí salen los aportes (fuente ``capa``), lo que se queda sin sumar y lo que dice
la ficha de un muro. Las lecturas por hoja se hacen una vez.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from itertools import pairwise
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.parametrico import _a_partida
from obractrl.application.casos_uso.zonas_de_losa import inclinacion_de_la_zona
from obractrl.domain.cuantificacion.acabados_de_espacio import es_m2
from obractrl.domain.cuantificacion.aportes import Aporte, FuenteDeAporte
from obractrl.domain.cuantificacion.capas_de_acabado import LADOS_DE_MURO
from obractrl.domain.cuantificacion.capas_de_muro import (
    Hueco,
    LadoDelTramo,
    NivelDeCara,
    Pedazo,
    TramoDelMuro,
    area_de_la_banda,
    capas_que_aplican,
    cara_en_la_base,
    caras_del_hueco,
    caras_del_hueco_por_lado,
    caras_por_ubicacion,
    intervalos_frente_a,
    partida_de_capa,
    pedazos_del_muro,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    NivelDePisoATecho,
    clave_corta_de_planta,
    nivel_de_cada_muro,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    ActividadSinNodo,
    Partida,
    partidas_posibles,
)
from obractrl.domain.cuantificacion.rastro import MotivoSinSumar, Omision
from obractrl.domain.cuantificacion.recintos import Segmento, caras_a_pano
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.cuantificacion.zonas_de_losa import (
    LosaEnPlano,
    PuntoDeNivelExterior,
    ZonaDeLosa,
    resolver_muro,
)

__all__ = ["MedidorDeCapas", "MuroMedido", "Renglon"]

_MILI = Decimal("0.001")
_EPS = 1e-6
_DESDE_LO_VISIBLE_M2 = 0.0005


def _m2(valor: float) -> Decimal:
    return Decimal(str(round(valor, 6))).quantize(_MILI, ROUND_HALF_UP)


_CERRADO_SIN_LOSA = "un espacio cerrado sin losa"
_AVISO_CERRADO = "Un lado da a un espacio cerrado sin losa dibujada: se mide como fachada. Si es un cuarto, dibuja su losa."


@dataclass(frozen=True)
class Renglon:
    """Un concepto de una capa en un lado de un muro: lo que mide y dónde cuenta."""

    trazo_id: UUID
    plantilla_id: UUID
    lado: str
    uid: str
    nombre: str
    dibujo: str
    cara: str
    concepto_id: UUID
    clave: str
    descripcion: str
    unidad: str | None
    desde_m: Decimal
    hasta_m: Decimal | None
    m2: Decimal
    planta_id: str | None
    espacio_id: UUID | None
    partida: Partida | None
    actividad: ActividadSinNodo | None = None
    """La actividad sin nodo del árbol en que cuenta, cuando ningún nodo del concepto tiene actividad."""
    opciones: tuple[Partida, ...] = ()
    motivo: MotivoSinSumar | None = None
    texto: str | None = None

    @property
    def donde(self) -> Partida | ActividadSinNodo | None:
        return self.partida or self.actividad

    @property
    def cuenta(self) -> bool:
        return self.motivo is None and self.donde is not None and self.m2 > 0


@dataclass
class LadoMedido:
    cara: str | None
    cara_elegida: str | None
    capas_elegidas: bool
    capas: list[dict[str, Any]]
    da_a: list[dict[str, Any]] = field(default_factory=list)
    cara_de_la_geometria: str | None = None
    """La cara que el lado tiene en su base sin contar lo fijado a mano."""


@dataclass
class MuroMedido:
    trazo_id: UUID
    plantilla_id: UUID
    plantilla: str
    lados: dict[str, LadoMedido]
    renglones: list[Renglon] = field(default_factory=list)
    huecos_sin_concepto: list[tuple[str, str, str, Decimal]] = field(default_factory=list)
    """``(capa, cara, desde dónde, m²)``: alturas de una cara para las que la capa no trae concepto."""
    avisos: list[str] = field(default_factory=list)
    aplican: dict[str, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)
    """``lado → cara → capas``, en orden: las que se midieron en cada cara. Las leen las láminas."""
    cubierto: dict[tuple[str, str, str, UUID | None], Decimal] = field(default_factory=dict)
    """``(lado, capa, cara, espacio) → m²`` de pared que cubre cada capa, una sola vez aunque traiga varios conceptos en la misma altura. Por dentro,
    cada tramo es del cuarto que le queda enfrente (un muro largo puede pasar por varios). Lo leen las láminas de acabados: solo se calcula si se pide con
    ``muros(..., por_cuarto=True)``; sin pedirlo queda vacío."""


@dataclass
class _Geometria:
    """Lo que de una obra decide a qué da cada cara de un muro."""

    niveles: dict[str, NivelDePisoATecho]
    nivel_del_muro: dict[str, NivelDePisoATecho | None]
    caras: dict[tuple[str, int], dict[tuple[str, str], tuple[tuple[float, float], ...]]]
    cerradas: dict[tuple[str, int], dict[tuple[str, str], tuple[tuple[float, float], ...]]]
    """Como ``caras``, solo lo que da a un espacio cerrado por muros."""
    hojas: dict[str, tuple[Any, Any, Any]] = field(default_factory=dict)
    """``plano → (zonas, losas, puntos de nivel)``: se leen una vez por hoja."""


@dataclass(frozen=True)
class _DelMuro:
    """Un muro clasificado: sus tramos y los pedazos de cada cara, antes de quitarle huecos y ponerle capas."""

    linea: list[tuple[float, float]]
    largo: float
    tramos: list[TramoDelMuro]
    con_losas: bool
    niveles: dict[str, NivelDeCara]
    por_ubicacion: Mapping[str, str] | None
    pedazos: list[Pedazo]
    pedazos_sin_mano: list[Pedazo]
    """Como ``pedazos``, sin contar la cara fijada a mano."""


@dataclass(kw_only=True)
class _Obra(_Geometria):
    plantas: dict[str, dict[str, Any]]
    partidas: list[Partida]
    nodos_con_actividad: set[UUID]
    sin_nodo: list[ActividadSinNodo]
    elegidas: dict[tuple[str, str | None, bool], UUID]
    conceptos: dict[str, dict[str, Any]]
    espacios: dict[str, dict[str, Any]]
    vanos: dict[str, list[dict[str, Any]]]
    revestimientos: dict[str, list[dict[str, Any]]]


class MedidorDeCapas:
    def __init__(self, *, repo: Any, zonas: Any, trazos: Any, parametrico: Any, niveles: Any, espacios: Any) -> None:
        self._repo = repo
        self._zonas = zonas
        self._trazos = trazos
        self._parametrico = parametrico
        self._niveles = niveles
        self._espacios = espacios

    # ── Para quien pregunta ──────────────────────────────────────────────────────────────────────

    async def muros(self, obra_id: UUID, trazo_id: UUID | None = None, *, de_trazos: Set[str] | None = None, por_cuarto: bool = False) -> list[MuroMedido]:
        """Los muros medidos de la obra (o solo ``trazo_id``, aunque su artefacto no traiga capas). Un muro en una hoja sin escala no se mide.
        ``por_cuarto`` reparte además cada capa entre los cuartos que le quedan enfrente (``MuroMedido.cubierto``)."""
        filas = await self._repo.muros_con_capas(obra_id, trazo_id)
        if de_trazos is not None:
            filas = [f for f in filas if str(f["trazo_id"]) in de_trazos]
        if not filas:
            return []
        obra = await self._leer(obra_id, filas)
        salida = []
        for f in filas:
            if f["escala"] is None or float(f["escala"]) <= 0:
                salida.append(self._sin_medir(f, "La hoja no tiene escala calibrada: los acabados de este muro no se pueden medir."))
                continue
            try:
                salida.append(await self._medir(f, obra, por_cuarto))
            except ErrorDeCuantificacion as e:
                salida.append(self._sin_medir(f, f"Los acabados de este muro no se pueden medir: {e}"))
        return salida

    async def aportes_de_la_obra(self, obra_id: UUID, omisiones: list[Omision] | None = None, renglones: list[Renglon] | None = None) -> list[Aporte]:
        aportes: list[Aporte] = []
        for muro in await self.muros(obra_id):
            if renglones is not None:
                renglones.extend(muro.renglones)
            for r in muro.renglones:
                if r.cuenta:
                    aportes.append(
                        Aporte(
                            fuente=FuenteDeAporte.CAPA, concepto_id=r.concepto_id, cantidad=r.m2, unidad="m²", partida_id=r.partida.id if r.partida else None,
                            actividad_id=r.actividad.id if r.actividad else None, origen_id=r.trazo_id,
                            espacio_id=r.partida.espacio_id if r.partida else None, nivel_id=r.donde.nivel_id if r.donde else None, origen_nombre=r.nombre, concepto_clave=r.clave,
                            trazo_id=r.trazo_id, plantilla_id=r.plantilla_id, elemento_uid=f"capa:{r.lado}:{r.uid}",
                        )
                    )
                elif omisiones is not None and r.motivo is not None and r.m2 > 0:
                    omisiones.append(
                        Omision(r.motivo, f"Capa {r.nombre}", r.texto or "", r.trazo_id, r.concepto_id, r.clave, r.m2, r.unidad, agrupa=True)
                    )
            if omisiones is not None:
                for nombre, cara, donde, m2 in muro.huecos_sin_concepto:
                    omisiones.append(
                        Omision(
                            MotivoSinSumar.CAPA_SIN_CONCEPTO, f"Capa {nombre}", f"La capa {nombre} no tiene concepto para {cara} {donde}.", muro.trazo_id,
                            cantidad=m2, unidad="m²", agrupa=True,
                        )
                    )
        return aportes

    # ── Lo que se lee ────────────────────────────────────────────────────────────────────────────

    async def _recordado(self, clave: tuple[str, ...], armar: Callable[[], Awaitable[Any]]) -> Any:
        recordado = getattr(self._repo, "recordado", None)
        return await (armar() if recordado is None else recordado(clave, armar))

    async def _leer_geometria(self, obra_id: UUID, filas: Sequence[Mapping[str, Any]]) -> _Geometria:
        niveles = await self._niveles.niveles(obra_id)
        por_muro = nivel_de_cada_muro(niveles, await self._niveles.muros_de_la_obra(obra_id, [str(f["trazo_id"]) for f in filas]))
        # La red de cada hoja, una vez: todas sus caras a paño (cortan también los muros sin capas).
        escalas = {str(f["plano_id"]): float(f["escala"]) for f in filas if f["escala"] is not None and float(f["escala"]) > 0}
        caras: dict[tuple[str, int], Any] = {}
        cerradas: dict[tuple[str, int], Any] = {}
        for plano, escala in escalas.items():
            suyas = await self._recordado(("red", plano), partial(self._red_a_pano, plano, escala))
            for version, (todas, solo_cerradas) in suyas.items():
                caras[(plano, version)], cerradas[(plano, version)] = todas, solo_cerradas
        return _Geometria(
            niveles={n.id: n for n in niveles if n.id is not None}, nivel_del_muro={t: n for t, (n, _) in por_muro.items()}, caras=caras, cerradas=cerradas,
        )

    async def _red_a_pano(self, plano_id: str, escala: float) -> dict[int, tuple[Any, Any]]:
        """``versión del plano → (caras a paño de su red, solo las que dan a un espacio cerrado)``."""
        segmentos: dict[int, list[Segmento]] = {}
        for t in await self._repo.red_de_los_planos([UUID(plano_id)]):
            linea = t["geojson"]["coordinates"]
            segmentos.setdefault(int(t["version_plano"]), []).append(
                Segmento(
                    str(t["trazo_id"]), (float(linea[0][0]), float(linea[0][1])), (float(linea[-1][0]), float(linea[-1][1])),
                    float(t["grosor_m"] or 0), str(t["alineacion"] or "centro"),
                )
            )
        return {v: (caras_a_pano(lista, escala), caras_a_pano(lista, escala, solo_cerradas=True)) for v, lista in segmentos.items()}

    async def _leer(self, obra_id: UUID, filas: Sequence[Mapping[str, Any]]) -> _Obra:
        trazos = [f["trazo_id"] for f in filas]
        geometria = await self._leer_geometria(obra_id, filas)
        ids = {str(x["concepto_id"]) for f in filas for lista in (f["capas"] or {}).values() for c in lista for x in c["conceptos"]}
        ids |= {
            str(x["concepto_id"])
            for f in filas
            for lado in (f["muro_capas"] or {}).values()
            for c in lado.get("capas") or []
            for x in c["conceptos"]
        }
        vanos: dict[str, list[dict[str, Any]]] = {}
        for v in await self._repo.vanos_de_los_muros(trazos):
            vanos.setdefault(str(v["trazo_id"]), []).append(v)
        revestimientos: dict[str, list[dict[str, Any]]] = {}
        for r in await self._repo.revestimientos_de_los_muros(trazos):
            revestimientos.setdefault(str(r["muro_id"]), []).append(r)

        con_espacio = any(f["en_la_red"] for f in filas)
        actividades = await self._repo.actividades_de_la_obra(obra_id)
        return _Obra(
            nodos_con_actividad={a["prototipo_nodo_id"] for a in actividades if a["prototipo_nodo_id"] is not None},
            sin_nodo=[
                ActividadSinNodo(a["id"], a["concepto_id"], a["nivel_id"], a["nombre"], a["nivel"])
                for a in actividades
                if a["prototipo_nodo_id"] is None and a["concepto_id"] is not None
            ],
            **vars(geometria),
            plantas=await self._repo.plantas(obra_id),
            partidas=[_a_partida(f) for f in await self._parametrico.partidas(obra_id)],
            elegidas={
                (str(e["concepto_id"]), str(e["planta_id"]) if e["planta_id"] else None, bool(e["fachada"])): UUID(str(e["nodo_id"]))
                for e in await self._repo.partidas_elegidas(obra_id)
            },
            conceptos=await self._repo.conceptos_por_id(sorted(ids)),
            espacios={str(e["id"]): e for e in await self._espacios.espacios(obra_id)} if con_espacio else {},
            vanos=vanos,
            revestimientos=revestimientos,
        )

    @staticmethod
    def _sin_medir(f: Mapping[str, Any], aviso: str) -> MuroMedido:
        lados = {}
        for lado in LADOS_DE_MURO:
            ajuste = (f["muro_capas"] or {}).get(lado) or {}
            lados[lado] = LadoMedido(ajuste.get("cara"), ajuste.get("cara"), ajuste.get("capas") is not None, list(ajuste.get("capas") or []))
        return MuroMedido(UUID(str(f["trazo_id"])), UUID(str(f["plantilla_id"])), str(f["plantilla"]), lados, avisos=[aviso])

    # ── Las alturas y los lados de un muro ───────────────────────────────────────────────────────

    async def _alturas(self, f: Mapping[str, Any], largo: float) -> list[tuple[float, float, float, float | None]]:
        """``(desde, hasta, alto, alto al final)`` del muro, con la misma altura con que se mide su mampostería."""
        partes = f["muro_partes"]
        conversion = f["conversion"] or {}
        if partes:
            return [(0.0, largo, max(float(p["hasta_m"]) for p in partes), None)]
        if f["muro_altura_m"] is not None:
            return [(0.0, largo, float(f["muro_altura_m"]), None)]
        if conversion.get("tramos"):
            salida = []
            for t in conversion["tramos"]:
                alto = max(float(p["hasta_m"]) for p in t["partes"]) if t.get("partes") else float(t["alt"])
                fin = float(t["alt_fin"]) if t.get("alt_fin") is not None and not t.get("partes") else None
                salida.append((float(t["desde_m"]), float(t["hasta_m"]), alto, fin))
            return salida
        if conversion.get("partes"):
            return [(0.0, largo, max(float(p["hasta_m"]) for p in conversion["partes"]), None)]
        if conversion.get("alt") not in (None, ""):
            return [(0.0, largo, float(conversion["alt"]), None)]
        return [(0.0, largo, float(await self._trazos.altura_base_de_trazo(UUID(str(f["trazo_id"])))), None)]

    async def _tramos(self, f: Mapping[str, Any], obra: _Geometria, linea: Sequence[tuple[float, float]], largo: float) -> tuple[list[TramoDelMuro], bool]:
        """Los tramos del muro con su base, su altura y lo que hay a cada lado, y si la hoja tiene losas dibujadas."""
        plano_id = UUID(str(f["plano_id"]))
        escala = float(f["escala"])
        if str(plano_id) not in obra.hojas:

            async def leer_la_hoja() -> tuple[Any, Any, Any]:
                return await self._zonas.zonas(plano_id), await self._zonas.losas(plano_id), await self._zonas.puntos_de_nivel(plano_id)

            obra.hojas[str(plano_id)] = await self._recordado(("hoja", str(plano_id)), leer_la_hoja)
        zonas_filas, todas, puntos_de_la_hoja = obra.hojas[str(plano_id)]

        def poligonos(geojson: Mapping[str, Any]) -> Any:
            def anillo(puntos: Sequence[Sequence[float]]) -> tuple[tuple[float, float], ...]:
                return tuple((float(p[0]) * escala, float(p[1]) * escala) for p in puntos)

            if geojson["type"] == "Polygon":
                return (tuple(anillo(a) for a in geojson["coordinates"]),)
            if geojson["type"] == "MultiPolygon":
                return tuple(tuple(anillo(a) for a in poli) for poli in geojson["coordinates"])
            return ()

        con_altura = [z for z in zonas_filas if not z.get("sin_losa") and z["altura_libre_m"] is not None]
        zonas = [
            ZonaDeLosa(
                id=str(z["id"]), nombre=str(z["nombre"]), altura_libre_m=Decimal(str(z["altura_libre_m"])),
                espesor_m=Decimal(str(z["espesor_m"])) if z["espesor_m"] is not None else None, cota_piso_m=Decimal(str(z["cota_piso_m"])),
                arranca_en=tuple(str(a) for a in z["arranca_en"]) if z.get("arranca_en") else None,
            )
            for z in con_altura
        ]
        losas = [
            LosaEnPlano(
                id=str(x["id"]), zona_id=str(x["zona_id"]), poligonos=poligonos(x["geojson"]),
                espesor_m=Decimal(str(x["espesor_propio_m"])) if x["espesor_propio_m"] is not None else None,
            )
            for x in todas
            if not x["sin_losa"]
        ]
        vacios = [LosaEnPlano(id=str(x["id"]), zona_id="vacio", poligonos=poligonos(x["geojson"])) for x in todas if x["sin_losa"]]
        inclinaciones = {str(z["id"]): i for z in con_altura if (i := inclinacion_de_la_zona(z, todas, escala)) is not None}
        puntos = [
            PuntoDeNivelExterior(id=str(p["id"]), x=float(p["x"]) * escala, y=float(p["y"]) * escala, cota_m=Decimal(str(p["cota_m"])), rotulo=p["rotulo"])
            for p in puntos_de_la_hoja
        ]
        alturas = await self._alturas(f, largo)
        grosor = float(f["grosor_m"])
        techo_mas_alto = Decimal(str(max(max(a, b if b is not None else a) for _, _, a, b in alturas)))
        resuelto = resolver_muro(
            linea, zonas=zonas, losas=losas, puntos_de_nivel=puntos, altura_explicita_m=techo_mas_alto, altura_base_m=techo_mas_alto, grosor_m=grosor,
            inclinaciones=inclinaciones,
        ).tramos
        en_vacio = (
            resolver_muro(
                linea, zonas=[ZonaDeLosa(id="vacio", nombre="vacío", altura_libre_m=Decimal(1), espesor_m=None)], losas=vacios,
                altura_base_m=Decimal(1), grosor_m=grosor,
            ).tramos
            if vacios
            else ()
        )

        del_muro = obra.nivel_del_muro.get(str(f["trazo_id"]))
        de_la_planta = [n for n in obra.niveles.values() if n.planta_id == str(f["planta_id"])]
        piso_del_muro = float(del_muro.piso_m) if del_muro is not None else min((float(n.piso_m) for n in de_la_planta), default=0.0)

        cortes = {0.0, largo}
        for t in (*resuelto, *en_vacio):
            cortes.update((float(t.desde_m), float(t.hasta_m)))
        for desde, hasta, _, _ in alturas:
            cortes.update((desde, hasta))
        orden = sorted(c for c in cortes if -_EPS <= c <= largo + _EPS)
        salida: list[TramoDelMuro] = []
        for d, h in pairwise(orden):
            if h - d < 0.002:
                continue
            medio = (d + h) / 2
            r = next((t for t in resuelto if float(t.desde_m) - 0.002 <= medio <= float(t.hasta_m) + 0.002), resuelto[-1])
            v = next((t for t in en_vacio if float(t.desde_m) - 0.002 <= medio <= float(t.hasta_m) + 0.002), None)
            desde, hasta, alto, fin = next((a for a in alturas if a[0] - 0.002 <= medio <= a[1] + 0.002), alturas[-1])
            if fin is not None and hasta > desde:
                pendiente = (fin - alto) / (hasta - desde)
                alto, fin = alto + pendiente * (d - desde), alto + pendiente * (h - desde)
            base = float(r.base_m) if r.base_m is not None else piso_del_muro
            # La calle de cada lado es la suya; si ese lado no tiene punto de nivel, la del otro.
            suelos = [float(x.nivel_exterior_m) if x.nivel_exterior_m is not None else None for x in (r.lado_a, r.lado_b)]
            # El piso de abajo sale de los niveles de OTRA planta, la de abajo: nunca de los de la planta de la hoja.
            abajo = max(
                (float(n.piso_m) for n in obra.niveles.values() if n.techo_m is not None and n.planta_id != str(f["planta_id"]) and float(n.piso_m) < base - 0.02),
                default=base,
            )

            lados = {}
            for lado, x, vacio in (("a", r.lado_a, v.lado_a if v else None), ("b", r.lado_b, v.lado_b if v else None)):
                cubierto = x.origen == "losa"
                lados[lado] = LadoDelTramo(
                    nivel_id=x.zona_id if cubierto else None,
                    vacio=vacio is not None and vacio.origen == "losa",
                    piso_de_abajo_m=abajo,
                    suelo_m=next((s for s in (suelos if lado == "a" else suelos[::-1]) if s is not None), 0.0),
                    suelo_propio=x.nivel_exterior_m is not None,
                    canto_m=float(x.espesor_m) if cubierto and x.espesor_m is not None else 0.0,
                    techo_m=float(x.cota_inferior_m) if cubierto and x.cota_inferior_m is not None else None,
                )
            salida.append(TramoDelMuro(desde_m=d, hasta_m=h, base_m=base, alto_m=alto, alto_fin_m=fin, a=lados["a"], b=lados["b"]))
        return salida, bool(losas)

    # ── Medir un muro ────────────────────────────────────────────────────────────────────────────

    async def caras_de_los_vanos(
        self, obra_id: UUID, vano_ids: Sequence[Any], *, por_lado: dict[str, dict[str, str | None]] | None = None
    ) -> dict[str, frozenset[str]]:
        """``vano → a qué caras da`` (A3): la misma clasificación que las capas, mirando solo los pedazos que su rectángulo toca. No se guarda.
        En ``por_lado`` queda además, en la misma pasada, la cara de cada lado del muro (``a`` izquierda, ``b`` derecha)."""
        vanos = await self._repo.vanos_por_id(vano_ids)
        if not vanos:
            return {}
        filas = await self._repo.muros_de_vanos(obra_id, sorted({str(v["trazo_id"]) for v in vanos}))
        geo = await self._leer_geometria(obra_id, filas)
        por_muro = {str(f["trazo_id"]): f for f in filas}
        salida: dict[str, frozenset[str]] = {}
        for v in vanos:
            f = por_muro.get(str(v["trazo_id"]))
            if f is None:
                continue
            muro = None
            if f["escala"] is not None and float(f["escala"]) > 0:
                try:
                    muro = await self._del_muro(f, geo)
                except ErrorDeCuantificacion:
                    muro = None
            if muro is None:  # no se puede medir: lo que diga su ubicación
                ubicacion = caras_por_ubicacion(str(f["ubicacion"] or "personalizada"), f["muro_partes"] or f["partes_de_plantilla"] or [])
                a_mano = f["muro_capas"] or {}
                lados = {lado: (a_mano.get(lado) or {}).get("cara") or ubicacion[lado] for lado in LADOS_DE_MURO}
                salida[str(v["id"])] = frozenset(lados.values())
                if por_lado is not None:
                    por_lado[str(v["id"])] = dict(lados)
                continue
            (hueco,) = self._vanos([v], muro.tramos, muro.largo)
            salida[str(v["id"])] = caras_del_hueco(muro.pedazos, hueco.s0, hueco.s1, hueco.z0, hueco.z1)
            if por_lado is not None:
                por_lado[str(v["id"])] = caras_del_hueco_por_lado(muro.pedazos, hueco.s0, hueco.s1, hueco.z0, hueco.z1)
        return salida

    async def _del_muro(self, f: Mapping[str, Any], geo: _Geometria) -> _DelMuro:
        """La clasificación de un muro, una vez por recálculo aunque la pidan sus capas y sus puertas."""
        medido: _DelMuro = await self._recordado(("muro", str(f["trazo_id"])), partial(self._clasificar, f, geo))
        return medido

    async def _clasificar(self, f: Mapping[str, Any], obra: _Geometria) -> _DelMuro:
        trazo = str(f["trazo_id"])
        escala = float(f["escala"])
        linea = [(float(p[0]) * escala, float(p[1]) * escala) for p in f["geojson"]["coordinates"]]
        largo = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(linea))
        tramos, con_losas = await self._tramos(f, obra, linea, largo)
        if not tramos:
            raise ErrorDeCuantificacion("el muro no tiene largo")

        # Por dónde corre cada cara: la de la red o, en un muro fuera de ella, su eje.
        de_la_red = obra.caras.get((str(f["plano_id"]), int(f["version_plano"])), {})
        intervalos = {
            "a": de_la_red.get((trazo, "izq"), ()) if f["en_la_red"] else ((0.0, largo),),
            "b": de_la_red.get((trazo, "der"), ()) if f["en_la_red"] else ((0.0, largo),),
        }
        del_muro = obra.nivel_del_muro.get(trazo)
        ubicacion = str(f["ubicacion"] or "")
        por_ubicacion = None
        if ubicacion == "pretil" or not con_losas:
            por_ubicacion = caras_por_ubicacion(ubicacion or "personalizada", f["muro_partes"] or f["partes_de_plantilla"] or [])
            if del_muro is not None and del_muro.id is not None:
                tramos = [
                    TramoDelMuro(
                        desde_m=t.desde_m, hasta_m=t.hasta_m, base_m=float(del_muro.piso_m) if ubicacion == "pretil" else t.base_m, alto_m=t.alto_m,
                        alto_fin_m=t.alto_fin_m, a=_con_nivel(t.a, del_muro.id), b=_con_nivel(t.b, del_muro.id),
                    )
                    for t in tramos
                ]
        niveles = {
            i: NivelDeCara(
                id=i, planta_id=n.planta_id, piso_m=float(n.piso_m), techo_m=float(n.techo_m) if n.techo_m is not None else None,
                cara_superior_m=float(n.cara_superior_m) if n.cara_superior_m is not None else None, arranca_en=tuple(n.arranca_en),
            )
            for i, n in obra.niveles.items()
        }
        ajustes = f["muro_capas"] or {}
        a_mano = {lado: (ajustes.get(lado) or {}).get("cara") for lado in LADOS_DE_MURO}
        planta_hoja = str(f["planta_id"]) if f["planta_id"] else None
        pedazos = pedazos_del_muro(tramos, intervalos, niveles, planta_hoja=planta_hoja, por_ubicacion=por_ubicacion, cara_a_mano=a_mano)
        sin_mano = pedazos
        if any(a_mano.values()):
            sin_mano = pedazos_del_muro(tramos, intervalos, niveles, planta_hoja=planta_hoja, por_ubicacion=por_ubicacion)
        return _DelMuro(linea, largo, tramos, con_losas, niveles, por_ubicacion, pedazos, sin_mano)

    async def _medir(self, f: Mapping[str, Any], obra: _Obra, por_cuarto: bool) -> MuroMedido:
        trazo = str(f["trazo_id"])
        escala = float(f["escala"])
        muro = await self._del_muro(f, obra)
        linea, largo, tramos, niveles, pedazos, por_ubicacion, con_losas = (
            muro.linea, muro.largo, muro.tramos, muro.niveles, muro.pedazos, muro.por_ubicacion, muro.con_losas
        )
        ajustes = f["muro_capas"] or {}
        planta_hoja = str(f["planta_id"]) if f["planta_id"] else None
        cara_base = {lado: cara_en_la_base(pedazos, lado) for lado in LADOS_DE_MURO}
        geometria = {lado: cara_en_la_base(muro.pedazos_sin_mano, lado) for lado in LADOS_DE_MURO}
        espacio_de = {"a": f["espacio_izq_id"], "b": f["espacio_der_id"]}

        medido = MuroMedido(UUID(trazo), UUID(str(f["plantilla_id"])), str(f["plantilla"]), {})
        aplican: dict[str, dict[str, list[dict[str, Any]]]] = {}
        cerradas = obra.cerradas.get((str(f["plano_id"]), int(f["version_plano"])), {}) if con_losas and por_ubicacion is None else {}
        for lado in LADOS_DE_MURO:
            encerrado = cerradas.get((trazo, {"a": "izq", "b": "der"}[lado]), ()) if f["en_la_red"] else ()
            ajuste = ajustes.get(lado) or {}
            caras = {p.cara for p in pedazos if p.lado == lado}
            base = cara_base[lado]
            principal, elegidas = capas_que_aplican(f["capas"], ajuste, cara=base or "interior", cara_base=base)
            para, vigente = ajuste.get("para"), base
            if ajuste.get("capas") is not None and ajuste.get("cara") is None and para is not None and vigente is not None and para != vigente:
                medido.avisos.append(f"Las capas puestas a mano eran para {para} y esta cara ahora es {vigente}: valen las del artefacto.")
            medido.lados[lado] = LadoMedido(
                cara=ajuste.get("cara") or (next(iter(caras)) if len(caras) == 1 else None), cara_elegida=ajuste.get("cara"), capas_elegidas=elegidas,
                capas=principal, da_a=self._da_a(pedazos, lado, espacio_de[lado], obra, tramos, encerrado), cara_de_la_geometria=geometria[lado],
            )
            if any(x["nombre"] == _CERRADO_SIN_LOSA for x in medido.lados[lado].da_a) and _AVISO_CERRADO not in medido.avisos:
                medido.avisos.append(_AVISO_CERRADO)
            aplican[lado] = {cara: capas_que_aplican(f["capas"], ajuste, cara=cara, cara_base=base)[0] for cara in caras}
        medido.aplican = aplican

        huecos = self._vanos(obra.vanos.get(trazo, []), tramos, largo)
        huecos += self._azulejo(f, linea, tramos, obra, niveles)
        huecos += self._revestimientos(obra.revestimientos.get(trazo, []), linea, escala, tramos, cara_base, aplican)
        self._renglones(medido, f, obra, pedazos, huecos, aplican, espacio_de, planta_hoja, self._frente_a_cada_cuarto(f, linea, obra) if por_cuarto else None)
        return medido

    def _renglones(
        self,
        medido: MuroMedido,
        f: Mapping[str, Any],
        obra: _Obra,
        pedazos: Sequence[Pedazo],
        huecos: Sequence[Hueco],
        aplican: Mapping[str, Mapping[str, list[dict[str, Any]]]],
        espacio_de: Mapping[str, Any],
        planta_hoja: str | None,
        frente: Mapping[str, Sequence[tuple[float, float, str]]] | None,
    ) -> None:
        sumas: dict[tuple[Any, ...], float] = {}
        capa_de: dict[tuple[str, str], dict[str, Any]] = {}
        sin_concepto: dict[tuple[str, str, str], float] = {}
        cubierto: dict[tuple[str, str, str, UUID | None], float] = {}
        for p in pedazos:
            espacio_de_la_cara = p.cara == "interior" and p.z0 <= p.base_m + _EPS
            espacio = espacio_de[p.lado] if espacio_de_la_cara else None
            for capa in aplican[p.lado].get(p.cara, []):
                sigue = bool(capa.get("sigue_bajo_azulejo"))
                capa_de[(p.lado, capa["uid"])] = capa
                bandas = []
                for x in capa["conceptos"]:
                    desde, hasta = Decimal(str(x["desde_m"])), Decimal(str(x["hasta_m"])) if x.get("hasta_m") is not None else None
                    bandas.append((float(desde), float(hasta) if hasta is not None else math.inf))
                    area = area_de_la_banda(p, huecos, desde_m=float(desde), hasta_m=float(hasta) if hasta is not None else None, sigue_debajo=sigue)
                    llave = (p.lado, capa["uid"], str(x["concepto_id"]), str(x.get("clave") or ""), desde, hasta, p.cara, p.planta_id, str(espacio) if espacio else None)
                    sumas[llave] = sumas.get(llave, 0.0) + area
                # Lo que la capa no cubre con ningún concepto.
                unidas: list[tuple[float, float]] = []
                for d, h in sorted(bandas):
                    if unidas and d <= unidas[-1][1] + _EPS:
                        unidas[-1] = (unidas[-1][0], max(unidas[-1][1], h))
                    else:
                        unidas.append((d, h))
                entera = area_de_la_banda(p, huecos, sigue_debajo=sigue)
                con_concepto = sum(area_de_la_banda(p, huecos, desde_m=d, hasta_m=None if h == math.inf else h, sigue_debajo=sigue) for d, h in unidas)
                for trozo, cuarto in () if frente is None else self._por_cuarto(p, frente.get(p.lado, ()) if espacio_de_la_cara else (), espacio):
                    suya = area_de_la_banda(trozo, huecos, sigue_debajo=sigue) if not unidas else sum(
                        area_de_la_banda(trozo, huecos, desde_m=d, hasta_m=None if h == math.inf else h, sigue_debajo=sigue) for d, h in unidas
                    )
                    llave_cubierta = (p.lado, capa["uid"], p.cara, UUID(cuarto) if cuarto else None)
                    cubierto[llave_cubierta] = cubierto.get(llave_cubierta, 0.0) + suya
                falta = entera - con_concepto
                if falta > 0.005:
                    fin = next((h for d, h in unidas if d <= _EPS), 0.0)
                    donde = f"arriba de {fin:.2f} m" if fin not in (0.0, math.inf) else "en esa altura"
                    llave_falta = (capa["nombre"], p.cara, donde)
                    sin_concepto[llave_falta] = sin_concepto.get(llave_falta, 0.0) + falta
        medido.huecos_sin_concepto = [(n, c, d, _m2(v)) for (n, c, d), v in sorted(sin_concepto.items())]
        medido.cubierto = {k: _m2(v) for k, v in cubierto.items() if v > _DESDE_LO_VISIBLE_M2}

        for (lado, uid, concepto_id, clave, desde, hasta, cara, planta_id, espacio), area in sumas.items():
            if area <= _DESDE_LO_VISIBLE_M2:
                continue
            capa = capa_de[(lado, uid)]
            ficha = obra.conceptos.get(concepto_id) or {}
            clave = str(ficha.get("clave") or clave)
            fachada = cara == "fachada"
            planta = obra.plantas.get(planta_id or "") or {}
            nombres = [clave_corta_de_planta(str(planta.get("clave") or ""), str(planta.get("descripcion") or "")), str(planta.get("descripcion") or ""), str(planta.get("clave") or "")]
            nivel_de_planta = UUID(str(planta["nivel_id"])) if planta.get("nivel_id") else None
            posibles = partidas_posibles(
                obra.partidas, UUID(concepto_id), nodos_con_actividad=obra.nodos_con_actividad, sin_nodo=obra.sin_nodo, nivel_id=nivel_de_planta
            )
            partida, actividad = None, posibles.actividad
            opciones: list[Partida] = []
            if posibles.nodos:
                partida, opciones = partida_de_capa(
                    posibles.nodos, UUID(concepto_id), elegida=obra.elegidas.get((concepto_id, None if fachada else planta_id, fachada)),
                    espacio_id=UUID(espacio) if espacio else None, fachada=fachada, nombres_de_planta=nombres, nivel_de_planta=nivel_de_planta,
                )
            unidad = ficha.get("unidad")
            motivo, texto = None, None
            if not es_m2(unidad):
                motivo = MotivoSinSumar.CAPA_EN_OTRA_UNIDAD
                texto = f"{clave} se mide en {unidad or 'una unidad sin definir'}, no en m²: no cuenta."
                partida, actividad = None, None
            elif posibles.varias:
                motivo = MotivoSinSumar.VARIAS_PARTIDAS
                lista = " o ".join(sorted(f"{a.nombre} ({a.nivel or 'sin nivel'})" for a in posibles.varias))
                texto = f"{clave} puede contar en {lista}: no se escribe en ninguna."
            elif partida is None and opciones:
                motivo = MotivoSinSumar.ELIGE_SU_PARTIDA
                donde = "la fachada" if fachada else (nombres[1] or nombres[0] or "su planta")
                rutas = [(" › ".join(reversed(o.ruta_nombres[1:])) or o.nombre, o.nombre) for o in opciones]
                if len({r for r, _ in rutas}) < len(rutas):  # dos partidas en la misma rama: se dice cuál es cada una
                    lista = " o ".join(sorted(f"{r} › {n}" for r, n in rutas))
                else:
                    lista = ", ".join(sorted(r for r, _ in rutas))
                texto = f"{clave} en {donde} puede ir en: {lista}."
            elif partida is None and actividad is None:
                motivo = MotivoSinSumar.FALTA_PARTIDA
                texto = f"{clave} no está en el presupuesto de la obra: ponlo con «Elegir del catálogo»; mientras tanto no cuenta."
            medido.renglones.append(
                Renglon(
                    trazo_id=medido.trazo_id, plantilla_id=medido.plantilla_id, lado=lado, uid=uid, nombre=str(capa["nombre"]), dibujo=str(capa.get("dibujo") or "otro"),
                    cara=cara, concepto_id=UUID(concepto_id), clave=clave, descripcion=str(ficha.get("descripcion") or ""), unidad=unidad, desde_m=desde,
                    hasta_m=hasta, m2=_m2(area), planta_id=planta_id, espacio_id=UUID(espacio) if espacio else None, partida=partida, actividad=actividad, opciones=tuple(opciones),
                    motivo=motivo, texto=texto,
                )
            )
        orden = {(lado, c["uid"]): i for lado, caras in aplican.items() for lista in caras.values() for i, c in enumerate(lista)}
        medido.renglones.sort(key=lambda r: (r.lado, r.cara, orden.get((r.lado, r.uid), 0), r.desde_m, r.clave, r.planta_id or ""))

    # ── A qué da y qué se le quita ───────────────────────────────────────────────────────────────

    def _da_a(
        self, pedazos: Sequence[Pedazo], lado: str, espacio_id: Any, obra: _Obra, tramos: Sequence[TramoDelMuro],
        encerrado: Sequence[tuple[float, float]],
    ) -> list[dict[str, Any]]:
        salida: dict[tuple[str, str], list[float]] = {}
        for p in pedazos:
            if p.lado != lado:
                continue
            nombre = "la calle"
            if p.cara == "interior":
                espacio = obra.espacios.get(str(espacio_id)) if espacio_id and p.z0 <= p.base_m + _EPS else None
                nivel = obra.niveles.get(p.nivel_id or "")
                planta = obra.plantas.get(p.planta_id or "") or {}
                if espacio is not None:
                    nombre = str(espacio["nombre"])
                elif nivel is not None:
                    nombre = nivel.etiqueta.split(" ", 1)[-1]
                else:
                    nombre = str(planta.get("descripcion") or "interior")
            nombres = [nombre]
            if p.cara == "fachada" and p.z0 <= max(p.base_m, p.piso_m) + _EPS:
                # Un lado sin losa (no un vacío dibujado) que da a un ciclo cerrado de muros: puede ser un patio o un cuarto al que le falta su losa.
                t = self._tramo_en(tramos, (p.s0 + p.s1) / 2)
                propio = t.a if lado == "a" else t.b
                dentro = sum(max(0.0, min(p.s1, x1) - max(p.s0, x0)) for x0, x1 in encerrado)
                if propio.nivel_id is None and not propio.vacio and dentro > 0.05:
                    nombres = [_CERRADO_SIN_LOSA, *([nombre] if p.s1 - p.s0 - dentro > 0.05 else [])]
            lo, hi = max(0.0, p.z0 - p.base_m), max(p.tope0, p.tope1) - p.base_m
            for cual in nombres:
                actual = salida.setdefault((cual, p.cara), [lo, hi])
                actual[0], actual[1] = min(actual[0], lo), max(actual[1], hi)
        return [{"nombre": n, "cara": c, "desde_m": _m2(d), "hasta_m": _m2(h)} for (n, c), (d, h) in sorted(salida.items(), key=lambda x: (x[1][0], x[0]))]

    @staticmethod
    def _tramo_en(tramos: Sequence[TramoDelMuro], s: float) -> TramoDelMuro:
        return next((t for t in tramos if t.desde_m - _EPS <= s <= t.hasta_m + _EPS), tramos[-1])

    def _vanos(self, vanos: Sequence[Mapping[str, Any]], tramos: Sequence[TramoDelMuro], largo: float) -> list[Hueco]:
        salida = []
        for v in vanos:
            if v["tipo"] == "castillo":
                continue
            centro = float(v["posicion_m"]) if v["posicion_m"] is not None else largo / 2
            ancho = float(v["ancho_m"]) * int(v["piezas"] or 1)
            z0 = self._tramo_en(tramos, centro).base_m + float(v["antepecho_m"] or 0)
            salida.append(Hueco(centro - ancho / 2, centro + ancho / 2, z0, z0 + float(v["alto_m"])))
        return salida

    def _azulejo(
        self, f: Mapping[str, Any], linea: Sequence[tuple[float, float]], tramos: Sequence[TramoDelMuro], obra: _Obra, niveles: Mapping[str, NivelDeCara]
    ) -> list[Hueco]:
        """Lo que el azulejo de los cuartos de la hoja tapa de cada cara: solo el tramo de cara que da a ese cuarto, hasta la altura del azulejo."""
        escala, grosor = float(f["escala"]), float(f["grosor_m"])
        izq, der = {"izquierda": (grosor, 0.0), "derecha": (0.0, grosor)}.get(str(f["alineacion"]), (grosor / 2, grosor / 2))
        salida = []
        for espacio in obra.espacios.values():
            tipo = espacio.get("tipo_efectivo") or {}
            if str(espacio.get("plano_id")) != str(f["plano_id"]) or not espacio["pano"] or not tipo.get("azulejo") or not tipo.get("azulejo_altura_m"):
                continue
            anillos = [[(x * escala, y * escala) for x, y in anillo] for anillo in (espacio["pano"], *espacio["huecos_pano"])]
            for lado, desplazamiento in (("a", izq), ("b", -der)):
                for s0, s1 in intervalos_frente_a(anillos, linea[0], linea[-1], desplazamiento):
                    t = self._tramo_en(tramos, (s0 + s1) / 2)
                    nivel = niveles.get((t.a if lado == "a" else t.b).nivel_id or "")
                    piso = max(t.base_m, nivel.piso_m) if nivel is not None else t.base_m
                    salida.append(Hueco(s0, s1, t.base_m, piso + float(tipo["azulejo_altura_m"]), lado=lado, solo_encima=True))
        return salida

    @staticmethod
    def _frente_a_cada_cuarto(f: Mapping[str, Any], linea: Sequence[tuple[float, float]], obra: _Obra) -> dict[str, list[tuple[float, float, str]]]:
        """``lado → (desde, hasta, cuarto)``: por dónde le queda enfrente cada cuarto de la hoja a cada cara, según su contorno a paño. En orden y sin
        encimarse."""
        if not f["en_la_red"]:
            return {}
        grosor = float(f["grosor_m"] or 0)
        escala = float(f["escala"])
        izq, der = {"izquierda": (grosor, 0.0), "derecha": (0.0, grosor)}.get(str(f["alineacion"]), (grosor / 2, grosor / 2))
        salida: dict[str, list[tuple[float, float, str]]] = {"a": [], "b": []}
        for espacio_id, espacio in obra.espacios.items():
            if str(espacio.get("plano_id")) != str(f["plano_id"]) or not espacio["pano"]:
                continue
            anillos = [[(x * escala, y * escala) for x, y in anillo] for anillo in (espacio["pano"], *espacio["huecos_pano"])]
            for lado, desplazamiento in (("a", izq), ("b", -der)):
                salida[lado] += [(s0, s1, espacio_id) for s0, s1 in intervalos_frente_a(anillos, linea[0], linea[-1], desplazamiento)]
        for lado, tramos_de_cuartos in salida.items():
            limpios: list[tuple[float, float, str]] = []
            for s0, s1, cuarto in sorted(tramos_de_cuartos):
                s0 = max(s0, limpios[-1][1]) if limpios else s0
                if s1 > s0 + _EPS:
                    limpios.append((s0, s1, cuarto))
            salida[lado] = limpios
        return salida

    @staticmethod
    def _por_cuarto(p: Pedazo, frente: Sequence[tuple[float, float, str]], de_su_lado: Any) -> list[tuple[Pedazo, str | None]]:
        """El pedazo partido entre los cuartos que le quedan enfrente; lo que no le queda a ninguno se va con el espacio de su lado (o sin cuarto)."""
        resto = str(de_su_lado) if de_su_lado else None

        def trozo(desde: float, hasta: float) -> Pedazo:
            return replace(p, s0=desde, s1=hasta, tope0=p.tope(desde), tope1=p.tope(hasta))

        salida: list[tuple[Pedazo, str | None]] = []
        va = p.s0
        for s0, s1, cuarto in frente:
            s0, s1 = max(s0, p.s0), min(s1, p.s1)
            if s1 <= s0 + _EPS:
                continue
            if s0 > va + _EPS:
                salida.append((trozo(va, s0), resto))
            salida.append((trozo(s0, s1), cuarto))
            va = s1
        if not salida:
            return [(p, resto)]
        if p.s1 > va + _EPS:
            salida.append((trozo(va, p.s1), resto))
        return salida

    def _revestimientos(
        self,
        revestimientos: Sequence[Mapping[str, Any]],
        linea: Sequence[tuple[float, float]],
        escala: float,
        tramos: Sequence[TramoDelMuro],
        cara_base: Mapping[str, str | None],
        aplican: Mapping[str, Mapping[str, list[dict[str, Any]]]],
    ) -> list[Hueco]:
        a, b = linea[0], linea[-1]
        eje = math.hypot(b[0] - a[0], b[1] - a[1])
        if eje <= _EPS:
            return []
        ux, uy = (b[0] - a[0]) / eje, (b[1] - a[1]) / eje
        salida = []
        for r in revestimientos:
            puntos = [(float(p[0]) * escala, float(p[1]) * escala) for p in r["geojson"]["coordinates"]]
            if r["altura_m"] is None or len(puntos) < 2:
                continue
            s = [(p[0] - a[0]) * ux + (p[1] - a[1]) * uy for p in puntos]
            medio = ((puntos[0][0] + puntos[-1][0]) / 2, (puntos[0][1] + puntos[-1][1]) / 2)
            # La izquierda (cara A) con la Y hacia abajo es (uy, -ux), como en `resolver_muro`.
            hacia = (medio[0] - a[0]) * uy - (medio[1] - a[1]) * ux
            del_lado = "a" if hacia > 0.005 else "b" if hacia < -0.005 else None
            de_ese_tipo = [lado for lado in LADOS_DE_MURO if cara_base.get(lado) == r["cara"]]
            if len(de_ese_tipo) == 1:
                lado = de_ese_tipo[0]
            elif del_lado is not None:
                lado = del_lado
            else:
                candidatos = de_ese_tipo or list(LADOS_DE_MURO)
                lado = next((x for x in candidatos if any(aplican[x].values())), candidatos[0])
            base = self._tramo_en(tramos, (min(s) + max(s)) / 2).base_m
            salida.append(Hueco(min(s), max(s), base, base + float(r["altura_m"]), lado=lado, solo_encima=True))
        return salida


def _con_nivel(lado: LadoDelTramo, nivel_id: str) -> LadoDelTramo:
    return LadoDelTramo(
        nivel_id=nivel_id, vacio=lado.vacio, piso_de_abajo_m=lado.piso_de_abajo_m, suelo_m=lado.suelo_m, suelo_propio=lado.suelo_propio, canto_m=lado.canto_m,
        techo_m=lado.techo_m
    )
