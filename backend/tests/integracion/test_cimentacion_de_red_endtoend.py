"""Cimentación como red por nodos (fase 2.5) contra Postgres real, con el modelo de LOSA DE CIMENTACIÓN y CONTRATRABES: copiar la red de planta baja como contratrabes bajo la losa,
las cotas (desplante, cara superior de la losa, arranque del muro de PB), sin doble conteo con la matriz de la losa, tipar crea el elemento y escribe su cantidad, ediciones por separado y RLS."""

# ruff: noqa: F811  (la fixture `arbol` se importa de la prueba de plantillas y se usa como parámetro)
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, nivel_de_la_hoja
from tests.integracion.test_espacios_endtoend import (  # noqa: F401
    _espacio,
    _rama_de_espacio,
)
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401
    _medido,
    arbol,
)

API = "/api/v1"
G = "0.15"


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


async def _hoja(c: httpx.AsyncClient, escenario: Escenario, nombre: str, **nivel: Any) -> str:
    plano = (await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": f"e2e/{nombre}.pdf"})).json()["id"]
    if nivel:
        await nivel_de_la_hoja(plano, **nivel)
    return str(plano)


async def _tramo(c: httpx.AsyncClient, plano: str, desde: Any, hasta: Any, grosor: str = G) -> dict[str, Any]:
    def punto(p: Any) -> dict[str, Any]:
        return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}

    r = await c.post(f"{API}/planos/{plano}/red-de-muros/tramos", json={"version_plano": 1, "desde": punto(desde), "hasta": punto(hasta), "grosor_m": grosor})
    assert r.status_code == 201, r.text
    return r.json()


async def _planta_baja(c: httpx.AsyncClient, escenario: Escenario) -> tuple[str, dict[str, Any]]:
    """Una L con una T: tres tramos que comparten nodos (la esquina y el cruce con el tercero)."""
    pb = await _hoja(c, escenario, "PB", tipo="planta", cota_piso_m="0")
    a = await _tramo(c, pb, (0, 0), (6, 0))
    b = await _tramo(c, pb, a["nodo_fin_id"], (6, 4))
    t = await _tramo(c, pb, (3, 0), (3, 4))  # engancha en (3, 0)? no: cae sobre el tramo A sin nodo; queda libre
    return pb, {"a": a, "b": b, "t": t}


POLIGONO_DE_LA_LOSA = "POLYGON((-1 -1, 7 -1, 7 5, -1 5, -1 -1))"
DESPLANTE = "-0.25"
"""El lecho inferior de la contratrabe CT1-15x25 (25 cm de peralte) bajo la cara superior de la losa, que por omisión es el piso de PB (0)."""


