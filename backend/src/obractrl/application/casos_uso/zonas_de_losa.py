"""Zonas de losa (Fase 1): alta y edición de zonas, polígonos con rol de losa, puntos de nivel exterior y la resolución de un muro
contra ellos (altura, enrase y cara interior o exterior por tramo).

Solo **Control de obra** escribe zonas (lo exige la API y también RLS); los demás roles leen. Aquí solo se orquesta: las reglas viven
en ``domain.cuantificacion.zonas_de_losa``. Lo que devuelve ``resolver_muro`` es una sugerencia para mostrar: no cambia ningún
trazo, enlace ni cantidad guardados.
"""

from __future__ import annotations

import math
from decimal import Decimal
from itertools import pairwise
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    PlanoNoEncontrado,
    TrazoNoEncontrado,
)
from obractrl.application.puertos.cuantificacion import RepositorioTrazos
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.application.puertos.zonas_de_losa import RepositorioZonasDeLosa
from obractrl.domain.cuantificacion.losa_inclinada import (
    ErrorDeLosaInclinada,
    LosaCuatroAguas,
    LosaInclinada,
    resolver_inclinacion,
)
from obractrl.domain.cuantificacion.zonas_de_losa import (
    ESPESOR_MAXIMO_M,
    ErrorDeZonaDeLosa,
    LosaEnPlano,
    Poligono,
    PuntoDeNivelExterior,
    ZonaDeLosa,
    resolver_muro,
    tramos_para_conversion,
    uso_de_losa_del_nivel,
    validar_zona,
)

__all__ = ["GestionarZonasDeLosa", "ZonaDeLosaNoEncontrada"]


