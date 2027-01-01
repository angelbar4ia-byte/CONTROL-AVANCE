"""La alineación declarada de dos hojas del mismo nivel (migración 0197) por HTTP de punta a punta contra Postgres real: el recorrido de una instalación se rutea por los muros de la hoja base.

Las hojas NO comparten origen: la hoja de instalaciones (A) es de 1 unidad = 1 m y la hoja base de arquitectura (B) de 1 unidad = 1 cm, y B está girada 90° y desplazada. El usuario marca dos puntos
homólogos y confirma; con eso los muros de B se llevan a A y se corre el mismo Dijkstra. Orden de prioridad del autotrazo: recorrido a mano (nunca se sobrescribe) → alineación vigente → muros de la
propia hoja → codo con aviso (la causa concreta).
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.domain.cuantificacion.circuitos_electricos import largo_del_arco
from tests.integracion.conftest import (
    DATABASE_URL_ADMIN,
    Escenario,
    nivel_de_la_hoja,
    quitar_escala,
)
from tests.integracion.red_de_prueba import tramo
from tests.integracion.test_autotrazo_de_instalaciones_endtoend import (  # noqa: F401
    SERVICIOS,
    _geometria,
    _largo,
    _origen,
    _recorridos,
    _salida,
)
from tests.integracion.test_espacios_endtoend import (  # noqa: F401
    _espacio,
    _rama_de_espacio,
)
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
    costos,
    residente,
)
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401
    _medido,
    arbol,
)
from tests.integracion.test_zapata_corrida_endtoend import _calibrar, _zona

API = "/api/v1"

# El cuarto de 10 × 6 m con un tabique, en centímetros (hoja base): A(0,0) B(400,0) F(1000,0) E(1000,600) D(0,600) C(400,400).
CUARTO_CM = [((0, 0), (400, 0)), ((400, 0), (1000, 0)), ((1000, 0), (1000, 600)), ((1000, 600), (0, 600)), ((0, 600), (0, 0)), ((400, 0), (400, 400))]


def _a_la_hoja(p: tuple[float, float]) -> tuple[float, float]:
    """La verdad de la prueba: de la hoja base (cm) a la hoja de instalaciones (m): escala 0.01, giro 90° y traslación (30, -5)."""
    return (30.0 - 0.01 * p[1], -5.0 + 0.01 * p[0])


# Los dos pares homólogos: la esquina (0,0) y el punto (1000,0) de la base (10 m) y sus lugares en la hoja de instalaciones.
BASE_1, BASE_2 = (0.0, 0.0), (1000.0, 0.0)
HOJA_1, HOJA_2 = _a_la_hoja(BASE_1), _a_la_hoja(BASE_2)


async def _admin(sql: str, **valores: Any) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text(sql), valores)
    finally:
        await motor.dispose()


async def _hoja_base(c: httpx.AsyncClient, escenario: Escenario, plano: str, nombre: str = "Arquitectura PB", *, calibrada: bool = True, muros: bool = True) -> str:
    """Una hoja del MISMO nivel que `plano`, calibrada a 1 cm por unidad, con el cuarto dibujado en sus coordenadas."""
    base = (await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": f"e2e/{uuid.uuid4().hex}.pdf"})).json()["id"]
    await _admin("update plano set nivel_de_obra_id = (select nivel_de_obra_id from plano where id = :a) where id = :b", a=plano, b=base)
    if not calibrada:
        await quitar_escala(base)  # los planos de las pruebas nacen calibrados 1:1 (conftest)
    else:
        assert (await c.put(f"{API}/planos/{base}/escala", json={"punto_a": [0, 0], "punto_b": [400, 0], "distancia_m": "4"})).status_code == 200
        if muros:
            for a, b in CUARTO_CM:
                await tramo(c, base, a, b)
    return base


def _cuerpo(base: str | None = None, *, hoja: tuple = (HOJA_1, HOJA_2), puntos_base: tuple = (BASE_1, BASE_2), confirmar: bool = True) -> dict[str, Any]:
    return {"plano_base_id": base, "puntos_hoja": [list(p) for p in hoja], "puntos_base": [list(p) for p in puntos_base], "confirmar": confirmar}


async def _confirmar(c: httpx.AsyncClient, plano: str, base: str | None = None, **kw: Any) -> dict[str, Any]:
    r = await c.post(f"{API}/planos/{plano}/alineacion", json=_cuerpo(base, **kw))
    assert r.status_code == 200, r.text
    return r.json()


def _cerca(lista: list[list[float]], esperada: list[tuple[float, float]]) -> None:
    assert len(lista) == len(esperada), (lista, esperada)
    for p, q in zip(lista, esperada, strict=True):
        assert p[0] == pytest.approx(q[0], abs=1e-6) and p[1] == pytest.approx(q[1], abs=1e-6), (lista, esperada)


# La ruta que esperamos en la hoja de instalaciones: sale perpendicular al muro sur, corre por él y llega perpendicular al muro este (los puntos de la base llevados a la hoja).
SALIDA_BASE, ORIGEN_BASE = (100.0, 50.0), (950.0, 100.0)
RUTA_BASE = [(100.0, 50.0), (100.0, 0.0), (1000.0, 0.0), (1000.0, 100.0), (950.0, 100.0)]


def _punto_wkt(p: tuple[float, float]) -> str:
    return f"POINT({p[0]} {p[1]})"


@pytest.mark.parametrize("servicio", [s for s in SERVICIOS if s != "electrica"])  # la eléctrica va por la losa (0243): su prueba, abajo
async def test_con_la_alineacion_confirmada_el_recorrido_va_por_los_muros_de_la_hoja_base_y_sin_ella_se_comporta_como_antes(
    control: httpx.AsyncClient, escenario: Escenario, servicio: str
) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)  # 1 unidad = 1 m
    base = await _hoja_base(control, escenario, plano)
    await _hoja_base(control, escenario, plano, "Estructura PB", muros=False)  # otra hoja del nivel: la sugerida sigue siendo la de arquitectura
    claves = SERVICIOS[servicio][4]
    await _origen(control, plano, servicio, _punto_wkt(_a_la_hoja(ORIGEN_BASE)), "Origen")

    # Sin alineación: la hoja no tiene muros → el codo de siempre, con la causa y la salida de la alineación.
    antes = await control.get(f"{API}/planos/{plano}/alineacion")
    assert antes.status_code == 200 and antes.json()["alineacion"] is None and antes.json()["hoja_base_sugerida"] == base and len(antes.json()["candidatas"]) == 2
    salida = await _salida(control, servicio, z["id"], plano, _punto_wkt(_a_la_hoja(SALIDA_BASE)))
    assert salida["autotrazo"]["ruteo"] == "codo" and "no tiene muros" in salida["autotrazo"]["aviso"] and "No hay alineación" in salida["autotrazo"]["aviso"]
    recs = await _recorridos(control, servicio, z["id"])
    assert len(recs) == len(claves) and all(r["trazado"] == "auto" for r in recs)
    codo = await _geometria(control, plano, recs[0]["trazo_id"])
    assert len(codo) == 3

    # Con la alineación se calcula (sin guardar) y se ve el error; después se confirma sin elegir hoja base (la sugerida es la de arquitectura).
    r = await control.post(f"{API}/planos/{plano}/alineacion", json=_cuerpo(None, confirmar=False))
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["aceptable"] and not p["confirmada"] and p["plano_base_id"] == base and p["alineacion"] is None
    assert p["ajuste"]["escala"] == pytest.approx(0.01) and p["ajuste"]["giro_grados"] == pytest.approx(90.0) and p["ajuste"]["residuo_m"] == pytest.approx(0.0, abs=1e-9)
    assert (await control.get(f"{API}/planos/{plano}/alineacion")).json()["alineacion"] is None  # calcular no guarda nada
    p = await _confirmar(control, plano, None)
    a = p["alineacion"]
    assert p["confirmada"] and a["vigente"] and a["motivo_de_invalidez"] is None and a["plano_base_id"] == base and a["plano_base_nombre"] == "Arquitectura PB"
    assert a["version_plano"] == 1 and a["version_base"] == 1 and a["confirmada_por"] is not None and a["confirmada_en"]
    assert a["distancia_hoja_m"] == pytest.approx(10.0) and a["distancia_base_m"] == pytest.approx(10.0) and a["residuo_m"] == pytest.approx(0.0, abs=1e-9)

    # Confirmar rehízo el recorrido automático (el mismo, sin crear otro) por los muros de la hoja base llevados a la hoja de instalaciones.
    recs2 = await _recorridos(control, servicio, z["id"])
    assert sorted(x["id"] for x in recs2) == sorted(x["id"] for x in recs) and all(x["trazado"] == "auto" for x in recs2)
    esperada = [_a_la_hoja(q) for q in RUTA_BASE]
    for rec in recs2:
        _cerca(await _geometria(control, plano, rec["trazo_id"]), esperada)
    # La longitud sale de esa línea (0.5 + 9 + 1 + 0.5 = 11 m) y el origen es explicable: no es la del codo.
    assert await _largo(control, servicio, z["id"], recs2[0]["id"]) == pytest.approx(11.0)

    # Una salida nueva ya trae su recorrido por la alineación y lo dice.
    otra = await _salida(control, servicio, z["id"], plano, _punto_wkt(_a_la_hoja((100.0, 150.0))))
    assert otra["autotrazo"]["ruteo"] == "alineacion" and otra["autotrazo"]["aviso"] is None and otra["autotrazo"]["hoja_base_id"] == base
    assert (await control.delete(f"{API}/{SERVICIOS[servicio][1]}/{otra['id']}")).status_code == 204

    # Mover la salida rehace por la alineación; quitar la alineación devuelve el recorrido al codo (la hoja no tiene muros) y avisa.
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "0", "dy": "0.2"})).status_code == 200
    assert await _largo(control, servicio, z["id"], recs2[0]["id"]) == pytest.approx(11.0, abs=0.5)
    assert (await control.delete(f"{API}/planos/{plano}/alineacion")).status_code == 204
    assert (await control.get(f"{API}/planos/{plano}/alineacion")).json()["alineacion"] is None
    assert (await control.delete(f"{API}/planos/{plano}/alineacion")).status_code == 404
    assert len(await _geometria(control, plano, recs2[0]["trazo_id"])) == 3  # el codo otra vez
    assert [x["trazado"] for x in await _recorridos(control, servicio, z["id"])] == ["auto"] * len(claves)


async def test_en_la_electrica_la_alineacion_no_cambia_el_arco_que_va_por_la_losa(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano)
    claves = SERVICIOS["electrica"][4]
    origen, punto = _a_la_hoja(ORIGEN_BASE), _a_la_hoja(SALIDA_BASE)
    await _origen(control, plano, "electrica", _punto_wkt(origen), "Origen")

    async def arco_hasta_el_origen(de: tuple[float, float], recorridos: list[str]) -> None:
        recs = await _recorridos(control, "electrica", z["id"])
        assert sorted(x["id"] for x in recs) == sorted(recorridos) and all(x["trazado"] == "auto" for x in recs)
        for rec in recs:
            linea = await _geometria(control, plano, rec["trazo_id"])
            assert len(linea) == 13
            _cerca([linea[0], linea[-1]], [de, origen])
            assert await _largo(control, "electrica", z["id"], rec["id"]) == pytest.approx(largo_del_arco(de, origen, 1.0), abs=0.01)

    # Sin alineación y sin muros en la hoja: no importa, la manguera va por la losa y no se avisa nada.
    salida = await _salida(control, "electrica", z["id"], plano, _punto_wkt(punto))
    assert salida["autotrazo"]["ruteo"] is None and salida["autotrazo"]["aviso"] is None and len(salida["autotrazo"]["recorridos"]) == len(claves)
    await arco_hasta_el_origen(punto, salida["autotrazo"]["recorridos"])

    # Con la alineación confirmada la línea es la misma: no baja a los muros de la hoja de arquitectura.
    assert (await _confirmar(control, plano, base))["confirmada"]
    await arco_hasta_el_origen(punto, salida["autotrazo"]["recorridos"])
    # Mover la salida rehace el arco (los mismos recorridos); quitar la alineación no lo toca.
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "0", "dy": "0.2"})).status_code == 200
    movido = (punto[0], punto[1] + 0.2)
    await arco_hasta_el_origen(movido, salida["autotrazo"]["recorridos"])
    assert (await control.delete(f"{API}/planos/{plano}/alineacion")).status_code == 204
    await arco_hasta_el_origen(movido, salida["autotrazo"]["recorridos"])


async def test_un_recorrido_a_mano_nunca_se_sobrescribe_y_volver_a_trazar_lo_rehace_por_la_alineacion(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano)
    await _origen(control, plano, "gas", _punto_wkt(_a_la_hoja(ORIGEN_BASE)))
    salida = await _salida(control, "gas", z["id"], plano, _punto_wkt(_a_la_hoja(SALIDA_BASE)))
    [rec] = await _recorridos(control, "gas", z["id"])
    r = await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[29.5, -4], [29.5, 3], [29, 4.5]]})
    assert r.status_code == 200 and r.json()["trazado"] == "manual", r.text
    manual = [[29.5, -4.0], [29.5, 3.0], [29.0, 4.5]]
    # Confirmar la alineación, cambiarla y mover la salida: lo que está a mano se queda tal cual.
    await _confirmar(control, plano, base)
    assert await _geometria(control, plano, rec["trazo_id"]) == manual
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "0.1", "dy": "0"})).status_code == 200
    assert await _geometria(control, plano, rec["trazo_id"]) == manual
    await _confirmar(control, plano, base)  # reconfirmar reemplaza la anterior: sigue habiendo una
    assert await _geometria(control, plano, rec["trazo_id"]) == manual
    # «Volver a trazar» sí lo rehace, ahora por la alineación, y lo deja automático.
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={})
    assert r.status_code == 200 and r.json()["trazado"] == "auto", r.text
    # (la salida se movió 0.1 m a la derecha: la línea empieza ahí y lo demás es la misma ruta por los muros)
    _cerca(await _geometria(control, plano, rec["trazo_id"]), [(29.6, -4.0), *[_a_la_hoja(q) for q in RUTA_BASE[1:]]])


async def test_si_la_alineacion_no_da_camino_se_usan_los_muros_de_la_propia_hoja_y_si_tampoco_hay_codo_con_la_causa(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano, muros=False)  # la hoja base NO tiene muros
    await _origen(control, plano, "hidraulica", "POINT(9.5 1)")
    await _confirmar(control, plano, base)
    # (d) La base no tiene muros y la propia hoja tampoco: codo y las dos causas.
    s1 = await _salida(control, "hidraulica", z["id"], plano, "POINT(1 0.5)")
    assert s1["autotrazo"]["ruteo"] == "codo"
    assert "no tiene muros trazados" in s1["autotrazo"]["aviso"] and "«Arquitectura PB»" in s1["autotrazo"]["aviso"] and "No hay alineación" not in s1["autotrazo"]["aviso"]
    assert (await control.delete(f"{API}/instalaciones-hidrosanitarias-de-zona/{s1['id']}")).status_code == 204
    # (c) Con muros en la propia hoja (como antes de las alineaciones): va por ellos y avisa que la alineación no se usó.
    for a, b in [((0, 0), (4, 0)), ((4, 0), (10, 0)), ((10, 0), (10, 6)), ((10, 6), (0, 6)), ((0, 6), (0, 0)), ((4, 0), (4, 4))]:
        await tramo(control, plano, a, b)
    s2 = await _salida(control, "hidraulica", z["id"], plano, "POINT(1 0.5)")
    assert s2["autotrazo"]["ruteo"] == "muros_de_la_hoja" and s2["autotrazo"]["hoja_base_id"] is None
    assert "La hoja base «Arquitectura PB» no tiene muros trazados" in s2["autotrazo"]["aviso"] and "muros de esta hoja" in s2["autotrazo"]["aviso"]
    [rec] = await _recorridos(control, "hidraulica", z["id"])
    assert await _geometria(control, plano, rec["trazo_id"]) == [[1.0, 0.5], [1.0, 0.0], [10.0, 0.0], [10.0, 1.0], [9.5, 1.0]]
    assert await _largo(control, "hidraulica", z["id"], rec["id"]) == pytest.approx(11.0)
    # Sin alineación y con muros propios: exactamente como antes, sin ningún aviso.
    assert (await control.delete(f"{API}/planos/{plano}/alineacion")).status_code == 204
    assert await _geometria(control, plano, rec["trazo_id"]) == [[1.0, 0.5], [1.0, 0.0], [10.0, 0.0], [10.0, 1.0], [9.5, 1.0]]
    assert (await control.delete(f"{API}/instalaciones-hidrosanitarias-de-zona/{s2['id']}")).status_code == 204
    s3 = await _salida(control, "hidraulica", z["id"], plano, "POINT(1 0.5)")
    assert s3["autotrazo"]["ruteo"] == "muros_de_la_hoja" and s3["autotrazo"]["aviso"] is None


async def test_la_alineacion_se_invalida_sola_si_cambia_la_version_o_la_escala_de_cualquiera_de_las_hojas(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano)
    await _origen(control, plano, "gas", _punto_wkt(_a_la_hoja(ORIGEN_BASE)))
    await _confirmar(control, plano, base)

    async def estado() -> dict[str, Any]:
        return (await control.get(f"{API}/planos/{plano}/alineacion")).json()["alineacion"]

    assert (await estado())["vigente"] is True
    # Cambia la versión de la hoja base: invalidada, no se usa y el aviso dice por qué.
    await _admin("update plano set version = 2 where id = :b", b=base)
    e = await estado()
    assert e["vigente"] is False and e["motivo_de_invalidez"] == "version_de_la_hoja_base" and "versión de la hoja base" in e["texto_de_invalidez"]
    s = await _salida(control, "gas", z["id"], plano, _punto_wkt(_a_la_hoja(SALIDA_BASE)))
    assert s["autotrazo"]["ruteo"] == "codo" and "invalidada" in s["autotrazo"]["aviso"] and "versión de la hoja base" in s["autotrazo"]["aviso"]
    assert (await control.delete(f"{API}/instalaciones-de-gas-de-zona/{s['id']}")).status_code == 204
    # Se vuelve a confirmar con la versión nueva (los muros de la hoja base siguen en la versión 1: ya no hay muros ahí → el recorrido cae a los de su propia hoja o al codo, con la causa).
    await _admin("update plano set version = 1 where id = :b", b=base)
    assert (await estado())["vigente"] is True  # volver a lo confirmado la vuelve a validar
    # Cambia la versión de la hoja de instalaciones.
    await _admin("update plano set version = 3 where id = :a", a=plano)
    assert (await estado())["motivo_de_invalidez"] == "version_de_la_hoja"
    await _admin("update plano set version = 1 where id = :a", a=plano)
    # Cambia la escala de la hoja base y la de la hoja de instalaciones (recalibrando con otra distancia).
    assert (await control.put(f"{API}/planos/{base}/escala", json={"punto_a": [0, 0], "punto_b": [400, 0], "distancia_m": "4.04"})).status_code == 200
    assert (await estado())["motivo_de_invalidez"] == "escala_de_la_hoja_base"
    assert (await control.put(f"{API}/planos/{base}/escala", json={"punto_a": [0, 0], "punto_b": [400, 0], "distancia_m": "4"})).status_code == 200
    assert (await estado())["vigente"] is True
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4.04"})).status_code == 200
    assert (await estado())["motivo_de_invalidez"] == "escala_de_la_hoja"
    # Reconfirmar con las escalas de hoy la deja vigente otra vez (y con las nuevas escalas guardadas).
    a = (await _confirmar(control, plano, base, hoja=(HOJA_1, HOJA_2), puntos_base=(BASE_1, BASE_2)))["alineacion"]
    assert a["vigente"] is True and float(a["escala_plano_m_por_unidad"]) == pytest.approx(1.01)


async def test_no_se_confirma_un_ajuste_fuera_de_tolerancia_ni_con_puntos_degenerados_ni_con_otra_hoja_base_invalida(
    control: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, _ = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano)
    url = f"{API}/planos/{plano}/alineacion"

    async def nada_guardado() -> None:
        assert (await control.get(url)).json()["alineacion"] is None

    # Un punto mal marcado: 10 m en la hoja de instalaciones contra 11 m en la base. Calcular muestra el error y que no es aceptable; confirmar da 422 y no guarda nada.
    mal = {"puntos_base": (BASE_1, (1100.0, 0.0))}
    r = await control.post(url, json=_cuerpo(base, **mal, confirmar=False))
    assert r.status_code == 200, r.text
    p = r.json()
    assert not p["aceptable"] and p["ajuste"]["residuo_m"] == pytest.approx(0.5) and p["ajuste"]["discrepancia_de_escala"] > 0.02
    assert any("escala" in m for m in p["rechazos"]) and any("error de ajuste" in m for m in p["rechazos"])
    r = await control.post(url, json=_cuerpo(base, **mal))
    assert r.status_code == 422 and "no se puede confirmar" in r.text, r.text
    await nada_guardado()
    # Puntos coincidentes o demasiado juntos: no hay ajuste.
    r = await control.post(url, json=_cuerpo(base, puntos_base=((5.0, 5.0), (5.0, 5.0)), confirmar=False))
    assert r.status_code == 200 and r.json()["ajuste"] is None and "coinciden" in r.json()["rechazos"][0]
    assert (await control.post(url, json=_cuerpo(base, hoja=((0.0, 0.0), (0.5, 0.0)), puntos_base=((0.0, 0.0), (50.0, 0.0))))).status_code == 422
    await nada_guardado()
    # Una hoja sin calibrar no se puede alinear (no habría con qué comprobar el ajuste).
    sin_escala = await _hoja_base(control, escenario, plano, "Sin escala", calibrada=False)
    r = await control.post(url, json=_cuerpo(sin_escala, confirmar=False))
    assert r.status_code == 200 and not r.json()["aceptable"] and "escala calibrada" in r.json()["rechazos"][0]
    assert (await control.post(url, json=_cuerpo(sin_escala))).status_code == 422
    # La hoja base debe ser otra hoja, de la misma obra y del mismo nivel.
    assert (await control.post(url, json=_cuerpo(plano))).status_code == 422
    otro_nivel = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Arquitectura PA", "archivo_url": "e2e/pa.pdf"})).json()["id"]
    await nivel_de_la_hoja(otro_nivel)
    r = await control.post(url, json=_cuerpo(otro_nivel))
    assert r.status_code == 422 and "mismo nivel" in r.text
    otra_obra = uuid.uuid4()
    await _admin(
        "insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba, prototipo_id) select :i, org_id, cluster_id, 'OTRA', residente_id, es_urba, prototipo_id from obra where id = :o",
        i=str(otra_obra), o=str(escenario.obra_id),
    )
    ajena = (await control.post(f"{API}/obras/{otra_obra}/planos", json={"nombre": "Arquitectura otra obra", "archivo_url": "e2e/oo.pdf"})).json()["id"]
    await nivel_de_la_hoja(ajena)
    r = await control.post(url, json=_cuerpo(ajena))
    assert r.status_code == 422 and ("misma obra" in r.text or "mismo nivel" in r.text)
    assert (await control.post(url, json=_cuerpo(str(uuid.uuid4())))).status_code == 404
    assert (await control.post(f"{API}/planos/{uuid.uuid4()}/alineacion", json=_cuerpo(base))).status_code == 404
    # Con dos hojas de arquitectura y sin elegir, no se adivina.
    await _hoja_base(control, escenario, plano, "Arquitectura copia", muros=False)
    r = await control.post(url, json=_cuerpo(None))
    assert r.status_code == 422 and "elige" in r.text
    await nada_guardado()
    assert (await control.get(url)).json()["hoja_base_sugerida"] is None


async def test_con_los_puntos_marcados_en_otro_lugar_la_salida_queda_lejos_de_los_muros_y_no_se_inventa_ruta(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano)
    await _origen(control, plano, "gas", _punto_wkt(_a_la_hoja(ORIGEN_BASE)))
    # El usuario marcó en la base las esquinas de la fila de arriba (a 10 m de las que eran): las distancias cuadran, el ajuste se confirma, pero los muros caen 10 m desplazados.
    await _confirmar(control, plano, base, puntos_base=((0.0, 1000.0), (1000.0, 1000.0)))
    s = await _salida(control, "gas", z["id"], plano, _punto_wkt(_a_la_hoja(SALIDA_BASE)))
    assert s["autotrazo"]["ruteo"] == "codo" and "puntos mal marcados" in s["autotrazo"]["aviso"] and "5.0 m" in s["autotrazo"]["aviso"]
    [rec] = await _recorridos(control, "gas", z["id"])
    assert len(await _geometria(control, plano, rec["trazo_id"])) == 3


async def test_solo_control_de_obra_confirma_o_quita_pero_los_demas_roles_la_leen(control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, _ = await _zona(control, escenario)
    await _calibrar(control, plano)
    base = await _hoja_base(control, escenario, plano)
    for quien in (costos, residente):
        assert (await quien.post(f"{API}/planos/{plano}/alineacion", json=_cuerpo(base))).status_code == 403
        assert (await quien.delete(f"{API}/planos/{plano}/alineacion")).status_code == 403
    await _confirmar(control, plano, base)
    for quien in (costos, residente):
        r = await quien.get(f"{API}/planos/{plano}/alineacion")
        assert r.status_code == 200 and r.json()["alineacion"]["vigente"] is True
    assert (await costos.delete(f"{API}/planos/{plano}/alineacion")).status_code == 403
    assert (await control.get(f"{API}/planos/{plano}/alineacion")).json()["alineacion"] is not None

