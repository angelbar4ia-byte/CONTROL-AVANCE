"""Los acabados de un tipo de espacio como partidas (migración 0188) contra Postgres real: un acabado con concepto elegido genera su cantidad por el espacio (piso, plafón, muro,
azulejo, subzonas), la escribe solo la función de aportes en la partida de ese espacio, lo que no se puede medir no cuenta y avisa, y sin concepto todo sigue como hoy."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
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
from tests.integracion.test_recintos_endtoend import (  # noqa: F401  (fixtures y ayudas compartidas)
    _actividad_con_concepto,
    _cuarto,
    _plano,
    _recintos,
    _tramo,
)

D = Decimal
API = "/api/v1"
ALTURA = D("3")  # la altura base de un muro sin altura propia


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


async def _catalogo_y_arbol(escenario: Escenario, partidas: tuple[str, ...] = ("PISO", "PLAFON", "MURO", "AZULEJO")) -> dict[str, str]:
    """Conceptos del catálogo en m² (más uno en ml, que no es de superficie), y una rama del árbol con una partida y una actividad por cada uno de `partidas`."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    ids = {k: str(uuid.uuid4()) for k in ("m2", "ml", "nivel", "etapa", "pb", "pb_e", "rama", "BARANDAL")}
    conceptos = {"PISO": "ACA-PISO", "PLAFON": "ACA-PLAF", "MURO": "ACA-MURO", "AZULEJO": "ACA-AZUL", "SUBZONA": "ACA-CHAR"}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            for k, clave in (("m2", "m2"), ("ml", "ml")):
                await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, :c, :c)"), {"i": ids[k], "o": org, "c": clave})
            for k, clave in conceptos.items():
                ids[k] = str(uuid.uuid4())
                await c.execute(
                    text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)"), {"i": ids[k], "o": org, "k": clave, "u": ids["m2"]}
                )
            await c.execute(
                text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, 'ACA-BAR', 'Barandal', :u)"), {"i": ids["BARANDAL"], "o": org, "u": ids["ml"]}
            )
            await c.execute(text("insert into nivel (id, org_id, clave, descripcion, orden) values (:i, :o, 'NIV-1', 'Planta baja', 1)"), {"i": ids["nivel"], "o": org})
            await c.execute(text("insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, 'ECO-1', 'Acabados', 1)"), {"i": ids["etapa"], "o": org})
            await c.execute(
                text("update actividad set nivel_id = :n, etapa_id = :e where id = :a"), {"n": ids["nivel"], "e": ids["etapa"], "a": str(escenario.actividad_id)}
            )

            async def nodo(ident: str, padre: str | None, tipo: str, nombre: str, **kw: str) -> None:
                await c.execute(
                    text(
                        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, nivel_id, etapa_id, orden) "
                        "values (:i, :o, :p, cast(:pa as uuid), cast(:t as tipo_prototipo_nodo), :n, :n, cast(:c as uuid), cast(:ni as uuid), cast(:et as uuid), 0)"
                    ),
                    {"i": ident, "o": org, "p": proto, "pa": padre, "t": tipo, "n": nombre, "c": kw.get("concepto"), "ni": kw.get("nivel"), "et": kw.get("etapa")},
                )

            await nodo(ids["pb"], None, "nivel", "Planta baja", nivel=ids["nivel"])
            await nodo(ids["pb_e"], ids["pb"], "etapa", "Acabados", etapa=ids["etapa"])
            await nodo(ids["rama"], ids["pb_e"], "agrupador", "Recámara 1")
            for k in partidas:
                ids[f"partida_{k}"], ids[f"actividad_{k}"] = str(uuid.uuid4()), str(uuid.uuid4())
                await nodo(ids[f"partida_{k}"], ids["rama"], "concepto", conceptos[k], concepto=ids[k])
                await c.execute(
                    text(
                        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
                        "values (:i, :o, :ob, :c, :n, :e, :pn, 100, 100, 10)"
                    ),
                    {"i": ids[f"actividad_{k}"], "o": org, "ob": obra, "c": ids[k], "n": ids["nivel"], "e": ids["etapa"], "pn": ids[f"partida_{k}"]},
                )
            await c.execute(text("update obra set prototipo_version_id = null where id = :o"), {"o": obra})
            await c.execute(text("delete from prototipo_version where prototipo_id = :p"), {"p": proto})
            await c.execute(text("update obra set prototipo_version_id = app._prototipo_tomar_version(prototipo_id, null, null) where id = :o"), {"o": obra})
    finally:
        await motor.dispose()
    return ids


