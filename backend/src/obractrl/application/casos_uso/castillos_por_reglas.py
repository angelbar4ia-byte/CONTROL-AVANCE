"""Dejar los castillos de una hoja como dicen sus reglas (fase 2.2): lo comparten la red de muros (al rehacer recortes) y las acciones sobre los castillos.

Aparte de `castillos_de_la_red` para que `red_de_muros` pueda llamarlo sin un import circular. Ver el docstring de `castillos_de_la_red` y el dominio
(`domain.cuantificacion.castillos_de_la_red`) para las reglas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.puertos.castillos_de_la_red import RepositorioCastillosDeRed
from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ORIGEN_REGLA,
    CastilloGuardado,
    PlanDeTramo,
    ReglasDeCastillos,
    VanoParaJamba,
    plan_del_tramo,
    reconciliar,
    red_en_memoria,
    tramo_de_cargo,
)
from obractrl.domain.cuantificacion.elementos_parametricos import normalizar_parametros
from obractrl.domain.cuantificacion.red_de_muros import RedDeMuros

__all__ = ["PlanesDeLaHoja", "ancho_del_elemento", "guardado_de", "planes_de_la_hoja", "rango_del_elemento", "reglas_de", "rehacer_castillos"]

_ANCHO_DE_RESPALDO_M = Decimal("0.15")


def ancho_del_elemento(elemento: dict[str, Any]) -> Decimal:
    """Lo que ocupa a lo largo del muro un castillo de la biblioteca (el `largo` de su sección)."""
    return Decimal(str(normalizar_parametros(elemento["tipo"], dict(elemento["parametros"] or {}))["largo"]))


def rango_del_elemento(elemento: dict[str, Any]) -> tuple[Decimal, Decimal]:
    """(sección = ancho × largo, área de varilla = piezas × número²) de un castillo de la biblioteca. El armex ya viene como el menor de los armados (4 varillas del no. 2)."""
    p = normalizar_parametros(elemento["tipo"], dict(elemento["parametros"] or {}))
    return Decimal(str(p["largo"])) * Decimal(str(p["ancho"])), Decimal(int(p["n_var"])) * Decimal(int(p["no_var"])) ** 2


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
        regla=f.get("regla"), tipo_a_mano=bool(f.get("tipo_a_mano")),
    )


@dataclass
class PlanesDeLaHoja:
    """Lo que pide cada tramo de la hoja (su artefacto o, sin él, la hoja), el ancho de cada tipo de castillo que se puede colocar y los avisos de los artefactos."""

    planes: dict[str, PlanDeTramo] = field(default_factory=dict)
    anchos: dict[str, Decimal] = field(default_factory=dict)
    rangos: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    """tipo → (sección, área de varilla): con ellos gana un tipo en un nodo que comparten varios muros."""
    avisos: list[str] = field(default_factory=list)
    reglas: ReglasDeCastillos = field(default_factory=ReglasDeCastillos)


async def planes_de_la_hoja(repo: RepositorioCastillosDeRed, plano_id: UUID, version_plano: int, dominio: RedDeMuros) -> PlanesDeLaHoja:
    """Qué castillos pide cada tramo de la hoja: los del artefacto del muro (su tipo y su separación) o, si no tiene artefacto, los de la regla de la hoja (D-661)."""
    reglas = reglas_de(await repo.reglas(plano_id))
    artefactos = await repo.artefactos_de_los_tramos(plano_id, version_plano)
    driver = await repo.separacion_del_driver(plano_id) if artefactos else None
    planes: dict[str, PlanDeTramo] = {}
    avisos: list[str] = []
    for tramo_id in dominio.tramos:
        elementos = artefactos.get(UUID(tramo_id))
        plan, de_este = plan_del_tramo(elementos, reglas, separacion_del_driver=driver)
        planes[tramo_id] = plan
        avisos.extend(a for a in de_este if a not in avisos)
    refs = {reglas.elemento_ref}
    for p in planes.values():
        refs.update(r for r in (p.nodo_ref, p.inter_ref, p.jamba_ref) if r)
    anchos: dict[str, Decimal] = {}
    rangos: dict[str, tuple[Decimal, Decimal]] = {}
    for ref in sorted(refs):
        elemento = await repo.elemento(ref)
        if elemento is not None:
            anchos[ref] = ancho_del_elemento(elemento)
            rangos[ref] = rango_del_elemento(elemento)
    # Sin el castillo del artefacto en la biblioteca no se coloca ese tipo (el aviso lo dice); sin el de la hoja, tampoco las reglas de la hoja.
    for ref in sorted(refs - set(anchos) - {reglas.elemento_ref}):
        avisos.append(f"El castillo {ref} no está en la biblioteca de elementos: no se coloca nada de ese tipo.")
    return PlanesDeLaHoja(planes, anchos, rangos, avisos, reglas)


async def rehacer_castillos(repo: RepositorioCastillosDeRed, plano_id: UUID, version_plano: int, dominio: RedDeMuros, escala: float) -> list[UUID]:
    """Deja los castillos de una hoja como dicen sus reglas y anota a qué tramo se carga cada uno. Devuelve los tramos cuyo ancho cargado CAMBIÓ (los que hay que recalcular).

    Los castillos de un tramo salen del artefacto de su muro (tipo y separación) y, sin artefacto, de la regla de la hoja (D-661). Dentro de la transacción de quien llama. Lo que
    quien cuantifica hizo a mano no se toca: los movidos, los quitados, los agregados y los de tipo cambiado a mano se conservan."""
    hoja = await planes_de_la_hoja(repo, plano_id, version_plano, dominio)
    reglas = hoja.reglas
    antes = await repo.cargado_por_tramo(plano_id, version_plano)
    filas = await repo.de_la_hoja(plano_id, version_plano)
    ancho_hoja = hoja.anchos.get(reglas.elemento_ref, _ANCHO_DE_RESPALDO_M)
    vanos = [
        VanoParaJamba(str(v["id"]), str(v["tramo_id"]), Decimal(str(v["posicion_m"])), Decimal(str(v["ancho_m"])), bool(v.get("con_jambas")))
        for v in await repo.vanos_de_los_tramos(plano_id, version_plano)
    ]
    # La red en memoria (muros que se tocan) se construye UNA vez por recálculo y la usan la regla y el cargo de cada castillo.
    memoria = red_en_memoria(dominio, escala, hoja.planes, hoja.anchos, ancho_hoja)
    r = reconciliar(dominio, reglas, [guardado_de(f) for f in filas], escala=escala, ancho_m=ancho_hoja, vanos=vanos, planes=hoja.planes, anchos=hoja.anchos, rangos=hoja.rangos, memoria=memoria)
    for c in r.crear:
        ref = c.elemento_ref or reglas.elemento_ref
        await repo.crear(
            uuid4(), plano_id=plano_id, version_plano=version_plano, nodo_id=UUID(c.nodo_id) if c.nodo_id else None, tramo_id=UUID(c.tramo_id) if c.tramo_id else None,
            distancia_m=c.distancia_m, elemento_ref=ref, ancho_m=hoja.anchos[ref], origen=ORIGEN_REGLA, regla=c.regla.value, clave=c.clave,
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
    for castillo_id, clave in r.renombrar:
        await repo.fijar_clave(UUID(castillo_id), clave)
    # Los castillos de regla siguen el tipo que dice el artefacto de su tramo (o la hoja): su ancho cambia con él. Uno cuyo tipo se cambió a mano lo conserva; los manuales, también.
    for f in filas:
        if f["origen"] != ORIGEN_REGLA or str(f["id"]) in r.borrar or f.get("tipo_a_mano"):
            continue
        nuevo = r.tipos.get(str(f["id"]))
        if nuevo is not None and nuevo in hoja.anchos and (str(f["elemento_ref"]) != nuevo or Decimal(str(f["ancho_m"])) != hoja.anchos[nuevo]):
            await repo.fijar_elemento(UUID(str(f["id"])), elemento_ref=nuevo, ancho_m=hoja.anchos[nuevo])
    cargos: dict[UUID, UUID | None] = {}
    for f in await repo.de_la_hoja(plano_id, version_plano):
        cargo = (
            None
            if f["suprimido"]
            else tramo_de_cargo(
                dominio, nodo_id=str(f["nodo_id"]) if f["nodo_id"] else None, tramo_id=str(f["tramo_id"]) if f["tramo_id"] else None,
                escala=escala, ref=str(f["elemento_ref"]), planes=hoja.planes, memoria=memoria,
            )
        )
        cargos[UUID(str(f["id"]))] = UUID(cargo) if cargo else None
    await repo.fijar_cargos(cargos)
    despues = await repo.cargado_por_tramo(plano_id, version_plano)
    return [t for t in dict.fromkeys([*antes, *despues]) if antes.get(t, Decimal(0)) != despues.get(t, Decimal(0))]
