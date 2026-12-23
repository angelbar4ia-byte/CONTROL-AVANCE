"""Revisión del PR de niveles por altura de piso a techo (D-662): numeración, cimentación, lo que guarda `cambiar`, azotea sin techo, el nivel de un muro entre losas a paño,
hoja que cambia de planta, muro que pasa de nivel, alta de planta y nivel en un paso. Cada prueba dice lo que pasaba antes."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx

from tests.integracion.casa_de_niveles import API, DER, IZQ, _obra, _plano, mide
from tests.integracion.casa_de_niveles import _muro as muro
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    _plantilla_confinada,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql


async def _niveles(c: httpx.AsyncClient, e: Escenario) -> list[dict[str, Any]]:
    r = await c.get(f"{API}/obras/{e.obra_id}/niveles-de-piso-a-techo")
    assert r.status_code == 200, r.text
    return r.json()["niveles"]


async def test_zafiro_de_0_a_5_y_azotea_pareja(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes la planta alta iba solo por altura: con el 3 a 4.20 sobre el 1 y el 4 a 3.00 sobre el 2, el de 3.00 se numeraba primero. Ahora va por el nivel donde arranca."""
    o = await _obra(control, escenario, presupuesto)
    por_numero = {n["numero"]: n for n in await _niveles(control, escenario)}
    assert sorted(por_numero) == [0, 1, 2, 3, 4, 5]
    assert [por_numero[i]["id"] for i in range(6)] == [o["n"][i] for i in range(6)]
    assert [por_numero[i]["planta_tipo"] for i in range(6)] == ["cimentacion", "planta", "planta", "planta", "planta", "azotea"]
    # Se invierten las alturas: el 3 (sobre el 1) pasa a 4.20 y el 4 (sobre el 2) a 3.00.
    assert (await control.put(f"{API}/niveles-de-piso-a-techo/{o['n'][3]}", json={"altura_libre_m": "4.20"})).status_code == 200
    assert (await control.put(f"{API}/niveles-de-piso-a-techo/{o['n'][4]}", json={"altura_libre_m": "3.00"})).status_code == 200
    por_numero = {n["numero"]: n for n in await _niveles(control, escenario)}
    assert (por_numero[3]["id"], float(por_numero[3]["altura_m"])) == (o["n"][3], 4.2)
    assert (por_numero[4]["id"], float(por_numero[4]["altura_m"])) == (o["n"][4], 3.0)
    assert [a["numero"] for a in por_numero[3]["arranca_en"]] == [1] and [a["numero"] for a in por_numero[4]["arranca_en"]] == [2]