async def concepto_de_la_actividad_de_la_red(escenario: Escenario) -> None:
    """Lo que hace la fixture `_actividad_con_concepto` de los recintos, para quien la necesita sin que valga para todo su módulo (la prueba de cantidades de referencia)."""
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as conn:
            concepto = uuid.uuid4()
            await conn.execute(
                text("insert into concepto (id, org_id, clave, descripcion) values (:id, :org, 'REC-1', 'Muro de tabique')"), {"id": str(concepto), "org": str(escenario.org_id)}
            )
            await conn.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": str(concepto), "id": str(escenario.actividad_id)},
            )
    finally:
        await motor.dispose()


async def _recamara(control: httpx.AsyncClient, escenario: Escenario, ids: dict[str, str]) -> tuple[str, dict[str, Any]]:
    """El cuarto de 4 × 3 m (a paño 3.85 × 2.85) confirmado como espacio «Recámara 1», con la rama del árbol asignada a él. Devuelve el plano y el espacio."""
    plano = await _plano(control, escenario)
    await _cuarto(control, plano, escenario, 0, 0, 4, 3)
    firma = (await _recintos(control, plano))["recintos"][0]["firma"]
    c = await control.post(f"{API}/planos/{plano}/recintos/confirmar", json={"firma": firma, "nombre": "Recámara 1", "tipo": "recamara"})
    assert c.status_code == 201, c.text
    espacio_id = c.json()["espacio_id"]
    assert (await control.put(f"{API}/espacios/{espacio_id}/nodos", json={"nodo_ids": [ids["rama"]]})).status_code == 200
    espacios = (await control.get(f"{API}/obras/{escenario.obra_id}/espacios")).json()
    return plano, next(e for e in espacios if e["id"] == espacio_id)


async def _tipo(control: httpx.AsyncClient, clave: str) -> dict[str, Any]:
    return next(t for t in (await control.get(f"{API}/tipos-de-espacio")).json() if t["clave"] == clave)


async def _elegir(control: httpx.AsyncClient, clave: str, **conceptos: Any) -> httpx.Response:
    """Cambia el tipo para toda la organización con estos conceptos (y alturas) de acabado; lo demás lo conserva."""
    t = await _tipo(control, clave)
    cuerpo = {k: t[k] for k in ("nombre", "muro_cara_interior", "muro_cara_exterior", "azulejo_altura_m", "piso", "plafon", "altura_libre_m")} | conceptos
    return await control.put(f"{API}/tipos-de-espacio/{t['id']}", json=cuerpo)


async def _lineas(control: httpx.AsyncClient, escenario: Escenario) -> dict[str, dict[str, Any]]:
    r = await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio")
    assert r.status_code == 200, r.text
    return {f"{ln['acabado']}|{ln['rotulo']}": ln for ln in r.json()}


async def _medido(escenario: Escenario, actividad: str) -> Decimal | None:
    """Lo que el Cuantificador escribió en la matriz de la actividad (su propio concepto), sin pasar por la lógica de la pantalla."""
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.connect() as conn:
            fila = (
                await conn.execute(
                    text("select m.cantidad_medida from actividad_matriz m join actividad a on a.id = m.actividad_id and a.concepto_id = m.concepto_id where a.id = :a"),
                    {"a": actividad},
                )
            ).first()
            return D(str(fila[0])) if fila else None
    finally:
        await motor.dispose()