async def _losa_de_cimentacion(c: httpx.AsyncClient, plano: str, *, espesor: str = "0.15") -> dict[str, Any]:
    """La losa de cimentación del nivel 0: una zona de uso «cimentacion» con su polígono sobre todo el predio."""
    z = await c.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Losa de cimentación", "altura_libre_m": "0.50", "espesor_m": espesor, "uso_de_losa": "cimentacion"})
    assert z.status_code == 201, z.text
    trazo = (await c.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": POLIGONO_DE_LA_LOSA, "enlaces": []})).json()["trazo_id"]
    assert (await c.put(f"{API}/trazos/{trazo}/losa", json={"zona_id": z.json()["id"]})).status_code == 200
    return {**z.json(), "poligono": trazo}


async def _calibrar(c: httpx.AsyncClient, plano: str) -> None:
    assert (await c.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200  # 1 m por unidad


async def _obra_con_losa(c: httpx.AsyncClient, escenario: Escenario) -> tuple[str, str, dict[str, Any]]:
    """Planta baja (L con un tramo suelto), hoja de cimentación en el nivel 0 con su losa y las dos con escala calibrada."""
    pb, _ = await _planta_baja(c, escenario)
    cim = await _hoja(c, escenario, "CIM", tipo="cimentacion", cota_piso_m=DESPLANTE)
    for plano in (pb, cim):
        await _calibrar(c, plano)
    return pb, cim, await _losa_de_cimentacion(c, cim)


async def _cimentacion(c: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    r = await c.get(f"{API}/planos/{plano}/cimentacion")
    assert r.status_code == 200, r.text
    return r.json()


def _neto(t: dict[str, Any]) -> float:
    """Lo que mide un tramo: el eje menos lo que recortan sus nodos."""
    return round(t["largo_m"] - float(t["recorte_ini_m"]) - float(t["recorte_fin_m"]), 6)


async def _concepto(escenario: Escenario, clave: str, unidad: str) -> str:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            u = (await c.execute(text("select id from unidad where org_id = :o and clave = :u"), {"o": str(escenario.org_id), "u": unidad})).scalar_one()
            return str(
                (
                    await c.execute(
                        text("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) returning id"), {"o": str(escenario.org_id), "k": clave, "u": str(u)}
                    )
                ).scalar_one()
            )
    finally:
        await motor.dispose()



async def test_copiar_la_red_de_planta_baja_crea_contratrabes_bajo_la_losa_y_cada_red_se_edita_por_separado(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, cim, _ = await _obra_con_losa(control, escenario)
    antes = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 201, r.text
    assert r.json()["nodos"] == len(antes["nodos"]) and len(r.json()["tramos"]) == len(antes["tramos"])

    c = await _cimentacion(control, cim)
    assert c["es_cimentacion"] is True and c["losa"]["nombre"] == "Losa de cimentación" and c["losa"]["espesor_m"] == 0.15
    # Cotas: el lecho inferior es el desplante del nivel 0 (-0.25); el superior, la cara superior de la losa (el piso de PB, 0), de donde arranca el muro de PB.
    v = c["verticales"]
    assert v["cota_desplante_m"] == -0.25 and v["cara_superior_de_la_losa_m"] == 0 and v["arranque_del_muro_de_pb_m"] == 0 and v["cota_piso_planta_baja_m"] == 0
    # Un muro de cimentación (otros tipos) llegaría al lecho inferior de la losa (0 − 0.15): de -0.25 a -0.15.
    assert v["lecho_inferior_de_la_losa_m"] == pytest.approx(-0.15) and v["altura_m"] == pytest.approx(0.10)
    assert {t["tipo"] for t in c["tramos"]} == {"contratrabe"} and {t["elemento_clave"] for t in c["tramos"]} == {"CT1-15x25"}
    assert all(t["concepto"]["clave"] == "EJ-725" and t["elementos"] == ["contratrabe"] for t in c["tramos"])  # colado y cimbra por ml (clave provisional)
    for t in c["tramos"]:
        assert t["cotas"]["lecho_inferior_m"] == -0.25 and t["cotas"]["lecho_superior_m"] == 0 and t["cotas"]["peralte_disponible_m"] == pytest.approx(0.25) and t["cotas"]["aviso"] is None
        assert float(t["grosor_m"]) == pytest.approx(0.15)  # el ancho de la CT1-15x25
    # Mismos largos y mismos recortes que la red de planta baja (las reglas de nodos son las mismas).
    mide = lambda red: sorted((round(t["largo_m"], 4), float(t["recorte_ini_m"]), float(t["recorte_fin_m"])) for t in red["tramos"])  # noqa: E731
    assert mide(c) == mide(antes)

    # Cada red se edita por separado: mover un nodo de la cimentación no mueve el de planta baja.
    nodo = c["nodos"][0]
    assert (await control.patch(f"{API}/red-de-muros/nodos/{nodo['id']}", json={"x": nodo["x"] + 1, "y": nodo["y"] + 1})).status_code == 200
    despues = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()
    assert sorted((n["x"], n["y"]) for n in despues["nodos"]) == sorted((n["x"], n["y"]) for n in antes["nodos"])

    # No se copia dos veces encima.
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 422 and "ya tiene red" in r.text


async def test_sin_losa_solo_la_contratrabe_se_rechaza_y_los_tipos_de_cimiento_corrido_funcionan(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    await _calibrar(control, cim)
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 422 and "necesita su losa" in r.text  # la copia crea contratrabes: necesita la losa
    t1, t2, t3, t4 = [(await _tramo(control, cim, (0, i * 2), (4, i * 2)))["trazo_id"] for i in range(4)]
    r = await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "contratrabe"})
    assert r.status_code == 422 and "necesita su losa" in r.text
    # Cimiento, zapata corrida, cadena de desplante y muro de concreto son para obras con cimiento corrido: tipan sin losa.
    for t, tipo, concepto in ((t1, "cimiento_mamposteria", "MCT-01011"), (t2, "zapata_corrida", "EJ-860"), (t3, "cadena_desplante", "BAP-01100"), (t4, "muro_concreto", None)):
        r = await control.put(f"{API}/cimentacion/tramos/{t}/tipo", json={"tipo": tipo})
        assert r.status_code == 200, (tipo, r.text)
        assert concepto is None or r.json()["concepto"]["clave"] == concepto
    c = await _cimentacion(control, cim)
    assert c["losa"] is None and {t["trazo_id"]: t["elementos"] for t in c["tramos"]} == {t1: ["cimiento"], t2: ["zapata_corrida"], t3: [], t4: ["muro_concreto"]}
    # Su corona sin losa es la de siempre: piso de PB (0) − 0.20; del desplante -0.60: 0.40 m.
    zona = r.json()["zona_id"]
    [e] = (await control.get(f"{API}/zonas-de-losa/{zona}/cimientos/calculo")).json()["cimientos"]
    assert e["origen_de_cotas"] == {"desplante": "nivel_de_cimentacion", "corona": "cadena_de_desplante"}
    assert e["calculo"]["cotas"]["corona_m"] == pytest.approx(-0.2) and e["calculo"]["cotas"]["altura_m"] == pytest.approx(0.4)
    # Una vez dibujada la losa, la contratrabe ya se puede tipar en la misma hoja.
    await _losa_de_cimentacion(control, cim)
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "contratrabe"})).status_code == 200


