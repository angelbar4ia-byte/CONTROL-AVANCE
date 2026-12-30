"""Lo medido sigue al momento a lo que cambia: después de cada gesto, lo guardado es lo mismo que da rehacer la obra a mano, y la obra se rehace una sola vez."""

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
from tests.integracion.test_rastro_de_artefactos_endtoend import _sincronizar, _sql

__all__ = ["control", "presupuesto"]

TRES = ["Repello", "Fina", "Pintura Titan"]
Gesto = Callable[[], Awaitable[Any]]
Caso = Callable[[CasaDePartidas], Awaitable[Gesto]]


async def casa_viva(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> CasaDePartidas:
    """La casa de capas con acabados por cara en sus muros, un revestimiento posible y el tipo «baño» con piso y azulejo."""
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.arbol((("ACABADOS", ("ACABADOS FACHADAS",), "ACA-05010", "m2"),))
    casa.plantilla = await casa.artefacto("Con acabados", TRES, TRES)
    await casa.levantar()
    bano = await tipo_de_espacio(casa, "bano")
    cuerpo = {x: bano[x] for x in ("nombre", "muro_cara_interior", "muro_cara_exterior", "piso", "plafon", "altura_libre_m")}
    cuerpo |= {"piso_concepto_id": casa.ids["ACA-02010"], "azulejo_concepto_id": casa.ids["ACA-02050"], "azulejo_altura_m": "2.10"}
    await ok(await control.put(f"{API}/tipos-de-espacio/{bano['id']}", json=cuerpo))
    return casa


async def tipo_de_espacio(casa: CasaDePartidas, clave: str) -> dict[str, Any]:
    return next(t for t in await ok(await casa.c.get(f"{API}/tipos-de-espacio")) if t["clave"] == clave)


async def medido(casa: CasaDePartidas) -> dict[str, float]:
    """Todo lo medido de la obra tal como está guardado, sin sincronizar."""
    filas = await ok(await casa.c.get(f"{API}/obras/{casa.e.obra_id}/cuantificacion"))
    return {f["nodo_id"]: round(float(f["cantidad_medida"]), 4) for f in filas if f["cantidad_medida"] not in (None, 0)}


# ── El punto de nivel exterior ───────────────────────────────────────────────────────────────────────


async def punto(casa: CasaDePartidas) -> str:
    cuerpo = {"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(4 -11)", "enlaces": []}
    return str((await ok(await casa.c.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json=cuerpo), 201))["trazo_id"])


def cota(casa: CasaDePartidas, trazo: str, cota_m: str | None) -> Awaitable[Any]:
    return casa.c.put(f"{API}/trazos/{trazo}/nivel-exterior", json={"cota_m": cota_m, "rotulo": "Calle"})


async def con_punto(casa: CasaDePartidas) -> str:
    t = await punto(casa)
    await ok(await cota(casa, t, "-1.20"))
    await _sincronizar(casa.c, casa.e)
    return t


async def poner_el_punto(casa: CasaDePartidas) -> Gesto:
    t = await punto(casa)
    return lambda: cota(casa, t, "-0.50")


async def cambiar_su_cota(casa: CasaDePartidas) -> Gesto:
    t = await con_punto(casa)
    return lambda: cota(casa, t, "-0.50")


async def quitarle_la_cota(casa: CasaDePartidas) -> Gesto:
    t = await con_punto(casa)
    return lambda: cota(casa, t, None)


async def mover_el_punto(casa: CasaDePartidas) -> Gesto:
    t = await con_punto(casa)
    return lambda: casa.c.post(f"{API}/trazos/transformar", json={"trazo_ids": [t], "dx": 300, "dy": 0, "grados": 0})


async def borrar_el_punto(casa: CasaDePartidas) -> Gesto:
    t = await con_punto(casa)
    return lambda: casa.c.delete(f"{API}/trazos/{t}")


# ── Los cuartos ──────────────────────────────────────────────────────────────────────────────────────


async def recinto(casa: CasaDePartidas) -> dict[str, Any]:
    return (await ok(await casa.c.get(f"{API}/planos/{casa.hoja['pb']}/recintos")))["recintos"][0]


def confirmacion(casa: CasaDePartidas, firma: str, tipo: str = "bano") -> Awaitable[Any]:
    return casa.c.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"version_plano": 1, "firma": firma, "nombre": "Cuarto", "tipo": tipo})


