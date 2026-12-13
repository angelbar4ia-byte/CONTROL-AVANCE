"""Escenario 5 (fase 4.3, migración 0187) por HTTP contra Postgres real: prototipo nuevo o versión nueva a partir de lo medido en una obra.

 1. La obra de diseño parte de la VERSIÓN vigente de un prototipo: su árbol propio es una copia con las cantidades «heredadas» y la obra guarda de qué versión salió.
 2. Lo medido sustituye lo heredado al aceptar la parte; la diferencia queda visible (heredada contra aceptada).
 3. El prototipo se publica solo cuando todas sus partes están autorizadas.
 4. Prototipo nuevo: nace con su versión 1.0 y lo aceptado; el original no cambia. Versión nueva: el prototipo toma lo aceptado en la 1.1 y la 1.0 y las casas en ella no cambian.
 5. Solo Control de obra crea y publica; una versión sin cambios no se publica; una clave en uso se rechaza.
"""
# ruff: noqa: F811  (las fixtures se importan de la prueba de la obra nueva)
from __future__ import annotations

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_obra_nueva_endtoend import (  # noqa: F401  (fixtures compartidas)
    _medir,
    _paso,
    control,
    prototipos_base,
    residente,
)

API = "/api/v1"


async def _crear(control: httpx.AsyncClient, escenario: Escenario, base: str, clave: str = "DIS-1", destino: str = "nuevo", **extra: object) -> httpx.Response:
    cuerpo: dict[str, object] = {"cluster_id": str(escenario.cluster_id), "clave": clave, "prototipo_id": base, "destino": destino}
    if destino == "nuevo":
        cuerpo.update({"clave_nuevo": "ZAF-2", "nombre_nuevo": "Zafiro dos"})
    cuerpo.update(extra)
    return await control.post(f"{API}/obras/diseno-de-prototipo", json=cuerpo)


async def _sql(consulta: str, **params: object) -> list[tuple]:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return [tuple(f) for f in (await c.execute(text(consulta), params)).all()]
    finally:
        await motor.dispose()


async def _autorizar_todo(control: httpx.AsyncClient, obra_id: str) -> str:
    clave = (await control.get(f"{API}/obras/{obra_id}/partes")).json()["partes"][0]["clave"]
    for accion in ("enviar_a_presupuesto", "autorizar", "validar"):
        r = await _paso(control, obra_id, accion, clave)
        assert r.status_code == 200, r.text
    return clave