async def test_dos_niveles_sin_arranque_van_por_altura_y_nombre(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    o = await _obra(control, escenario, presupuesto, dibujar=())
    pb = next(n["planta_id"] for n in await _niveles(control, escenario) if n["id"] == o["n"][1])
    for nombre in ("Zeta 3.50", "Alfa 3.50"):
        r = await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": pb, "nombre": nombre, "altura_libre_m": "3.50", "espesor_m": "0.25"})
        assert r.status_code == 201, r.text
    nombres = [n["nombre"] for n in sorted(await _niveles(control, escenario), key=lambda n: n["numero"]) if n["planta_id"] == pb]
    # Todos arrancan sobre la cimentación: van por altura y, a igual altura, por nombre.
    assert nombres == ["Losa 3.00", "Alfa 3.50", "Zeta 3.50", "Losa 4.20"]


async def test_la_cimentacion_es_el_0_con_todos_sus_niveles(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes una segunda zona de cimentación recorría a PB (1 pasaba a 2)."""
    await _obra(control, escenario, presupuesto, dibujar=())
    cim = next(n for n in await _niveles(control, escenario) if n["planta_tipo"] == "cimentacion")
    r = await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": cim["planta_id"], "nombre": "Zapatas"})
    assert r.status_code == 201, r.text
    niveles = await _niveles(control, escenario)
    assert sorted(n["numero"] for n in niveles if n["planta_tipo"] == "cimentacion") == [0, 0]
    assert sorted(n["numero"] for n in niveles if n["planta_tipo"] == "planta") == [1, 2, 3, 4]
    assert max(n["numero"] for n in niveles) == 5


async def test_cambiar_guarda_solo_lo_que_viene(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes, al cambiar el nombre, el espesor y la hoja que el nivel heredaba de la planta se escribían como propios (espesor null -> 0.120, plano null -> la hoja)."""
    o = await _obra(control, escenario, presupuesto, dibujar=())
    pa = next(n["planta_id"] for n in await _niveles(control, escenario) if n["id"] == o["n"][3])
    n = (await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": pa, "nombre": "Hereda todo", "arranca_en_id": o["n"][1]})).json()
    antes = (await _sql("select altura_libre_m, espesor_m, plano_id, cota_piso_m from losa_zona where id = :i", i=n["id"]))[0]
    assert antes["espesor_m"] is None and antes["plano_id"] is None
    r = await control.put(f"{API}/niveles-de-piso-a-techo/{n['id']}", json={"nombre": "Hereda todo 2"})
    assert r.status_code == 200, r.text
    despues = (await _sql("select altura_libre_m, espesor_m, plano_id, cota_piso_m, nombre from losa_zona where id = :i", i=n["id"]))[0]
    assert (despues["altura_libre_m"], despues["espesor_m"], despues["plano_id"], despues["cota_piso_m"]) == (None, None, None, None)
    assert despues["nombre"] == "Hereda todo 2"
    # Un valor propio se guarda; un null explícito vuelve a heredar.
    assert (await control.put(f"{API}/niveles-de-piso-a-techo/{n['id']}", json={"espesor_m": "0.15"})).status_code == 200
    assert float((await _sql("select espesor_m from losa_zona where id = :i", i=n["id"]))[0]["espesor_m"]) == 0.15
    assert (await control.put(f"{API}/niveles-de-piso-a-techo/{n['id']}", json={"espesor_m": None})).status_code == 200
    assert (await _sql("select espesor_m from losa_zona where id = :i", i=n["id"]))[0]["espesor_m"] is None


async def test_la_losa_de_la_ultima_planta_nace_de_azotea(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes los niveles 3 y 4 nacían como entrepiso (concreto CON-00003 en vez de CON-00004) y se les sugería «LOSA ENTREPISO - 3.00»."""
    ramas = (await _obra(control, escenario, presupuesto, dibujar=()))["ramas"]
    niveles = {n["numero"]: n for n in await _niveles(control, escenario)}
    assert [niveles[i]["uso_de_losa"] for i in range(6)] == ["cimentacion", "entrepiso", "entrepiso", "azotea", "azotea", "azotea"]
    pa = niveles[3]["planta_id"]
    nuevo = (await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": pa, "nombre": "Otro PA", "altura_libre_m": "3.00", "arranca_en_id": niveles[1]["id"]})).json()
    assert nuevo["uso_de_losa"] == "azotea"
    assert nuevo["partida_sugerida_id"] == ramas["LOSA AZOTEA"]
    # Lo ya guardado no cambia solo.
    assert (await _sql("select uso_de_losa from losa_zona where id = :i", i=niveles[1]["id"]))[0]["uso_de_losa"] == "entrepiso"


async def test_azotea_sin_altura_no_pide_partida_ni_sugiere_losa(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    await _obra(control, escenario, presupuesto, dibujar=())
    az = next(n for n in await _niveles(control, escenario) if n["numero"] == 5)
    assert az["altura_m"] is None and az["partida_sugerida_id"] is None
    assert not any("partida" in f for f in az["faltas"])
    # Con altura (un cuarto de azotea) sí lleva losa y partida.
    r = await control.put(f"{API}/niveles-de-piso-a-techo/{az['id']}", json={"altura_libre_m": "2.40"})
    assert r.status_code == 200, r.text
    assert any("no tiene partida" in f for f in r.json()["faltas"]) and r.json()["partida_sugerida_id"] is not None


async def test_losas_a_paño_dan_siempre_el_nivel_mas_alto(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes, con las dos losas al paño del muro (15 cm entre ellas) el eje no caía en ninguna y el acero iba a la losa del nivel activo al trazar (3.00 con el 3, 4.20 con el 4)."""
    o = await _obra(control, escenario, presupuesto, dibujar=())
    for k, ident, wkt in (
        ("pa", 3, "POLYGON((0 -10, 19.925 -10, 19.925 0, 0 0, 0 -10))"),
        ("pa", 4, "POLYGON((20.075 -10, 40 -10, 40 0, 20.075 0, 20.075 -10))"),
    ):
        t = (await control.post(f"{API}/planos/{o['hoja'][k]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []})).json()["trazo_id"]
        assert (await control.put(f"{API}/trazos/{t}/losa", json={"zona_id": o["n"][ident]})).status_code == 200
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    for activo in (3, 4):
        t = await muro(control, o, "pa", (20, -10), (20, 0), plantilla, red=True, nivel=activo)
        r = await mide(control, escenario, [t])
        assert r["conceptos"]["EST-10010"][1] == ["LOSA ENTREPISO - 4.20"], (activo, r)
        assert (await control.delete(f"{API}/trazos/{t}")).status_code in (200, 204)


async def test_hoja_que_cambia_de_planta_suelta_el_nivel_de_sus_muros(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes los muros de la hoja se quedaban con el nivel de la planta anterior (200 y seguía en el 2 de PB a 4.20)."""
    o = await _obra(control, escenario, presupuesto, dibujar=())
    otra = await _plano(control, escenario, "otra")
    por_numero = {n["numero"]: n["planta_id"] for n in await _niveles(control, escenario)}
    plantas = {"PB": por_numero[1], "PA": por_numero[3]}
    assert (await control.put(f"{API}/planos/{otra}/nivel", json={"nivel_de_obra_id": plantas["PB"]})).status_code == 200
    r = await control.post(f"{API}/planos/{otra}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 10 0)", "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "nivel_piso_techo_id": o["n"][2]})
    trazo = r.json()["trazo_id"]
    assert float((await control.get(f"{API}/trazos/{trazo}/muro")).json()["altura_efectiva_m"]) == 4.2
    cambio = await control.put(f"{API}/planos/{otra}/nivel", json={"nivel_de_obra_id": plantas["PA"]})
    assert cambio.status_code == 200 and cambio.json()["muros_sin_nivel"] == 1, cambio.text
    assert (await _sql("select nivel_piso_techo_id from trazo where id = :i", i=trazo))[0]["nivel_piso_techo_id"] is None
    # Ya sin el nivel de PB, el muro se mide con las cotas de su planta nueva (3.12 - 0.12 = 3.00), no con 4.20.
    assert float((await control.get(f"{API}/trazos/{trazo}/muro")).json()["altura_efectiva_m"]) == 3.0
    # Una hoja cuyos muros no tienen nivel elegido dice 0.
    sin = await control.put(f"{API}/planos/{otra}/nivel", json={"nivel_de_obra_id": plantas["PB"]})
    assert sin.json()["muros_sin_nivel"] == 0


async def test_pasar_un_muro_a_otro_nivel_lo_mide_con_su_altura(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes el muro pasado del nivel 1 al 2 se quedaba en 3.00. Si trae su alto a mano no se toca y si lo cubre una losa dibujada el nivel sale de la losa: el panel lo dice."""
    o = await _obra(control, escenario, presupuesto, dibujar=())
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    t = await muro(control, o, "pb", (5, -5), (15, -5), plantilla, red=True, nivel=1)
    assert (await mide(control, escenario, [t]))["altos"] == [3.0]
    r = await control.put(f"{API}/trazos/{t}/muro/contexto", json={"nivel_piso_techo_id": o["n"][2]})
    assert r.status_code == 200 and r.json()["altura_del_nivel"] == "aplicada", r.text
    assert (await mide(control, escenario, [t]))["altos"] == [4.2]
    # A mano: no se toca.
    a_mano = await muro(control, o, "pb", (5, -8), (15, -8), plantilla, red=True, nivel=1)
    assert (await control.put(f"{API}/trazos/{a_mano}/muro", json={"altura_m": "2.50", "caras": 2})).status_code == 200
    r = await control.put(f"{API}/trazos/{a_mano}/muro/contexto", json={"nivel_piso_techo_id": o["n"][2]})
    assert r.json()["altura_del_nivel"] == "a_mano" and "a mano" in r.json()["aviso_de_altura"]
    assert (await mide(control, escenario, [a_mano]))["altos"] == [2.5]
    # Bajo una losa dibujada: el nivel sale de la losa.
    t_losa = (await control.post(f"{API}/planos/{o['hoja']['pb']}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": IZQ, "enlaces": []})).json()["trazo_id"]
    assert (await control.put(f"{API}/trazos/{t_losa}/losa", json={"zona_id": o["n"][1]})).status_code == 200
    bajo = await muro(control, o, "pb", (5, -2), (15, -2), plantilla, red=True, nivel=1)
    r = await control.put(f"{API}/trazos/{bajo}/muro/contexto", json={"nivel_piso_techo_id": o["n"][2]})
    assert r.json()["altura_del_nivel"] == "losa" and "losa" in r.json()["aviso_de_altura"]


async def test_alta_de_planta_y_nivel_en_un_paso(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Antes «+ Nivel» con una planta del catálogo que la obra no usa mandaba a las cotas de la planta (dos pasos). Ahora crea la planta y el nivel en la misma transacción."""
    catalogo = (await control.get(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo")).json()["catalogo"]
    pb = next(c for c in catalogo if c["numero_de_nivel"] == 1)
    hoja = await _plano(control, escenario, "Hoja PB")
    r = await control.post(
        f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"nivel_catalogo_id": pb["id"], "plano_id": hoja, "nombre": "Entrepiso", "altura_libre_m": "3.00"}
    )
    assert r.status_code == 201, r.text
    nivel = r.json()
    assert nivel["planta_clave"] == pb["clave"] and nivel["planta_tipo"] == "planta" and nivel["numero"] == 1 and nivel["plano_id"] == hoja
    # La hoja quedó en la planta recién creada.
    assert str((await _sql("select nivel_de_obra_id from plano where id = :i", i=hoja))[0]["nivel_de_obra_id"]) == nivel["planta_id"]
    # Con la planta ya en la obra, se toma esa (no se duplica).
    otro = await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"nivel_catalogo_id": pb["id"], "nombre": "Otro", "altura_libre_m": "4.20"})
    assert otro.status_code == 201 and otro.json()["planta_id"] == nivel["planta_id"]
    # O la planta o el catálogo, no los dos ni ninguno.
    nada = await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"nombre": "Nada"})
    assert nada.status_code == 422


async def test_el_alta_en_un_paso_es_una_sola_transaccion(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Si el nivel no se puede dar de alta (aquí, una hoja que es de otra planta), tampoco queda la planta."""
    o = await _obra(control, escenario, presupuesto, dibujar=())
    ocupada = o["hoja"]["pb"]  # es de PB
    catalogo = (await control.get(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo")).json()["catalogo"]
    nuevo = await control.post(f"{API}/niveles", json={"clave": "ZZ", "descripcion": "Planta de prueba"})
    assert nuevo.status_code in (200, 201), nuevo.text
    assert (await control.put(f"{API}/niveles/{nuevo.json()['id']}/numero-de-nivel", json={"numero_de_nivel": 9})).status_code == 200
    antes = len(await _sql("select 1 from nivel_de_obra where obra_id = :o", o=str(escenario.obra_id)))
    r = await control.post(
        f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"nivel_catalogo_id": nuevo.json()["id"], "plano_id": ocupada, "altura_libre_m": "3.00"}
    )
    assert r.status_code == 422, r.text
    assert len(await _sql("select 1 from nivel_de_obra where obra_id = :o", o=str(escenario.obra_id))) == antes
    assert catalogo


async def test_pretil_en_azotea_y_muro_del_nivel_2(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Un pretil de 1.20 m en la azotea suma EST-10012 en LOSA AZOTEA; un muro del nivel 2 suma EST-10011 en LOSA CIMENTACIÓN."""
    o = await _obra(control, escenario, presupuesto)
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    pretil = await _plantilla_confinada(
        control, nombre="Pretil", ubicacion="pretil", altura_m="1.20", partes=[{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "1.2", "rol": "cuerpo"}]
    )
    t = await muro(control, o, "az", (5, 0), (15, 0), pretil, red=True, nivel=5)
    r = await mide(control, escenario, [t])
    assert r["conceptos"]["EST-10012"][1] == ["LOSA AZOTEA"], r
    confinado = await _plantilla_confinada(control, nombre="Confinado")
    t2 = await muro(control, o, "pb", (25, -5), (35, -5), confinado, red=True, nivel=2)
    r2 = await mide(control, escenario, [t2])
    assert r2["conceptos"]["EST-10011"][1] == ["LOSA CIMENTACIÓN"] and r2["altos"] == [4.2], r2
    assert DER