async def con_bano(casa: CasaDePartidas) -> tuple[str, dict[str, Any]]:
    r = await recinto(casa)
    espacio = (await ok(await confirmacion(casa, r["firma"]), 201))["espacio_id"]
    await _sincronizar(casa.c, casa.e)
    return str(espacio), r


async def confirmar_el_cuarto(casa: CasaDePartidas) -> Gesto:
    r = await recinto(casa)
    return lambda: confirmacion(casa, r["firma"])


async def cambiar_el_tipo_del_cuarto(casa: CasaDePartidas) -> Gesto:
    espacio, _ = await con_bano(casa)
    return lambda: casa.c.put(f"{API}/espacios/{espacio}", json={"nombre": "Cuarto", "tipo": "recamara"})


async def quitarle_el_contorno(casa: CasaDePartidas) -> Gesto:
    espacio, _ = await con_bano(casa)
    return lambda: casa.c.delete(f"{API}/espacios/{espacio}/contorno")


async def dibujarle_el_contorno(casa: CasaDePartidas) -> Gesto:
    espacio, r = await con_bano(casa)
    await ok(await casa.c.delete(f"{API}/espacios/{espacio}/contorno"))
    await _sincronizar(casa.c, casa.e)
    cuerpo = {"plano_id": casa.hoja["pb"], "version_plano": 1, "vertices": r["contorno_pano"]}
    return lambda: casa.c.put(f"{API}/espacios/{espacio}/contorno", json=cuerpo)


def divisoria(casa: CasaDePartidas, r: dict[str, Any]) -> Awaitable[Any]:
    xs, ys = [p[0] for p in r["contorno"]], [p[1] for p in r["contorno"]]
    x = (min(xs) + max(xs)) / 2
    return casa.c.post(f"{API}/planos/{casa.hoja['pb']}/lineas-divisorias", json={"version_plano": 1, "desde": {"x": x, "y": min(ys)}, "hasta": {"x": x, "y": max(ys)}})


async def poner_una_divisoria(casa: CasaDePartidas) -> Gesto:
    _, r = await con_bano(casa)
    return lambda: divisoria(casa, r)


async def quitar_la_divisoria(casa: CasaDePartidas) -> Gesto:
    _, r = await con_bano(casa)
    d = await ok(await divisoria(casa, r), 201)
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.delete(f"{API}/lineas-divisorias/{d['id']}")


# ── La escala ────────────────────────────────────────────────────────────────────────────────────────


async def cambiar_la_escala(casa: CasaDePartidas) -> Gesto:
    cuerpo = {"punto_a": [0, 0], "punto_b": [10, 0], "distancia_m": "12"}
    return lambda: casa.c.put(f"{API}/planos/{casa.hoja['pb']}/escala", json=cuerpo)


# ── Lo que había que comprobar ───────────────────────────────────────────────────────────────────────


async def reglas_de_castillos(casa: CasaDePartidas) -> Gesto:
    for y in (-20, -25):
        cuerpo = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "desde": {"x": 0, "y": y}, "hasta": {"x": 9, "y": y}}
        await ok(await casa.c.post(f"{API}/planos/{casa.hoja['pb']}/red-de-muros/tramos", json=cuerpo), 201)
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.put(f"{API}/planos/{casa.hoja['pb']}/castillos/reglas", params={"version_plano": 1}, json={"separacion_max_m": "1.5"})


def revestimiento(casa: CasaDePartidas) -> Awaitable[Any]:
    enlace = {
        "medida": "longitud", "factor": "1", "actividad_id": casa.actividad["ACABADOS FACHADAS|ACA-05010"],
        "conversion": {"modo": "area", "mide": "eje", "alt": 2.1},
    }
    cuerpo = {
        "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(2 -10.2, 6 -10.2)", "enlaces": [enlace],
        "revestimiento_muro_id": casa.muros[("pb", 0)], "revestimiento_cara": "fachada",
    }
    return casa.c.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json=cuerpo)


async def con_revestimiento(casa: CasaDePartidas) -> str:
    t = str((await ok(await revestimiento(casa), 201))["trazo_id"])
    await _sincronizar(casa.c, casa.e)
    return t


async def dibujar_un_revestimiento(casa: CasaDePartidas) -> Gesto:
    return lambda: revestimiento(casa)


async def soltar_el_revestimiento(casa: CasaDePartidas) -> Gesto:
    t = await con_revestimiento(casa)
    return lambda: casa.c.put(f"{API}/trazos/{t}/revestimiento", json={"muro_id": None})