async def test_sin_concepto_los_acabados_siguen_siendo_informativos(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario)
    await _recamara(control, escenario, ids)
    assert (await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio")).json() == []
    for k in ("PISO", "PLAFON", "MURO", "AZULEJO"):
        assert await _medido(escenario, ids[f"actividad_{k}"]) is None


async def test_el_piso_y_el_plafon_con_concepto_cuentan_el_area_del_espacio_en_su_partida(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario)
    await _recamara(control, escenario, ids)
    r = await _elegir(control, "recamara", piso_concepto_id=ids["PISO"], plafon_concepto_id=ids["PLAFON"])
    assert r.status_code == 200, r.text
    assert r.json()["piso_concepto_id"] == ids["PISO"]
    lineas = await _lineas(control, escenario)
    assert set(lineas) == {"piso|Piso", "plafon|Plafón"}
    assert D(str(lineas["piso|Piso"]["cantidad"])) == D("10.97") and lineas["piso|Piso"]["cuenta"] is True
    assert lineas["piso|Piso"]["partida_id"] == ids["partida_PISO"] and lineas["piso|Piso"]["unidad"] == "m²"
    # La cantidad la escribió la función de aportes en la actividad de la partida de ESE espacio.
    assert await _medido(escenario, ids["actividad_PISO"]) == D("10.97")
    assert await _medido(escenario, ids["actividad_PLAFON"]) == D("10.97")
    assert await _medido(escenario, ids["actividad_MURO"]) is None
    # Quitar el concepto del piso lo deja otra vez informativo: la cantidad desaparece.
    assert (await _elegir(control, "recamara", plafon_concepto_id=ids["PLAFON"])).status_code == 200
    assert await _medido(escenario, ids["actividad_PISO"]) is None
    assert await _medido(escenario, ids["actividad_PLAFON"]) == D("10.97")


async def test_el_muro_y_el_azulejo_miden_cada_cara_a_paño_por_la_altura_menos_los_vanos(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario)
    plano, _ = await _recamara(control, escenario, ids)
    cuerpo = {"muro_concepto_id": ids["MURO"], "azulejo_concepto_id": ids["AZULEJO"], "azulejo_altura_m": "1.2"}
    assert (await _elegir(control, "recamara", **cuerpo)).status_code == 200
    perimetro = D("3.85") * 2 + D("2.85") * 2  # el contorno a paño: 13.40 m
    lineas = await _lineas(control, escenario)
    azulejo = perimetro * D("1.2")  # la franja de azulejo
    assert D(str(lineas["azulejo|Azulejo"]["cantidad"])) == azulejo
    assert D(str(lineas["muro|Muro (cara interior)"]["cantidad"])) == perimetro * ALTURA - azulejo  # el muro se mide desde el azulejo hacia arriba
    assert await _medido(escenario, ids["actividad_MURO"]) == perimetro * ALTURA - azulejo
    assert await _medido(escenario, ids["actividad_AZULEJO"]) == azulejo

    # Una puerta de 0.90 × 2.10 sobre un tramo resta de la cara: del azulejo lo que cae bajo 1.20 m y del muro el resto.
    tramos = (await control.get(f"{API}/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()
    trazo = tramos["tramos"][0]["trazo_id"]
    v = await control.post(f"{API}/trazos/{trazo}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1"})
    assert v.status_code == 201, v.text
    lineas = await _lineas(control, escenario)
    assert D(str(lineas["azulejo|Azulejo"]["cantidad"])) == azulejo - D("0.9") * D("1.2")
    assert D(str(lineas["muro|Muro (cara interior)"]["cantidad"])) == perimetro * ALTURA - azulejo - D("0.9") * (D("2.1") - D("1.2"))
    # Un acabado de azulejo SIN su altura no se mide: avisa y no cuenta (el muro cubre toda la altura).
    assert (await _elegir(control, "recamara", muro_concepto_id=ids["MURO"], azulejo_concepto_id=ids["AZULEJO"], azulejo_altura_m=None)).status_code == 200
    lineas = await _lineas(control, escenario)
    assert lineas["azulejo|Azulejo"]["cuenta"] is False and lineas["azulejo|Azulejo"]["estado"] == "sin_medida" and "altura del azulejo" in lineas["azulejo|Azulejo"]["aviso"]
    assert D(str(lineas["muro|Muro (cara interior)"]["cantidad"])) == perimetro * ALTURA - D("0.9") * D("2.1")
    assert await _medido(escenario, ids["actividad_AZULEJO"]) is None


async def test_las_subzonas_se_descuentan_del_piso_y_cada_una_cuenta_con_su_concepto(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario, ("PISO", "SUBZONA"))
    _, espacio = await _recamara(control, escenario, ids)
    assert (await _elegir(control, "recamara", piso_concepto_id=ids["PISO"])).status_code == 200
    cuadro = [[1, 1], [2, 1], [2, 2], [1, 2]]  # 1 m² dentro del cuarto
    s = await control.post(f"{API}/espacios/{espacio['id']}/subzonas", json={"nombre": "Charola", "acabado": "Azulejo", "vertices": cuadro})
    assert s.status_code == 201, s.text
    # Una subzona sin concepto no cuenta en ningún piso y avisa; el piso base ya no la incluye.
    lineas = await _lineas(control, escenario)
    assert D(str(lineas["piso|Piso"]["cantidad"])) == D("9.97")
    assert lineas["piso|Piso · Charola"]["estado"] == "sin_concepto" and lineas["piso|Piso · Charola"]["cuenta"] is False and "no tiene concepto" in lineas["piso|Piso · Charola"]["aviso"]
    # Con su concepto, su área cuenta en la partida del suyo.
    assert (await control.put(f"{API}/subzonas/{s.json()['id']}", json={"nombre": "Charola", "vertices": cuadro, "concepto_id": ids["SUBZONA"]})).status_code == 200
    lineas = await _lineas(control, escenario)
    assert lineas["piso|Piso · Charola"]["cuenta"] is True and D(str(lineas["piso|Piso · Charola"]["cantidad"])) == D("1.00")
    assert await _medido(escenario, ids["actividad_SUBZONA"]) == D("1.00") and await _medido(escenario, ids["actividad_PISO"]) == D("9.97")
    # Borrarla devuelve el metro cuadrado al piso base.
    assert (await control.delete(f"{API}/subzonas/{s.json()['id']}")).status_code == 204
    assert await _medido(escenario, ids["actividad_SUBZONA"]) is None and await _medido(escenario, ids["actividad_PISO"]) == D("10.97")


async def test_un_concepto_fuera_del_arbol_o_que_no_es_de_m2_no_cuenta_y_avisa(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario, ("PISO",))  # el plafón no está en el árbol
    await _recamara(control, escenario, ids)
    assert (await _elegir(control, "recamara", piso_concepto_id=ids["PISO"], plafon_concepto_id=ids["PLAFON"])).status_code == 200
    lineas = await _lineas(control, escenario)
    assert lineas["piso|Piso"]["cuenta"] is True
    plafon = lineas["plafon|Plafón"]
    assert plafon["cuenta"] is False and plafon["estado"] == "falta_partida" and "no está en el presupuesto de la obra" in plafon["aviso"] and plafon["partida_id"] is None
    # Un concepto que no se mide en m² se rechaza al elegirlo.
    r = await _elegir(control, "recamara", piso_concepto_id=ids["BARANDAL"])
    assert r.status_code == 422 and "m²" in r.text
    # Y uno que no existe.
    assert (await _elegir(control, "recamara", piso_concepto_id=str(uuid.uuid4()))).status_code == 422


async def test_un_espacio_sin_muros_de_la_red_no_mide_muro_y_avisa(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario, ("PISO", "MURO"))
    espacio = (await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Recámara 1", "tipo": "recamara", "area_m2": "12"})).json()
    assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [ids["rama"]]})).status_code == 200
    assert (await _elegir(control, "recamara", piso_concepto_id=ids["PISO"], muro_concepto_id=ids["MURO"])).status_code == 200
    lineas = await _lineas(control, escenario)
    # El piso cuenta con los m² tecleados; el muro no tiene caras que medir.
    assert D(str(lineas["piso|Piso"]["cantidad"])) == D("12.00") and lineas["piso|Piso"]["cuenta"] is True
    muro = lineas["muro|Muro (cara interior)"]
    assert muro["cuenta"] is False and muro["estado"] == "sin_medida" and "ningún muro de la red" in muro["aviso"]
    assert await _medido(escenario, ids["actividad_MURO"]) is None


