"""El recorrido de una instalación se **autotraza** desde su salida (fase 3.3 del reordenamiento del Cuantificador; D-659 §11, decisión 8 del 2026-12-08).

El usuario indica dónde está la salida del mueble; el recorrido (ducto y cableado, tubería hidráulica, sanitaria o de gas) **sale con ella**: una línea ortogonal del punto de la salida al
**origen** más cercano de su servicio en la misma hoja (`origen_de_instalacion`, 0175). El recorrido es un recorrido de siempre (mismos conceptos, mismo exceso sobre lo que trae la salida,
misma escritura por `aportes`): lo único que cambia es quién lo traza (`trazado = 'auto'`) y que se rehace solo cuando se mueve la salida o su origen. Si el usuario lo ajusta a mano
(vértices, o mueve la línea) pasa a `trazado = 'manual'` y nadie lo toca hasta que pida «volver a trazar».

Aquí viven tres cosas:

- `TrazoAutomaticoDeRecorridos`: el comportamiento que reciben los gestores de cada instalación (eléctrica, hidrosanitaria y gas).
- `GestionarOrigenesDeInstalacion`: marcar, cambiar y quitar los orígenes (cada cambio rehace los recorridos automáticos del servicio en esa hoja).
- `AutotrazoDeInstalaciones`: la fachada que reparte por servicio y que oye cuando se mueve un trazo.

**El recorrido va por los muros** (decisión del 2026-12-13): sigue la red de muros de la hoja (tramos y nodos de la fase 2.1) por el camino más corto, de la salida al origen
(`domain/cuantificacion/ruteo_por_muros.py`). Si no hay camino por muros (la hoja no tiene muros, la red está incompleta o la salida y el origen caen en partes que no se tocan) no se inventa
nada: cae a la línea con un codo de siempre y **avisa**. Un recorrido ajustado a mano nunca se sobrescribe; «volver a trazar» rehace el automático (por muros si hay camino).

Sin origen en la hoja la salida no trae recorrido y se avisa. Toda cantidad se sigue escribiendo solo por `domain/cuantificacion/aportes.py` (no se escribe nada aquí).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    GobiernoDeCuantificacionInvalido,
    MedicionNoEncontrada,
    TrazoNoEncontrado,
)
from obractrl.application.puertos.origenes_de_instalacion import (
    RepositorioOrigenesDeInstalacion,
)
from obractrl.application.puertos.repositorios import (
    UnidadDeTrabajo,
    UnidadDeTrabajoConRetorno,
)
from obractrl.domain.cuantificacion.alineacion_de_hojas import (
    Semejanza,
    ruta_a_la_linea_por_alineacion,
    ruta_por_alineacion,
)
from obractrl.domain.cuantificacion.recorrido_automatico import (
    SERVICIOS,
    es_servicio,
    origen_mas_cercano,
    perfil_de,
    punto_de_geojson,
    ruta_ortogonal,
    wkt_de_linea,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.cuantificacion.ruteo_por_muros import (
    RutaPorMuros,
    punto_mas_cercano_de_la_linea,
    ruta_a_la_linea,
    ruta_por_muros,
)

__all__ = [
    "AutotrazoDeInstalaciones",
    "ErrorDeOrigenDeInstalacion",
    "GestionarOrigenesDeInstalacion",
    "OrigenNoEncontrado",
    "RuteoDelRecorrido",
    "TrazoAutomaticoDeRecorridos",
]


@dataclass(frozen=True, slots=True)
class RuteoDelRecorrido:
    """Cómo se rutea un recorrido: la `ruta` (o `None` si se traza con un codo), de dónde sale (`origen`: `alineacion` = muros de la hoja base alineada, `muros_de_la_hoja`, `codo`) y el
    `aviso` que explica por qué no se usó lo que el usuario esperaba (`''` si no hay nada que avisar)."""

    ruta: RutaPorMuros | None
    origen: str
    aviso: str = ""
    hoja_base_id: UUID | None = None


class ErrorDeOrigenDeInstalacion(ErrorDeCuantificacion):
    """El origen o el recorrido no se puede marcar o ajustar así."""


class OrigenNoEncontrado(MedicionNoEncontrada):
    """El origen no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


def _misma_linea(geojson: dict[str, Any] | None, puntos: Sequence[tuple[float, float]]) -> bool:
    if not geojson or geojson.get("type") != "LineString" or len(geojson["coordinates"]) != len(puntos):
        return False
    return all(math.isclose(a[0], b[0], abs_tol=1e-6) and math.isclose(a[1], b[1], abs_tol=1e-6) for a, b in zip(geojson["coordinates"], puntos, strict=True))


def _horizontal_primero(geojson: dict[str, Any] | None) -> bool:
    """Si una línea de tres puntos ya sale en vertical, el codo está del otro lado: se conserva al rehacerla."""
    if not geojson or geojson.get("type") != "LineString" or len(geojson["coordinates"]) != 3:
        return True
    (x0, _), (x1, _y1) = geojson["coordinates"][0][:2], geojson["coordinates"][1][:2]
    return not math.isclose(x0, x1, abs_tol=1e-9)