async def volver_a_ligarlo(casa: CasaDePartidas) -> Gesto:
    t = await con_revestimiento(casa)
    await ok(await casa.c.put(f"{API}/trazos/{t}/revestimiento", json={"muro_id": None}))
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.put(f"{API}/trazos/{t}/revestimiento", json={"muro_id": casa.muros[("pb", 0)], "cara": "fachada"})


async def borrar_el_revestimiento(casa: CasaDePartidas) -> Gesto:
    t = await con_revestimiento(casa)
    return lambda: casa.c.delete(f"{API}/trazos/{t}")


async def partida_de(casa: CasaDePartidas, rama: str, clave: str) -> dict[str, Any]:
    filas = await _sql(
        "select a.id, a.concepto_id, pn.etapa_id, p.etapa_id as etapa_de_la_rama from actividad a join prototipo_nodo pn on pn.id = a.prototipo_nodo_id "
        "join prototipo_nodo p on p.id = pn.parent_id join concepto c on c.id = a.concepto_id where a.obra_id = :o and p.nombre = :r and c.clave = :c",
        o=str(casa.e.obra_id), r=rama, c=clave,
    )
    return dict(filas[0])


async def quitar_una_partida(casa: CasaDePartidas) -> Gesto:
    p = await partida_de(casa, "PINTURA PA", "ACA-03025")
    return lambda: casa.c.delete(f"{API}/actividades/{p['id']}/partida")


async def quitar_del_todo(casa: CasaDePartidas, rama: str, clave: str) -> tuple[str, str | None]:
    """Quita la partida de esa rama y devuelve su concepto y su etapa, para volverla a agregar."""
    p = await partida_de(casa, rama, clave)
    r = await casa.c.delete(f"{API}/actividades/{p['id']}/partida")
    assert r.status_code == 204, r.text
    etapa = p["etapa_id"] or p["etapa_de_la_rama"]
    return str(p["concepto_id"]), str(etapa) if etapa else None


async def agregar_una_partida(casa: CasaDePartidas) -> Gesto:
    concepto, etapa = await quitar_del_todo(casa, "PINTURA PA", "ACA-03025")
    await quitar_del_todo(casa, "PINTURA PB", "ACA-03025")
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.post(f"{API}/obras/{casa.e.obra_id}/partidas", json={"concepto_id": concepto, "etapa_id": etapa})


async def mover_una_partida_de_etapa(casa: CasaDePartidas) -> Gesto:
    """La pintura se queda en dos partidas adicionales, sin rama: el nivel de su etapa dice en cuál cuenta cada planta."""
    concepto, _ = await quitar_del_todo(casa, "PINTURA PA", "ACA-03025")
    await quitar_del_todo(casa, "PINTURA PB", "ACA-03025")
    etapas = {}
    for clave, nivel in (("DE-PB", 1), ("SIN-NIVEL", None), ("DE-PA", 2)):
        fila = await _sql(
            "insert into etapa_constructiva (id, org_id, clave, descripcion, orden, nivel_id) values (gen_random_uuid(), :o, :k, :k, 9, cast(:n as uuid)) returning id",
            o=str(casa.e.org_id), k=clave, n=casa.presupuesto["nivel"][nivel] if nivel else None,
        )
        etapas[clave] = str(fila[0]["id"])
    nuevas = [await ok(await casa.c.post(f"{API}/obras/{casa.e.obra_id}/partidas", json={"concepto_id": concepto, "etapa_id": etapas[k]}), 201) for k in ("DE-PB", "SIN-NIVEL")]
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.put(f"{API}/actividades/{nuevas[1]['actividad_id']}/ubicacion", json={"etapa_id": etapas["DE-PA"]})


async def renombrar_una_rama(casa: CasaDePartidas) -> Gesto:
    # La obra de las pruebas tomó su versión antes de que existieran estas ramas: sin versión, el árbol propio se copia del vivo.
    await _sql("update obra set prototipo_version_id = null where id = :o", o=str(casa.e.obra_id))
    await ok(await casa.c.post(f"{API}/obras/{casa.e.obra_id}/arbol/propio"), 201)
    await _sincronizar(casa.c, casa.e)
    nodo = await _sql(
        "select n.id from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id where o.id = :o and n.nombre = 'PINTURA FACHADA'", o=str(casa.e.obra_id)
    )
    return lambda: casa.c.patch(f"{API}/obras/{casa.e.obra_id}/arbol/nodos/{nodo[0]['id']}", json={"nombre": "PINTURA DE BARDAS"})


