"""Espacios por prototipo (migración 0149) con versiones de prototipo (0185) por HTTP de punta a punta contra Postgres real.

Un espacio dibujado en el prototipo es un BORRADOR: llega a las casas con la VERSIÓN que publica Control de obra y solo cuando la casa se actualiza a mano; una casa ya asignada queda
en la versión que tomó y no hereda cambios posteriores. Cada casa lo hereda (sigue a su versión), lo desvincula (copia propia que ya no sigue), vuelve a heredar (destructivo: pide
confirmación; vuelve a lo de SU versión) o no lo hereda y crea uno nuevo. Las ramas del árbol se llevan a la obra por posición (también con árbol propio); un nodo es de un solo espacio
por obra (sin doble conteo).
"""

# ruff: noqa: F811  (las fixtures `control`, `residente` y `arbol` se importan de la prueba de plantillas por prototipo y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401  (fixtures compartidas)
    arbol,
    control,
    residente,
)

API = "/api/v1"


async def _otra_obra(escenario: Escenario, clave: str) -> str:
    """Una casa más del mismo prototipo (la inserta el admin: el disparador toma la versión vigente y le da sus espacios heredados, 0149 y 0185)."""
    obra = uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("insert into obra (id, org_id, cluster_id, prototipo_id, clave) values (:i, :o, :c, :p, :k)"),
                {"i": str(obra), "o": str(escenario.org_id), "c": str(escenario.cluster_id), "p": str(escenario.prototipo_id), "k": clave},
            )
    finally:
        await motor.dispose()
    return str(obra)