async def test_el_recorte_de_nodos_aplica_a_todos_los_tipos_de_tramo(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """La esquina se cuenta una vez: lo que mide cada elemento del tramo es el eje menos lo que recortan sus nodos, sea del tipo que sea."""
    pb, cim, z = await _obra_con_losa(control, escenario)
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    tramos = (await _cimentacion(control, cim))["tramos"]
    assert any(float(t["recorte_ini_m"]) + float(t["recorte_fin_m"]) > 0 for t in tramos)  # la esquina de la L recorta
    ids = [t["trazo_id"] for t in tramos]
    for t, tipo in zip(ids, ("cimiento_mamposteria", "zapata_corrida", "muro_concreto"), strict=True):
        assert (await control.put(f"{API}/cimentacion/tramos/{t}/tipo", json={"tipo": tipo})).status_code == 200
    neto = {t["trazo_id"]: _neto(t) for t in tramos}
    base = f"{API}/zonas-de-losa/{z['id']}"
    cimiento = (await control.get(f"{base}/cimientos/calculo")).json()["cimientos"]
    zapata = (await control.get(f"{base}/zapatas-corridas/calculo")).json()["zapatas"]
    muro = (await control.get(f"{base}/muros-de-concreto/calculo")).json()
    assert [round(x["longitud_m"], 4) for x in cimiento] == [round(neto[ids[0]], 4)]
    assert [round(x["longitud_m"], 4) for x in zapata] == [round(neto[ids[1]], 4)]
    assert muro["totales"]["longitud_m"] == pytest.approx(neto[ids[2]])


async def test_la_contratrabe_mide_el_eje_menos_los_recortes_sin_contar_dos_veces_con_la_losa(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, cim, z = await _obra_con_losa(control, escenario)
    antes = (await control.get(f"{API}/zonas-de-losa/{z['id']}/matriz")).json()
    assert (await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 201
    c = await _cimentacion(control, cim)
    m = (await control.get(f"{API}/zonas-de-losa/{z['id']}/matriz")).json()
    # Largos: 6 + 4 + 4 = 14 m de eje; la esquina del L se cuenta una vez (recorta medio grosor del que llega).
    assert sum(t["largo_m"] for t in c["tramos"]) == pytest.approx(14)
    esperado = sum(_neto(t) for t in c["tramos"])
    assert esperado == pytest.approx(14 - 0.075) and m["totales"]["longitud_de_elementos_ml"] == pytest.approx(esperado)
    assert all(e["pago"] == "propio" and e["origen"] == "trazo" for e in m["elementos"])
    # La losa por m² no cambia: el concreto y la cimbra de la contratrabe los paga SU concepto de colado y cimbra por ml (pago propio), no la losa.
    losa = lambda matriz: next(x for x in matriz["conceptos"] if x["parte"] == "losa")  # noqa: E731
    assert losa(m)["cantidad"] == pytest.approx(losa(antes)["cantidad"])
    assert "EJ-725" in {x["concepto"]["clave"] for x in m["conceptos"] if x["parte"] == "colado"}
    # La red de planta baja ni se enteró.
    assert (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()["tramos"] and all(
        float(t["recorte_ini_m"]) + float(t["recorte_fin_m"]) <= 0.075 + 1e-9 for t in (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()["tramos"]
    )


async def test_tipar_crea_el_elemento_y_cambiar_el_tipo_lo_reemplaza(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, cim, z = await _obra_con_losa(control, escenario)
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    [t1, t2, t3] = [t["trazo_id"] for t in (await _cimentacion(control, cim))["tramos"]]

    async def de(t: str) -> list[str]:
        return next(x for x in (await _cimentacion(control, cim))["tramos"] if x["trazo_id"] == t)["elementos"]

    r = await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "zapata_corrida"})
    assert r.status_code == 200, r.text
    assert r.json()["concepto"]["clave"] == "EJ-860" and r.json()["concepto"]["provisional"] is True and r.json()["zona_id"] == z["id"]
    assert await de(t1) == ["zapata_corrida"]  # la contratrabe anterior se quitó: no se cuenta dos veces
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "cimiento_mamposteria"})).json()["concepto"]["clave"] == "MCT-01011"
    assert await de(t1) == ["cimiento"]
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "muro_concreto"})).status_code == 200 and await de(t1) == ["muro_concreto"]
    r = await control.put(f"{API}/cimentacion/tramos/{t2}/tipo", json={"tipo": "contratrabe", "elemento_clave": "CT3-25x30"})
    assert r.status_code == 200 and r.json()["concepto"]["clave"] == "EJ-731" and await de(t2) == ["contratrabe"]
    assert next(x for x in (await _cimentacion(control, cim))["tramos"] if x["trazo_id"] == t2)["grosor_m"] in ("0.2500", 0.25)  # el ancho de la sección elegida
    # La cadena de desplante no lleva elemento de zona: su cantidad sale del tramo. BAP-01100, o BAP-03010 si es aparente.
    r = await control.put(f"{API}/cimentacion/tramos/{t3}/tipo", json={"tipo": "cadena_desplante"})
    assert r.json()["concepto"]["clave"] == "BAP-01100" and r.json()["elemento_clave"] == "BAP-01100"
    assert await de(t3) == []
    r = await control.put(f"{API}/cimentacion/tramos/{t3}/tipo", json={"tipo": "cadena_desplante", "aparente": True})
    assert r.json()["concepto"]["clave"] == "BAP-03010" and r.json()["elemento_clave"] == "BAP-03010" and r.json()["aparente"] is True
    malos = [
        ({"tipo": "contratrabe", "elemento_clave": "T-1-15x25"}, "contratrabe"),
        ({"tipo": "zapata_corrida", "elemento_clave": "CIM-01010"}, "usa el elemento"),
    ]
    for cuerpo, texto in malos:
        r = await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json=cuerpo)
        assert r.status_code == 422 and texto in r.text, (cuerpo, r.text)
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "columpio"})).status_code == 422
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "contratrabe", "espacio_id": str(uuid.uuid4())})).status_code == 422
    assert (await control.put(f"{API}/cimentacion/tramos/{uuid.uuid4()}/tipo", json={"tipo": "zapata_corrida"})).status_code == 404
    # Un tramo de planta baja no es de cimentación.
    [tpb, *_] = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()["tramos"]
    r = await control.put(f"{API}/cimentacion/tramos/{tpb['trazo_id']}/tipo", json={"tipo": "zapata_corrida"})
    assert r.status_code == 422 and "nivel de cimentación" in r.text