class ZonaDeLosaNoEncontrada(LookupError):
    """La zona no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


def _zona_de_dominio(z: dict[str, Any]) -> ZonaDeLosa:
    """Solo para un nivel con altura: un nivel sin altura no tiene techo (azotea, cimentación) y no da altura, cara ni enrase al muro."""
    return ZonaDeLosa(
        id=str(z["id"]), nombre=z["nombre"], altura_libre_m=Decimal(str(z["altura_libre_m"])),
        espesor_m=Decimal(str(z["espesor_m"])) if z["espesor_m"] is not None else None,
        cota_piso_m=Decimal(str(z["cota_piso_m"])), nivel=z.get("nivel"),
        arranca_en=tuple(str(a) for a in z["arranca_en"]) if z.get("arranca_en") else None,
    )


def _cotas_de_la_losa(z: dict[str, Any]) -> tuple[Decimal | None, Decimal | None]:
    """Las cotas bajo y alta de la losa de la zona; un vacío sin altura libre ni espesor (no los exige) no tiene losa que cotar."""
    if z["altura_libre_m"] is None or z["espesor_m"] is None:
        return None, None  # sin altura no hay techo; sin espesor, no se sabe la cota de arriba
    dom = _zona_de_dominio(z)
    return dom.cota_inferior_m, dom.cota_superior_m


def _poligonos(geojson: dict[str, Any], escala: float) -> tuple[Poligono, ...]:
    def anillo(puntos: list[list[float]]) -> tuple[tuple[float, float], ...]:
        return tuple((float(p[0]) * escala, float(p[1]) * escala) for p in puntos)

    if geojson["type"] == "Polygon":
        return (tuple(anillo(a) for a in geojson["coordinates"]),)
    if geojson["type"] == "MultiPolygon":
        return tuple(tuple(anillo(a) for a in poli) for poli in geojson["coordinates"])
    return ()


def inclinacion_de_la_zona(zona: dict[str, Any], losas: list[dict[str, Any]], escala: float) -> LosaInclinada | LosaCuatroAguas | None:
    """La losa inclinada de una zona resuelta contra TODOS sus polígonos (un solo plano para la zona); ``None`` si la zona es plana, es un vacío o aún no tiene polígonos.
    Levanta ``ErrorDeLosaInclinada`` si lo capturado ya no cabe en la geometría (una cumbrera que quedó fuera de la losa)."""
    if not zona.get("inclinacion") or zona.get("sin_losa"):
        return None
    poligonos = [p for lo in losas if lo["zona_id"] == zona["id"] for p in _poligonos(lo["geojson"], escala)]
    if not poligonos:
        return None
    return resolver_inclinacion(zona["inclinacion"], poligonos)


def _faldones(inc: LosaInclinada | LosaCuatroAguas | None, zona: dict[str, Any]) -> list[dict[str, Any]]:
    """Los faldones para mostrar: de dónde a dónde (m desde el borde de arranque, o del alero a lo más alto del faldón a cuatro aguas), su altura libre en cada extremo y su pendiente y ángulo."""
    return [] if inc is None else inc.resumen_de_faldones()


CONSERVAR_INCLINACION: Any = object()
"""Al cambiar una zona, si la petición no trae ``inclinacion`` la zona conserva la suya (un cliente que no conoce las losas inclinadas no la aplana); ``None`` la deja plana."""


class GestionarZonasDeLosa:
    def __init__(self, *, zonas: RepositorioZonasDeLosa, trazos: RepositorioTrazos, uow: UnidadDeTrabajo, tomas: Any | None = None) -> None:
        self._zonas = zonas
        self._trazos = trazos
        self._uow = uow
        # Lo que da a fachada o a interior sale de las losas: al cambiarlas se rehacen las tomas de la obra.
        self._tomas = tomas

    async def _rehacer_la_obra(self, obra_id: Any) -> None:
        """Dentro de la transacción de quien llama."""
        if self._tomas is not None and obra_id is not None:
            await self._tomas.de_la_obra(UUID(str(obra_id)))

    async def _obra_de_la_zona(self, zona: dict[str, Any]) -> Any:
        nivel = await self._zonas.nivel_de_obra(UUID(str(zona["nivel_de_obra_id"])))
        return nivel["obra_id"] if nivel is not None else None

    # ── Lectura ─────────────────────────────────────────────────────────────────────────────────────────

    async def del_plano(self, plano_id: UUID) -> dict[str, Any]:
        plano = await self._zonas.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        zonas = await self._zonas.zonas(plano_id)
        losas = await self._zonas.losas(plano_id)
        escala = float(plano["escala_m_por_unidad"]) if plano["escala_m_por_unidad"] is not None else 1.0
        por_zona: dict[Any, list[dict[str, Any]]] = {}
        for losa in losas:
            por_zona.setdefault(losa["zona_id"], []).append(losa)
        salida = []
        for z in zonas:
            inferior, superior = _cotas_de_la_losa(z)
            aviso: str | None = None
            try:
                faldones = _faldones(inclinacion_de_la_zona(z, losas, escala), z)
            except ErrorDeLosaInclinada as e:
                faldones, aviso = [], str(e)
            salida.append(
                {
                    **z,
                    "faldones": faldones,
                    "aviso_de_inclinacion": aviso,
                    "cota_inferior_m": inferior,
                    "cota_superior_m": superior,
                    "losas": [
                        {
                            "trazo_id": lo["id"],
                            "espesor_propio_m": lo["espesor_propio_m"],
                            "espesor_m": lo["espesor_propio_m"] if lo["espesor_propio_m"] is not None else z["espesor_m"],
                        }
                        for lo in por_zona.get(z["id"], [])
                    ],
                }
            )
        puntos = await self._zonas.puntos_de_nivel(plano_id)
        return {
            "plano_id": plano_id,
            "nivel_de_obra_id": plano.get("nivel_de_obra_id"),
            "escala_definida": plano["escala_m_por_unidad"] is not None,
            "zonas": salida,
            "puntos_de_nivel": [
                {"trazo_id": p["id"], "cota_m": p["cota_m"], "rotulo": p["rotulo"]} for p in puntos
            ],
        }

    async def una_zona(self, zona_id: UUID) -> dict[str, Any]:
        """La zona con sus losas y cotas, tal como la lista la devuelve. Un nivel sin hoja (aún sin plano) no tiene polígonos: se devuelve sin losas, en vez de buscar su plano."""
        z = await self._zona_existente(zona_id)
        if z["plano_id"] is not None:
            del_plano = await self.del_plano(z["plano_id"])
            return next(x for x in del_plano["zonas"] if x["id"] == z["id"])
        inferior, superior = _cotas_de_la_losa(z)
        return {**z, "faldones": [], "aviso_de_inclinacion": None, "cota_inferior_m": inferior, "cota_superior_m": superior, "losas": []}

    async def _zona_existente(self, zona_id: UUID) -> dict[str, Any]:
        z = await self._zonas.zona(zona_id)
        if z is None:
            raise ZonaDeLosaNoEncontrada(f"La zona de losa {zona_id} no existe o no está en tu alcance.")
        return z

    # ── Escritura (Control de obra) ─────────────────────────────────────────────────────────────────────

    async def _exigir_cotas_resueltas(self, nivel_de_obra_id: UUID, datos: dict[str, Any]) -> dict[str, Any]:
        """La zona hereda del nivel lo que no ajusta: si ni ella ni el nivel traen la altura libre o el espesor, no se puede calcular y se dice cuál falta.
        Un vacío (zona sin losa) no es losa y no exige cotas."""
        nivel = await self._zonas.nivel_de_obra(nivel_de_obra_id)
        if nivel is None:
            raise ErrorDeZonaDeLosa("El nivel de la hoja no existe o no está en tu alcance.")
        if datos.get("sin_losa"):
            return nivel
        libre = datos["altura_libre_m"]
        if libre is None and nivel["altura_entrepiso_m"] is not None and nivel["espesor_losa_m"] is not None:
            libre = Decimal(str(nivel["altura_entrepiso_m"])) - Decimal(str(nivel["espesor_losa_m"]))
        if libre is None:
            raise ErrorDeZonaDeLosa(
                "La zona no tiene altura libre: el nivel no trae su altura de entrepiso y el espesor de su losa. Captúralos en el nivel o ajusta la altura libre de la zona."
            )
        if datos["espesor_m"] is None and nivel["espesor_losa_m"] is None:
            raise ErrorDeZonaDeLosa("La zona no tiene espesor de losa: el nivel no lo trae. Captúralo en el nivel o ajusta el espesor de la zona.")
        return nivel

    async def crear(
        self, plano_id: UUID, *, nombre: str, altura_libre_m: Any = None, espesor_m: Any = None, cota_piso_m: Any = None,
        tipo_de_losa: str | None = None, uso_de_losa: str | None = None, sin_losa: bool | None = None, inclinacion: dict[str, Any] | None = None,
        autor_id: UUID,
    ) -> dict[str, Any]:
        """Crea una zona en el nivel de la hoja (la zona es subdivisión del nivel): lo que no ajusta lo hereda de él. Una hoja sin nivel no puede tener zonas."""
        plano = await self._zonas.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        if plano.get("nivel_de_obra_id") is None:
            raise ErrorDeZonaDeLosa("La hoja no tiene nivel: asígnale uno en Planos antes de crear zonas (la zona es una subdivisión del nivel).")
        datos = validar_zona(
            nombre=nombre, altura_libre_m=altura_libre_m, espesor_m=espesor_m, cota_piso_m=cota_piso_m,
            tipo_de_losa=tipo_de_losa, uso_de_losa=uso_de_losa, sin_losa=bool(sin_losa), inclinacion=inclinacion,
        )
        nivel = await self._exigir_cotas_resueltas(UUID(str(plano["nivel_de_obra_id"])), datos)
        if datos["uso_de_losa"] is None:
            datos["uso_de_losa"] = uso_de_losa_del_nivel(nivel["tipo"])
        async with self._uow:
            nueva = await self._zonas.crear(plano_id=plano_id, nivel_de_obra_id=UUID(str(plano["nivel_de_obra_id"])), datos=datos, autor_id=autor_id)
            await self._uow.commit()
        return await self._zona_existente(nueva)

    async def cambiar(
        self, zona_id: UUID, *, nombre: str, altura_libre_m: Any = None, espesor_m: Any = None, cota_piso_m: Any = None,
        tipo_de_losa: str | None = None, uso_de_losa: str | None = None, sin_losa: bool | None = None,
        inclinacion: Any = CONSERVAR_INCLINACION,
    ) -> dict[str, Any]:
        """Cambia el nombre y los ajustes de la zona (los tres campos viajan completos: `null` = la cota del nivel). La zona no cambia de nivel."""
        zona = await self._zona_existente(zona_id)
        datos = validar_zona(
            nombre=nombre, altura_libre_m=altura_libre_m, espesor_m=espesor_m, cota_piso_m=cota_piso_m,
            tipo_de_losa=tipo_de_losa, uso_de_losa=uso_de_losa, sin_losa=bool(zona["sin_losa"]) if sin_losa is None else sin_losa,
            inclinacion=zona["inclinacion"] if inclinacion is CONSERVAR_INCLINACION else inclinacion,
        )
        if datos["inclinacion"] is not None:
            # Si la zona ya tiene polígonos, lo capturado tiene que caber en ellos (p. ej. una cumbrera dentro de la losa).
            plano = await self._zonas.plano(zona["plano_id"]) if zona["plano_id"] else None
            escala = float(plano["escala_m_por_unidad"]) if plano and plano["escala_m_por_unidad"] is not None else 1.0
            if zona["plano_id"]:
                inclinacion_de_la_zona({**zona, "inclinacion": datos["inclinacion"], "sin_losa": False}, await self._zonas.losas(zona["plano_id"]), escala)
        if datos["sin_losa"] and not zona["sin_losa"] and await self._zonas.cuantos_elementos(zona_id):
            raise ErrorDeZonaDeLosa(
                f"La zona «{zona['nombre']}» ya tiene elementos de losa (trabes, nervaduras): quítalos antes de marcarla sin losa."
            )
        await self._exigir_cotas_resueltas(UUID(str(zona["nivel_de_obra_id"])), datos)
        obra = await self._obra_de_la_zona(zona)
        async with self._uow:
            await self._zonas.actualizar(zona_id, datos)
            await self._rehacer_la_obra(obra)
            await self._uow.commit()
        return await self._zona_existente(zona_id)

    async def eliminar(self, zona_id: UUID) -> None:
        obra = await self._obra_de_la_zona(await self._zona_existente(zona_id))
        async with self._uow:
            await self._zonas.eliminar(zona_id)
            await self._rehacer_la_obra(obra)
            await self._uow.commit()

    async def fijar_losa(self, trazo_id: UUID, *, zona_id: UUID | None, espesor_m: Decimal | None) -> dict[str, Any]:
        """Da (o quita, con ``zona_id`` nulo) el rol de losa de una zona a un polígono. ``espesor_m`` lo vuelve subzona."""
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if zona_id is None:
            espesor_m = None
        else:
            if trazo["tipo"] not in ("POLYGON", "MULTIPOLYGON") or trazo["hueco_de"] is not None:
                raise ErrorDeZonaDeLosa("Solo un polígono (no un hueco) puede ser una losa: dibuja el área de la losa.")
            zona = await self._zona_existente(zona_id)
            if zona["plano_id"] is None:
                # El nivel nació sin hoja (0214): la primera losa que se dibuja le da la suya, si es de su planta.
                hoja = await self._zonas.plano(trazo["plano_id"])
                if hoja is None or str(hoja.get("nivel_de_obra_id") or "") != str(zona["nivel_de_obra_id"]):
                    raise ErrorDeZonaDeLosa("La hoja no es de la planta de este nivel.")
                async with self._uow:
                    await self._zonas.fijar_hoja(zona_id, trazo["plano_id"])
                    await self._uow.commit()
            elif zona["plano_id"] != trazo["plano_id"]:
                raise ErrorDeZonaDeLosa("La zona es de otro plano.")
            if espesor_m is not None and not 0 < espesor_m <= ESPESOR_MAXIMO_M:
                raise ErrorDeZonaDeLosa(f"El espesor de la subzona va de más de 0 a {ESPESOR_MAXIMO_M} m.")
        hoja = await self._zonas.plano(trazo["plano_id"])
        async with self._uow:
            await self._zonas.fijar_losa(trazo_id, zona_id, espesor_m)
            await self._rehacer_la_obra(hoja["obra_id"] if hoja is not None else None)
            await self._uow.commit()
        return {"trazo_id": trazo_id, "zona_id": zona_id, "espesor_propio_m": espesor_m}

    async def fijar_nivel_exterior(self, trazo_id: UUID, *, cota_m: Decimal | None, rotulo: str | None) -> dict[str, Any]:
        """Marca (o quita, con ``cota_m`` nulo) un punto como punto de nivel exterior con su cota y su rótulo."""
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        limpio = (rotulo or "").strip() or None
        if cota_m is None:
            limpio = None
        else:
            if trazo["tipo"] != "POINT" or trazo["hueco_de"] is not None:
                raise ErrorDeZonaDeLosa("Solo un punto puede ser un punto de nivel exterior.")
            if not cota_m.is_finite() or not -30 <= cota_m <= 100:
                raise ErrorDeZonaDeLosa("La cota del punto de nivel va de -30 a 100 m (relativa al piso terminado de PB = 0).")
            if limpio is not None and len(limpio) > 60:
                raise ErrorDeZonaDeLosa("El rótulo va de 1 a 60 caracteres.")
            cota_m = cota_m.quantize(Decimal("0.001"))
        async with self._uow:
            await self._zonas.fijar_nivel_exterior(trazo_id, cota_m, limpio)
            hoja = await self._zonas.plano(trazo["plano_id"])
            await self._rehacer_la_obra(hoja["obra_id"] if hoja is not None else None)
            await self._uow.commit()
        return {"trazo_id": trazo_id, "cota_m": cota_m, "rotulo": limpio}

    # ── Resolución de un muro ───────────────────────────────────────────────────────────────────────────

    async def resolver_muro(self, trazo_id: UUID) -> dict[str, Any]:
        """Qué zona, altura, enrase y cara aplicarían a este muro. Solo muestra: no cambia nada guardado (Q1)."""
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if trazo["tipo"] != "LINESTRING":
            raise ErrorDeZonaDeLosa("Las zonas de losa se resuelven sobre una línea (un muro).")
        plano_id = trazo["plano_id"]
        plano = await self._zonas.plano(plano_id)
        escala_definida = plano is not None and plano["escala_m_por_unidad"] is not None
        escala = float(plano["escala_m_por_unidad"]) if escala_definida and plano else 1.0
        linea = tuple((float(p[0]) * escala, float(p[1]) * escala) for p in trazo["geojson"]["coordinates"])

        zonas_filas = [z for z in await self._zonas.zonas(plano_id) if not z.get("sin_losa")]  # un vacío no es losa: no da altura ni cara al muro
        zonas = [_zona_de_dominio(z) for z in zonas_filas if z["altura_libre_m"] is not None]
        todas_las_losas = await self._zonas.losas(plano_id)
        inclinaciones = {str(z["id"]): inc for z in zonas_filas if (inc := inclinacion_de_la_zona(z, todas_las_losas, escala)) is not None}
        losas = [
            LosaEnPlano(
                id=str(lo["id"]), zona_id=str(lo["zona_id"]), poligonos=_poligonos(lo["geojson"], escala),
                espesor_m=Decimal(str(lo["espesor_propio_m"])) if lo["espesor_propio_m"] is not None else None,
            )
            for lo in todas_las_losas
            if not lo["sin_losa"]
        ]
        puntos = [
            PuntoDeNivelExterior(
                id=str(p["id"]), x=float(p["x"]) * escala, y=float(p["y"]) * escala, cota_m=Decimal(str(p["cota_m"])), rotulo=p["rotulo"]
            )
            for p in await self._zonas.puntos_de_nivel(plano_id)
        ]

        muro = await self._trazos.muro_de_trazo(trazo_id)
        partes = muro.get("partes")
        if partes:
            explicita: Decimal | None = max(Decimal(str(p["hasta_m"])) for p in partes)
        elif muro.get("altura_m") is not None:
            explicita = Decimal(str(muro["altura_m"]))
        else:
            explicita = None
        base, origen_de_base = await self._trazos.altura_base_con_origen(trazo_id)
        guardada = await self._trazos.altura_de_la_conversion(trazo_id)

        r = resolver_muro(
            linea, zonas=zonas, losas=losas, puntos_de_nivel=puntos, altura_explicita_m=explicita, altura_base_m=base,
            origen_de_base=origen_de_base,
            grosor_m=float(trazo["grosor_m"]) if trazo["grosor_m"] is not None else None,
            inclinaciones=inclinaciones,
        )
        # Cada vano cae en el tramo donde está su centro (`posicion_m`, sobre el eje); sin posición, en el primero.
        largo = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(linea))
        vanos_por_tramo: list[list[dict[str, Any]]] = [[] for _ in r.tramos]
        for v in await self._trazos.vanos_de_trazo(trazo_id):
            pos = min(max(float(v["posicion_m"] or 0), 0.0), max(largo - 1e-6, 0.0))
            for i, t in enumerate(r.tramos):
                if float(t.desde_m) - 1e-6 <= pos < float(t.hasta_m) - 1e-6:
                    vanos_por_tramo[i].append({"vano_id": v["id"], "clave": v["clave"], "tipo": v["tipo"], "posicion_m": v["posicion_m"]})
                    break
        return {
            "trazo_id": trazo_id,
            "escala_definida": escala_definida,
            "altura_explicita_m": explicita,
            "altura_base_m": base,
            "altura_guardada_m": guardada,
            "resolucion": r,
            "vanos_por_tramo": vanos_por_tramo,
            "tramos_de_conversion": tramos_para_conversion(r) if r.con_zona else [],
        }

    async def tramos_del_muro_nuevo(self, trazo_id: UUID) -> list[dict[str, Any]] | None:
        """Los tramos lógicos con los que nace un muro NUEVO que cae bajo alguna zona de losa; `None` si el trazo no es una línea o no
        toca ninguna zona (entonces nace con la altura estándar). La altura explícita del trazo no cuenta: aún no tiene."""
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None or trazo["tipo"] != "LINESTRING" or not await self._zonas.zonas(trazo["plano_id"]):
            return None
        datos = await self.resolver_muro(trazo_id)
        r = datos["resolucion"]
        return tramos_para_conversion(r) if r.con_zona else None