async def test_la_obra_de_diseno_parte_de_la_version_vigente_con_las_cantidades_heredadas(escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient) -> None:
    r = await _crear(control, escenario, prototipos_base["p1"])
    assert r.status_code == 201, r.text
    d = r.json()
    assert (d["destino"], d["partidas_heredadas"], d["actividades_generadas"], d["motivo_sin_generar"]) == ("nuevo", 1, 1, None)
    obra = d["obra_id"]

    [(forma, de_una_obra, version, origen)] = await _sql(
        "select o.forma_de_arranque, p.de_una_obra, v.etiqueta, o.prototipo_origen_id::text from obra o join prototipo p on p.id = o.prototipo_id "
        "left join prototipo_version v on v.id = o.prototipo_version_id where o.id = :o", o=obra,
    )
    assert (forma, de_una_obra, version, origen) == ("prototipo_nuevo", True, "1.0", prototipos_base["p1"])
    # El árbol propio trae la cantidad del prototipo, marcada heredada; la actividad nace igual.
    [(cantidad, modo)] = await _sql("select cantidad, modo_cantidad::text from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=d["prototipo_id"])
    assert (float(cantidad), modo) == (250.0, "heredada")
    [(cant_base, modo_act, heredada)] = await _sql("select cant_base, modo_cantidad::text, cant_heredada from actividad where obra_id = :o", o=obra)
    assert (float(cant_base), modo_act, heredada) == (250.0, "heredada", None)
    # El original no cambia.
    assert await _sql("select cantidad, modo_cantidad::text from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=prototipos_base["p1"]) == [(250, "capturada")]

    estado = (await control.get(f"{API}/obras/{obra}/diseno")).json()
    assert (estado["es_diseno"], estado["destino"], estado["estado"], estado["origen_clave"], estado["origen_version"]) == (True, "nuevo", "en_diseno", "P1-NU", "1.0")
    assert (estado["clave_nuevo"], estado["nombre_nuevo"], estado["puede_publicar"], estado["partes_sin_autorizar"]) == ("ZAF-2", "Zafiro dos", False, 1)
    assert estado["sustitucion"] == {"renglones": 1, "heredados": 1, "sustituidos": 0, "suben": 0, "bajan": 0, "iguales": 0}
    assert "Faltan 1 de 1" in estado["motivo"]
    assert (await control.get(f"{API}/obras/{escenario.obra_id}/diseno")).json() == {**(await control.get(f"{API}/obras/{escenario.obra_id}/diseno")).json(), "es_diseno": False}


async def test_lo_medido_sustituye_lo_heredado_con_la_diferencia_visible_y_solo_se_publica_con_todo_autorizado(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    obra = (await _crear(control, escenario, prototipos_base["p1"])).json()["obra_id"]
    actividad = (await control.get(f"{API}/obras/{obra}/actividades")).json()[0]["id"]
    await _medir(control, obra, actividad, 300.0)
    # Medir no mueve nada: lo heredado sigue hasta que la parte se acepta.
    assert (await control.get(f"{API}/obras/{obra}/diseno")).json()["sustitucion"]["heredados"] == 1

    clave = (await control.get(f"{API}/obras/{obra}/partes")).json()["partes"][0]["clave"]
    # Sin autorizar no se publica (la parte está en cuantificando).
    r = await control.post(f"{API}/obras/{obra}/diseno/publicar", json={})
    assert r.status_code == 409 and "autorizadas" in r.text, r.text
    for accion in ("enviar_a_presupuesto", "autorizar"):
        assert (await _paso(control, obra, accion, clave)).status_code == 200
    # Enviada y por validar todavía no es autorizada.
    assert (await control.post(f"{API}/obras/{obra}/diseno/publicar", json={})).status_code == 409
    estado = (await control.get(f"{API}/obras/{obra}/diseno")).json()
    assert (estado["puede_publicar"], estado["partes_sin_autorizar"], estado["partes"][0]["estado"]) == (False, 1, "por_validar")
    # La diferencia se ve: heredada 250, aceptada 300.
    assert estado["sustitucion"] == {"renglones": 1, "heredados": 0, "sustituidos": 1, "suben": 1, "bajan": 0, "iguales": 0}
    assert [(float(x["heredada"]), float(x["aceptada"]), x["concepto_clave"]) for x in estado["diferencias"]] == [(250.0, 300.0, "CON-NU")]

    assert (await _paso(control, obra, "validar", clave)).status_code == 200
    estado = (await control.get(f"{API}/obras/{obra}/diseno")).json()
    assert (estado["puede_publicar"], estado["motivo"]) == (True, None)


async def test_publicar_un_prototipo_nuevo_nace_con_lo_aceptado_y_su_1_0_y_el_original_no_cambia(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    obra = (await _crear(control, escenario, prototipos_base["p1"])).json()["obra_id"]
    actividad = (await control.get(f"{API}/obras/{obra}/actividades")).json()[0]["id"]
    await _medir(control, obra, actividad, 300.0)
    await _autorizar_todo(control, obra)

    r = await control.post(f"{API}/obras/{obra}/diseno/publicar", json={"nota": "  Zafiro   con 300 "})
    assert r.status_code == 201, r.text
    p = r.json()
    assert (p["destino"], p["etiqueta"], p["numero"], p["nodos_nuevos"]) == ("nuevo", "1.0", 1, 2)

    [(clave, nombre, de_una_obra, proyecto)] = await _sql("select clave, nombre, de_una_obra, proyecto_id::text from prototipo where id = :p", p=p["prototipo_id"])
    assert (clave, nombre, de_una_obra, proyecto) == ("ZAF-2", "Zafiro dos", False, str(escenario.proyecto_id))
    assert await _sql("select cantidad, modo_cantidad::text from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=p["prototipo_id"]) == [(300, "medida")]
    assert await _sql("select pp.cantidad, pp.importe from presupuesto pr join partida_presupuesto pp on pp.presupuesto_id = pr.id where pr.prototipo_id = :p and pr.vigente", p=p["prototipo_id"]) == [(300, 30000)]
    assert await _sql("select numero, etiqueta, nota from prototipo_version where prototipo_id = :p", p=p["prototipo_id"]) == [(1, "1.0", "Zafiro con 300")]
    assert await _sql("select count(*) from prototipo_version_nodo where version_id = :v and cantidad = 300", v=p["version_id"]) == [(1,)]
    # El original no cambió: ni su árbol vivo ni su versión.
    assert await _sql("select cantidad from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=prototipos_base["p1"]) == [(250,)]
    assert await _sql("select numero, etiqueta from prototipo_version where prototipo_id = :p order by numero", p=prototipos_base["p1"]) == [(1, "1.0")]

    estado = (await control.get(f"{API}/obras/{obra}/diseno")).json()
    assert (estado["estado"], estado["publicado_clave"], estado["publicado_version"], estado["puede_publicar"]) == ("publicado", "ZAF-2", "1.0", False)
    assert (await control.post(f"{API}/obras/{obra}/diseno/publicar", json={})).status_code == 422  # ya se publicó

    # Una casa nueva del prototipo nuevo toma lo aceptado y su versión 1.0.
    nueva = (await control.post(f"{API}/obras", json={"cluster_id": str(escenario.cluster_id), "clave": "CASA-ZAF", "prototipo_id": p["prototipo_id"]})).json()
    assert (await _sql("select v.etiqueta from obra o join prototipo_version v on v.id = o.prototipo_version_id where o.id = :o", o=nueva["id"])) == [("1.0",)]
    assert [float(a["cant_base"]) for a in (await control.get(f"{API}/obras/{nueva['id']}/actividades")).json()] == [300.0]


async def test_un_prototipo_nuevo_solo_lleva_lo_aceptado_y_lo_no_aceptado_no_pasa_ni_al_presupuesto_v1(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    obra = (await _crear(control, escenario, prototipos_base["p1"], clave="DIS-A")).json()["obra_id"]
    actividad = (await control.get(f"{API}/obras/{obra}/actividades")).json()[0]["id"]
    await _medir(control, obra, actividad, 300.0)
    await _autorizar_todo(control, obra)
    # La parte quedó autorizada pero sin su aceptación de 4.1 (p. ej. un estado puesto por fuera del flujo): lo que no se aceptó no pasa al prototipo.
    assert await _sql("select count(*) from parte_aceptacion where obra_id = :o", o=obra) == [(1,)]
    await _sql("delete from parte_aceptacion where obra_id = :o returning 1", o=obra)

    r = await control.post(f"{API}/obras/{obra}/diseno/publicar", json={})
    assert r.status_code == 201, r.text
    p = r.json()
    assert (p["destino"], p["etiqueta"], p["nodos_nuevos"]) == ("nuevo", "1.0", 1)  # solo el nodo que no es concepto
    assert await _sql("select count(*) from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=p["prototipo_id"]) == [(0,)]
    assert await _sql(
        "select count(*), coalesce(sum(pr.monto_total), 0) from presupuesto pr left join partida_presupuesto pp on pp.presupuesto_id = pr.id where pr.prototipo_id = :p and pr.vigente",
        p=p["prototipo_id"],
    ) == [(1, 0)]
    assert await _sql("select count(*) from partida_presupuesto pp join presupuesto pr on pr.id = pp.presupuesto_id where pr.prototipo_id = :p", p=p["prototipo_id"]) == [(0,)]
    # La versión 1.0 nace con lo mismo: nada de lo no aceptado.
    assert await _sql("select count(*) from prototipo_version_nodo where version_id = :v and tipo = 'concepto'", v=p["version_id"]) == [(0,)]
    # El original no cambia.
    assert await _sql("select cantidad from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=prototipos_base["p1"]) == [(250,)]


async def test_una_version_nueva_no_cambia_aunque_falte_la_aceptacion(escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient) -> None:
    obra = (await _crear(control, escenario, prototipos_base["p1"], clave="DIS-VA", destino="version")).json()["obra_id"]
    actividad = (await control.get(f"{API}/obras/{obra}/actividades")).json()[0]["id"]
    await _medir(control, obra, actividad, 180.0)
    await _autorizar_todo(control, obra)
    await _sql("delete from parte_aceptacion where obra_id = :o returning 1", o=obra)

    p = (await control.post(f"{API}/obras/{obra}/diseno/publicar", json={})).json()
    # La versión nueva sigue tomando la cantidad de la partida del prototipo de origen (no se quita ninguna partida).
    assert (p["destino"], p["etiqueta"], p["partidas_con_otra_cantidad"], p["nodos_nuevos"]) == ("version", "1.1", 1, 0)
    assert await _sql("select cantidad from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=prototipos_base["p1"]) == [(180,)]


async def test_publicar_una_version_nueva_deja_intacta_la_anterior_y_a_las_casas_en_ella(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    casa = (await control.post(f"{API}/obras", json={"cluster_id": str(escenario.cluster_id), "clave": "CASA-P1", "prototipo_id": prototipos_base["p1"]})).json()["id"]
    obra = (await _crear(control, escenario, prototipos_base["p1"], clave="DIS-V", destino="version")).json()["obra_id"]
    actividad = (await control.get(f"{API}/obras/{obra}/actividades")).json()[0]["id"]
    await _medir(control, obra, actividad, 180.0)
    await _autorizar_todo(control, obra)

    p = (await control.post(f"{API}/obras/{obra}/diseno/publicar", json={"nota": "Medido en obra"})).json()
    assert (p["destino"], p["etiqueta"], p["partidas_con_otra_cantidad"], p["prototipo_id"]) == ("version", "1.1", 1, prototipos_base["p1"])
    # El prototipo vivo toma lo aceptado (con el mismo nodo: las casas siguen ligadas), la 1.0 queda como estaba.
    assert await _sql("select cantidad, modo_cantidad::text from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'", p=prototipos_base["p1"]) == [(180, "medida")]
    assert await _sql(
        "select v.etiqueta, n.cantidad from prototipo_version v join prototipo_version_nodo n on n.version_id = v.id where v.prototipo_id = :p and n.tipo = 'concepto' order by v.numero",
        p=prototipos_base["p1"],
    ) == [("1.0", 250), ("1.1", 180)]
    assert await _sql("select pp.cantidad from presupuesto pr join partida_presupuesto pp on pp.presupuesto_id = pr.id where pr.prototipo_id = :p and pr.vigente", p=prototipos_base["p1"]) in ([(180,)], [])
    # La casa que ya tenía la 1.0 no hereda el cambio: se queda y avisa que hay una versión nueva.
    estado = (await control.get(f"{API}/obras/{casa}/version-de-prototipo")).json()
    assert (estado["version"]["etiqueta"], estado["vigente"]["etiqueta"], estado["desfasada"]) == ("1.0", "1.1", True)
    assert (await control.get(f"{API}/obras/{obra}/diseno")).json()["publicado_version"] == "1.1"


async def test_una_version_sin_cambios_no_se_publica(escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient) -> None:
    obra = (await _crear(control, escenario, prototipos_base["p1"], clave="DIS-S", destino="version")).json()["obra_id"]
    await _autorizar_todo(control, obra)  # se acepta tal cual: nada cambió
    r = await control.post(f"{API}/obras/{obra}/diseno/publicar", json={})
    assert r.status_code == 422 and "nada nuevo" in r.text, r.text
    assert await _sql("select count(*) from prototipo_version where prototipo_id = :p", p=prototipos_base["p1"]) == [(1,)]
    assert (await control.get(f"{API}/obras/{obra}/diseno")).json()["estado"] == "en_diseno"


async def test_lo_que_no_se_puede_crear_se_rechaza_y_solo_control_de_obra_escribe(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient, residente: httpx.AsyncClient
) -> None:
    base = prototipos_base["p1"]
    assert (await _crear(control, escenario, base, clave="D-1", destino="nuevo", clave_nuevo="P1-NU")).status_code == 422  # clave en uso
    assert (await _crear(control, escenario, base, clave="D-2", destino="nuevo", clave_nuevo=None)).status_code == 422  # falta la clave
    assert (await _crear(control, escenario, base, clave="D-3", destino="version", clave_nuevo="X-1", nombre_nuevo="X")).status_code == 422
    assert (await _crear(control, escenario, base, clave="D-4", destino="otro")).status_code == 422
    assert (await _crear(control, escenario, "00000000-0000-0000-0000-000000000000", clave="D-5")).status_code == 404
    assert (await _crear(control, escenario, base, clave="D-6", cluster_id="00000000-0000-0000-0000-000000000000")).status_code == 404
    # Un árbol propio no es punto de partida.
    propio = (await _crear(control, escenario, base, clave="D-7")).json()["prototipo_id"]
    assert (await _crear(control, escenario, propio, clave="D-8", clave_nuevo="ZAF-9")).status_code == 422
    # Solo Control de obra crea y publica; el residente lee.
    assert (await _crear(residente, escenario, base, clave="D-9")).status_code == 403
    obra = (await _crear(control, escenario, base, clave="D-10", clave_nuevo="ZAF-10")).json()["obra_id"]
    assert (await residente.post(f"{API}/obras/{obra}/diseno/publicar", json={})).status_code == 403
    assert (await residente.get(f"{API}/obras/{obra}/diseno")).status_code in (200, 404)