async def test_tipar_escribe_la_cantidad_en_la_partida_del_espacio_para_contratrabe_y_cadena_de_desplante(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    pb, cim, _ = await _obra_con_losa(control, escenario)
    acero = elemento_estructural("CT1-15x25")["catalogo"][0]["clave"]  # el auxiliar del catálogo que paga el acero de la contratrabe, por ml
    c_acero, c_cadena, c_aparente = await _concepto(escenario, acero, "ml"), await _concepto(escenario, "BAP-01100", "ml"), await _concepto(escenario, "BAP-03010", "ml")
    espacio = await _espacio(control, escenario.obra_id, "Cimentación")
    ramas = {k: await _rama_de_espacio(escenario, arbol, f"Cim {k}", cid) for k, cid in (("acero", c_acero), ("cadena", c_cadena), ("aparente", c_aparente))}
    assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas.values()]})).status_code == 200

    # Sin espacio, la cantidad no escribe en ninguna partida (regla de las zonas); la API lo avisa.
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 201 and r.json()["espacio_id"] is None and "Sin espacio" in r.json()["avisos"][0]
    assert await _medido(control, escenario, ramas["acero"]["actividad"]) is None
    tramos = (await _cimentacion(control, cim))["tramos"]
    [t1, t2, t3] = [t["trazo_id"] for t in tramos]
    neto = {t["trazo_id"]: _neto(t) for t in tramos}
    # Al darles espacio, las contratrabes escriben su acero (ml netos) en la partida de ese espacio.
    for t in (t1, t2, t3):
        r = await control.put(f"{API}/cimentacion/tramos/{t}/tipo", json={"tipo": "contratrabe", "espacio_id": espacio["id"]})
        assert r.status_code == 200 and r.json()["avisos"] == [], r.text
    assert await _medido(control, escenario, ramas["acero"]["actividad"]) == pytest.approx(sum(neto.values()))
    # Un tramo pasa a cadena de desplante: deja de ser contratrabe (no se cuenta dos veces) y escribe en BAP-01100.
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "cadena_desplante"})).status_code == 200  # conserva su espacio
    assert await _medido(control, escenario, ramas["acero"]["actividad"]) == pytest.approx(neto[t2] + neto[t3])
    assert await _medido(control, escenario, ramas["cadena"]["actividad"]) == pytest.approx(neto[t1])
    # Aparente: BAP-03010 en vez de BAP-01100.
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "cadena_desplante", "aparente": True})).status_code == 200
    assert await _medido(control, escenario, ramas["aparente"]["actividad"]) == pytest.approx(neto[t1]) and not await _medido(control, escenario, ramas["cadena"]["actividad"])
    # Y otra vez contratrabe: la cadena deja de escribir.
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "contratrabe"})).status_code == 200
    assert not await _medido(control, escenario, ramas["aparente"]["actividad"])
    assert await _medido(control, escenario, ramas["acero"]["actividad"]) == pytest.approx(sum(neto.values()))


