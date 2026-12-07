"""Red de muros por nodos (fase 2.1) contra Postgres real: trazar tramos que comparten nodos, uniones que salen del nodo, medir a ejes sin duplicar la intersección,
mover un nodo, borrar un tramo, adoptar muros de dos vértices y las guardas de lo que ya no se captura a mano (uniones, fusión, mover un tramo suelto)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

D = Decimal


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


@pytest.fixture(autouse=True)
async def _actividad_con_concepto(escenario: Escenario) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    concepto = uuid.uuid4()
    try:
        async with motor.begin() as conn:
            await conn.execute(
                text("insert into concepto (id, org_id, clave, descripcion) values (:id, :org, 'RED-1', 'Muro de tabique')"),
                {"id": str(concepto), "org": str(escenario.org_id)},
            )
            await conn.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": str(concepto), "id": str(escenario.actividad_id)},
            )
    finally:
        await motor.dispose()


async def _plano(cliente: httpx.AsyncClient, escenario: Escenario) -> str:
    r = await cliente.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _enlace(escenario: Escenario, modo: str = "largo", **extra: Any) -> dict[str, Any]:
    return {"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": modo, **extra}}


async def _tramo(
    cliente: httpx.AsyncClient, plano: str, escenario: Escenario, desde: Any, hasta: Any, grosor: str = "0.15", modo: str = "largo", **extra: Any
) -> httpx.Response:
    def punto(p: Any) -> dict[str, Any]:
        return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}

    return await cliente.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={
            "version_plano": 1, "desde": punto(desde), "hasta": punto(hasta), "grosor_m": grosor,
            "enlaces": [_enlace(escenario, modo, **extra)],
        },
    )


async def _red(cliente: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    r = await cliente.get(f"/api/v1/planos/{plano}/red-de-muros", params={"version_plano": 1})
    assert r.status_code == 200, r.text
    return r.json()


def _total(r: httpx.Response) -> Decimal:
    return Decimal(str(r.json()["recalculos"][0]["cantidad_total"])).quantize(Decimal("0.0001"))


async def test_una_esquina_en_l_sale_del_nodo_y_el_volumen_de_la_interseccion_se_cuenta_una_vez(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    assert a.status_code == 201, a.text
    assert _total(a) == D("10.0000")
    nodo_esquina = a.json()["nodo_fin_id"]

    # El segundo tramo (más grueso) arranca en el nodo de la esquina: engancha por id; y el primero recorta medio grosor del que pasa (0.30 / 2).
    b = await _tramo(control, plano, escenario, nodo_esquina, (10, 8), "0.30")
    assert b.status_code == 201, b.text
    assert b.json()["nodo_ini_id"] == nodo_esquina
    assert _total(b) == D("17.8500")  # (10 − 0.15) + 8

    red = await _red(control, plano)
    assert len(red["nodos"]) == 3 and len(red["tramos"]) == 2
    esquina = next(n for n in red["nodos"] if n["id"] == nodo_esquina)
    assert esquina["tipo"] == "esquina" and esquina["n_tramos"] == 2
    assert esquina["pasan"] == [b.json()["trazo_id"]]  # pasa el más grueso
    ta = next(t for t in red["tramos"] if t["trazo_id"] == a.json()["trazo_id"])
    assert (D(ta["recorte_ini_m"]), D(ta["recorte_fin_m"])) == (D(0), D("0.15")) and ta["largo_m"] == 10 and abs(ta["largo_medido_m"] - 9.85) < 1e-9


async def test_el_clic_cerca_de_un_nodo_engancha_a_el_y_no_crea_otro(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0))
    assert a.status_code == 201, a.text
    # A 3 cm del nodo final (dentro de los 5 cm): es el mismo nodo.
    b = await _tramo(control, plano, escenario, (10.03, 0.0), (10, 6))
    assert b.status_code == 201, b.text
    assert b.json()["nodo_ini_id"] == a.json()["nodo_fin_id"]
    assert len((await _red(control, plano))["nodos"]) == 3
    # A 20 cm ya es otro nodo.
    c = await _tramo(control, plano, escenario, (10.2, 6.0), (14, 6))
    assert c.status_code == 201
    assert c.json()["nodo_ini_id"] not in (a.json()["nodo_fin_id"], b.json()["nodo_fin_id"])


async def test_una_te_y_un_cruce_miden_a_ejes_y_pasa_la_linea_recta(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    izq = await _tramo(control, plano, escenario, (0, 0), (5, 0), "0.15")
    n = izq.json()["nodo_fin_id"]
    der = await _tramo(control, plano, escenario, n, (10, 0), "0.15")
    assert _total(der) == D("10.0000")  # un muro partido en dos mide lo mismo
    rama = await _tramo(control, plano, escenario, n, (5, 4), "0.12")
    assert rama.status_code == 201, rama.text
    assert _total(rama) == D("13.9250")  # 5 + 5 + (4 − 0.15/2)
    red = await _red(control, plano)
    te = next(x for x in red["nodos"] if x["id"] == n)
    assert te["tipo"] == "te" and set(te["pasan"]) == {izq.json()["trazo_id"], der.json()["trazo_id"]}
    # Hacia abajo, la rama que completa el cruce: recorta lo mismo.
    abajo = await _tramo(control, plano, escenario, n, (5, -4), "0.12")
    assert _total(abajo) == D("17.8500")  # 5 + 5 + (4 − 0.075) + (4 − 0.075)
    assert next(x for x in (await _red(control, plano))["nodos"] if x["id"] == n)["tipo"] == "cruce"


async def test_en_area_a_ejes_la_esquina_no_cuenta_el_volumen_dos_veces(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """Dos tramos de 0.15 y 0.30 en L, a eje y 3 m de altura: el que llega pierde medio grosor del que pasa."""
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15", modo="area", mide="eje", alt=3)
    assert _total(a) == D("30.0000")
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (10, 8), "0.30", modo="area", mide="eje", alt=3)
    assert _total(b) == D("53.5500")  # (10 − 0.15) × 3 + 8 × 3


async def test_mover_un_nodo_ajusta_los_tramos_y_recalcula_lo_que_miden(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (10, 8), "0.15")
    assert _total(b) == D("17.9250")
    nodo = a.json()["nodo_fin_id"]

    r = await control.patch(f"/api/v1/red-de-muros/nodos/{nodo}", json={"x": 12.0, "y": 0.0})
    assert r.status_code == 200, r.text
    assert set(r.json()["tramos"]) == {a.json()["trazo_id"], b.json()["trazo_id"]}
    # a: de (0,0) a (12,0) = 12; b: de (12,0) a (10,8) = √(4+64); hay una esquina: el segundo recorta 0.075.
    esperado = D(12) - D(0) + D(str((4 + 64) ** 0.5)) - D("0.075")
    assert abs(D(str(r.json()["recalculos"][0]["cantidad_total"])) - esperado) < D("0.001")

    # La geometría de los dos trazos es la de los nodos.
    trazos = {f["id"]: f for f in (await control.get(f"/api/v1/planos/{plano}/trazos")).json()["features"]}
    assert trazos[a.json()["trazo_id"]]["geometry"]["coordinates"] == [[0.0, 0.0], [12.0, 0.0]]
    assert trazos[b.json()["trazo_id"]]["geometry"]["coordinates"] == [[12.0, 0.0], [10.0, 8.0]]

    # No se puede dejar un tramo de menos de 5 cm ni caer sobre otro nodo.
    assert (await control.patch(f"/api/v1/red-de-muros/nodos/{nodo}", json={"x": 0.01, "y": 0.0})).status_code == 422
    assert (await control.patch(f"/api/v1/red-de-muros/nodos/{uuid.uuid4()}", json={"x": 1, "y": 1})).status_code == 404


async def test_mover_un_nodo_cambia_el_angulo_y_con_el_la_regla_de_quien_pasa(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """Un muro en línea recta (nodo de paso) que se dobla al mover el nodo pasa a ser una esquina: el segundo tramo recorta."""
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (5, 0))
    n = a.json()["nodo_fin_id"]
    b = await _tramo(control, plano, escenario, n, (10, 0))
    assert _total(b) == D("10.0000")
    r = await control.patch(f"/api/v1/red-de-muros/nodos/{n}", json={"x": 5.0, "y": 3.0})
    assert r.status_code == 200, r.text
    esperado = D(str((25 + 9) ** 0.5)) * 2 - D("0.075")
    assert abs(D(str(r.json()["recalculos"][0]["cantidad_total"])) - esperado) < D("0.001")
    assert next(x for x in (await _red(control, plano))["nodos"] if x["id"] == n)["tipo"] == "esquina"


async def test_borrar_un_tramo_devuelve_el_recorte_a_su_vecino_y_quita_el_nodo_que_se_queda_solo(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (10, 8), "0.30")
    assert _total(b) == D("17.8500")
    r = await control.delete(f"/api/v1/trazos/{b.json()['trazo_id']}")
    assert r.status_code == 200, r.text
    assert D(str(r.json()["recalculos"][-1]["cantidad_total"])).quantize(D("0.0001")) == D("10.0000")
    red = await _red(control, plano)
    assert len(red["tramos"]) == 1 and len(red["nodos"]) == 2  # el nodo (10, 8) se fue; el de la esquina queda como extremo
    assert next(n for n in red["nodos"] if n["id"] == a.json()["nodo_fin_id"])["tipo"] == "extremo"
    assert D((await _red(control, plano))["tramos"][0]["recorte_fin_m"]) == D(0)


async def test_las_uniones_a_mano_la_fusion_y_mover_un_tramo_suelto_no_valen_en_la_red(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0))
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (10, 8))
    ta, tb = a.json()["trazo_id"], b.json()["trazo_id"]
    assert (await control.get(f"/api/v1/trazos/{ta}/uniones")).json() == {"extremos": [], "candidatos": []}
    assert (await control.put(f"/api/v1/trazos/{ta}/uniones/fin", json={"op": "union", "con_trazo_id": tb})).status_code == 422
    assert (await control.post(f"/api/v1/trazos/{ta}/fusion", json={"con_trazo_id": tb})).status_code == 422
    # Mover solo uno de dos tramos que comparten un nodo estiraría al otro: se pide mover el nodo.
    r = await control.post("/api/v1/trazos/transformar", json={"trazo_ids": [ta], "dx": 1, "dy": 0})
    assert r.status_code == 422, r.text
    # Mover los dos juntos (un grupo cerrado) es un movimiento rígido: no cambia ningún largo.
    r = await control.post("/api/v1/trazos/transformar", json={"trazo_ids": [ta, tb], "dx": 2, "dy": 1})
    assert r.status_code == 200, r.text
    trazos = {f["id"]: f for f in (await control.get(f"/api/v1/planos/{plano}/trazos")).json()["features"]}
    assert trazos[ta]["geometry"]["coordinates"] == [[2.0, 1.0], [12.0, 1.0]]
    assert trazos[tb]["geometry"]["coordinates"] == [[12.0, 1.0], [12.0, 9.0]]
    # Y girarlos en grupo también (sin pivote, sobre el centro del grupo): la red sigue coherente.
    r = await control.post("/api/v1/trazos/transformar", json={"trazo_ids": [ta, tb], "grados": 90})
    assert r.status_code == 200, r.text
    red = await _red(control, plano)
    assert len(red["nodos"]) == 3 and all(abs(t["largo_m"] - largo) < 1e-6 for t, largo in zip(sorted(red["tramos"], key=lambda t: t["orden"]), (10, 8), strict=True))


async def test_un_tramo_lleva_grosor_largo_minimo_y_no_se_repite(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0))
    assert a.status_code == 201
    assert (await _tramo(control, plano, escenario, (0, 0), (0.02, 0))).status_code == 422  # mide menos de 5 cm
    assert (await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], a.json()["nodo_ini_id"])).status_code == 422  # ya hay un tramo entre esos nodos
    assert (await _tramo(control, plano, escenario, a.json()["nodo_ini_id"], a.json()["nodo_ini_id"])).status_code == 422
    assert (await _tramo(control, plano, escenario, str(uuid.uuid4()), (3, 3))).status_code == 422  # nodo inexistente
    sin_grosor = await control.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos", json={"version_plano": 1, "desde": {"x": 0, "y": 1}, "hasta": {"x": 5, "y": 1}}
    )
    assert sin_grosor.status_code == 422


async def test_un_vano_cuelga_del_tramo_y_resta_de_su_cantidad(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """El id del tramo es el del trazo: lo que cuelga de él (aquí un vano) funciona sin cambios."""
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    r = await control.post(f"/api/v1/trazos/{a.json()['trazo_id']}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1"})
    assert r.status_code == 201, r.text
    assert Decimal(str(r.json()["recalculos"][0]["cantidad_total"])).quantize(D("0.0001")) == D("9.1000")


async def test_adoptar_pasa_a_la_red_los_muros_de_dos_vertices_y_deja_los_de_varios_como_legado(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)

    async def muro(wkt: str, grosor: str = "0.15") -> str:
        r = await control.post(
            f"/api/v1/planos/{plano}/trazos",
            json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "grosor_m": grosor, "alineacion": "centro", "enlaces": [_enlace(escenario)]},
        )
        assert r.status_code == 201, r.text
        return str(r.json()["trazo_id"])

    m1 = await muro("LINESTRING(0 0, 10 0)")
    m2 = await muro("LINESTRING(10.02 0, 10 8)", "0.30")  # su inicio cae a 2 cm del final de m1
    legado = await muro("LINESTRING(20 0, 25 0, 25 5)")
    # Una unión capturada a mano en m1: al adoptar se quita (en la red la da el nodo).
    assert (await control.put(f"/api/v1/trazos/{m1}/uniones/fin", json={"op": "union", "con_trazo_id": m2})).status_code == 200

    r = await control.post(f"/api/v1/planos/{plano}/red-de-muros/adoptar", json={"version_plano": 1})
    assert r.status_code == 200, r.text
    assert set(r.json()["tramos"]) >= {m1, m2}
    assert [o["trazo_id"] for o in r.json()["omitidos"]] == [legado]
    red = await _red(control, plano)
    assert len(red["tramos"]) == 2 and len(red["nodos"]) == 3
    assert {t["trazo_id"] for t in red["tramos"]} == {m1, m2}  # mismo id: nada de lo que cuelga se pierde
    # La esquina sale del nodo: m2 (0.30) pasa y m1 recorta 0.15 (y la unión a mano ya no suma otro recorte).
    t1 = next(t for t in red["tramos"] if t["trazo_id"] == m1)
    assert D(t1["recorte_fin_m"]) == D("0.15") and D(t1["recorte_ini_m"]) == D(0)
    assert (await control.get(f"/api/v1/trazos/{m1}/uniones")).json()["extremos"] == []
    # Adoptar otra vez no hace nada nuevo: solo queda el legado.
    otra = await control.post(f"/api/v1/planos/{plano}/red-de-muros/adoptar", json={"version_plano": 1})
    assert otra.status_code == 200 and [o["trazo_id"] for o in otra.json()["omitidos"]] == [legado]


async def test_el_residente_traza_y_mueve_lo_suyo_pero_no_adopta(escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    r = await residente.post(f"/api/v1/planos/{plano}/red-de-muros/adoptar", json={"version_plano": 1})
    assert r.status_code == 403
    a = await _tramo(residente, plano, escenario, (0, 0), (10, 0))
    assert a.status_code == 201, a.text
    # Un tramo del control: el residente no mueve su nodo.
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (10, 8))
    assert b.status_code == 201
    r = await residente.patch(f"/api/v1/red-de-muros/nodos/{a.json()['nodo_fin_id']}", json={"x": 11, "y": 0})
    assert r.status_code == 403, r.text
    # El suyo sí.
    solo = await _tramo(residente, plano, escenario, (0, 20), (10, 20))
    assert (await residente.patch(f"/api/v1/red-de-muros/nodos/{solo.json()['nodo_ini_id']}", json={"x": 0, "y": 21})).status_code == 200


async def test_unir_dos_nodos_cierra_un_anillo(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0))
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (10, 8))
    c = await _tramo(control, plano, escenario, b.json()["nodo_fin_id"], (0.5, 8))
    d = await _tramo(control, plano, escenario, c.json()["nodo_fin_id"], (0.5, 0.6))  # queda a 0.5 m del inicio: otro nodo
    assert d.status_code == 201
    assert len((await _red(control, plano))["nodos"]) == 5
    # Mover el último nodo exactamente sobre el primero no se permite (se unen, no se encima)…
    assert (await control.patch(f"/api/v1/red-de-muros/nodos/{d.json()['nodo_fin_id']}", json={"x": 0.0, "y": 0.0})).status_code == 422
    # … se juntan con «unir nodos»: el del inicio se queda.
    r = await control.post(f"/api/v1/red-de-muros/nodos/{a.json()['nodo_ini_id']}/unir", json={"con_nodo_id": d.json()["nodo_fin_id"]})
    assert r.status_code == 200, r.text
    red = await _red(control, plano)
    assert len(red["nodos"]) == 4 and len(red["tramos"]) == 4
    assert next(n for n in red["nodos"] if n["id"] == a.json()["nodo_ini_id"])["tipo"] == "esquina"
