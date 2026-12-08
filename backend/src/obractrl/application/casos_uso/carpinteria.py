"""Cancel de baño y domo (fase 2.6): las dos piezas de carpintería y cancelería que no son vanos de un muro.

- **Cancel de baño**: una línea (su ancho es el largo de la línea por la escala del plano) con un alto, dentro de un espacio de tipo baño. No descuenta muro.
- **Domo**: un rectángulo sobre la losa de un entrepiso o de la azotea. Deja su hueco en cada polígono de losa que cubre (el mecanismo de huecos de siempre), así que la losa se mide sobre
  el área real.

Cada pieza viene de un tipo del catálogo por obra de la organización (`vano_version`: CB-01…, D-01…) y se puede cambiar en una pieza concreta: su tipo sigue a sus medidas. Las cantidades
(la pieza al concepto, los m² a la matriz de subcontrato) las escribe SOLO la función de aportes: aquí, tras cada cambio, se rehacen las tomas de la obra.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import PlanoNoEncontrado
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.carpinteria import (
    ErrorDeCarpinteria,
    esquinas_del_domo,
    longitud_de_linea_m,
    validar_cancel_de_bano,
    validar_domo,
    validar_uso_de_losa,
    wkt_del_rectangulo,
)

__all__ = ["GestionarCancelesDeBano", "GestionarDomos", "PiezaNoEncontrada"]

_TOLERANCIA_DEL_CONTORNO_M = Decimal("0.05")


class PiezaNoEncontrada(LookupError):
    """El cancel, el domo o el espacio no existe o salió del alcance (RLS): indistinguibles a propósito."""


def _linea_wkt(desde: tuple[float, float], hasta: tuple[float, float]) -> str:
    return f"LINESTRING({desde[0]:.9f} {desde[1]:.9f}, {hasta[0]:.9f} {hasta[1]:.9f})"


def _punto_wkt(x: float, y: float) -> str:
    return f"POINT({x:.9f} {y:.9f})"


class _Base:
    def __init__(self, *, repo: Any, tomas: Any, uow: UnidadDeTrabajo) -> None:
        self._repo = repo
        self._tomas = tomas
        self._uow = uow

    async def _plano(self, plano_id: UUID) -> dict[str, Any]:
        plano = await self._repo.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        return plano

    async def _version(self, version_id: UUID | None, *, tipo: str, por_omision: str, autor_id: UUID) -> dict[str, Any]:
        if version_id is not None:
            version = await self._repo.version(version_id)
            if version is None:
                raise ErrorDeCarpinteria("El tipo no existe en el catálogo de tu organización.")
            if version["tipo"] != tipo:
                raise ErrorDeCarpinteria(f"El tipo {version['clave']} es de {version['tipo']}, no de {tipo}.")
            return version
        version = await self._repo.version(clave=por_omision, tipo=tipo)
        if version is None and await self._repo.sembrar_catalogo(autor_id):
            version = await self._repo.version(clave=por_omision, tipo=tipo)  # el catálogo nace perezoso: si nadie lo abrió aún, primero sus tipos de partida
        if version is None:
            raise ErrorDeCarpinteria("Falta el catálogo de tipos: ábrelo en «Tipos de vano» para que nazca con los de partida.")
        return version

    async def _sincronizar(self, obra_id: UUID) -> None:
        await self._tomas.de_la_obra(obra_id)
        await self._uow.commit()


class GestionarCancelesDeBano(_Base):
    async def _validar_y_medir(self, espacio: dict[str, Any], plano: dict[str, Any], desde: tuple[float, float], hasta: tuple[float, float], alto_m: Decimal) -> Decimal:
        escala = plano.get("escala_m_por_unidad")
        if escala is None:
            raise ErrorDeCarpinteria("El plano no tiene escala calibrada: sin escala no se sabe cuánto mide el cancel.")
        escala = Decimal(str(escala))
        ancho = longitud_de_linea_m(desde, hasta, escala)
        validar_cancel_de_bano(tipo_de_espacio=espacio["tipo"], ancho_m=ancho, alto_m=alto_m)
        if espacio["obra_id"] != plano["obra_id"]:
            raise ErrorDeCarpinteria("La hoja y el espacio deben ser de la misma obra.")
        if espacio.get("plano_id") is not None and espacio["plano_id"] != plano["id"]:
            raise ErrorDeCarpinteria("El espacio está dibujado en otra hoja: coloca el cancel en la hoja del baño.")
        tolerancia = float(_TOLERANCIA_DEL_CONTORNO_M / escala)
        if not await self._repo.linea_dentro_del_espacio(UUID(str(espacio["id"])), _linea_wkt(desde, hasta), tolerancia):
            raise ErrorDeCarpinteria(f"La línea del cancel no cae dentro del baño «{espacio['nombre']}»: trázala sobre su contorno.")
        return ancho

    async def agregar(
        self, *, plano_id: UUID, version_plano: int, espacio_id: UUID, desde: tuple[float, float], hasta: tuple[float, float], version_id: UUID | None, alto_m: Decimal | None,
        concepto_id: UUID | None, autor_id: UUID,
    ) -> dict[str, Any]:
        plano = await self._plano(plano_id)
        espacio = await self._repo.espacio(espacio_id)
        if espacio is None:
            raise PiezaNoEncontrada(f"El espacio {espacio_id} no existe o no está en tu alcance.")
        version = await self._version(version_id, tipo="cancel_bano", por_omision="CB-01", autor_id=autor_id)
        alto = alto_m if alto_m is not None else Decimal(str(version["alto_m"]))
        ancho = await self._validar_y_medir(espacio, plano, desde, hasta, alto)
        if concepto_id is not None and not await self._repo.concepto_existe(concepto_id):
            raise ErrorDeCarpinteria("Ese concepto no existe en el catálogo de tu organización.")
        version_final, clave = UUID(str(version["id"])), str(version["clave"])
        cancel_id = await self._repo.crear_cancel(
            obra_id=UUID(str(plano["obra_id"])), espacio_id=espacio_id, plano_id=plano_id, version_plano=version_plano, wkt=_linea_wkt(desde, hasta), clave=clave,
            version_id=version_final, alto_m=alto, concepto_id=concepto_id, autor_id=autor_id,
        )
        await self._seguir_a_sus_medidas(cancel_id, version, ancho, alto, autor_id)
        await self._sincronizar(UUID(str(plano["obra_id"])))
        return await self._ver(cancel_id)

    async def _seguir_a_sus_medidas(self, cancel_id: UUID, version: dict[str, Any], ancho: Decimal, alto: Decimal, autor_id: UUID) -> None:
        """Una pieza con otras medidas que las de su tipo pasa al tipo del catálogo con esas medidas, o lo crea (un concepto por tipo y medida)."""
        if Decimal(str(version["ancho_m"])) == ancho and Decimal(str(version["alto_m"])) == alto:
            return
        version_id, clave = await self._repo.ajustar_version("cancel_de_bano", cancel_id, autor_id, ancho_m=ancho, alto_m=alto, tipo="cancel_bano")
        await self._repo.cambiar_cancel(cancel_id, {"version_id": str(version_id), "clave": clave})

    async def _ver(self, cancel_id: UUID) -> dict[str, Any]:
        c = await self._repo.cancel(cancel_id)
        if c is None:
            raise PiezaNoEncontrada(f"El cancel {cancel_id} no existe o no está en tu alcance.")
        return self.con_ancho(c)

    @staticmethod
    def con_ancho(c: dict[str, Any]) -> dict[str, Any]:
        escala = c.get("escala_m_por_unidad")
        ancho = longitud_de_linea_m((c["x1"], c["y1"]), (c["x2"], c["y2"]), Decimal(str(escala))) if escala is not None else None
        return {**c, "ancho_m": ancho, "area_m2": (ancho * Decimal(str(c["alto_m"]))).quantize(Decimal("0.000001")) if ancho is not None else None}

    async def listar(self, *, plano_id: UUID | None = None, espacio_id: UUID | None = None, version_plano: int | None = None) -> list[dict[str, Any]]:
        if espacio_id is not None:
            filas = await self._repo.canceles_del_espacio(espacio_id)
        elif plano_id is not None:
            filas = await self._repo.canceles_del_plano(plano_id, version_plano)
        else:
            raise ErrorDeCarpinteria("Indica la hoja o el espacio.")
        return [self.con_ancho(c) for c in filas]

    async def cambiar(
        self, cancel_id: UUID, *, alto_m: Decimal | None, desde: tuple[float, float] | None, hasta: tuple[float, float] | None, version_id: UUID | None,
        concepto_id: UUID | None, quitar_concepto: bool, autor_id: UUID,
    ) -> dict[str, Any]:
        c = await self._repo.cancel(cancel_id)
        if c is None:
            raise PiezaNoEncontrada(f"El cancel {cancel_id} no existe o no está en tu alcance.")
        plano = await self._plano(UUID(str(c["plano_id"])))
        espacio = await self._repo.espacio(UUID(str(c["espacio_id"])))
        if espacio is None:
            raise PiezaNoEncontrada("El espacio del cancel no existe o no está en tu alcance.")
        if (desde is None) != (hasta is None):
            raise ErrorDeCarpinteria("Para mover la línea del cancel manda sus dos extremos.")
        p1 = desde or (float(c["x1"]), float(c["y1"]))
        p2 = hasta or (float(c["x2"]), float(c["y2"]))
        alto = alto_m if alto_m is not None else Decimal(str(c["alto_m"]))
        ancho = await self._validar_y_medir(espacio, plano, p1, p2, alto)
        cambios: dict[str, Any] = {"alto_m": alto, "wkt": _linea_wkt(p1, p2)}
        if concepto_id is not None:
            if not await self._repo.concepto_existe(concepto_id):
                raise ErrorDeCarpinteria("Ese concepto no existe en el catálogo de tu organización.")
            cambios["concepto_id"] = str(concepto_id)
        elif quitar_concepto:
            cambios["concepto_id"] = None
        if version_id is not None:
            version = await self._version(version_id, tipo="cancel_bano", por_omision="CB-01", autor_id=autor_id)
            cambios["version_id"] = str(version["id"])
            cambios["clave"] = str(version["clave"])
        await self._repo.cambiar_cancel(cancel_id, cambios)
        actual = await self._repo.cancel(cancel_id)
        version = await self._repo.version(UUID(str(actual["version_id"]))) if actual and actual["version_id"] else None
        if version is not None:
            await self._seguir_a_sus_medidas(cancel_id, version, ancho, alto, autor_id)
        await self._sincronizar(UUID(str(c["obra_id"])))
        return await self._ver(cancel_id)

    async def quitar(self, cancel_id: UUID) -> None:
        c = await self._repo.cancel(cancel_id)
        if c is None:
            raise PiezaNoEncontrada(f"El cancel {cancel_id} no existe o no está en tu alcance.")
        await self._repo.quitar_cancel(cancel_id)
        await self._sincronizar(UUID(str(c["obra_id"])))


class GestionarDomos(_Base):
    async def _huecos(self, domo_id: UUID, plano: dict[str, Any], version_plano: int, centro: tuple[float, float], ancho: Decimal, largo: Decimal, grados: Decimal, autor_id: UUID) -> UUID:
        """Los polígonos de losa que cubre el domo y los huecos que deja. Devuelve la losa donde cae su centro (o la que más cubre)."""
        escala = Decimal(str(plano["escala_m_por_unidad"]))
        rect = wkt_del_rectangulo(esquinas_del_domo(centro, ancho, largo, escala, grados))
        losas = await self._repo.losas_bajo(UUID(str(plano["id"])), version_plano, rect, _punto_wkt(*centro))
        con_losa = [lo for lo in losas if not lo["sin_losa"]]
        aptas = [lo for lo in con_losa if lo["uso_de_losa"] in ("entrepiso", "azotea")]
        if not aptas:
            if con_losa:
                validar_uso_de_losa(con_losa[0]["uso_de_losa"])
            if losas:
                validar_uso_de_losa(None, sin_losa=True)
            raise ErrorDeCarpinteria("El domo no cae sobre ninguna losa de la hoja: colócalo sobre el polígono de losa de la azotea o del entrepiso.")
        elegida = next((lo for lo in aptas if lo["contiene_el_centro"]), None) or max(aptas, key=lambda lo: float(lo["area_cubierta"] or 0))
        await self._repo.rehacer_huecos(domo_id, rect, [UUID(str(lo["id"])) for lo in aptas], autor_id)
        return UUID(str(elegida["id"]))

    def _medidas(self, plano: dict[str, Any], ancho: Decimal, largo: Decimal) -> None:
        validar_domo(ancho_m=ancho, largo_m=largo, escala_m_por_unidad=Decimal(str(plano["escala_m_por_unidad"])) if plano.get("escala_m_por_unidad") is not None else None)

    async def agregar(
        self, *, plano_id: UUID, version_plano: int, x: float, y: float, version_id: UUID | None, ancho_m: Decimal | None, largo_m: Decimal | None, angulo_grados: Decimal,
        concepto_id: UUID | None, autor_id: UUID,
    ) -> dict[str, Any]:
        plano = await self._plano(plano_id)
        version = await self._version(version_id, tipo="domo", por_omision="D-01", autor_id=autor_id)
        ancho = ancho_m if ancho_m is not None else Decimal(str(version["ancho_m"]))
        largo = largo_m if largo_m is not None else Decimal(str(version["alto_m"]))
        self._medidas(plano, ancho, largo)
        if concepto_id is not None and not await self._repo.concepto_existe(concepto_id):
            raise ErrorDeCarpinteria("Ese concepto no existe en el catálogo de tu organización.")
        domo_id = await self._repo.crear_domo(
            obra_id=UUID(str(plano["obra_id"])), plano_id=plano_id, version_plano=version_plano, centro_wkt=_punto_wkt(x, y), ancho_m=ancho, largo_m=largo, angulo=angulo_grados,
            clave=str(version["clave"]), version_id=UUID(str(version["id"])), concepto_id=concepto_id, losa_trazo_id=None, autor_id=autor_id,
        )
        losa = await self._huecos(domo_id, plano, version_plano, (x, y), ancho, largo, angulo_grados, autor_id)
        await self._repo.cambiar_domo(domo_id, {"losa_trazo_id": str(losa)})
        await self._seguir_a_sus_medidas(domo_id, version, ancho, largo, autor_id)
        await self._sincronizar(UUID(str(plano["obra_id"])))
        return await self._ver(domo_id)

    async def _seguir_a_sus_medidas(self, domo_id: UUID, version: dict[str, Any], ancho: Decimal, largo: Decimal, autor_id: UUID) -> None:
        if Decimal(str(version["ancho_m"])) == ancho and Decimal(str(version["alto_m"])) == largo:
            return
        version_id, clave = await self._repo.ajustar_version("domo", domo_id, autor_id, ancho_m=ancho, alto_m=largo, tipo="domo")
        await self._repo.cambiar_domo(domo_id, {"version_id": str(version_id), "clave": clave})

    async def _ver(self, domo_id: UUID) -> dict[str, Any]:
        d = await self._repo.domo(domo_id)
        if d is None:
            raise PiezaNoEncontrada(f"El domo {domo_id} no existe o no está en tu alcance.")
        return self.con_area(d)

    @staticmethod
    def con_area(d: dict[str, Any]) -> dict[str, Any]:
        return {**d, "area_m2": (Decimal(str(d["ancho_m"])) * Decimal(str(d["largo_m"]))).quantize(Decimal("0.000001"))}

    async def listar(self, plano_id: UUID, version_plano: int | None = None) -> list[dict[str, Any]]:
        await self._plano(plano_id)
        return [self.con_area(d) for d in await self._repo.domos_del_plano(plano_id, version_plano)]

    async def cambiar(
        self, domo_id: UUID, *, x: float | None, y: float | None, ancho_m: Decimal | None, largo_m: Decimal | None, angulo_grados: Decimal | None, version_id: UUID | None,
        concepto_id: UUID | None, quitar_concepto: bool, autor_id: UUID,
    ) -> dict[str, Any]:
        d = await self._repo.domo(domo_id)
        if d is None:
            raise PiezaNoEncontrada(f"El domo {domo_id} no existe o no está en tu alcance.")
        plano = await self._plano(UUID(str(d["plano_id"])))
        if (x is None) != (y is None):
            raise ErrorDeCarpinteria("Para mover el domo manda su x y su y.")
        centro = (x, y) if x is not None and y is not None else (float(d["x"]), float(d["y"]))
        ancho = ancho_m if ancho_m is not None else Decimal(str(d["ancho_m"]))
        largo = largo_m if largo_m is not None else Decimal(str(d["largo_m"]))
        grados = angulo_grados if angulo_grados is not None else Decimal(str(d["angulo_grados"]))
        self._medidas(plano, ancho, largo)
        cambios: dict[str, Any] = {"ancho_m": ancho, "largo_m": largo, "angulo_grados": grados, "centro_wkt": _punto_wkt(*centro)}
        if concepto_id is not None:
            if not await self._repo.concepto_existe(concepto_id):
                raise ErrorDeCarpinteria("Ese concepto no existe en el catálogo de tu organización.")
            cambios["concepto_id"] = str(concepto_id)
        elif quitar_concepto:
            cambios["concepto_id"] = None
        if version_id is not None:
            version = await self._version(version_id, tipo="domo", por_omision="D-01", autor_id=autor_id)
            cambios["version_id"] = str(version["id"])
            cambios["clave"] = str(version["clave"])
        await self._repo.cambiar_domo(domo_id, cambios)
        losa = await self._huecos(domo_id, plano, int(d["version_plano"]), centro, ancho, largo, grados, autor_id)
        await self._repo.cambiar_domo(domo_id, {"losa_trazo_id": str(losa)})
        actual = await self._repo.domo(domo_id)
        version = await self._repo.version(UUID(str(actual["version_id"]))) if actual and actual["version_id"] else None
        if version is not None:
            await self._seguir_a_sus_medidas(domo_id, version, ancho, largo, autor_id)
        await self._sincronizar(UUID(str(d["obra_id"])))
        return await self._ver(domo_id)

    async def quitar(self, domo_id: UUID) -> None:
        d = await self._repo.domo(domo_id)
        if d is None:
            raise PiezaNoEncontrada(f"El domo {domo_id} no existe o no está en tu alcance.")
        await self._repo.quitar_domo(domo_id)
        await self._sincronizar(UUID(str(d["obra_id"])))