async def _base(c: httpx.AsyncClient, escenario: Escenario, nombre: str, **extra: Any) -> dict:
    r = await c.post(f"{API}/prototipos/{escenario.prototipo_id}/espacios", json={"nombre": nombre, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def _publicar(c: httpx.AsyncClient, escenario: Escenario, nota: str | None = None) -> dict:
    """Control de obra publica la versión nueva del prototipo (lo que el prototipo vivo tiene hoy)."""
    r = await c.post(f"{API}/prototipos/{escenario.prototipo_id}/versiones", json={"nota": nota})
    assert r.status_code == 201, r.text
    return r.json()


async def _actualizar(c: httpx.AsyncClient, obra: object, numero: int | None = None) -> dict:
    """Actualiza la casa a mano a la versión (por omisión la vigente) y devuelve lo que hizo."""
    r = await c.post(f"{API}/obras/{obra}/version-de-prototipo/actualizar", json={"numero": numero})
    assert r.status_code == 200, r.text
    return r.json()["efecto"]


async def _espacios(c: httpx.AsyncClient, obra: object) -> dict[str, dict]:
    r = await c.get(f"{API}/obras/{obra}/espacios")
    assert r.status_code == 200, r.text
    return {e["nombre"]: e for e in r.json()}


async def _herencia(c: httpx.AsyncClient, obra: object) -> dict:
    r = await c.get(f"{API}/obras/{obra}/espacios/herencia")
    assert r.status_code == 200, r.text
    return r.json()


async def _muro_en(escenario: Escenario, espacio_id: str) -> str:
    """Un muro (línea) del plano de la obra asignado al espacio: lo que se pierde al no heredar."""
    plano, trazo = uuid.uuid4(), uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("insert into plano (id, org_id, obra_id, nombre, archivo_url) values (:i, :o, :ob, 'P', 'r2://p')"),
                {"i": str(plano), "o": str(escenario.org_id), "ob": str(escenario.obra_id)},
            )
            await c.execute(
                text(
                    "insert into trazo (id, org_id, plano_id, version_plano, fuente, geometria, espacio_id) "
                    "values (:i, :o, :p, 1, 'pdf', ST_GeomFromText('LINESTRING(0 0, 4 0)', 0), :e)"
                ),
                {"i": str(trazo), "o": str(escenario.org_id), "p": str(plano), "e": espacio_id},
            )
    finally:
        await motor.dispose()
    return str(trazo)


async def test_el_espacio_del_prototipo_llega_a_las_casas_con_la_version_y_la_actualizacion_a_mano(control: httpx.AsyncClient, escenario: Escenario) -> None:
    obra2 = await _otra_obra(escenario, "OBRA 02")
    base = await _base(control, escenario, "Recámara 1", tipo="recamara", area_m2="12.50")
    assert base["version"] == 1
    assert base["propagacion"] is None  # ya no se propaga: el espacio base vivo es un borrador
    assert base["hereda"] == 0
    for obra in (escenario.obra_id, obra2):
        assert "Recámara 1" not in await _espacios(control, obra)  # las casas siguen en la versión que tomaron

    version = await _publicar(control, escenario, "Con la recámara")
    assert (version["etiqueta"], version["espacios"]) == ("1.1", 1)
    for obra in (escenario.obra_id, obra2):
        assert "Recámara 1" not in await _espacios(control, obra)  # publicar tampoco mueve a las casas ya asignadas
        efecto = await _actualizar(control, obra)
        assert (efecto["creados"], efecto["actualizados"]) == (1, 0)
        e = (await _espacios(control, obra))["Recámara 1"]
        assert (e["herencia"], e["tipo"], e["area_m2"], e["origen_id"], e["version_origen"], e["desfasado"]) == ("hereda", "recamara", "12.50", base["id"], 1, False)
        panel = await _herencia(control, obra)
        assert panel["prototipo_id"] == str(escenario.prototipo_id)
        assert (panel["version_de_prototipo"], panel["version_de_prototipo_etiqueta"]) == (2, "1.1")
        assert [(p["nombre"], p["estado"]) for p in panel["plantillas"]] == [("Recámara 1", "hereda")]

    # Una casa NUEVA toma la versión vigente y hereda por omisión (sin avisos: es su estado de partida).
    obra3 = await _otra_obra(escenario, "OBRA 03")
    assert (await _espacios(control, obra3))["Recámara 1"]["herencia"] == "hereda"
    assert (await control.get(f"{API}/obras/{obra3}/espacios/avisos")).json() == []


async def test_una_casa_ya_asignada_no_hereda_los_cambios_del_prototipo_hasta_que_se_actualiza_a_mano(control: httpx.AsyncClient, escenario: Escenario) -> None:
    obra2 = await _otra_obra(escenario, "OBRA 02")
    base = await _base(control, escenario, "Baño", tipo="bano", area_m2="4.00")
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    await _actualizar(control, obra2)
    espacio2 = (await _espacios(control, obra2))["Baño"]

    # La casa 2 lo desvincula y lo ajusta por su cuenta: no se pierde nada.
    r = await control.post(f"{API}/espacios/{espacio2['id']}/desvincular")
    assert r.status_code == 200, r.text
    assert r.json()["herencia"] == "desvinculado"
    r = await control.put(f"{API}/espacios/{espacio2['id']}", json={"nombre": "Baño principal", "tipo": "bano", "area_m2": "6.00"})
    assert r.status_code == 200, r.text

    # Un espacio que HEREDA no se ajusta en la obra: se desvincula antes.
    e1 = (await _espacios(control, escenario.obra_id))["Baño"]
    r = await control.put(f"{API}/espacios/{e1['id']}", json={"nombre": "Otro", "tipo": "bano"})
    assert r.status_code == 422, r.text
    assert "hereda del prototipo" in r.json()["detail"]

    # El prototipo cambia (y hasta se publica): las casas NO se enteran. Quedan atrasadas, nunca se actualizan solas.
    r = await control.put(f"{API}/espacios-base/{base['id']}", json={"nombre": "Baño", "tipo": "bano", "area_m2": "5.00"})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2 and r.json()["propagacion"] is None
    e1 = (await _espacios(control, escenario.obra_id))["Baño"]
    assert (e1["area_m2"], e1["version_origen"], e1["desfasado"]) == ("4.00", 1, False)
    await _publicar(control, escenario, "Baño más grande")
    e1 = (await _espacios(control, escenario.obra_id))["Baño"]
    assert (e1["area_m2"], e1["version_origen"]) == ("4.00", 1)
    estado = (await control.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).json()
    assert (estado["version"]["etiqueta"], estado["vigente"]["etiqueta"], estado["desfasada"], estado["versiones_atras"]) == ("1.1", "1.2", True, 1)
    assert estado["resumen"]["espacios_cambiados"] == 1

    # Actualizar a mano: la que hereda se actualiza y avisa; la desvinculada no se toca y queda marcada como atrasada.
    efecto = await _actualizar(control, escenario.obra_id)
    assert (efecto["creados"], efecto["actualizados"]) == (0, 1)
    efecto = await _actualizar(control, obra2)
    assert efecto["actualizados"] == 0

    e1 = (await _espacios(control, escenario.obra_id))["Baño"]
    assert (e1["area_m2"], e1["version_origen"], e1["desfasado"]) == ("5.00", 2, False)
    avisos = (await control.get(f"{API}/obras/{escenario.obra_id}/espacios/avisos?solo_sin_leer=true")).json()
    assert {a["tipo"] for a in avisos} == {"heredado", "actualizado"}
    e2 = (await _espacios(control, obra2))["Baño principal"]
    assert (e2["area_m2"], e2["version_origen"], e2["desfasado"], e2["herencia"]) == ("6.00", 1, True, "desvinculado")
    assert {a["tipo"] for a in (await control.get(f"{API}/obras/{obra2}/espacios/avisos")).json()} == {"heredado"}  # la desvinculada no recibe «actualizado»

    # El aviso se marca como leído.
    assert (await control.post(f"{API}/obras/{escenario.obra_id}/espacios/avisos/leidos", json={})).json() == {"marcados": 2}
    assert (await control.get(f"{API}/obras/{escenario.obra_id}/espacios/avisos?solo_sin_leer=true")).json() == []

    # El prototipo ve cuántas casas hacen qué.
    lista = (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/espacios")).json()
    assert [(b["hereda"], b["desvinculadas"], b["omitidas"]) for b in lista] == [(1, 1, 0)]
    obras = {o["clave"]: o["estado"] for o in (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/espacios/obras")).json()}
    assert obras == {"OBRA 01": "hereda", "OBRA 02": "desvinculado"}


async def test_volver_a_heredar_vuelve_a_lo_de_la_version_de_la_casa_pero_conserva_lo_asignado_y_pide_confirmacion(
    control: httpx.AsyncClient, escenario: Escenario
) -> None:
    base = await _base(control, escenario, "Cocina", tipo="cocina", area_m2="9.00")
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Cocina"]
    await control.post(f"{API}/espacios/{e['id']}/desvincular")
    await control.put(f"{API}/espacios/{e['id']}", json={"nombre": "Cocina integral", "tipo": "cocina", "area_m2": "11.00"})
    trazo = await _muro_en(escenario, e["id"])
    await control.put(f"{API}/espacios-base/{base['id']}", json={"nombre": "Cocina", "tipo": "cocina", "area_m2": "9.50"})  # borrador: no cuenta para la casa

    impacto = (await control.get(f"{API}/espacios/{e['id']}/herencia/impacto?accion=volver_a_heredar")).json()
    assert impacto["destructivo"] is True
    assert any("Cocina integral" in p for p in impacto["pierde"])
    assert impacto["muros"] == 1 and any("se conservan" in c for c in impacto["conserva"])

    # Sin confirmar no se hace nada.
    r = await control.post(f"{API}/espacios/{e['id']}/volver-a-heredar", json={})
    assert r.status_code == 422, r.text
    assert (await _espacios(control, escenario.obra_id))["Cocina integral"]["herencia"] == "desvinculado"

    r = await control.post(f"{API}/espacios/{e['id']}/volver-a-heredar", json={"confirmar": True})
    assert r.status_code == 200, r.text
    nuevo = (await _espacios(control, escenario.obra_id))["Cocina"]
    # Vuelve a lo que dice SU versión (9.00), no al borrador del prototipo (9.50).
    assert (nuevo["id"], nuevo["herencia"], nuevo["area_m2"], nuevo["version_origen"], nuevo["muros"]) == (e["id"], "hereda", "9.00", 1, 1)
    r = await control.get(f"{API}/trazos/{trazo}/espacio")
    assert r.json()["espacio_id"] == e["id"]  # el muro sigue asignado al mismo espacio

    # Y al actualizar la casa a la versión nueva sí llega el 9.50.
    await _publicar(control, escenario, "Cocina más grande")
    await _actualizar(control, escenario.obra_id)
    assert (await _espacios(control, escenario.obra_id))["Cocina"]["area_m2"] == "9.50"


async def test_no_heredar_crea_uno_nuevo_y_el_prototipo_no_lo_vuelve_a_crear(control: httpx.AsyncClient, escenario: Escenario) -> None:
    base = await _base(control, escenario, "Sala", tipo="sala", area_m2="15.00")
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Sala"]
    await _muro_en(escenario, e["id"])

    impacto = (await control.get(f"{API}/espacios/{e['id']}/herencia/impacto?accion=no_heredar")).json()
    assert impacto["destructivo"] is True and impacto["muros"] == 1
    r = await control.post(f"{API}/espacios/{e['id']}/no-heredar", json={})
    assert r.status_code == 422, r.text

    r = await control.post(
        f"{API}/espacios/{e['id']}/no-heredar", json={"confirmar": True, "nuevo": {"nombre": "Sala-comedor", "tipo": "sala", "area_m2": "22.00"}}
    )
    assert r.status_code == 200, r.text
    assert r.json()["nuevo"]["herencia"] == "propio"
    assert set(await _espacios(control, escenario.obra_id)) == {"Sala-comedor"}
    panel = await _herencia(control, escenario.obra_id)
    assert [(p["nombre"], p["estado"], p["motivo_omitido"]) for p in panel["plantillas"]] == [("Sala", "omitido", "decidido")]

    # El prototipo cambia y se publica: la casa que no lo quiere NO lo recibe de vuelta al actualizarse.
    await control.put(f"{API}/espacios-base/{base['id']}", json={"nombre": "Sala", "tipo": "sala", "area_m2": "16.00"})
    await _publicar(control, escenario)
    efecto = await _actualizar(control, escenario.obra_id)
    assert (efecto["creados"], efecto["omitidos"]) == (0, 0)
    assert set(await _espacios(control, escenario.obra_id)) == {"Sala-comedor"}

    # Pero puede cambiar de opinión y heredarlo (el nombre ya no choca).
    r = await control.post(f"{API}/obras/{escenario.obra_id}/espacios/herencia/{base['id']}/heredar")
    assert r.status_code == 200, r.text
    assert (await _espacios(control, escenario.obra_id))["Sala"]["herencia"] == "hereda"


async def test_un_espacio_del_prototipo_con_nombre_ya_usado_en_la_obra_no_pisa_al_de_la_obra(control: httpx.AsyncClient, escenario: Escenario) -> None:
    propio = await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Patio", "tipo": "patio"})
    assert propio.status_code == 201
    await _base(control, escenario, "Patio", tipo="patio")
    await _publicar(control, escenario)
    efecto = await _actualizar(control, escenario.obra_id)
    assert (efecto["creados"], efecto["actualizados"], efecto["omitidos"]) == (0, 0, 1)
    assert (await _espacios(control, escenario.obra_id))["Patio"]["herencia"] == "propio"
    assert [a["tipo"] for a in (await control.get(f"{API}/obras/{escenario.obra_id}/espacios/avisos")).json()] == ["nombre_repetido"]
    panel = await _herencia(control, escenario.obra_id)
    assert panel["plantillas"][0]["estado"] == "omitido" and panel["plantillas"][0]["motivo_omitido"] == "nombre_repetido"


async def test_las_ramas_se_llevan_al_arbol_de_la_obra_sin_doble_conteo_tambien_con_arbol_propio(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            niveles = (await c.execute(text("select id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel'"), {"p": str(escenario.prototipo_id)})).scalars().all()
            etapas = (await c.execute(text("select id from prototipo_nodo where prototipo_id = :p and tipo = 'etapa'"), {"p": str(escenario.prototipo_id)})).scalars().all()
    finally:
        await motor.dispose()
    nivel, etapa = str(niveles[0]), str(etapas[0])

    base = await _base(control, escenario, "Recámara 2", tipo="recamara")
    r = await control.put(f"{API}/espacios-base/{base['id']}/nodos", json={"nodo_ids": [etapa]})
    assert r.status_code == 200, r.text
    assert r.json()["nodos"] == [etapa] and r.json()["version"] == 2
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Recámara 2"]
    assert e["nodos"] == [etapa]  # árbol compartido: el mismo nodo

    # Un nodo que no es del árbol de este prototipo no vale.
    r = await control.put(f"{API}/espacios-base/{base['id']}/nodos", json={"nodo_ids": [str(uuid.uuid4())]})
    assert r.status_code == 422

    # La obra crea su árbol propio: la rama del espacio SIGUE a su copia (0143) y una versión posterior llega a la copia por posición.
    r = await control.post(f"{API}/obras/{escenario.obra_id}/arbol/propio")
    assert r.status_code == 201, r.text
    e = (await _espacios(control, escenario.obra_id))["Recámara 2"]
    assert len(e["nodos"]) == 1 and e["nodos"] != [etapa]
    copia = e["nodos"][0]
    assert (await control.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).json()["version"]["etiqueta"] == "1.1"  # el árbol propio no cambia la versión
    r = await control.put(f"{API}/espacios-base/{base['id']}/nodos", json={"nodo_ids": [nivel, etapa]})
    assert r.status_code == 200, r.text
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Recámara 2"]
    assert len(e["nodos"]) == 2 and copia in e["nodos"]
    assert (await _herencia(control, escenario.obra_id))["arbol_propio"] is True

    # Un nodo es de una sola plantilla: al pasar a otra, la primera lo pierde, también en la obra.
    otra = await _base(control, escenario, "Recámara 3", tipo="recamara")
    r = await control.put(f"{API}/espacios-base/{otra['id']}/nodos", json={"nodo_ids": [nivel]})
    assert r.status_code == 200, r.text
    assert (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/espacios")).json()[0]["nodos"] == [etapa]
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e2 = await _espacios(control, escenario.obra_id)
    assert len(e2["Recámara 2"]["nodos"]) == 1 and len(e2["Recámara 3"]["nodos"]) == 1
    todas = [n for e in e2.values() for n in e["nodos"]]
    assert len(todas) == len(set(todas))


async def test_una_rama_que_ya_es_de_un_espacio_propio_de_la_obra_no_se_le_quita(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            etapa = str((await c.execute(text("select id from prototipo_nodo where prototipo_id = :p and tipo = 'etapa'"), {"p": str(escenario.prototipo_id)})).scalars().first())
    finally:
        await motor.dispose()
    propio = (await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Mi cuarto"})).json()
    r = await control.put(f"{API}/espacios/{propio['id']}/nodos", json={"nodo_ids": [etapa]})
    assert r.status_code == 200, r.text

    base = await _base(control, escenario, "Recámara 9", tipo="recamara")
    r = await control.put(f"{API}/espacios-base/{base['id']}/nodos", json={"nodo_ids": [etapa]})
    assert r.status_code == 200, r.text
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    espacios = await _espacios(control, escenario.obra_id)
    assert espacios["Mi cuarto"]["nodos"] == [etapa]  # la rama sigue siendo del espacio propio
    assert espacios["Recámara 9"]["nodos"] == []  # el heredado no la toma: no hay doble conteo
    assert "rama_en_conflicto" in {a["tipo"] for a in (await control.get(f"{API}/obras/{escenario.obra_id}/espacios/avisos")).json()}


async def test_borrar_el_espacio_base_no_toca_a_las_casas_y_la_version_siguiente_las_deja_con_su_espacio_propio_y_su_aviso(
    control: httpx.AsyncClient, escenario: Escenario
) -> None:
    base = await _base(control, escenario, "Bodega", tipo="bodega")
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Bodega"]
    await _muro_en(escenario, e["id"])
    r = await control.delete(f"{API}/espacios-base/{base['id']}")
    assert r.status_code == 200, r.text
    assert r.json() == {"hereda": 1, "desvinculadas": 0}
    e = (await _espacios(control, escenario.obra_id))["Bodega"]
    assert (e["herencia"], e["origen_id"], e["muros"]) == ("hereda", base["id"], 1)  # la casa sigue con su versión

    await _publicar(control, escenario, "Sin la bodega")
    efecto = await _actualizar(control, escenario.obra_id)
    assert efecto["propios"] == 1
    e = (await _espacios(control, escenario.obra_id))["Bodega"]
    assert (e["herencia"], e["origen_id"], e["muros"]) == ("propio", None, 1)  # nada asignado se pierde
    assert {a["tipo"] for a in (await control.get(f"{API}/obras/{escenario.obra_id}/espacios/avisos")).json()} == {"heredado", "prototipo_borrado"}


async def test_un_espacio_que_hereda_no_se_borra_a_mano_y_un_propio_se_comporta_como_siempre(control: httpx.AsyncClient, escenario: Escenario) -> None:
    await _base(control, escenario, "Estancia", tipo="estancia")
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Estancia"]
    assert (await control.delete(f"{API}/espacios/{e['id']}")).status_code == 422
    assert (await control.put(f"{API}/espacios/{e['id']}/nodos", json={"nodo_ids": []})).status_code == 422
    propio = (await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Escalera"})).json()
    assert propio["herencia"] == "propio" and propio["desfasado"] is False
    assert (await control.delete(f"{API}/espacios/{propio['id']}")).status_code == 204
    assert (await control.post(f"{API}/espacios/{propio['id']}/desvincular")).status_code == 404


async def test_solo_control_de_obra_escribe_los_demas_leen(control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario) -> None:
    base = await _base(control, escenario, "Pasillo", tipo="pasillo")
    await _publicar(control, escenario)
    await _actualizar(control, escenario.obra_id)
    e = (await _espacios(control, escenario.obra_id))["Pasillo"]
    assert (await residente.get(f"{API}/prototipos/{escenario.prototipo_id}/espacios")).status_code == 200
    assert (await residente.get(f"{API}/obras/{escenario.obra_id}/espacios/herencia")).status_code == 200
    for r in (
        await residente.post(f"{API}/prototipos/{escenario.prototipo_id}/espacios", json={"nombre": "X"}),
        await residente.put(f"{API}/espacios-base/{base['id']}", json={"nombre": "X"}),
        await residente.delete(f"{API}/espacios-base/{base['id']}"),
        await residente.post(f"{API}/espacios/{e['id']}/desvincular"),
        await residente.post(f"{API}/espacios/{e['id']}/volver-a-heredar", json={"confirmar": True}),
        await residente.post(f"{API}/espacios/{e['id']}/no-heredar", json={"confirmar": True}),
    ):
        assert r.status_code == 403, r.text


async def test_una_obra_con_prototipo_sin_plantillas_se_comporta_igual(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Aditivo: sin plantillas, el panel de herencia está vacío y los espacios propios funcionan como hasta hoy."""
    panel = await _herencia(control, escenario.obra_id)
    assert panel["plantillas"] == [] and panel["avisos_sin_leer"] == 0
    r = await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Cochera", "tipo": "cochera"})
    assert r.status_code == 201
    assert r.json()["herencia"] == "propio" and r.json()["origen_id"] is None