async def test_el_ajuste_de_la_obra_manda_sobre_el_catalogo_y_se_hereda_lo_vacio(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario)
    await _recamara(control, escenario, ids)
    assert (await _elegir(control, "recamara", piso_concepto_id=ids["PISO"], plafon_concepto_id=ids["PLAFON"])).status_code == 200
    # En esta obra el plafón se cobra con otro concepto y el piso (vacío) se hereda del catálogo.
    r = await control.put(f"{API}/obras/{escenario.obra_id}/tipos-de-espacio/recamara", json={"plafon_concepto_id": ids["MURO"]})
    assert r.status_code == 200, r.text
    lineas = await _lineas(control, escenario)
    assert lineas["piso|Piso"]["concepto_id"] == ids["PISO"] and lineas["plafon|Plafón"]["concepto_id"] == ids["MURO"]
    assert await _medido(escenario, ids["actividad_MURO"]) == D("10.97") and await _medido(escenario, ids["actividad_PLAFON"]) is None
    # Quitar el ajuste devuelve el catálogo.
    vacio = dict.fromkeys(("muro_cara_interior", "muro_cara_exterior", "azulejo_altura_m", "piso", "plafon", "altura_libre_m", "piso_concepto_id", "plafon_concepto_id", "muro_concepto_id", "azulejo_concepto_id"))
    assert (await control.put(f"{API}/obras/{escenario.obra_id}/tipos-de-espacio/recamara", json=vacio)).status_code == 200
    assert await _medido(escenario, ids["actividad_PLAFON"]) == D("10.97") and await _medido(escenario, ids["actividad_MURO"]) is None