async def test_el_espacio_del_poligono_de_la_losa_lo_heredan_los_tramos_nuevos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, cim, z = await _obra_con_losa(control, escenario)
    espacio = await _espacio(control, escenario.obra_id, "Losa de cimentación")
    r = await control.put(f"{API}/trazos/{z['poligono']}/espacio", json={"espacio_id": espacio["id"]})
    assert r.status_code == 200, r.text
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 201 and r.json()["espacio_id"] == espacio["id"] and r.json()["avisos"] == []
    assert {t["espacio_id"] for t in (await _cimentacion(control, cim))["tramos"]} == {espacio["id"]}


async def test_la_corona_del_cimiento_llega_al_lecho_de_la_losa_y_sin_losa_conserva_la_regla_de_la_cadena(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Con losa de cimentación en el nivel 0 el muro de cimentación llega al lecho inferior de la losa (cara superior − espesor); sin ella, al piso de PB − 0.20."""
    await nivel_de_la_hoja(await _hoja(control, escenario, "PB"), tipo="planta", cota_piso_m="0")
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    await _calibrar(control, cim)
    z = (await control.post(f"{API}/planos/{cim}/zonas-de-losa", json={"nombre": "Cim", "altura_libre_m": "0.50", "espesor_m": "0.14", "uso_de_losa": "cimentacion"})).json()
    linea = (await control.post(f"{API}/planos/{cim}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 5 0)"})).json()["trazo_id"]
    r = await control.post(f"{API}/zonas-de-losa/{z['id']}/cimientos", json={"trazo_id": linea})  # sin cota de desplante: la del nivel 0
    assert r.status_code == 201, r.text
    [e] = (await control.get(f"{API}/zonas-de-losa/{z['id']}/cimientos/calculo")).json()["cimientos"]
    # Sin losa (la zona no tiene polígono): el piso de PB (0) − 0.20 = -0.20; del desplante -0.60: 0.40 m (la regla de siempre).
    assert e["origen_de_cotas"] == {"desplante": "nivel_de_cimentacion", "corona": "cadena_de_desplante"}
    assert e["calculo"]["cotas"]["desplante_m"] == -0.6 and e["calculo"]["cotas"]["altura_m"] == pytest.approx(0.4)
    # Con losa: cara superior (0) − espesor (0.14) = -0.14; del desplante -0.60: 0.46 m.
    poligono = (await control.post(f"{API}/planos/{cim}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": POLIGONO_DE_LA_LOSA, "enlaces": []})).json()["trazo_id"]
    assert (await control.put(f"{API}/trazos/{poligono}/losa", json={"zona_id": z["id"]})).status_code == 200
    [e] = (await control.get(f"{API}/zonas-de-losa/{z['id']}/cimientos/calculo")).json()["cimientos"]
    assert e["origen_de_cotas"]["corona"] == "losa_de_cimentacion"
    assert e["calculo"]["cotas"]["corona_m"] == pytest.approx(-0.14) and e["calculo"]["cotas"]["altura_m"] == pytest.approx(0.46)


async def test_la_copia_exige_hoja_de_cimentacion_hoja_de_planta_y_red_con_tramos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    sin_nivel = await _hoja(control, escenario, "SN")
    otra_planta = await _hoja(control, escenario, "P2", tipo="planta", cota_piso_m="3")
    vacia = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m=DESPLANTE)
    await _losa_de_cimentacion(control, vacia)
    assert (await control.post(f"{API}/planos/{sin_nivel}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 422
    assert (await control.post(f"{API}/planos/{otra_planta}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 422
    assert (await control.post(f"{API}/planos/{vacia}/cimentacion/copiar-planta-baja", json={"origen_plano_id": sin_nivel})).status_code == 422
    r = await control.post(f"{API}/planos/{vacia}/cimentacion/copiar-planta-baja", json={"origen_plano_id": otra_planta})
    assert r.status_code == 422 and "no tiene tramos" in r.text
    assert (await control.post(f"{API}/planos/{vacia}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb, "espacio_id": str(uuid.uuid4())})).status_code == 422
    assert (await control.post(f"{API}/planos/{uuid.uuid4()}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 404
    assert (await control.get(f"{API}/planos/{sin_nivel}/cimentacion")).json()["es_cimentacion"] is False


async def test_la_escala_distinta_conserva_los_metros(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m=DESPLANTE)
    assert (await control.put(f"{API}/planos/{pb}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200  # 1 m por unidad
    assert (await control.put(f"{API}/planos/{cim}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "2"})).status_code == 200  # 0.5 m por unidad
    await _losa_de_cimentacion(control, cim)
    assert (await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 201
    a = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()
    b = await _cimentacion(control, cim)
    assert sorted(round(t["largo_m"], 4) for t in b["tramos"]) == sorted(round(t["largo_m"], 4) for t in a["tramos"])


async def test_rls_solo_control_de_obra_copia_y_tipa_y_el_ajeno_no_ve(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, ajeno: httpx.AsyncClient, escenario: Escenario
) -> None:
    pb, cim, _ = await _obra_con_losa(control, escenario)
    assert (await residente.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 403
    assert (await ajeno.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code in (403, 404)
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    tramos = (await _cimentacion(control, cim))["tramos"]
    assert (await residente.get(f"{API}/planos/{cim}/cimentacion")).status_code == 200
    assert (await residente.put(f"{API}/cimentacion/tramos/{tramos[0]['trazo_id']}/tipo", json={"tipo": "zapata_corrida"})).status_code == 403
    assert (await ajeno.get(f"{API}/planos/{cim}/cimentacion")).status_code == 404
    assert (await ajeno.put(f"{API}/cimentacion/tramos/{tramos[0]['trazo_id']}/tipo", json={"tipo": "zapata_corrida"})).status_code in (403, 404)


async def test_un_tramo_de_cimentacion_solo_vive_en_una_hoja_del_nivel_0(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, cim, _ = await _obra_con_losa(control, escenario)
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    [t, *_] = (await _cimentacion(control, cim))["tramos"]
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as conn:
            n_pb = (await conn.execute(text("select nivel_de_obra_id from plano where id = :p"), {"p": pb})).scalar_one()
            with pytest.raises(Exception, match="nivel de cimentación"):
                await conn.execute(text("update cimentacion_tramo set nivel_de_obra_id = :n where trazo_id = :t"), {"n": str(n_pb), "t": t["trazo_id"]})
    finally:
        await motor.dispose()
    # Borrar el trazo borra el tramo y su tipo (cascada) y su contratrabe (el elemento cuelga del trazo).
    assert (await control.delete(f"{API}/trazos/{t['trazo_id']}")).status_code in (200, 204)
    quedan = (await _cimentacion(control, cim))["tramos"]
    assert t["trazo_id"] not in {x["trazo_id"] for x in quedan}
