"""Dejar los castillos de una hoja como dicen sus reglas (fase 2.2): lo comparten la red de muros (al rehacer recortes) y las acciones sobre los castillos.

Aparte de `castillos_de_la_red` para que `red_de_muros` pueda llamarlo sin un import circular. Ver el docstring de `castillos_de_la_red` y el dominio
(`domain.cuantificacion.castillos_de_la_red`) para las reglas.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.puertos.castillos_de_la_red import RepositorioCastillosDeRed
from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ORIGEN_REGLA,
    CastilloGuardado,
    ReglasDeCastillos,
    VanoParaJamba,
    reconciliar,
    tramo_de_cargo,
)
from obractrl.domain.cuantificacion.elementos_parametricos import normalizar_parametros
from obractrl.domain.cuantificacion.red_de_muros import RedDeMuros

__all__ = ["ancho_del_elemento", "guardado_de", "reglas_de", "rehacer_castillos"]

_ANCHO_DE_RESPALDO_M = Decimal("0.15")


def ancho_del_elemento(elemento: dict[str, Any]) -> Decimal:
    """Lo que ocupa a lo largo del muro un castillo de la biblioteca (el `largo` de su sección)."""
    return Decimal(str(normalizar_parametros(elemento["tipo"], dict(elemento["parametros"] or {}))["largo"]))


def reglas_de(fila: dict[str, Any] | None) -> ReglasDeCastillos:
    """Las reglas de una hoja (lo que guarda `muro_castillo_reglas`) como reglas de dominio; sin fila, las de por defecto."""
    if fila is None:
        return ReglasDeCastillos()
    sep = fila.get("separacion_max_m")
    return ReglasDeCastillos(
        extremos=bool(fila["extremos"]), esquinas=bool(fila["esquinas"]), tes=bool(fila["tes"]), cruces=bool(fila["cruces"]), jambas=bool(fila["jambas"]),
        separacion_max_m=Decimal(str(sep)) if sep is not None else None, elemento_ref=str(fila["elemento_ref"]),
    )


def guardado_de(f: dict[str, Any]) -> CastilloGuardado:
    return CastilloGuardado(
        id=str(f["id"]), ancho_m=Decimal(str(f["ancho_m"])), origen=str(f["origen"]), clave=f.get("clave"), suprimido=bool(f["suprimido"]), movido=bool(f["movido"]),
        nodo_id=str(f["nodo_id"]) if f.get("nodo_id") else None, tramo_id=str(f["tramo_id"]) if f.get("tramo_id") else None,
        distancia_m=Decimal(str(f["distancia_m"])) if f.get("distancia_m") is not None else None,
        regla=f.get("regla"),
    )


async def rehacer_castillos(repo: RepositorioCastillosDeRed, plano_id: UUID, version_plano: int, dominio: RedDeMuros, escala: float) -> list[UUID]:
    """Deja los castillos de la hoja como dicen sus reglas y anota a qué tramo se carga cada uno. Devuelve los tramos cuyo ancho cargado CAMBIÓ (los que hay que recalcular).

    Dentro de la transacción de quien llama. Sin el castillo de las reglas en la biblioteca no hay nada que colocar por reglas: se quitan los de regla que nadie tocó y se
    conservan los manuales y los movidos."""
    reglas = reglas_de(await repo.reglas(plano_id))
    antes = await repo.cargado_por_tramo(plano_id, version_plano)
    filas = await repo.de_la_hoja(plano_id, version_plano)
    elemento = await repo.elemento(reglas.elemento_ref)
    if elemento is None:
        reglas = ReglasDeCastillos(False, False, False, False, False, None, reglas.elemento_ref)
        ancho = _ANCHO_DE_RESPALDO_M
    else:
        ancho = ancho_del_elemento(elemento)
    # Sin el castillo de las reglas en la biblioteca no se coloca nada, tampoco las jambas de los vanos que las piden.
    vanos = [
        VanoParaJamba(str(v["id"]), str(v["tramo_id"]), Decimal(str(v["posicion_m"])), Decimal(str(v["ancho_m"])), bool(v.get("con_jambas")) and elemento is not None)
        for v in await repo.vanos_de_los_tramos(plano_id, version_plano)
    ]
    r = reconciliar(dominio, reglas, [guardado_de(f) for f in filas], escala=escala, ancho_m=ancho, vanos=vanos)
    for c in r.crear:
        await repo.crear(
            uuid4(), plano_id=plano_id, version_plano=version_plano, nodo_id=UUID(c.nodo_id) if c.nodo_id else None, tramo_id=UUID(c.tramo_id) if c.tramo_id else None,
            distancia_m=c.distancia_m, elemento_ref=reglas.elemento_ref, ancho_m=ancho, origen=ORIGEN_REGLA, regla=c.regla.value, clave=c.clave,
            vano_id=UUID(c.vano_id) if c.vano_id else None, lado=c.lado,
        )
    for castillo_id, c in r.mover:
        await repo.poner_donde(UUID(castillo_id), nodo_id=UUID(c.nodo_id) if c.nodo_id else None, tramo_id=UUID(c.tramo_id) if c.tramo_id else None, distancia_m=c.distancia_m)
    por_id = {str(f["id"]): f for f in filas}
    for castillo_id, distancia in r.recortar:
        f = por_id[castillo_id]
        await repo.poner_donde(UUID(castillo_id), nodo_id=None, tramo_id=UUID(str(f["tramo_id"])), distancia_m=distancia)
    for castillo_id, regla in r.reclasificar:
        await repo.fijar_regla(UUID(castillo_id), regla)
    await repo.borrar([UUID(i) for i in r.borrar])
    # Los castillos de regla siguen el castillo de la biblioteca de las reglas (su ancho cambia si el elemento cambió de sección); los manuales conservan el suyo.
    if elemento is not None:
        for f in filas:
            if f["origen"] == ORIGEN_REGLA and str(f["id"]) not in r.borrar and (str(f["elemento_ref"]) != reglas.elemento_ref or Decimal(str(f["ancho_m"])) != ancho):
                await repo.fijar_elemento(UUID(str(f["id"])), elemento_ref=reglas.elemento_ref, ancho_m=ancho)
    cargos: dict[UUID, UUID | None] = {}
    for f in await repo.de_la_hoja(plano_id, version_plano):
        cargo = None if f["suprimido"] else tramo_de_cargo(dominio, nodo_id=str(f["nodo_id"]) if f["nodo_id"] else None, tramo_id=str(f["tramo_id"]) if f["tramo_id"] else None)
        cargos[UUID(str(f["id"]))] = UUID(cargo) if cargo else None
    await repo.fijar_cargos(cargos)
    despues = await repo.cargado_por_tramo(plano_id, version_plano)
    return [t for t in dict.fromkeys([*antes, *despues]) if antes.get(t, Decimal(0)) != despues.get(t, Decimal(0))]