async def test_solo_control_de_obra_elige_los_conceptos_y_los_demas_roles_leen(escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario)
    await _recamara(control, escenario, ids)
    assert (await _elegir(control, "recamara", piso_concepto_id=ids["PISO"])).status_code == 200
    t = await _tipo(control, "recamara")
    assert (await residente.put(f"{API}/tipos-de-espacio/{t['id']}", json={"nombre": "Recámara", "piso_concepto_id": ids["PISO"]})).status_code == 403
    r = await residente.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio")
    assert r.status_code == 200 and r.json()[0]["acabado"] == "piso"
    assert (await residente.get(f"{API}/obras/{uuid.uuid4()}/acabados-de-espacio")).status_code == 404


async def test_mover_un_muro_rehace_las_cantidades_de_los_acabados(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario)
    plano, _ = await _recamara(control, escenario, ids)
    assert (await _elegir(control, "recamara", piso_concepto_id=ids["PISO"], muro_concepto_id=ids["MURO"])).status_code == 200
    assert await _medido(escenario, ids["actividad_PISO"]) == D("10.97")
    # Se mueve el nodo (4, 3) a (5, 3): el cuarto crece y las cantidades se rehacen con la red.
    nodos = (await control.get(f"{API}/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()["nodos"]
    nodo = next(n for n in nodos if abs(n["x"] - 4) < 1e-6 and abs(n["y"] - 3) < 1e-6)
    m = await control.patch(f"{API}/red-de-muros/nodos/{nodo['id']}", json={"x": 5.0, "y": 3.0})
    assert m.status_code == 200, m.text
    piso = await _medido(escenario, ids["actividad_PISO"])
    assert piso is not None and piso > D("10.97")
    lineas = await _lineas(control, escenario)
    assert D(str(lineas["piso|Piso"]["cantidad"])) == piso and lineas["muro|Muro (cara interior)"]["cuenta"] is True


async def test_el_azulejo_de_dos_cuartos_bajo_un_muro_de_una_pieza_no_cambia_al_partirlo(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario, ("AZULEJO",))
    plano = await _plano(control, escenario)
    # El muro de arriba va de una pieza sobre los dos cuartos de 4 × 3; el que los divide llega a su mitad.
    arriba = (await _tramo(control, plano, escenario, (0, 0), (8, 0))).json()
    derecho = (await _tramo(control, plano, escenario, arriba["nodo_fin_id"], (8, 3))).json()
    abajo_der = (await _tramo(control, plano, escenario, derecho["nodo_fin_id"], (4, 3))).json()
    abajo_izq = (await _tramo(control, plano, escenario, abajo_der["nodo_fin_id"], (0, 3))).json()
    await _tramo(control, plano, escenario, abajo_izq["nodo_fin_id"], arriba["nodo_ini_id"])
    await _tramo(control, plano, escenario, abajo_der["nodo_fin_id"], (4, 0))
    recintos = (await _recintos(control, plano))["recintos"]
    assert len(recintos) == 2
    for nombre, recinto in zip(("Baño 1", "Baño 2"), recintos, strict=True):
        c = await control.post(f"{API}/planos/{plano}/recintos/confirmar", json={"firma": recinto["firma"], "nombre": nombre, "tipo": "recamara"})
        assert c.status_code == 201, c.text
    # Una puerta sobre el muro largo, entera frente a un solo cuarto: resta una vez.
    trazo = (await control.get(f"{API}/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()["tramos"][0]["trazo_id"]
    v = await control.post(f"{API}/trazos/{trazo}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "posicion_m": "6"})
    assert v.status_code == 201, v.text
    assert (await _elegir(control, "recamara", azulejo_concepto_id=ids["AZULEJO"], azulejo_altura_m="1.2")).status_code == 200

    esperado = (D("3.85") * 2 + D("2.85") * 2) * D("1.2") * 2 - D("0.9") * D("1.2")

    async def revisar() -> None:
        r = await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio")
        assert r.status_code == 200, r.text
        lineas = r.json()
        assert len(lineas) == 2 and all(ln["cuenta"] and ln["partida_id"] == ids["partida_AZULEJO"] for ln in lineas), lineas
        assert sum(D(str(ln["cantidad"])) for ln in lineas) == esperado
        assert await _medido(escenario, ids["actividad_AZULEJO"]) == esperado

    await revisar()
    p = await control.post(f"{API}/red-de-muros/tramos/{trazo}/partir", json={"distancia_m": "4"})
    assert p.status_code == 200, p.text
    await revisar()


async def test_un_cuarto_que_se_abre_deja_de_contar_su_azulejo_y_avisa_hasta_cerrarse(escenario: Escenario, control: httpx.AsyncClient) -> None:
    ids = await _catalogo_y_arbol(escenario, ("AZULEJO",))
    plano, _ = await _recamara(control, escenario, ids)
    assert (await _elegir(control, "recamara", azulejo_concepto_id=ids["AZULEJO"], azulejo_altura_m="1.2")).status_code == 200
    esperado = (D("3.85") * 2 + D("2.85") * 2) * D("1.2")
    assert await _medido(escenario, ids["actividad_AZULEJO"]) == esperado

    # Sin uno de sus muros el cuarto conserva su último contorno, pero ya no se mide contra él.
    muro = (await control.get(f"{API}/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()["tramos"][-1]
    assert (await control.delete(f"{API}/trazos/{muro['trazo_id']}")).status_code == 200
    linea = (await _lineas(control, escenario))["azulejo|Azulejo"]
    assert linea["cuenta"] is False and linea["estado"] == "sin_medida" and "ningún muro de la red" in linea["aviso"]
    assert await _medido(escenario, ids["actividad_AZULEJO"]) is None

    await _tramo(control, plano, escenario, muro["nodo_ini_id"], muro["nodo_fin_id"])
    linea = (await _lineas(control, escenario))["azulejo|Azulejo"]
    assert linea["cuenta"] is True and D(str(linea["cantidad"])) == esperado
    assert await _medido(escenario, ids["actividad_AZULEJO"]) == esperado
