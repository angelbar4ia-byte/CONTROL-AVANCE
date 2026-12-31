"""Lo medido sigue al momento a lo que cambia: después de cada gesto, lo guardado es lo mismo que da rehacer la obra a mano, y la obra se rehace una sola vez."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx
import pytest

from obractrl.application.casos_uso.tomas_de_elemento import SincronizarTomas
from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import ContextoSesion, Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import control, presupuesto
from tests.integracion.test_rastro_de_artefactos_endtoend import _sincronizar, _sql
from tests.integracion.test_recintos_endtoend import _cliente

__all__ = ["control", "presupuesto"]

TRES = ["Repello", "Fina", "Pintura Titan"]
Gesto = Callable[[], Awaitable[Any]]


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


# ── Los cuartos ──────────────────────────────────────────────────────────────────────────────────────


async def recinto(casa: CasaDePartidas) -> dict[str, Any]:
    return (await ok(await casa.c.get(f"{API}/planos/{casa.hoja['pb']}/recintos")))["recintos"][0]


def confirmacion(casa: CasaDePartidas, firma: str, tipo: str = "bano") -> Awaitable[Any]:
    return casa.c.post(f"{API}/planos/{casa.hoja['pb']}/recintos/confirmar", json={"version_plano": 1, "firma": firma, "nombre": "Cuarto", "tipo": tipo})


async def con_bano(casa: CasaDePartidas) -> str:
    r = await recinto(casa)
    return str((await ok(await confirmacion(casa, r["firma"]), 201))["espacio_id"])


def divisoria(casa: CasaDePartidas, r: dict[str, Any]) -> Awaitable[Any]:
    xs, ys = [p[0] for p in r["contorno"]], [p[1] for p in r["contorno"]]
    x = (min(xs) + max(xs)) / 2
    return casa.c.post(f"{API}/planos/{casa.hoja['pb']}/lineas-divisorias", json={"version_plano": 1, "desde": {"x": x, "y": min(ys)}, "hasta": {"x": x, "y": max(ys)}})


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


async def partida_de(casa: CasaDePartidas, rama: str, clave: str) -> dict[str, Any]:
    filas = await _sql(
        "select a.id, a.concepto_id, pn.etapa_id, p.etapa_id as etapa_de_la_rama from actividad a join prototipo_nodo pn on pn.id = a.prototipo_nodo_id "
        "join prototipo_nodo p on p.id = pn.parent_id join concepto c on c.id = a.concepto_id where a.obra_id = :o and p.nombre = :r and c.clave = :c",
        o=str(casa.e.obra_id), r=rama, c=clave,
    )
    return dict(filas[0])


async def quitar_del_todo(casa: CasaDePartidas, rama: str, clave: str) -> tuple[str, str | None]:
    """Quita la partida de esa rama y devuelve su concepto y su etapa, para volverla a agregar."""
    p = await partida_de(casa, rama, clave)
    r = await casa.c.delete(f"{API}/actividades/{p['id']}/partida")
    assert r.status_code == 204, r.text
    etapa = p["etapa_id"] or p["etapa_de_la_rama"]
    return str(p["concepto_id"]), str(etapa) if etapa else None


async def hoja_suelta_con_un_muro(casa: CasaDePartidas) -> str:
    """Una hoja sin losas (la de una planta no se puede cambiar de planta) con un muro en la planta baja."""
    hoja = str((await casa.c.post(f"{API}/obras/{casa.e.obra_id}/planos", json={"nombre": "OTRA", "archivo_url": "e2e/p.pdf"})).json()["id"])
    await ok(await casa.c.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": casa.planta["pb"]}))
    cuerpo = {
        "version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "muro_plantilla_id": casa.plantilla,
        "desde": {"x": 0, "y": -30}, "hasta": {"x": 7, "y": -30},
    }
    await ok(await casa.c.post(f"{API}/planos/{hoja}/red-de-muros/tramos", json=cuerpo), 201)
    return hoja


async def historia(casa: CasaDePartidas) -> AsyncIterator[tuple[str, Gesto]]:
    """Los gestos, uno tras otro sobre la misma casa: lo que va entre un `yield` y el siguiente solo prepara el que sigue."""
    hoja, espacios = casa.hoja["pb"], f"{API}/espacios"

    # El punto de nivel exterior.
    t = await punto(casa)
    yield "poner_el_punto", lambda: cota(casa, t, "-0.50")
    yield "cambiar_su_cota", lambda: cota(casa, t, "-1.20")
    yield "quitarle_la_cota", lambda: cota(casa, t, None)
    await ok(await cota(casa, t, "-0.50"))
    yield "mover_el_punto", lambda: casa.c.post(f"{API}/trazos/transformar", json={"trazo_ids": [t], "dx": 300, "dy": 0, "grados": 0})
    assert (await casa.c.delete(f"{API}/trazos/{t}")).is_success
    otro = await punto(casa)
    await ok(await cota(casa, otro, "-1.20"))
    yield "borrar_el_punto", lambda: casa.c.delete(f"{API}/trazos/{otro}")

    # El cuarto.
    r = await recinto(casa)
    yield "confirmar_el_cuarto", lambda: confirmacion(casa, r["firma"])
    espacio = next(str(x["espacio_id"]) for x in (await ok(await casa.c.get(f"{API}/planos/{hoja}/recintos")))["recintos"] if x["espacio_id"])
    ficha = f"{espacios}/{espacio}"
    nivel = next(x["nivel_id"] for x in await ok(await casa.c.get(f"{API}/obras/{casa.e.obra_id}/espacios")) if x["id"] == espacio)
    cuarto = {"nombre": "Cuarto", "nivel_id": nivel}
    yield "cambiar_el_tipo_del_cuarto", lambda: casa.c.put(ficha, json={**cuarto, "tipo": "recamara"})
    await ok(await casa.c.put(ficha, json={**cuarto, "tipo": "bano"}))
    yield "poner_una_divisoria", lambda: divisoria(casa, r)
    d = (await ok(await casa.c.get(f"{API}/planos/{hoja}/lineas-divisorias", params={"version_plano": 1})))[0]
    yield "quitar_la_divisoria", lambda: casa.c.delete(f"{API}/lineas-divisorias/{d['id']}")
    yield "quitarle_el_contorno", lambda: casa.c.delete(f"{ficha}/contorno")
    yield "cambiar_los_metros_de_un_cuarto", lambda: casa.c.put(ficha, json={**cuarto, "tipo": "bano", "area_m2": "12"})
    contorno = {"plano_id": hoja, "version_plano": 1, "vertices": r["contorno_pano"]}
    yield "dibujarle_el_contorno", lambda: casa.c.put(f"{ficha}/contorno", json=contorno)

    # El revestimiento.
    dibujados: list[str] = []

    async def dibujar() -> httpx.Response:
        respuesta = await revestimiento(casa)
        dibujados.append(str(respuesta.json().get("trazo_id")))
        return respuesta

    yield "dibujar_un_revestimiento", dibujar
    rev = f"{API}/trazos/{dibujados[0]}"
    yield "soltar_el_revestimiento", lambda: casa.c.put(f"{rev}/revestimiento", json={"muro_id": None})
    yield "volver_a_ligarlo", lambda: casa.c.put(f"{rev}/revestimiento", json={"muro_id": casa.muros[("pb", 0)], "cara": "fachada"})
    yield "borrar_el_revestimiento", lambda: casa.c.delete(rev)

    # Las partidas.
    pa = await partida_de(casa, "PINTURA PA", "ACA-03025")
    concepto, etapa_id = str(pa["concepto_id"]), pa["etapa_id"] or pa["etapa_de_la_rama"]
    etapa = str(etapa_id) if etapa_id else None
    yield "quitar_una_partida", lambda: casa.c.delete(f"{API}/actividades/{pa['id']}/partida")
    await quitar_del_todo(casa, "PINTURA PB", "ACA-03025")
    partidas = f"{API}/obras/{casa.e.obra_id}/partidas"
    yield "agregar_una_partida", lambda: casa.c.post(partidas, json={"concepto_id": concepto, "etapa_id": etapa})
    suelta = await _sql(
        "select a.id from actividad a where a.obra_id = :o and a.concepto_id = cast(:c as uuid) order by a.created_at desc limit 1",
        o=str(casa.e.obra_id), c=concepto,
    )
    assert (await casa.c.delete(f"{API}/actividades/{suelta[0]['id']}/partida")).status_code == 204
    # La pintura se queda en dos partidas adicionales, sin rama: el nivel de su etapa dice en cuál cuenta cada planta.
    etapas = {}
    for clave, nivel in (("DE-PB", 1), ("SIN-NIVEL", None), ("DE-PA", 2)):
        fila = await _sql(
            "insert into etapa_constructiva (id, org_id, clave, descripcion, orden, nivel_id) values (gen_random_uuid(), :o, :k, :k, 9, cast(:n as uuid)) returning id",
            o=str(casa.e.org_id), k=clave, n=casa.presupuesto["nivel"][nivel] if nivel else None,
        )
        etapas[clave] = str(fila[0]["id"])
    nuevas = [await ok(await casa.c.post(partidas, json={"concepto_id": concepto, "etapa_id": etapas[k]}), 201) for k in ("DE-PB", "SIN-NIVEL")]
    yield "mover_una_partida_de_etapa", lambda: casa.c.put(f"{API}/actividades/{nuevas[1]['actividad_id']}/ubicacion", json={"etapa_id": etapas["DE-PA"]})

    # La obra de las pruebas tomó su versión antes de que existieran estas ramas: sin versión, el árbol propio se copia del vivo.
    await _sql("update obra set prototipo_version_id = null where id = :o", o=str(casa.e.obra_id))
    await ok(await casa.c.post(f"{API}/obras/{casa.e.obra_id}/arbol/propio"), 201)
    await _sincronizar(casa.c, casa.e)
    nodo = await _sql(
        "select n.id from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id where o.id = :o and n.nombre = 'PINTURA FACHADA'", o=str(casa.e.obra_id)
    )
    yield "renombrar_una_rama", lambda: casa.c.patch(f"{API}/obras/{casa.e.obra_id}/arbol/nodos/{nodo[0]['id']}", json={"nombre": "PINTURA DE BARDAS"})

    otra = await hoja_suelta_con_un_muro(casa)
    yield "asignar_la_hoja_a_otra_planta", lambda: casa.c.put(f"{API}/planos/{otra}/nivel", json={"nivel_de_obra_id": casa.planta["pa"]})

    for y in (-20, -25):
        cuerpo = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "desde": {"x": 0, "y": y}, "hasta": {"x": 9, "y": y}}
        await ok(await casa.c.post(f"{API}/planos/{hoja}/red-de-muros/tramos", json=cuerpo), 201)
    yield "reglas_de_castillos", lambda: casa.c.put(f"{API}/planos/{hoja}/castillos/reglas", params={"version_plano": 1}, json={"separacion_max_m": "1.5"})

    # Un muro confinado suelto (fuera de la red) con los castillos estimados: la separación del driver dice cuántos m² le descuentan.
    estimada = await casa.artefacto("Estimada", TRES, TRES, elementos=[{"ref": "K-1"}])
    cuerpo = {
        "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 -35, 10 -35)", "grosor_m": "0.15", "alineacion": "centro",
        "muro_plantilla_id": estimada, "muro_nivel_id": casa.presupuesto["nivel"][1], "enlaces": [],
    }
    await ok(await casa.c.post(f"{API}/planos/{hoja}/trazos", json=cuerpo), 201)
    yield "autorizar_un_driver_de_la_obra", lambda: casa.c.put(f"{API}/obras/{casa.e.obra_id}/drivers/separacion_castillos", json={"valor": "0.50"})

    escala = {"punto_a": [0, 0], "punto_b": [10, 0], "distancia_m": "12"}
    yield "cambiar_la_escala", lambda: casa.c.put(f"{API}/planos/{hoja}/escala", json=escala)


async def test_lo_guardado_es_lo_que_da_rehacer_la_obra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    casa = await casa_viva(control, escenario, presupuesto)
    veces: list[Any] = []
    original = SincronizarTomas.de_la_obra

    async def contada(self: SincronizarTomas, obra_id: Any) -> None:
        veces.append(obra_id)
        await original(self, obra_id)

    monkeypatch.setattr(SincronizarTomas, "de_la_obra", contada)
    fallas: list[str] = []
    probados: list[str] = []
    async for nombre, gesto in historia(casa):
        await _sincronizar(control, escenario)
        antes = await medido(casa)
        veces.clear()
        r = await gesto()
        assert r.is_success, f"{nombre}: {r.text}"
        hechas = len(veces)
        despues = await medido(casa)
        await _sincronizar(control, escenario)
        a_mano = await medido(casa)
        probados.append(nombre)
        if antes == a_mano:
            fallas.append(f"{nombre}: el gesto no cambia nada medido, la prueba no probaría nada")
        if despues != a_mano:
            fallas.append(f"{nombre}: quedó {sorted(despues.values())} · a mano {sorted(a_mano.values())}")
        if hechas != 1:
            fallas.append(f"{nombre}: la obra se rehizo {hechas} veces")
    assert not fallas, "\n".join(fallas)
    assert len(probados) == 24, probados


# ── Lo guardado en metros sigue a la escala ──────────────────────────────────────────────────────────

# Los contornos van en unidades del plano; con la hoja sin escala, una unidad es un metro. Al calibrar 10 unidades = 12 m, los m² se multiplican por 1.44.
DIBUJADO = [(20, 0), (24, 0), (24, 3), (20, 3)]  # 4 × 3 = 12 m² → 17.28
SUBZONA = [(20, 0), (22, 0), (22, 1), (20, 1)]  # 2 × 1 = 2 m² → 2.88
AJUSTADO = [(30, 0), (34, 0), (34, 3), (30, 3)]


async def espacio_dibujado(casa: CasaDePartidas, nombre: str, tipo: str, vertices: list[tuple[int, int]], hoja: str | None = None) -> str:
    cuerpo = {"nombre": nombre, "tipo": tipo}
    espacio = str((await ok(await casa.c.post(f"{API}/obras/{casa.e.obra_id}/espacios", json=cuerpo), 201))["id"])
    contorno = {"plano_id": hoja or casa.hoja["pb"], "version_plano": 1, "vertices": vertices}
    await ok(await casa.c.put(f"{API}/espacios/{espacio}/contorno", json=contorno))
    return espacio


async def metros(casa: CasaDePartidas) -> dict[str, tuple[float | None, ...]]:
    """`nombre → (m², m² a ejes, m² a paño)` tal como está guardado."""
    filas = await _sql("select nombre, area_m2, area_ejes_m2, area_pano_m2 from espacio where obra_id = :o", o=str(casa.e.obra_id))
    return {f["nombre"]: tuple(None if f[k] is None else float(f[k]) for k in ("area_m2", "area_ejes_m2", "area_pano_m2")) for f in filas}


async def de_subzonas(casa: CasaDePartidas) -> list[float]:
    return [float(f["area_m2"]) for f in await _sql("select area_m2 from espacio_subzona where obra_id = :o", o=str(casa.e.obra_id))]


async def del_piso(casa: CasaDePartidas) -> float:
    """Los m² de piso de cerámica que hoy están guardados en sus partidas, sin sincronizar."""
    guardado = await medido(casa)
    return round(sum(guardado.get(a, 0) for llave, a in casa.actividad.items() if llave.endswith("|ACA-02010")), 2)


async def muro_suelto(casa: CasaDePartidas, y: int, plantilla: str | None = None) -> str:
    """Un muro de la red de 9 unidades, aparte de la casa."""
    cuerpo = {
        "version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "desde": {"x": 0, "y": y}, "hasta": {"x": 9, "y": y},
        **({"muro_plantilla_id": plantilla} if plantilla else {}),
    }
    return str((await ok(await casa.c.post(f"{API}/planos/{casa.hoja['pb']}/red-de-muros/tramos", json=cuerpo), 201))["trazo_id"])


async def castillos(casa: CasaDePartidas, y: int) -> list[dict[str, Any]]:
    hoja = await ok(await casa.c.get(f"{API}/planos/{casa.hoja['pb']}/castillos", params={"version_plano": 1}))
    return [c for c in hoja["castillos"] if c["y"] is not None and abs(c["y"] - y) < 0.01 and not c["suprimido"]]


async def test_al_calibrar_lo_guardado_sigue_a_la_escala(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], contexto_residente: ContextoSesion,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    casa = await casa_viva(control, escenario, presupuesto)
    await con_bano(casa)  # el cuarto de la red: 9 × 5 a ejes, muros de 15 cm
    dibujado = await espacio_dibujado(casa, "Dibujado", "bano", DIBUJADO)
    await ok(await control.post(f"{API}/espacios/{dibujado}/subzonas", json={"nombre": "Charola", "vertices": SUBZONA}), 201)
    ajustado = await espacio_dibujado(casa, "Ajustado", "recamara", AJUSTADO)
    await ok(await control.put(f"{API}/espacios/{ajustado}", json={"nombre": "Ajustado", "tipo": "recamara", "area_m2": "7.5"}))
    con_separacion = await casa.artefacto("Por separación", TRES, TRES, elementos=[{"ref": "K-1", "regla": "separacion"}])
    await muro_suelto(casa, -20)  # sin artefacto: manda la regla de la hoja
    await muro_suelto(casa, -25, con_separacion)  # manda la separación de la obra
    a_mano = await muro_suelto(casa, -30)
    # Una puerta a 3 m: corregir la escala no la mueve del dibujo.
    con_puerta = await muro_suelto(casa, -45)
    cuerpo_de_puerta = {
        "clave": "P-1", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "antepecho_m": "0", "piezas": 1, "posicion_m": "3", "concepto_id": casa.ids["CAR-02020"],
    }
    await ok(await control.post(f"{API}/trazos/{con_puerta}/vanos", json=cuerpo_de_puerta), 201)

    async def puerta(plano: str = casa.hoja["pb"], trazo: str = con_puerta) -> tuple[float, float]:
        """``(x en el dibujo, posicion_m guardada)`` de la puerta."""
        v = next(v for v in await ok(await control.get(f"{API}/planos/{plano}/vanos")) if v["trazo_id"] == trazo)
        return round(v["x"], 3), float(v["posicion_m"])

    assert await puerta() == (3.0, 3.0)
    reglas = f"{API}/planos/{casa.hoja['pb']}/castillos/reglas"
    await ok(await control.put(reglas, params={"version_plano": 1}, json={"separacion_max_m": "3"}))
    await ok(await control.put(f"{API}/obras/{escenario.obra_id}/drivers/separacion_castillos", json={"valor": "3"}))
    # Uno movido y uno agregado a mano: se conservan donde quedaron.
    movido = next(c for c in await castillos(casa, -30) if c["tramo_id"] and abs(float(c["distancia_m"]) - 3) < 0.01)
    await ok(await control.patch(f"{API}/castillos/{movido['id']}", json={"tramo_id": a_mano, "distancia_m": "2.5"}))
    nuevo = {"version_plano": 1, "tramo_id": a_mano, "distancia_m": "4"}
    await ok(await control.post(f"{API}/planos/{casa.hoja['pb']}/castillos", json=nuevo), 201)

    await _sincronizar(control, escenario)

    async def piezas() -> tuple[int, int]:
        return len(await castillos(casa, -20)), len(await castillos(casa, -25))

    async def de_la_mano() -> list[dict[str, Any]]:
        return [c for c in await castillos(casa, -30) if c["origen"] == "manual" or c["movido"]]

    async def conservados() -> list[tuple[str, float]]:
        """Dónde están en el dibujo los movidos y los puestos a mano."""
        return sorted((c["id"], round(c["x"], 3)) for c in await de_la_mano())

    async def distancias() -> list[float]:
        return sorted(float(c["distancia_m"]) for c in await de_la_mano())

    hechos = await conservados()
    assert [x for _, x in sorted(hechos, key=lambda h: h[1])] == [2.5, 4.0] and await distancias() == [2.5, 4.0]
    veces: list[Any] = []
    original = SincronizarTomas.de_la_obra

    async def contada(self: SincronizarTomas, obra_id: Any) -> None:
        veces.append(obra_id)
        await original(self, obra_id)

    monkeypatch.setattr(SincronizarTomas, "de_la_obra", contada)

    async def gesto(pedir: Awaitable[Any], esperadas: tuple[int, int]) -> None:
        veces.clear()
        antes = await medido(casa)
        await ok(await pedir)
        assert len(veces) == 1 and await piezas() == esperadas and await conservados() == hechos
        guardado = await medido(casa)
        assert guardado != antes
        # Es la misma cuenta que guardar las reglas de la hoja: volver a guardarlas no mueve nada.
        await ok(await control.put(reglas, params={"version_plano": 1}, json={"separacion_max_m": "3"}))
        assert await piezas() == esperadas and await medido(casa) == guardado

    assert await piezas() == (4, 4)  # 9 m cada 3: los dos extremos y dos intermedios
    # 9 m cada 0.50: los dos extremos y 17 intermedios. La regla de la hoja no cambia.
    await gesto(control.put(f"{API}/obras/{escenario.obra_id}/drivers/separacion_castillos", json={"valor": "0.50"}), (4, 19))
    antes = await metros(casa)
    assert antes["Cuarto"] == (42.92, 45.0, 42.92) and antes["Dibujado"] == (12.0, None, 12.0) and antes["Ajustado"] == (7.5, None, 12.0)
    assert await de_subzonas(casa) == [2.0]
    assert await del_piso(casa) == 52.92  # 42.92 del cuarto + 12 del dibujado − 2 de su subzona
    # Una hoja sin un solo trazo, solo con un cuarto dibujado.
    hoja = str((await ok(await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "SIN MUROS", "archivo_url": "e2e/p.pdf"}), 201))["id"])
    await ok(await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": casa.planta["pb"]}))
    await espacio_dibujado(casa, "Suelto", "bano", [(0, 0), (2, 0), (2, 2), (0, 2)], hoja)
    await _sincronizar(control, escenario)
    assert await del_piso(casa) == 56.92

    # Otra hoja que todavía no tiene escala, con una puerta ya puesta.
    nueva = str((await ok(await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "SIN ESCALA", "archivo_url": "e2e/p.pdf"}), 201))["id"])
    tramo = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "desde": {"x": 0, "y": 0}, "hasta": {"x": 9, "y": 0}}
    muro = str((await ok(await control.post(f"{API}/planos/{nueva}/red-de-muros/tramos", json=tramo), 201))["trazo_id"])
    await ok(await control.post(f"{API}/trazos/{muro}/vanos", json=cuerpo_de_puerta), 201)
    await _sql("update plano set escala_m_por_unidad = null, escala_referencia = null, escala_calibrada_por = null, escala_calibrada_en = null where id = :p", p=nueva)
    assert await puerta(nueva, muro) == (3.0, 3.0)

    def calibrar(cliente: httpx.AsyncClient, plano: str, metros_de_10: str) -> Awaitable[Any]:
        return cliente.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [10, 0], "distancia_m": metros_de_10})

    # Calibra un residente: también a él le deben seguir los contornos, aunque no edite espacios.
    # 10 unidades pasan a 12 m: el muro mide 10.8 m; cada 3 son 3 intermedios y cada 0.50, 20.
    async with _cliente(contexto_residente) as residente:
        await gesto(calibrar(residente, casa.hoja["pb"], "12"), (5, 22))

    assert await puerta() == (3.0, 3.6) and await distancias() == [3.0, 4.8]
    despues = await metros(casa)
    assert despues["Cuarto"] == (62.30, 64.80, 62.30)  # (10.8 − 0.15) × (6 − 0.15) a paño
    assert despues["Dibujado"] == (17.28, None, 17.28)
    assert despues["Ajustado"] == (7.5, None, 17.28)  # los 7.5 los escribió una persona; el paño sigue a la escala
    assert await de_subzonas(casa) == [2.88]
    assert await del_piso(casa) == 80.70  # 62.30 + (17.28 − 2.88) + 4 de la hoja sin muros
    await ok(await calibrar(control, hoja, "12"))
    assert (await metros(casa))["Suelto"] == (5.76, None, 5.76)
    await ok(await calibrar(control, nueva, "12"))
    assert await puerta(nueva, muro) == (3.0, 3.6)
    assert await del_piso(casa) == 82.46

    # Recalibra Costos, que tampoco edita espacios: 10 unidades son 15 m, los m² son 2.25 veces los del dibujo.
    usuario = await _sql(
        "insert into usuario (id, org_id, nombre, email, rol) values (gen_random_uuid(), :o, 'Costos', :m, 'costos') returning id",
        o=str(escenario.org_id), m=f"costos-{escenario.org_id}@prueba.mx",
    )
    contexto = ContextoSesion(org_id=escenario.org_id, usuario_id=usuario[0]["id"], rol="costos")
    async with _cliente(contexto) as costos:
        await ok(await calibrar(costos, casa.hoja["pb"], "15"))
    assert await puerta() == (3.0, 4.5) and await distancias() == [3.75, 6.0] and await conservados() == hechos
    despues = await metros(casa)
    assert despues["Cuarto"] == (98.12, 101.25, 98.12) and despues["Dibujado"] == (27.0, None, 27.0) and despues["Ajustado"] == (7.5, None, 27.0)
    assert await de_subzonas(casa) == [4.5]
    assert await del_piso(casa) == 126.38  # 98.12 + (27 − 4.5) + 5.76
    guardado = await medido(casa)
    await _sincronizar(control, escenario)
    assert await medido(casa) == guardado
    # Al guardarlo sin sus m², toma los del paño de la escala de hoy y deja de estar ajustado.
    await ok(await control.put(f"{API}/espacios/{ajustado}", json={"nombre": "Ajustado", "tipo": "recamara"}))
    assert (await metros(casa))["Ajustado"] == (27.0, None, 27.0)
    assert not (await _sql("select area_ajustada from espacio where id = :e", e=ajustado))[0]["area_ajustada"]