async def hoja_suelta_con_un_muro(casa: CasaDePartidas) -> str:
    """Una hoja sin losas (la de una planta no se puede cambiar de planta) con un muro en la planta baja."""
    hoja = str((await casa.c.post(f"{API}/obras/{casa.e.obra_id}/planos", json={"nombre": "OTRA", "archivo_url": "e2e/p.pdf"})).json()["id"])
    await ok(await casa.c.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": casa.planta["pb"]}))
    cuerpo = {
        "version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "muro_plantilla_id": casa.plantilla,
        "desde": {"x": 0, "y": -30}, "hasta": {"x": 7, "y": -30},
    }
    await ok(await casa.c.post(f"{API}/planos/{hoja}/red-de-muros/tramos", json=cuerpo), 201)
    await _sincronizar(casa.c, casa.e)
    return hoja


async def asignar_la_hoja_a_otra_planta(casa: CasaDePartidas) -> Gesto:
    hoja = await hoja_suelta_con_un_muro(casa)
    return lambda: casa.c.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": casa.planta["pa"]})


async def autorizar_un_driver_de_la_obra(casa: CasaDePartidas) -> Gesto:
    """Un muro confinado suelto (fuera de la red) con los castillos estimados: la separación del driver dice cuántos m² le descuentan."""
    estimada = await casa.artefacto("Estimada", TRES, TRES, elementos=[{"ref": "K-1"}])
    cuerpo = {
        "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 -20, 10 -20)", "grosor_m": "0.15", "alineacion": "centro",
        "muro_plantilla_id": estimada, "muro_nivel_id": casa.presupuesto["nivel"][1], "enlaces": [],
    }
    await ok(await casa.c.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json=cuerpo), 201)
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.put(f"{API}/obras/{casa.e.obra_id}/drivers/separacion_castillos", json={"valor": "0.50"})


async def cambiar_los_metros_de_un_cuarto(casa: CasaDePartidas) -> Gesto:
    espacio, _ = await con_bano(casa)
    await ok(await casa.c.delete(f"{API}/espacios/{espacio}/contorno"))
    await _sincronizar(casa.c, casa.e)
    return lambda: casa.c.put(f"{API}/espacios/{espacio}", json={"nombre": "Cuarto", "tipo": "bano", "area_m2": "12"})


GESTOS: list[Caso] = [
    poner_el_punto, cambiar_su_cota, quitarle_la_cota, mover_el_punto, borrar_el_punto,
    confirmar_el_cuarto, cambiar_el_tipo_del_cuarto, quitarle_el_contorno, dibujarle_el_contorno, poner_una_divisoria, quitar_la_divisoria,
    cambiar_la_escala, reglas_de_castillos, dibujar_un_revestimiento, soltar_el_revestimiento, volver_a_ligarlo, borrar_el_revestimiento,
    quitar_una_partida, agregar_una_partida, mover_una_partida_de_etapa, renombrar_una_rama, asignar_la_hoja_a_otra_planta, autorizar_un_driver_de_la_obra,
    cambiar_los_metros_de_un_cuarto,
]


@pytest.mark.parametrize("caso", GESTOS, ids=lambda f: f.__name__)
async def test_lo_guardado_es_lo_que_da_rehacer_la_obra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], caso: Caso, monkeypatch: pytest.MonkeyPatch
) -> None:
    casa = await casa_viva(control, escenario, presupuesto)
    gesto = await caso(casa)
    antes = await medido(casa)
    veces: list[Any] = []
    original = SincronizarTomas.de_la_obra

    async def contada(self: SincronizarTomas, obra_id: Any) -> None:
        veces.append(obra_id)
        await original(self, obra_id)

    monkeypatch.setattr(SincronizarTomas, "de_la_obra", contada)
    r = await gesto()
    assert r.is_success, r.text
    hechas = len(veces)
    despues = await medido(casa)
    await _sincronizar(control, escenario)
    a_mano = await medido(casa)
    cambio = antes != a_mano
    viejo = despues != a_mano
    print(f"RESULTADO {caso.__name__} cambia={cambio} viejo={viejo} veces={hechas}")
    assert cambio, "el gesto no cambia nada medido: la prueba no probaría nada"
    assert not viejo, f"quedó {sorted(despues.values())} · a mano {sorted(a_mano.values())}"
    assert hechas == 1