class TrazoAutomaticoDeRecorridos:
    """Lo que un gestor de instalaciones recibe para autotrazar los recorridos de sus salidas.

    El gestor aporta `_instalaciones`, `_uow`, `_zona`, `_datos`, `_resincronizar`, `_maneja_salida(clave)` y `_parametros_de_recorrido(clave, salida)`; y, para que el autotrazo
    exista, `_origenes` (sin él las salidas se agregan como siempre y no traen recorrido)."""

    _origenes: RepositorioOrigenesDeInstalacion | None = None
    de_muebles: Any | None = None
    """El `LectorDeMuebles` (I1): qué elementos de muebles traen cada recorrido."""
    armador: Any | None = None
    """`CircuitosDeLaHoja` (0243): solo la eléctrica lo tiene; sus salidas no se trazan una por una, se arma la hoja."""
    _instalaciones: Any
    _uow: UnidadDeTrabajoConRetorno
    _resincronizar: Any

    # ── lo que cada gestor define ──
    async def _zona(self, zona_id: UUID) -> dict[str, Any]:
        """La zona de losa de una salida; la lee cada instalación."""
        raise NotImplementedError

    def _maneja_salida(self, clave: str) -> bool:  # pragma: no cover - lo define el gestor
        raise NotImplementedError

    def _parametros_de_recorrido(self, clave: str, salida: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    async def _traidos_por_muebles(self, filas: list[dict[str, Any]]) -> dict[str, list[Any]]:
        """Por recorrido de estas filas, los elementos de muebles que lo traen."""
        if self.de_muebles is None:
            return {}
        recorridos = [f["id"] for f in filas if f["elemento_clave"].startswith("REC-")]
        traidos: dict[str, list[Any]] = await self.de_muebles.conectadas(recorridos)
        return traidos

    async def _ajustar_diametro(self, salida: dict[str, Any], recorrido: dict[str, Any]) -> None:
        """Lo que la instalación corrige del diámetro al volver a trazar un recorrido automático. Ducto, cable y gas no cambian."""

    def por_circuitos(self, salida: dict[str, Any]) -> bool:
        """Si el recorrido de esta salida lo traza el armado de los circuitos de su hoja y no la salida por su cuenta."""
        return False

    def _es_salida_de_artefacto(self, clave: str) -> bool:
        return perfil_de(clave) is not None and self._maneja_salida(clave)

    # ── el núcleo, sin commit (lo llama quien ya tiene su transacción) ──
    async def _quitar_recorrido_automatico(self, r: dict[str, Any]) -> None:
        assert self._origenes is not None
        await self._instalaciones.eliminar(r["id"])
        await self._origenes.borrar_trazo(r["trazo_id"])

    async def _recorridos_que_se_van_con(self, salida_id: UUID) -> list[dict[str, Any]]:
        """La regla de quitar una salida: los recorridos que el sistema trazó desde ella se van con ella; los manuales se quedan, sin salida conectada."""
        return [r for r in await self._instalaciones.recorridos_de_la_salida(salida_id) if r["trazado"] == "auto"]

    async def recorridos_de_la_salida_del_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Si el trazo es el punto de una salida de esta instalación, los recorridos que se van con ella."""
        if self._origenes is None:
            return []
        inst = await self._instalaciones.de_trazo(trazo_id)
        if inst is None or not self._maneja_salida(inst["elemento_clave"]):
            return []
        return await self._recorridos_que_se_van_con(inst["id"])

    async def _trazar_de_la_salida(self, s: dict[str, Any], *, autor_id: UUID, horizontal_primero: bool | None = None, forzar: bool = False) -> dict[str, Any]:
        """Crea o rehace los recorridos automáticos de la salida. Devuelve `{recorridos: [ids], aviso}`; no confirma la transacción.

        La «salida» puede ser el elemento de un mueble puesto (I1): entonces trae `enlace` (de dónde se leen sus recorridos y dónde se anota el nuevo, en vez de
        la conexión de salida a recorrido) y `tubos` (lo que trae)."""
        resultado: dict[str, Any] = {"recorridos": [], "aviso": None, "ruteo": None, "hoja_base_id": None}
        perfil = perfil_de(s["elemento_clave"])
        if self._origenes is None or perfil is None:
            return resultado
        zona = await self._zona(s["zona_id"])
        punto = punto_de_geojson(s.get("geojson"))
        enlace = s.get("enlace")
        lo_suyo = await (enlace.recorridos() if enlace is not None else self._instalaciones.recorridos_de_la_salida(s["id"]))
        existentes = {r["elemento_clave"]: r for r in lo_suyo}
        lineas = await self._origenes.lineas_que_reciben(zona["plano_id"], perfil.servicio) if perfil.linea and punto is not None else []
        origen = None
        if not lineas:
            origenes = [
                (o, p) for o in await self._origenes.de_la_hoja(zona["plano_id"], perfil.servicio) if (p := punto_de_geojson(o.get("geojson"))) is not None
            ]
            origen = origen_mas_cercano(punto, origenes) if punto is not None else None
        if origen is None and not lineas:
            for r in existentes.values():
                if r["trazado"] == "auto":
                    await self._quitar_recorrido_automatico(r)
            if punto is not None:
                cosa = "la salida" if enlace is None else "el mueble"
                if perfil.linea:
                    falta, como = f"{perfil.origen}, o trazar {perfil.linea},", "Marca ese origen o traza la línea"
                else:
                    falta, como = perfil.origen, "Marca ese origen"
                resultado["aviso"] = f"Falta marcar {falta} en esta hoja: {cosa} no trae recorrido. {como} y el recorrido se traza solo."
            return resultado
        assert punto is not None
        if lineas:
            ruteo = await self._ruta_por_muros(s, punto, lineas, "la línea")
            # Sin muros se va con un codo al punto de la línea más cercano a ejes.
            destino = punto_mas_cercano_de_la_linea(punto, lineas, a_ejes=True)
            sin_recorrido = "La salida está sobre la línea: no necesita recorrido."
        else:
            assert origen is not None
            destino = punto_de_geojson(origen["geojson"])
            assert destino is not None
            ruteo = await self._ruta_por_muros(s, punto, destino, perfil.origen)
            sin_recorrido = "La salida está sobre su origen: no necesita recorrido."
        assert destino is not None
        traza_alguno = False
        for clave in perfil.recorridos:
            previo = existentes.get(clave)
            if previo is not None and previo["trazado"] == "manual" and not forzar:
                resultado["recorridos"].append(previo["id"])
                continue
            actual = await self._instalaciones.uno(previo["id"]) if previo is not None else None
            hp = horizontal_primero if horizontal_primero is not None else (_horizontal_primero(actual["geojson"]) if actual is not None else True)
            ruta = list(ruteo.ruta.puntos) if ruteo.ruta is not None else ruta_ortogonal(punto, destino, horizontal_primero=hp)
            if len(ruta) < 2:
                resultado["aviso"] = sin_recorrido
                if previo is not None and previo["trazado"] == "auto":
                    await self._quitar_recorrido_automatico(previo)
                continue
            traza_alguno = True
            wkt = wkt_de_linea(ruta)
            if previo is not None:
                # Solo se escribe la que cambió de forma.
                if actual is None or not _misma_linea(actual["geojson"], ruta):
                    await self._origenes.reemplazar_linea(previo["trazo_id"], wkt)
                if previo["trazado"] != "auto":
                    await self._instalaciones.fijar_trazado(previo["id"], "auto")
                if actual is not None:
                    await self._ajustar_diametro(s, actual)
                if str(previo.get("espacio_id") or "") != str(s.get("espacio_id") or ""):
                    # El recorrido que trazó el sistema se mide en el espacio de su salida.
                    await self._instalaciones.fijar_espacio(previo["id"], s.get("espacio_id"))
                resultado["recorridos"].append(previo["id"])
                continue
            hoja = await self._origenes.plano_del_trazo(s["trazo_id"])
            if hoja is None:
                raise TrazoNoEncontrado(f"El trazo {s['trazo_id']} no existe o no está en tu alcance.")
            trazo_id = await self._origenes.crear_linea(
                plano_id=hoja["plano_id"], version_plano=hoja["version_plano"], fuente=hoja["fuente"], geometria_wkt=wkt, autor_id=autor_id
            )
            datos = await self._datos(
                zona, elemento_clave=clave, trazo_id=trazo_id, espacio_id=s.get("espacio_id"), salidas_conectadas=[] if enlace is not None else [s["id"]],
                **self._parametros_de_recorrido(clave, s),
            )
            datos["trazado"] = "auto"
            nuevo = await self._instalaciones.agregar(zona_id=zona["id"], datos=datos, autor_id=autor_id)
            if enlace is not None:
                await enlace.conectar(nuevo, clave)
            else:
                await self._instalaciones.conectar(nuevo, [s["id"]])
            resultado["recorridos"].append(nuevo)
        if traza_alguno:
            resultado["ruteo"] = ruteo.origen
            resultado["hoja_base_id"] = ruteo.hoja_base_id
            if ruteo.aviso and resultado["aviso"] is None:
                resultado["aviso"] = ruteo.aviso
        return resultado

    async def _ruta_por_muros(
        self, s: dict[str, Any], punto: tuple[float, float], destino: tuple[float, float] | list[list[tuple[float, float]]], origen: str
    ) -> RuteoDelRecorrido:
        """Por dónde se rutea el recorrido (prioridad pedida por el usuario; un recorrido a mano nunca llega aquí: `_trazar_de_la_salida` lo salta):

        1. **Alineación confirmada y vigente** de la hoja de la salida con su hoja base: se leen los muros de la hoja base, se llevan a las coordenadas de esta hoja y se corre el mismo Dijkstra.
        2. Si la alineación no da camino (o no hay alineación, o está invalidada): los muros de la PROPIA hoja de la salida, exactamente como antes de las alineaciones.
        3. Si tampoco hay camino: `ruta = None` (el codo de siempre) y un `aviso` con la causa concreta de cada paso que falló.

        ``destino`` es el origen de la hoja o, si hay líneas principales que reciben, sus polilíneas: se llega al punto de ellas con menos tubo (I2).

        No se combinan los muros de las dos hojas: son dos redes con nodos distintos que no se tocan entre sí (cada hoja dibuja su propia versión de los mismos muros), así que un camino que saltara de
        una a otra cruzaría por donde no hay muro y la longitud no tendría explicación."""
        assert self._origenes is not None
        lineas = destino if isinstance(destino, list) else None
        if isinstance(destino, tuple):
            if math.isclose(punto[0], destino[0], abs_tol=1e-9) and math.isclose(punto[1], destino[1], abs_tol=1e-9):
                return RuteoDelRecorrido(None, "codo")
        else:
            a_la_linea = punto_mas_cercano_de_la_linea(punto, destino)
            if a_la_linea is not None and math.dist(punto, a_la_linea) <= 1e-7:
                return RuteoDelRecorrido(RutaPorMuros((punto,), ()), "codo")
        hoja = await self._origenes.plano_del_trazo(s["trazo_id"])
        if hoja is None:
            raise TrazoNoEncontrado(f"El trazo {s['trazo_id']} no existe o no está en tu alcance.")
        causa_de_la_alineacion = ""
        alin = await self._origenes.alineacion_de_la_hoja(hoja["plano_id"])
        if alin is not None:
            base = f"«{alin['plano_base_nombre']}»"
            if not alin["vigente"]:
                causa_de_la_alineacion = f"La alineación con la hoja {base} está invalidada ({alin['texto_de_invalidez']}): no se usa hasta que se vuelva a confirmar."
            else:
                red_base = await self._origenes.red_de_muros(alin["plano_base_id"], alin["version_base"])
                semejanza = Semejanza(alin["escala"], alin["giro_rad"], alin["tx"], alin["ty"])
                if lineas is None:
                    assert isinstance(destino, tuple)
                    alineada = ruta_por_alineacion(
                        punto, destino, red_base["nodos"], red_base["tramos"], semejanza, escala_hoja_m_por_unidad=alin["escala_plano_m_por_unidad"]
                    )
                else:
                    alineada = ruta_a_la_linea_por_alineacion(
                        punto, lineas, red_base["nodos"], red_base["tramos"], semejanza, escala_hoja_m_por_unidad=alin["escala_plano_m_por_unidad"]
                    )
                if alineada.ruta is not None:
                    return RuteoDelRecorrido(alineada.ruta, "alineacion", hoja_base_id=alin["plano_base_id"])
                if alineada.causa == "sin_muros":
                    causa_de_la_alineacion = f"La hoja base {base} no tiene muros trazados."
                elif alineada.causa == "lejos_de_los_muros":
                    causa_de_la_alineacion = (
                        f"La salida o {origen} queda a {alineada.distancia_al_muro_m:.1f} m de los muros de la hoja base {base}: revisa la alineación (puntos mal marcados)."
                    )
                else:
                    causa_de_la_alineacion = f"No hay camino por los muros de la hoja base {base} entre la salida y {origen}."
        red = await self._origenes.red_de_muros(hoja["plano_id"], hoja["version_plano"])
        propia = ""
        if not red["tramos"]:
            propia = "Esta hoja no tiene muros trazados: el recorrido se trazó con un codo, sin ruteo por muros. Traza los muros y vuelve a trazar."
        else:
            if lineas is None:
                assert isinstance(destino, tuple)
                ruta = ruta_por_muros(punto, destino, red["nodos"], red["tramos"])
            else:
                ruta = ruta_a_la_linea(punto, lineas, red["nodos"], red["tramos"])
            if ruta is not None:
                aviso = f"{causa_de_la_alineacion} El recorrido va por los muros de esta hoja." if causa_de_la_alineacion else ""
                return RuteoDelRecorrido(ruta, "muros_de_la_hoja", aviso)
            propia = f"No hay camino por los muros entre la salida y {origen}: el recorrido se trazó con un codo. Completa la red de muros de la hoja y vuelve a trazar."
        if alin is None:
            propia += " No hay alineación con otra hoja del nivel (se puede declarar una para rutear por los muros de la hoja de arquitectura)."
        return RuteoDelRecorrido(None, "codo", f"{causa_de_la_alineacion} {propia}".strip())

    async def _retrazar_la_hoja_sin_commit(self, plano_id: UUID, servicio: str, *, autor_id: UUID) -> None:
        for s in await self._instalaciones.salidas_de_la_hoja(plano_id):
            perfil = perfil_de(s["elemento_clave"])
            if perfil is not None and perfil.servicio == servicio and self._maneja_salida(s["elemento_clave"]) and not self.por_circuitos(s):
                await self._trazar_de_la_salida(s, autor_id=autor_id)

    async def servicio_manejado(self, servicio: str) -> bool:
        return any(p.servicio == servicio and self._maneja_salida(p.salida) for p in (perfil_de(c) for c in ("SAL-ELE", "SAL-HID", "SAL-SAN", "SAL-GAS")) if p)

    async def _trazar_y_confirmar(self, salida_id: UUID, plano_id: UUID, *, autor_id: UUID) -> dict[str, Any]:
        """Lo que sigue a guardar una salida, dentro de su misma transacción: le traza el recorrido, rehace las tomas **una** vez y confirma. Si algo de eso falla, la salida se
        confirma sincronizada y sin el recorrido, y el error sigue hacia quien llama."""
        try:
            async with self._uow.punto_de_retorno():
                s = await self._instalaciones.uno(salida_id)
                if s is None or not self._es_salida_de_artefacto(s["elemento_clave"]):
                    raise ErrorDeOrigenDeInstalacion("Solo una salida de instalación trae recorrido autotrazado.")
                resultado = await self._trazar_de_la_salida(s, autor_id=autor_id)
                await self._resincronizar(plano_id)
        except Exception:
            await self._resincronizar(plano_id)
            await self._uow.commit()
            raise
        await self._uow.commit()
        return resultado

    # ── lo que se pide desde la API (cada uno confirma) ──
    async def autotrazar(self, salida_id: UUID, *, autor_id: UUID, horizontal_primero: bool | None = None, forzar: bool = False) -> dict[str, Any]:
        s = await self._instalaciones.uno(salida_id)
        if s is None or not self._es_salida_de_artefacto(s["elemento_clave"]):
            raise ErrorDeOrigenDeInstalacion("Solo una salida de instalación trae recorrido autotrazado.")
        zona = await self._zona(s["zona_id"])
        async with self._uow:
            resultado = await self._trazar_de_la_salida(s, autor_id=autor_id, horizontal_primero=horizontal_primero, forzar=forzar)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()
        return resultado

    async def ajustar_a_mano(self, recorrido_id: UUID, vertices: list[tuple[float, float]]) -> dict[str, Any]:
        """Deja la línea del recorrido en esos vértices (coordenadas de plano) y la marca `manual`: nadie la rehace hasta «volver a trazar»."""
        if self._origenes is None:
            raise ErrorDeOrigenDeInstalacion("El autotrazo no está disponible.")
        r = await self._instalaciones.uno(recorrido_id)
        if r is None or not r["elemento_clave"].startswith("REC-") or not self._maneja_recorrido(r["elemento_clave"]):
            raise ErrorDeOrigenDeInstalacion("Solo se ajusta a mano la línea de un recorrido de esta instalación.")
        if len(vertices) < 2 or any(not (math.isfinite(x) and math.isfinite(y)) for x, y in vertices):
            raise ErrorDeOrigenDeInstalacion("La línea necesita al menos dos vértices con coordenadas válidas.")
        if all(math.isclose(a[0], b[0], abs_tol=1e-9) and math.isclose(a[1], b[1], abs_tol=1e-9) for a, b in pairwise(vertices)):
            raise ErrorDeOrigenDeInstalacion("La línea no tiene largo.")
        zona = await self._zona(r["zona_id"])
        async with self._uow:
            await self._origenes.reemplazar_linea(r["trazo_id"], wkt_de_linea(vertices))
            await self._instalaciones.fijar_trazado(recorrido_id, "manual")
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()
        return await self._una_fila(recorrido_id)

    def _maneja_recorrido(self, clave: str) -> bool:
        return any(clave in p.recorridos and self._maneja_salida(p.salida) for p in (perfil_de(c) for c in ("SAL-ELE", "SAL-HID", "SAL-SAN", "SAL-GAS")) if p)

    async def _una_fila(self, instalacion_id: UUID) -> dict[str, Any]:  # pragma: no cover - lo define el gestor
        raise NotImplementedError

    async def volver_a_trazar(self, recorrido_id: UUID, *, autor_id: UUID, horizontal_primero: bool | None = None) -> dict[str, Any]:
        """El recorrido (aunque esté ajustado a mano) se rehace desde su salida y vuelve a ser automático. `horizontal_primero` mueve el codo."""
        r = await self._instalaciones.uno(recorrido_id)
        if r is None or not r["elemento_clave"].startswith("REC-") or not r["conectadas"]:
            raise ErrorDeOrigenDeInstalacion("Solo se vuelve a trazar un recorrido conectado a su salida.")
        return await self.autotrazar(r["conectadas"][0], autor_id=autor_id, horizontal_primero=horizontal_primero, forzar=True)

    # ── lo que oye cuando se mueve un trazo (dentro de la transacción de quien llama) ──
    async def al_mover_trazo(self, trazo_id: UUID, *, autor_id: UUID, ajusta_a_mano: bool = True) -> bool:
        """Si el trazo es el punto de una salida: rehace sus recorridos automáticos. Si es la línea de un recorrido automático: pasa a manual (el usuario la movió). Devuelve si hizo algo."""
        if self._origenes is None:
            return False
        inst = await self._instalaciones.de_trazo(trazo_id)
        if inst is None:
            return False
        if self._es_salida_de_artefacto(inst["elemento_clave"]):
            if self.por_circuitos(inst):
                # Quien mueve arma la hoja una vez, ya con todo en su lugar (`lineas_tocadas`).
                return False
            await self._trazar_de_la_salida(inst, autor_id=autor_id)
            return True
        if inst["elemento_clave"].startswith("REC-") and inst.get("trazado") == "auto":
            if not ajusta_a_mano:
                raise GobiernoDeCuantificacionInvalido("Solo Control de obra ajusta un recorrido a mano: mueve el punto y su recorrido se rehace solo.")
            await self._instalaciones.fijar_trazado(inst["id"], "manual")
            return True
        return False


class GestionarOrigenesDeInstalacion:
    """Marcar el origen de cada servicio en una hoja: un punto del plano que no se cobra y a donde llegan los recorridos autotrazados."""

    def __init__(self, *, origenes: RepositorioOrigenesDeInstalacion, uow: UnidadDeTrabajo, autotrazo: AutotrazoDeInstalaciones) -> None:
        self._origenes = origenes
        self._uow = uow
        self._autotrazo = autotrazo

    async def listar(self, plano_id: UUID) -> list[dict[str, Any]]:
        return [self._fila(o) for o in await self._origenes.de_la_hoja(plano_id)]

    @staticmethod
    def _fila(o: dict[str, Any]) -> dict[str, Any]:
        return {"id": o["id"], "plano_id": o["plano_id"], "servicio": o["servicio"], "trazo_id": o["trazo_id"], "nombre": o["nombre"]}

    async def _uno(self, origen_id: UUID) -> dict[str, Any]:
        o = await self._origenes.uno(origen_id)
        if o is None:
            raise OrigenNoEncontrado(f"El origen {origen_id} no existe o no está en tu alcance.")
        return o

    async def agregar(self, plano_id: UUID, *, servicio: str, trazo_id: UUID, nombre: str = "", autor_id: UUID) -> dict[str, Any]:
        if not es_servicio(servicio):
            raise ErrorDeOrigenDeInstalacion(f"El servicio «{servicio}» no existe: {', '.join(SERVICIOS)}.")
        hoja = await self._origenes.plano_del_trazo(trazo_id)
        if hoja is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if hoja["plano_id"] != plano_id:
            raise ErrorDeOrigenDeInstalacion("El punto es de otra hoja.")
        if hoja["tipo"] != "POINT":
            raise ErrorDeOrigenDeInstalacion("El origen de una instalación se marca con un punto del plano.")
        if await self._origenes.de_trazo(trazo_id) is not None or await self._autotrazo.mide_algo(trazo_id):
            raise ErrorDeOrigenDeInstalacion("Ese punto ya mide otra cosa (otro origen o una salida): márcalo en un punto aparte.")
        async with self._uow:
            nuevo = await self._origenes.agregar(plano_id=plano_id, servicio=servicio, trazo_id=trazo_id, nombre=nombre.strip(), autor_id=autor_id)
            await self._autotrazo.retrazar_servicio(plano_id, servicio, autor_id=autor_id)
            await self._uow.commit()
        return self._fila(await self._uno(nuevo))

    async def cambiar(self, origen_id: UUID, *, servicio: str | None, nombre: str | None, autor_id: UUID) -> dict[str, Any]:
        o = await self._uno(origen_id)
        if servicio is not None and not es_servicio(servicio):
            raise ErrorDeOrigenDeInstalacion(f"El servicio «{servicio}» no existe: {', '.join(SERVICIOS)}.")
        async with self._uow:
            await self._origenes.cambiar(origen_id, servicio=servicio, nombre=nombre.strip() if nombre is not None else None)
            for s in {o["servicio"], servicio or o["servicio"]}:
                await self._autotrazo.retrazar_servicio(o["plano_id"], s, autor_id=autor_id)
            await self._uow.commit()
        return self._fila(await self._uno(origen_id))

    async def quitar(self, origen_id: UUID, *, autor_id: UUID) -> None:
        o = await self._uno(origen_id)
        async with self._uow:
            await self._origenes.eliminar(origen_id)
            await self._autotrazo.retrazar_servicio(o["plano_id"], o["servicio"], autor_id=autor_id)
            await self._uow.commit()


class AutotrazoDeInstalaciones:
    """Reparte el autotrazo entre los gestores de cada instalación (por servicio) y oye cuando se mueve un trazo."""

    def __init__(
        self, *, gestores: list[TrazoAutomaticoDeRecorridos], origenes: RepositorioOrigenesDeInstalacion, sincronizador: Any | None = None,
        muebles: Any | None = None,
    ) -> None:
        self._gestores = gestores
        self._origenes = origenes
        self._sincronizador = sincronizador
        # Los recorridos que salieron con un mueble (I1): todo lo que rehace los de las salidas también los alcanza.
        self._muebles = muebles
        # Lo armado en esta operación, por hoja: de ahí salen el aviso y el circuito de la respuesta.
        self._armados: dict[UUID, Any] = {}

    @property
    def _armador(self) -> Any | None:
        gestor = self._de("electrica")
        return None if gestor is None else gestor.armador

    def lo_armado(self, colocado_id: Any) -> tuple[str | None, dict[str, Any] | None]:
        """``(aviso, circuito)`` de las salidas eléctricas de ese mueble en las hojas que se armaron."""
        avisos: list[str] = []
        circuito: dict[str, Any] | None = None
        for armado in self._armados.values():
            for s in armado.hoja.salidas.values():
                if str(s.colocado_id) != str(colocado_id):
                    continue
                if (aviso := armado.aviso_de(s.id)) and aviso not in avisos:
                    avisos.append(aviso)
                circuito = circuito or armado.circuito_de(s.id)
        return " ".join(avisos) or None, circuito

    def _de(self, servicio: str) -> TrazoAutomaticoDeRecorridos | None:
        perfil = next((perfil_de(c) for c in ("SAL-ELE", "SAL-HID", "SAL-SAN", "SAL-GAS") if (p := perfil_de(c)) and p.servicio == servicio), None)
        if perfil is None:
            return None
        return next((g for g in self._gestores if g._maneja_salida(perfil.salida)), None)

    async def _gestor_del_recorrido(self, recorrido_id: UUID) -> TrazoAutomaticoDeRecorridos:
        for g in self._gestores:
            r = await g._instalaciones.uno(recorrido_id)
            if r is not None and r["elemento_clave"].startswith("REC-") and g._maneja_recorrido(r["elemento_clave"]):
                return g
        raise ErrorDeOrigenDeInstalacion(f"El recorrido {recorrido_id} no existe o no está en tu alcance.")

    async def volver_a_trazar(self, recorrido_id: UUID, *, autor_id: UUID, horizontal_primero: bool | None = None) -> dict[str, Any]:
        g = await self._gestor_del_recorrido(recorrido_id)
        if self._muebles is not None and await self._muebles.de_un_mueble(recorrido_id):
            fila = await g._instalaciones.uno(recorrido_id)
            assert fila is not None
            zona = await g._zona(fila["zona_id"])
            async with g._uow:
                await self._muebles.volver_a_trazar(recorrido_id, autor_id=autor_id, horizontal_primero=horizontal_primero)
                await self._resincronizar(zona["plano_id"])
                await g._uow.commit()
        else:
            await g.volver_a_trazar(recorrido_id, autor_id=autor_id, horizontal_primero=horizontal_primero)
        return await g._una_fila(recorrido_id)

    async def ajustar_a_mano(self, recorrido_id: UUID, vertices: list[tuple[float, float]]) -> dict[str, Any]:
        g = await self._gestor_del_recorrido(recorrido_id)
        return await g.ajustar_a_mano(recorrido_id, vertices)

    async def recorridos_de_salidas(self, trazo_ids: Sequence[UUID]) -> list[tuple[TrazoAutomaticoDeRecorridos, dict[str, Any]]]:
        """Los recorridos automáticos que se van al borrar esos trazos porque son puntos de salida, con el gestor de cada uno. Solo lee."""
        salidas = await self._origenes.trazos_con_instalacion(trazo_ids)
        return [(g, r) for t in trazo_ids if t in salidas for g in self._gestores for r in await g.recorridos_de_la_salida_del_trazo(t)]

    async def arcos_de_circuito(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        """De esos trazos, las líneas que traza un circuito: no se borran por su cuenta ni se arrastran con lo demás (0243)."""
        return set() if self._armador is None else await self._armador.arcos_de_circuito(trazo_ids)

    async def quitar_recorridos(self, recorridos: Sequence[tuple[TrazoAutomaticoDeRecorridos, dict[str, Any]]]) -> None:
        """Quita lo que devolvió ``recorridos_de_salidas`` (dentro de la transacción de quien llama, antes de borrar las salidas)."""
        for gestor, r in recorridos:
            await gestor._quitar_recorrido_automatico(r)

    async def mide_algo(self, trazo_id: UUID) -> bool:
        return any([await g._instalaciones.de_trazo(trazo_id) for g in self._gestores])

    async def lineas_tocadas(self, *, colocados: Sequence[Any] = (), trazos: Sequence[Any] = ()) -> set[tuple[UUID, str]]:
        """``(hoja, servicio)`` de lo que entre esos colocados o trazos obliga a rehacer la hoja: las líneas principales que reciben recorridos y, en la eléctrica, sus salidas y centros de
        carga (0243). Se pide antes de quitarlos y después de ponerlos."""
        hojas = set(await self._origenes.hojas_con_linea(colocados=colocados, trazos=trazos))
        if self._armador is not None:
            hojas |= {(p, "electrica") for p in await self._armador.hojas_electricas(colocados=colocados, trazos=trazos)}
        return hojas

    async def rehacer_lineas(self, hojas: set[tuple[UUID, str]], *, autor_id: UUID) -> None:
        """Rehace los recorridos de esas hojas, sin confirmar ni sincronizar la obra: quien llama la rehace una sola vez."""
        for plano_id, servicio in sorted(hojas, key=str):
            await self.retrazar_servicio(plano_id, servicio, autor_id=autor_id, sincronizar=False)

    async def obra_del_plano(self, plano_id: UUID) -> UUID | None:
        return await self._origenes.obra_del_plano(plano_id)

    async def retrazar_servicio(self, plano_id: UUID, servicio: str, *, autor_id: UUID, sincronizar: bool = True) -> None:
        """Rehace los recorridos automáticos de las salidas del servicio en la hoja (sin confirmar: lo hace quien llama) y las tomas de la obra."""
        g = self._de(servicio)
        if g is None:
            return
        await g._retrazar_la_hoja_sin_commit(plano_id, servicio, autor_id=autor_id)
        if self._muebles is not None:
            await self._muebles.retrazar_hoja(plano_id, servicio=servicio, autor_id=autor_id)
        if servicio == "electrica" and g.armador is not None and (armado := await g.armador.armar(plano_id, autor_id=autor_id)) is not None:
            self._armados[plano_id] = armado
        if sincronizar:
            await self._resincronizar(plano_id)

    async def retrazar_hoja(self, plano_id: UUID, *, autor_id: UUID) -> None:
        """Rehace los recorridos automáticos de TODAS las salidas de la hoja, de los cuatro servicios (sin confirmar: lo hace quien llama). Los recorridos a mano no se tocan."""
        for servicio in SERVICIOS:
            g = self._de(servicio)
            if g is not None:
                await g._retrazar_la_hoja_sin_commit(plano_id, servicio, autor_id=autor_id)
        if self._muebles is not None:
            await self._muebles.retrazar_hoja(plano_id, servicio=None, autor_id=autor_id)
        await self._resincronizar(plano_id)

    async def retrazar_agua_y_gas(self, plano_id: UUID, *, autor_id: UUID) -> None:
        """Lo que cambia al declarar o quitar la hoja de apoyo: la tubería de agua y de gas de la hoja (sin confirmar)."""
        for servicio in ("hidraulica", "gas"):
            await self.retrazar_servicio(plano_id, servicio, autor_id=autor_id, sincronizar=False)
        await self._resincronizar(plano_id)

    async def _resincronizar(self, plano_id: UUID) -> None:
        if self._sincronizador is None:
            return
        obra = await self._origenes.obra_del_plano(plano_id)
        if obra is not None:
            await self._sincronizador.de_la_obra(obra)

    async def se_rehacen_desde_su_punto(self, trazo_ids: list[UUID]) -> set[UUID]:
        """De lo que se va a mover: las líneas de recorridos automáticos cuyo punto (salida o mueble) va en la misma selección. No se transforman ni pasan a mano."""
        elegidos = {str(t) for t in trazo_ids}
        # Con una salida o el centro de carga en la selección, la hoja se arma otra vez: los arcos alcanzados se rehacen, no se arrastran (al encerrar un contacto caen los de la caja que cuelga de él).
        lineas: set[UUID] = set(await self.arcos_de_circuito(trazo_ids)) if self._armador is not None and await self._armador.hay_puntos_electricos(trazo_ids) else set()
        for trazo_id in trazo_ids:
            for g in self._gestores:
                inst = await g._instalaciones.de_trazo(trazo_id)
                if inst is None:
                    continue
                if inst["elemento_clave"].startswith("REC-") and inst.get("trazado") == "auto" and elegidos & await self._puntos_del_recorrido(g, inst):
                    lineas.add(trazo_id)
                break
        return lineas

    async def _puntos_del_recorrido(self, gestor: TrazoAutomaticoDeRecorridos, inst: dict[str, Any]) -> set[str]:
        """Los trazos de los puntos que traen ese recorrido."""
        puntos = set(await self._muebles.puntos_de(inst["id"])) if self._muebles is not None else set()
        completo = await gestor._instalaciones.uno(inst["id"])
        for salida_id in (completo or {}).get("conectadas") or []:
            salida = await gestor._instalaciones.uno(salida_id)
            if salida is not None:
                puntos.add(str(salida["trazo_id"]))
        return puntos

    async def al_mover_muebles(self, trazo_ids: list[UUID], *, autor_id: UUID | None) -> None:
        """Después de mover: los muebles de esos trazos rehacen sus recorridos, todos de una vez."""
        if autor_id is not None and self._muebles is not None:
            await self._muebles.al_mover_trazos(trazo_ids, autor_id=autor_id)

    async def al_mover(self, trazo_id: UUID, *, autor_id: UUID | None, ajusta_a_mano: bool = True) -> None:
        """Se movió o giró un trazo: si es una salida, un recorrido automático o un origen, los recorridos se acomodan (dentro de la transacción de quien llama)."""
        if autor_id is None:
            return
        hoja = await self._origenes.plano_del_trazo(trazo_id)
        if hoja is None:
            return
        hecho = False
        for g in self._gestores:
            if await g.al_mover_trazo(trazo_id, autor_id=autor_id, ajusta_a_mano=ajusta_a_mano):
                hecho = True
                break
        if not hecho:
            origen = await self._origenes.de_trazo(trazo_id)
            # El centro de carga que se mueve arma su hoja con `lineas_tocadas`, una vez aunque se muevan más cosas.
            if origen is not None and not (origen["servicio"] == "electrica" and self._armador is not None):
                await self.retrazar_servicio(origen["plano_id"], origen["servicio"], autor_id=autor_id)
                return
        if hecho:
            await self._resincronizar(hoja["plano_id"])
