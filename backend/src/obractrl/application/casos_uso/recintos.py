"""Recintos detectados, línea divisoria y contorno de los espacios (fase 2.4, D-659 §7).

La PROPUESTA no se guarda: es la detección del dominio (`domain.cuantificacion.recintos`) sobre la red de la hoja. Lo que se guarda es lo CONFIRMADO (un espacio con su contorno).
`SincronizarRecintos` rehace, tras cada cambio de la red, el contorno de los confirmados (conservan nombre, tipo y ajustes) y las caras de los tramos. Nada de esto escribe
cantidades: las cantidades siguen saliendo solo de la función de aportes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.cuantificar import PlanoNoEncontrado
from obractrl.application.casos_uso.espacios import EspacioNoEncontrado
from obractrl.application.puertos.recintos import RepositorioRecintos
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.espacios import (
    TIPOS_DE_ESPACIO,
    ErrorDeEspacio,
    validar_que_edita,
)
from obractrl.domain.cuantificacion.geometria_plana import Punto, area_con_signo
from obractrl.domain.cuantificacion.recintos import (
    TOLERANCIA_DE_ENGANCHE_M,
    Confirmado,
    Deteccion,
    ErrorDeRecintos,
    Recinto,
    Segmento,
    detectar_recintos,
    nombre_por_tipo,
    nombre_unico,
    proponer_nombre,
    reconocer,
)
from obractrl.domain.cuantificacion.subzonas_de_espacio import ErrorDeSubzona

__all__ = [
    "DivisoriaNoEncontrada",
    "GestionarRecintos",
    "NoEncontradoDeRecintos",
    "PuntoDeDivisoria",
    "RecintoNoEncontrado",
    "SincronizarRecintos",
    "SubzonaNoEncontrada",
    "wkt_poligono",
]


class NoEncontradoDeRecintos(LookupError):
    """Un recinto, línea divisoria o subzona que no existe o salió del alcance (RLS: indistinguibles a propósito)."""


class RecintoNoEncontrado(NoEncontradoDeRecintos):
    pass


class DivisoriaNoEncontrada(NoEncontradoDeRecintos):
    pass


class SubzonaNoEncontrada(NoEncontradoDeRecintos):
    pass


def wkt_poligono(exterior: Sequence[Punto], huecos: Sequence[Sequence[Punto]] = ()) -> str | None:
    """`POLYGON((…),(…))` del exterior y sus huecos, o `None` si el exterior no es un polígono."""
    if len(exterior) < 3:
        return None

    def anillo(a: Sequence[Punto]) -> str:
        cerrado = [*a, a[0]]
        return "(" + ", ".join(f"{x!r} {y!r}" for x, y in cerrado) + ")"

    return "POLYGON(" + ", ".join([anillo(exterior), *(anillo(h) for h in huecos if len(h) >= 3)]) + ")"


def _escala(plano: dict[str, Any]) -> float:
    e = plano.get("escala_m_por_unidad")
    return float(e) if e is not None else 1.0


def _segmentos(datos: dict[str, list[dict[str, Any]]]) -> list[Segmento]:
    tramos = [
        Segmento(str(t["trazo_id"]), (float(t["ax"]), float(t["ay"])), (float(t["bx"]), float(t["by"])), float(t["grosor_m"]), str(t["alineacion"] or "centro"))
        for t in datos["tramos"]
    ]
    divisorias = [
        Segmento(str(d["id"]), (float(d["x1"]), float(d["y1"])), (float(d["x2"]), float(d["y2"])), 0.0, "centro", divisoria=True) for d in datos["divisorias"]
    ]
    return [*tramos, *divisorias]


def _datos_de_contorno(r: Recinto) -> dict[str, Any]:
    return {
        "firma": r.firma, "ejes": wkt_poligono(r.contorno, r.huecos), "pano": wkt_poligono(r.contorno_pano, r.huecos_pano),
        "punto": f"POINT({r.punto_interior[0]!r} {r.punto_interior[1]!r})", "area_ejes_m2": r.area_ejes_m2, "area_pano_m2": r.area_pano_m2,
    }


@dataclass
class ResultadoDeSincronizacion:
    actualizados: int = 0
    abiertos: int = 0
    caras_cambiadas: int = 0


class SincronizarRecintos:
    """Rehace los espacios confirmados y las caras de la hoja contra la red de ahora. No hace nada si la hoja no tiene confirmados ni caras."""

    def __init__(self, *, recintos: RepositorioRecintos) -> None:
        self._recintos = recintos

    async def detectar(self, plano_id: UUID, version_plano: int) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]], Deteccion]:
        plano = await self._recintos.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        datos = await self._recintos.segmentos(plano_id, version_plano)
        return plano, datos, detectar_recintos(_segmentos(datos), _escala(plano))

    async def al_calibrar(self, plano_id: UUID) -> None:
        """La escala de la hoja cambió: los m² guardados de sus espacios y subzonas se vuelven a medir. Dentro de la transacción de quien llama."""
        for version in await self._recintos.versiones_con_cuartos(plano_id):
            await self(plano_id, version)
        await self._recintos.reescalar_lo_dibujado(plano_id)

    async def __call__(self, plano_id: UUID, version_plano: int) -> ResultadoDeSincronizacion:
        resultado = ResultadoDeSincronizacion()
        confirmados = await self._recintos.confirmados(plano_id, version_plano)
        if not confirmados and not await self._recintos.hay_caras(plano_id, version_plano):
            return resultado
        _, datos, deteccion = await self.detectar(plano_id, version_plano)
        conocidos = [
            Confirmado(
                str(c["id"]), c["firma_recinto"], (float(c["x"]), float(c["y"])) if c["x"] is not None and c["y"] is not None else None,
                float(c["area_pano_m2"] or c["area_m2"] or 0),
            )
            for c in confirmados
        ]
        encontrados = reconocer(deteccion.recintos, conocidos)
        espacio_de_firma: dict[str, UUID] = {}
        for c in confirmados:
            r = encontrados[str(c["id"])]
            if r is None:
                await self._recintos.fijar_recinto(c["id"], ejes=None, pano=None, punto=None, area_ejes_m2=None, area_pano_m2=None, firma=None, cerrado=False)
                resultado.abiertos += 1
                continue
            d = _datos_de_contorno(r)
            await self._recintos.fijar_recinto(
                c["id"], ejes=d["ejes"], pano=d["pano"], punto=d["punto"], area_ejes_m2=r.area_ejes_m2, area_pano_m2=r.area_pano_m2, firma=r.firma, cerrado=True
            )
            espacio_de_firma[r.firma] = UUID(str(c["id"]))
            resultado.actualizados += 1
        caras = deteccion.caras()
        deseadas: dict[UUID, tuple[UUID | None, UUID | None]] = {}
        for t in datos["tramos"]:
            lados = caras.get(str(t["trazo_id"]), {})
            deseadas[UUID(str(t["trazo_id"]))] = (espacio_de_firma.get(lados.get("izq", "")), espacio_de_firma.get(lados.get("der", "")))
        resultado.caras_cambiadas = await self._recintos.fijar_caras(plano_id, version_plano, deseadas)
        return resultado


@dataclass(frozen=True, slots=True)
class PuntoDeDivisoria:
    """Un extremo de la línea divisoria: un nodo de la red (`nodo_id`) o un punto del plano `(x, y)`."""

    nodo_id: UUID | None = None
    x: float | None = None
    y: float | None = None


def _proyectar(p: Punto, a: Punto, b: Punto) -> tuple[float, Punto]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2, 0.0), 1.0)
    q = (a[0] + t * dx, a[1] + t * dy)
    return math.hypot(p[0] - q[0], p[1] - q[1]), q


class GestionarRecintos:
    def __init__(self, *, recintos: RepositorioRecintos, sincronizar: SincronizarRecintos, uow: UnidadDeTrabajo, tomas: Any | None = None) -> None:
        self._recintos = recintos
        self._sincronizar = sincronizar
        self._uow = uow
        # Un cuarto dice qué acabado lleva cada cara de sus muros: lo que cambia aquí se rehace en las partidas dentro de la misma transacción.
        self._tomas = tomas

    async def _rehacer_la_obra(self, obra_id: Any) -> None:
        if self._tomas is not None:
            await self._tomas.de_la_obra(UUID(str(obra_id)))

    # ── Propuestas ──────────────────────────────────────────────────────────────────────────────────────

    async def _vista(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        plano, datos, deteccion = await self._sincronizar.detectar(plano_id, version_plano)
        confirmados = await self._recintos.confirmados(plano_id, version_plano)
        encontrados = reconocer(
            deteccion.recintos,
            [
                Confirmado(
                    str(c["id"]), c["firma_recinto"], (float(c["x"]), float(c["y"])) if c["x"] is not None else None, float(c["area_pano_m2"] or c["area_m2"] or 0)
                )
                for c in confirmados
            ],
        )
        por_firma = {r.firma: c for c in confirmados if (r := encontrados[str(c["id"])]) is not None}
        notas = [(float(n["x"]), float(n["y"]), str(n["texto"])) for n in await self._recintos.notas(plano_id, version_plano)]
        descartadas = set(await self._recintos.descartados(plano_id, version_plano))
        recintos = []
        descartados = []
        for r in deteccion.recintos:
            c = por_firma.get(r.firma)
            if c is None and r.firma in descartadas:
                descartados.append({"firma": r.firma, "contorno_pano": r.contorno_pano, "area_pano_m2": r.area_pano_m2, "area_ejes_m2": r.area_ejes_m2, "centroide": r.centroide})
                continue
            nombre, tipo = proponer_nombre(r, notas)
            recintos.append(
                {
                    "firma": r.firma, "contorno": r.contorno, "huecos": r.huecos, "contorno_pano": r.contorno_pano, "huecos_pano": r.huecos_pano,
                    "area_ejes_m2": r.area_ejes_m2, "area_pano_m2": r.area_pano_m2, "centroide": r.centroide, "punto_interior": r.punto_interior,
                    "segmentos": list(r.segmentos), "nombre_propuesto": nombre, "tipo_propuesto": tipo,
                    "bordes": [{"trazo_id": b.segmento_id, "lado": b.lado, "largo_m": b.largo_m} for b in r.bordes],
                    "estado": "confirmado" if c else "propuesto", "espacio_id": c["id"] if c else None, "espacio_nombre": c["nombre"] if c else None,
                }
            )
        abiertos = [{"espacio_id": c["id"], "nombre": c["nombre"], "tipo": c["tipo"]} for c in confirmados if encontrados[str(c["id"])] is None]
        caras_firma = deteccion.caras()
        espacio_de_firma = {k: v["id"] for k, v in por_firma.items()}
        caras = []
        for t in datos["tramos"]:
            lados = caras_firma.get(str(t["trazo_id"]), {})
            caras.append(
                {
                    "trazo_id": t["trazo_id"], "recinto_izq": lados.get("izq"), "recinto_der": lados.get("der"),
                    "espacio_izq_id": espacio_de_firma.get(lados.get("izq", "")), "espacio_der_id": espacio_de_firma.get(lados.get("der", "")),
                }
            )
        return {"plano_id": plano_id, "version_plano": version_plano, "escala_m_por_unidad": _escala(plano), "recintos": recintos, "abiertos": abiertos, "caras": caras, "descartados": descartados}

    async def propuestas(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        return await self._vista(plano_id, version_plano)

    async def confirmar(
        self, plano_id: UUID, version_plano: int, firma: str, *, rol: str, autor_id: UUID, nombre: str | None, tipo: str | None, espacio_id: UUID | None
    ) -> dict[str, Any]:
        """Confirma un recinto propuesto: crea el espacio con el nombre del plano (o el que se da, o el del tipo elegido) o lo liga a un espacio existente sin contorno."""
        validar_que_edita(rol)
        plano, _, deteccion = await self._sincronizar.detectar(plano_id, version_plano)
        recinto = next((r for r in deteccion.recintos if r.firma == firma), None)
        if recinto is None:
            raise RecintoNoEncontrado("Ese recinto ya no existe: la red de muros cambió. Vuelve a pedir las propuestas.")
        vista = await self._vista(plano_id, version_plano)
        ya = next(r for r in vista["recintos"] if r["firma"] == firma)
        if ya["estado"] == "confirmado":
            raise ErrorDeRecintos(f"Ese recinto ya está confirmado como «{ya['espacio_nombre']}».")
        obra_id = UUID(str(plano["obra_id"]))
        datos = _datos_de_contorno(recinto)
        async with self._uow:
            if espacio_id is not None:
                e = await self._recintos.espacio(espacio_id)
                if e is None or UUID(str(e["obra_id"])) != obra_id:
                    raise EspacioNoEncontrado(f"El espacio {espacio_id} no existe o no está en tu alcance.")
                if e["contorno_origen"] != "manual":
                    raise ErrorDeEspacio("Ese espacio ya tiene contorno: quítaselo antes de ligarlo a otro recinto.")
                await self._recintos.vincular_espacio_a_recinto(
                    espacio_id, datos | {"plano_id": plano_id, "version_plano": version_plano}
                )
                nuevo = espacio_id
            else:
                t = tipo or ya["tipo_propuesto"] or "otro"
                validos = await self._recintos.claves_de_tipos() or list(TIPOS_DE_ESPACIO)
                if t not in validos:
                    raise ErrorDeEspacio(f"El tipo de espacio debe ser uno de: {', '.join(validos)}.")
                if nombre is not None and nombre.strip():
                    n = " ".join(nombre.split())
                else:
                    n = nombre_unico(ya["nombre_propuesto"] or nombre_por_tipo(t), await self._recintos.nombres_de_espacios(obra_id))
                if not 1 <= len(n) <= 60:
                    raise ErrorDeEspacio("El nombre del espacio va de 1 a 60 caracteres.")
                nuevo = await self._recintos.crear_espacio_de_recinto(
                    obra_id=obra_id,
                    datos=datos | {"nombre": n, "tipo": t, "nivel_id": plano.get("nivel_id"), "plano_id": plano_id, "version_plano": version_plano},
                    autor_id=autor_id,
                )
            await self._sincronizar(plano_id, version_plano)
            await self._rehacer_la_obra(obra_id)
            await self._uow.commit()
        vista = await self._vista(plano_id, version_plano)
        return next(r for r in vista["recintos"] if r["espacio_id"] == nuevo)

    async def descartar(self, plano_id: UUID, version_plano: int, firma: str, *, rol: str, autor_id: UUID) -> dict[str, Any]:
        """Descarta la propuesta de un recinto que no es un espacio (ducto, cubo, patinillo): deja de salir. Un recinto ya confirmado no se descarta."""
        validar_que_edita(rol)
        _, _, deteccion = await self._sincronizar.detectar(plano_id, version_plano)
        if not any(r.firma == firma for r in deteccion.recintos):
            raise RecintoNoEncontrado("Ese recinto ya no existe: la red de muros cambió. Vuelve a pedir las propuestas.")
        vista = await self._vista(plano_id, version_plano)
        ya = next((r for r in vista["recintos"] if r["firma"] == firma), None)
        if ya is not None and ya["estado"] == "confirmado":
            raise ErrorDeRecintos(f"Ese recinto ya está confirmado como «{ya['espacio_nombre']}»: quítale el contorno al espacio en lugar de descartarlo.")
        async with self._uow:
            await self._recintos.descartar(plano_id, version_plano, firma, autor_id=autor_id)
            await self._uow.commit()
        return await self._vista(plano_id, version_plano)

    async def recuperar(self, plano_id: UUID, version_plano: int, firma: str, *, rol: str) -> dict[str, Any]:
        """Vuelve a proponer un recinto descartado."""
        validar_que_edita(rol)
        async with self._uow:
            if not await self._recintos.recuperar(plano_id, version_plano, firma):
                raise RecintoNoEncontrado("Ese recinto no estaba descartado.")
            await self._uow.commit()
        return await self._vista(plano_id, version_plano)

    # ── Línea divisoria ─────────────────────────────────────────────────────────────────────────────────

    async def divisorias(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        plano = await self._recintos.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        datos = await self._recintos.segmentos(plano_id, version_plano)
        tol = TOLERANCIA_DE_ENGANCHE_M / _escala(plano)
        return [self._con_extremos_sueltos(d, datos["tramos"], datos["nodos"], tol) for d in datos["divisorias"]]

    @staticmethod
    def _con_extremos_sueltos(d: dict[str, Any], tramos: list[dict[str, Any]], nodos: list[dict[str, Any]], tol: float) -> dict[str, Any]:
        """Marca los extremos de la línea que perdieron su nodo (se quitó el muro al que se enganchaba) y ya no tocan ningún muro: la línea sigue ahí pero no cierra nada."""

        def suelto(nodo_id: Any, x: float, y: float) -> bool:
            if nodo_id is not None:
                return False
            if any(math.hypot(float(n["x"]) - x, float(n["y"]) - y) <= tol for n in nodos):
                return False
            return not any(
                _proyectar((x, y), (float(t["ax"]), float(t["ay"])), (float(t["bx"]), float(t["by"])))[0] <= 2 * tol for t in tramos
            )

        return d | {
            "extremo_ini_suelto": suelto(d["nodo_ini_id"], float(d["x1"]), float(d["y1"])),
            "extremo_fin_suelto": suelto(d["nodo_fin_id"], float(d["x2"]), float(d["y2"])),
        }

    async def _extremo(self, plano_id: UUID, version: int, p: PuntoDeDivisoria, escala: float, tramos: list[dict[str, Any]]) -> tuple[float, float, UUID | None]:
        datos = await self._recintos.segmentos(plano_id, version)
        if p.nodo_id is not None:
            n = next((n for n in datos["nodos"] if str(n["id"]) == str(p.nodo_id)), None)
            if n is None:
                raise ErrorDeRecintos("Ese nodo no existe en esta hoja y versión del plano.")
            return float(n["x"]), float(n["y"]), UUID(str(n["id"]))
        if p.x is None or p.y is None or not (math.isfinite(p.x) and math.isfinite(p.y)):
            raise ErrorDeRecintos("Un extremo de la línea divisoria es un nodo o un punto del plano.")
        tol = TOLERANCIA_DE_ENGANCHE_M / escala
        cercano = await self._recintos.nodo_cercano(plano_id, version, p.x, p.y, tol)
        if cercano is not None:
            return float(cercano["x"]), float(cercano["y"]), UUID(str(cercano["id"]))
        # Si cae a 10 cm o menos de un muro, se pega a su eje (así cierra el recinto aunque el clic no sea exacto).
        mejor: tuple[float, Punto] | None = None
        for t in tramos:
            d, q = _proyectar((p.x, p.y), (float(t["ax"]), float(t["ay"])), (float(t["bx"]), float(t["by"])))
            if d <= 2 * tol and (mejor is None or d < mejor[0]):
                mejor = (d, q)
        return (mejor[1][0], mejor[1][1], None) if mejor else (p.x, p.y, None)

    async def trazar_divisoria(self, plano_id: UUID, version_plano: int, desde: PuntoDeDivisoria, hasta: PuntoDeDivisoria, *, autor_id: UUID) -> dict[str, Any]:
        plano = await self._recintos.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        escala = _escala(plano)
        tramos = (await self._recintos.segmentos(plano_id, version_plano))["tramos"]
        x1, y1, n1 = await self._extremo(plano_id, version_plano, desde, escala, tramos)
        x2, y2, n2 = await self._extremo(plano_id, version_plano, hasta, escala, tramos)
        if math.hypot(x2 - x1, y2 - y1) * escala < TOLERANCIA_DE_ENGANCHE_M:
            raise ErrorDeRecintos("Una línea divisoria mide al menos 5 cm.")
        nueva = uuid4()
        async with self._uow:
            await self._recintos.crear_divisoria(
                nueva, plano_id=plano_id, version_plano=version_plano, x1=x1, y1=y1, x2=x2, y2=y2, nodo_ini_id=n1, nodo_fin_id=n2, autor_id=autor_id
            )
            await self._sincronizar(plano_id, version_plano)
            await self._rehacer_la_obra(plano["obra_id"])
            await self._uow.commit()
        d = await self._recintos.divisoria(nueva)
        assert d is not None
        return d

    async def quitar_divisoria(self, divisoria_id: UUID) -> None:
        d = await self._recintos.divisoria(divisoria_id)
        if d is None:
            raise DivisoriaNoEncontrada(f"La línea divisoria {divisoria_id} no existe o no está en tu alcance.")
        plano = await self._recintos.plano(d["plano_id"])
        if plano is None:
            raise PlanoNoEncontrado(f"La hoja de la línea divisoria {divisoria_id} no existe o no está en tu alcance.")
        async with self._uow:
            await self._recintos.quitar_divisoria(divisoria_id)
            await self._sincronizar(UUID(str(d["plano_id"])), int(d["version_plano"]))
            await self._rehacer_la_obra(plano["obra_id"])
            await self._uow.commit()

    # ── Contorno dibujado (opción a paño) ───────────────────────────────────────────────────────────────

    async def dibujar_contorno(self, espacio_id: UUID, plano_id: UUID, version_plano: int, vertices: Sequence[Punto], *, rol: str) -> dict[str, Any]:
        """El espacio se dibuja o ajusta a mano a paño (cuando no hay red): deja de seguir a la red."""
        validar_que_edita(rol)
        e = await self._recintos.espacio(espacio_id)
        plano = await self._recintos.plano(plano_id)
        if e is None:
            raise EspacioNoEncontrado(f"El espacio {espacio_id} no existe o no está en tu alcance.")
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        if UUID(str(plano["obra_id"])) != UUID(str(e["obra_id"])):
            raise ErrorDeEspacio("La hoja no es de la obra del espacio.")
        escala = _escala(plano)
        if len(vertices) < 3 or any(not (math.isfinite(x) and math.isfinite(y)) for x, y in vertices):
            raise ErrorDeSubzona("El contorno lleva al menos 3 vértices del plano.")
        area = abs(area_con_signo(vertices)) * escala * escala
        if not 0.25 <= area <= 100000:
            raise ErrorDeSubzona("El contorno va de 0.25 a 100000 m².")
        async with self._uow:
            await self._recintos.fijar_contorno_dibujado(
                espacio_id, plano_id=plano_id, version_plano=version_plano, pano=str(wkt_poligono(list(vertices))), area_pano_m2=area
            )
            await self._rehacer_la_obra(e["obra_id"])
            await self._uow.commit()
        return (await self._recintos.espacio(espacio_id)) or {}

    async def quitar_contorno(self, espacio_id: UUID, *, rol: str) -> dict[str, Any]:
        validar_que_edita(rol)
        e = await self._recintos.espacio(espacio_id)
        if e is None:
            raise EspacioNoEncontrado(f"El espacio {espacio_id} no existe o no está en tu alcance.")
        async with self._uow:
            await self._recintos.quitar_contorno(espacio_id)
            await self._rehacer_la_obra(e["obra_id"])
            await self._uow.commit()
        return (await self._recintos.espacio(espacio_id)) or {}
