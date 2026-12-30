"""Lo que cambia una losa rehace la obra en el momento: lo medido del muro con acabados y del vano con artefacto queda como al sincronizar a mano."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from obractrl.application.casos_uso.tomas_de_elemento import SincronizarTomas
from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import control, presupuesto
from tests.integracion.test_rastro_de_artefactos_endtoend import _sincronizar
from tests.integracion.test_vano_completo_endtoend import (
    artefacto,
    casa_con_boquillas,
    poner,
    vano,
)

__all__ = ["control", "presupuesto"]

TRES = ["Repello", "Fina", "Pintura Titan"]
HUECO = "POLYGON((9.01 -9, 12 -9, 12 -1, 9.01 -1, 9.01 -9))"
AL_SUR = "POLYGON((0 -15, 9 -15, 9 -10, 0 -10, 0 -15))"


async def casa_con_acabados(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> CasaDePartidas:
    """El muro de en medio (x = 9) y el del sur llevan acabados por cara y un vano con su artefacto."""
    casa = await casa_con_boquillas(control, escenario, presupuesto, levantar=False)
    casa.plantilla = await casa.artefacto("Con acabados", TRES, TRES)
    await casa.levantar()
    a = await artefacto(casa)
    await poner(casa, a, await vano(casa, casa.muros[("pb", 6)], "puerta", "5"))
    await poner(casa, a, await vano(casa, casa.muros[("pb", 0)], "ventana", "4", ancho="1.2"))
    await _sincronizar(control, escenario)
    return casa


async def medido(casa: CasaDePartidas) -> dict[str, float]:
    """Todo lo medido de la obra tal como está guardado, sin sincronizar."""
    filas = await ok(await casa.c.get(f"{API}/obras/{casa.e.obra_id}/cuantificacion"))
    return {f["nodo_id"]: round(float(f["cantidad_medida"]), 4) for f in filas if f["cantidad_medida"] not in (None, 0)}


async def losa(casa: CasaDePartidas, zona: int) -> str:
    plano = await ok(await casa.c.get(f"{API}/planos/{casa.hoja['pb']}/zonas-de-losa"))
    return str(next(z for z in plano["zonas"] if z["id"] == casa.nivel[zona])["losas"][0]["trazo_id"])


async def trazar(casa: CasaDePartidas, wkt: str) -> str:
    cuerpo = {"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []}
    return str((await ok(await casa.c.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json=cuerpo), 201))["trazo_id"])


async def cambiar_zona(casa: CasaDePartidas, zona: int, **cambios: Any) -> None:
    plano = await ok(await casa.c.get(f"{API}/planos/{casa.hoja['pb']}/zonas-de-losa"))
    z = next(z for z in plano["zonas"] if z["id"] == casa.nivel[zona])
    cuerpo = {k: z[k] for k in ("nombre", "altura_libre_m", "espesor_m", "cota_piso_m", "tipo_de_losa", "uso_de_losa", "sin_losa")}
    await ok(await casa.c.put(f"{API}/zonas-de-losa/{casa.nivel[zona]}", json=cuerpo | cambios))


# Cada operación devuelve lo que se hace, después de preparar (y sincronizar) lo que necesita antes.
Operacion = Callable[[CasaDePartidas], Awaitable[Callable[[], Awaitable[Any]]]]


async def dar_el_papel(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await trazar(casa, AL_SUR)
    return lambda: casa.c.put(f"{API}/trazos/{t}/losa", json={"zona_id": casa.nivel[1]})


async def quitar_el_papel(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    return lambda: casa.c.put(f"{API}/trazos/{t}/losa", json={"zona_id": None})


async def cambiar_el_espesor(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    return lambda: casa.c.put(f"{API}/trazos/{t}/losa", json={"zona_id": casa.nivel[2], "espesor_m": "0.90"})


async def borrarla(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    return lambda: casa.c.delete(f"{API}/trazos/{t}")


async def borrar_varias(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    ids = [await losa(casa, 1), await losa(casa, 2)]
    return lambda: casa.c.post(f"{API}/trazos/eliminar", json={"trazo_ids": ids})


async def moverla(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    return lambda: casa.c.post(f"{API}/trazos/transformar", json={"trazo_ids": [t], "dx": 100, "dy": 0, "grados": 0})


async def girarla(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    return lambda: casa.c.post(f"{API}/trazos/transformar", json={"trazo_ids": [t], "dx": 0, "dy": 0, "grados": 180, "pivote": [13, 0]})


async def recortarle_un_hueco(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    return lambda: casa.c.post(f"{API}/trazos/{t}/huecos", json={"geometria_wkt": HUECO})


async def quitarle_un_hueco(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    t = await losa(casa, 2)
    hueco = await ok(await casa.c.post(f"{API}/trazos/{t}/huecos", json={"geometria_wkt": HUECO}), 201)
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.delete(f"{API}/trazos/{t}/huecos/{hueco['hueco_id']}")


async def dejarla_como_vacio(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    return lambda: cambiar_zona(casa, 2, sin_losa=True)


async def cambiarle_la_altura(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    return lambda: cambiar_zona(casa, 2, altura_libre_m="2.00")


async def cambiarle_la_cota(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    return lambda: cambiar_zona(casa, 2, cota_piso_m="1.50")


async def borrar_la_zona(casa: CasaDePartidas) -> Callable[[], Awaitable[Any]]:
    return lambda: casa.c.delete(f"{API}/zonas-de-losa/{casa.nivel[2]}")


@pytest.mark.parametrize(
    "operacion",
    [
        dar_el_papel, quitar_el_papel, cambiar_el_espesor, borrarla, borrar_varias, moverla, girarla, recortarle_un_hueco, quitarle_un_hueco,
        dejarla_como_vacio, cambiarle_la_altura, cambiarle_la_cota, borrar_la_zona,
    ],
    ids=lambda f: f.__name__,
)
async def test_lo_que_cambia_una_losa_rehace_la_obra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], operacion: Operacion
) -> None:
    casa = await casa_con_acabados(control, escenario, presupuesto)
    hacer = await operacion(casa)
    antes = await medido(casa)
    r = await hacer()
    if r is not None:
        assert r.is_success, r.text
    despues = await medido(casa)
    await _sincronizar(control, escenario)
    a_mano = await medido(casa)
    assert despues == a_mano, f"antes {sorted(antes.values())} · quedó {sorted(despues.values())} · a mano {sorted(a_mano.values())}"
    print("cambió" if antes != a_mano else "igual")


@pytest.mark.parametrize("operacion", [borrar_varias, quitar_el_papel, borrar_la_zona], ids=lambda f: f.__name__)
async def test_la_obra_se_rehace_una_sola_vez(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], operacion: Operacion, monkeypatch: pytest.MonkeyPatch
) -> None:
    casa = await casa_con_acabados(control, escenario, presupuesto)
    hacer = await operacion(casa)
    veces: list[Any] = []
    original = SincronizarTomas.de_la_obra

    async def contada(self: SincronizarTomas, obra_id: Any) -> None:
        veces.append(obra_id)
        await original(self, obra_id)

    monkeypatch.setattr(SincronizarTomas, "de_la_obra", contada)
    r = await hacer()
    assert r is None or r.is_success, r.text
    assert len(veces) == 1
