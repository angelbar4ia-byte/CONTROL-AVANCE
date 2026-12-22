"""Niveles por altura de piso a techo (D-662, 0214) de punta a punta contra Postgres real, con los números de Zafiro Plus: PB con una losa de 3.00 y otra de 4.20 (de 0.25), planta
alta con losas de 3.00 libres sobre cada una y azotea. Lo que se prueba, con lo que pasaba antes en el comentario:

- numeración, etiquetas, piso derivado y arranque pendiente;
- el muro nace con la altura del nivel que se eligió al trazar (antes: la de la planta, 42.0 m² en vez de 30.0);
- un muro entre dos niveles que arrancan en losas distintas se mide desde el piso más alto (antes: desde el más bajo);
- los castillos de un muro con cuerpo y enrase suben lo que sube el muro (antes: 15 m en vez de 21);
- el acero del castillo se paga en la losa donde arranca el nivel del muro (antes: no contaba);
- el concreto de una losa va a la partida de su nivel (antes: sin espacio y con el concepto en dos losas, no sumaba);
- la planta sigue eligiendo los conceptos: un muro del nivel 3 o 4 de la planta alta sigue en EST-02010.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    _muro_con_plantilla,
    _plantilla_confinada,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _cantidad,
    _filas,
    _rastro,
    _sincronizar,
    _sql,
)

API = "/api/v1"
IZQ = "POLYGON((0 -10, 20 -10, 20 0, 0 0, 0 -10))"
DER = "POLYGON((20 -10, 40 -10, 40 0, 20 0, 20 -10))"
TODO = "POLYGON((0 -10, 40 -10, 40 0, 0 0, 0 -10))"


async def _plano(c: httpx.AsyncClient, escenario: Escenario, nombre: str) -> str:
    r = await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": "e2e/p.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _planta(c: httpx.AsyncClient, escenario: Escenario, catalogo: str, **cuerpo: Any) -> str:
    """Da de alta la planta (el nivel del catálogo en la obra) y devuelve su id de nivel de obra."""
    r = await c.put(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo}", json={"tipo": "planta", **cuerpo})
    assert r.status_code == 200, r.text
    return str(r.json()["id"])


async def _nivel(c: httpx.AsyncClient, escenario: Escenario, planta: str, **cuerpo: Any) -> dict[str, Any]:
    r = await c.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": planta, **cuerpo})
    assert r.status_code == 201, r.text
    return r.json()


async def _niveles(c: httpx.AsyncClient, escenario: Escenario) -> dict[str, dict[str, Any]]:
    r = await c.get(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo")
    assert r.status_code == 200, r.text
    return {n["nombre"]: n for n in r.json()["niveles"]}


async def _dibujar(c: httpx.AsyncClient, plano: str, nivel: str, wkt: str) -> None:
    t = (await c.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []})).json()["trazo_id"]
    r = await c.put(f"{API}/trazos/{t}/losa", json={"zona_id": nivel})
    assert r.status_code == 200, r.text


async def _muro(c: httpx.AsyncClient, plano: str, wkt: str, **extra: Any) -> str:
    r = await c.post(
        f"{API}/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], **extra},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["trazo_id"])


async def _altura(c: httpx.AsyncClient, trazo: str) -> float:
    return float((await c.get(f"{API}/trazos/{trazo}/muro")).json()["altura_efectiva_m"])


async def _zafiro(c: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> dict[str, Any]:
    """PB (planta de 3.25 con losa de 0.25) con los niveles 1 (3.00) y 2 (4.20); planta alta con los niveles 3 y 4 (3.00 libres sobre cada uno)."""
    pb = await _planta(c, escenario, presupuesto["nivel"][1], cota_piso_m="0", altura_entrepiso_m="3.25", espesor_losa_m="0.25")
    pa = await _planta(c, escenario, presupuesto["nivel"][2], cota_piso_m="3.25", altura_entrepiso_m="3.12", espesor_losa_m="0.12")
    hoja_pb, hoja_pa = await _plano(c, escenario, "PB"), await _plano(c, escenario, "PA")
    for hoja, planta in ((hoja_pb, pb), (hoja_pa, pa)):
        assert (await c.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": planta})).status_code == 200
    n1 = await _nivel(c, escenario, pb, plano_id=hoja_pb, nombre="Entrepiso 3.00", altura_libre_m="3.00", espesor_m="0.25")
    n2 = await _nivel(c, escenario, pb, plano_id=hoja_pb, nombre="Entrepiso 4.20", altura_libre_m="4.20", espesor_m="0.25")
    n3 = await _nivel(c, escenario, pa, plano_id=hoja_pa, nombre="Azotea sobre 3.00", altura_libre_m="3.00", arranca_en_id=n1["id"], espesor_m="0.12")
    n4 = await _nivel(c, escenario, pa, plano_id=hoja_pa, nombre="Azotea sobre 4.20", altura_libre_m="3.00", arranca_en_id=n2["id"], espesor_m="0.12")
    await _dibujar(c, hoja_pb, n1["id"], IZQ)
    await _dibujar(c, hoja_pb, n2["id"], DER)
    await _dibujar(c, hoja_pa, n3["id"], IZQ)
    await _dibujar(c, hoja_pa, n4["id"], DER)
    return {"pb": pb, "pa": pa, "hoja_pb": hoja_pb, "hoja_pa": hoja_pa, "n": {1: n1, 2: n2, 3: n3, 4: n4}}


async def test_numeracion_etiquetas_piso_y_arranque(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    pb = await _planta(control, escenario, presupuesto["nivel"][1], cota_piso_m="0", altura_entrepiso_m="3.25", espesor_losa_m="0.25")
    pa = await _planta(control, escenario, presupuesto["nivel"][2], cota_piso_m="3.25", altura_entrepiso_m="3.12", espesor_losa_m="0.12")
    # Sin niveles dados de alta, cada planta cuenta como un nivel y se comporta como hasta hoy.
    sin = (await control.get(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo")).json()["niveles"]
    assert [(n["numero"], n["de_alta"]) for n in sin] == [(1, False), (2, False)]
    n1 = await _nivel(control, escenario, pb, nombre="Entrepiso 3.00", altura_libre_m="3.00", espesor_m="0.25")
    n2 = await _nivel(control, escenario, pb, nombre="Entrepiso 4.20", altura_libre_m="4.20", espesor_m="0.25")
    n3 = await _nivel(control, escenario, pa, nombre="Azotea sobre 3.00", altura_libre_m="3.00", espesor_m="0.12")
    por_nombre = await _niveles(control, escenario)
    assert [(n["nombre"], n["numero"]) for n in sorted(por_nombre.values(), key=lambda n: n["numero"])] == [
        ("Entrepiso 3.00", 1), ("Entrepiso 4.20", 2), ("Azotea sobre 3.00", 3)
    ]
    assert por_nombre["Entrepiso 4.20"]["etiqueta"].endswith("+4.20") and por_nombre["Entrepiso 4.20"]["etiqueta"].startswith("2 ")
    # Con dos niveles abajo y sin decir sobre cuál arranca, no se adivina.
    assert por_nombre["Azotea sobre 3.00"]["arranque_pendiente"] is True and por_nombre["Azotea sobre 3.00"]["arranca_en"] == []
    assert any("arranca" in f for f in por_nombre["Azotea sobre 3.00"]["faltas"])
    r = await control.put(f"{API}/niveles-de-piso-a-techo/{n3['id']}", json={"arranca_en_id": n2["id"]})
    assert r.status_code == 200, r.text
    n3b = r.json()
    # El piso sale de donde arranca: 0 + 4.20 + 0.25.
    assert (float(n3b["piso_m"]), n3b["arranque_elegido"], n3b["arranque_pendiente"]) == (4.45, True, False)
    # Agregar un nivel recorre los números de los de arriba.
    await _nivel(control, escenario, pb, nombre="Entrepiso 3.50", altura_libre_m="3.50", espesor_m="0.25")
    assert (await _niveles(control, escenario))["Azotea sobre 3.00"]["numero"] == 4
    # La altura es obligatoria al dar de alta (salvo cimentación y azotea); el espesor ya no.
    sin_cotas = await _planta(control, escenario, presupuesto["nivel"][3])
    r = await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": sin_cotas, "nombre": "Sin altura"})
    assert r.status_code == 422 and "altura" in r.text.lower()
    # Si la planta ya trae su altura (entrepiso menos losa), el nivel la hereda y no se captura de más.
    heredado = await _nivel(control, escenario, pb, nombre="Hereda")
    assert float(heredado["altura_m"]) == 3.0 and heredado["ajusta_altura"] is False
    assert n1["numero"] == 1


async def test_el_muro_nace_con_la_altura_del_nivel_elegido(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    z = await _zafiro(control, escenario, presupuesto)
    # Sin losa dibujada encima y con el nivel elegido al trazar, el muro nace con la altura de ese nivel (antes: la de la planta).
    hoja = await _plano(control, escenario, "Otra hoja de PB")
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": z["pb"]})).status_code == 200
    en_2 = await _muro(control, hoja, "LINESTRING(0 0, 10 0)", nivel_piso_techo_id=z["n"][2]["id"])
    en_1 = await _muro(control, hoja, "LINESTRING(0 2, 10 2)", nivel_piso_techo_id=z["n"][1]["id"])
    sin_elegir = await _muro(control, hoja, "LINESTRING(0 4, 10 4)")
    assert (await _altura(control, en_2), await _altura(control, en_1)) == (4.2, 3.0)
    assert await _altura(control, sin_elegir) == pytest.approx(3.0)  # las cotas de la planta: 3.25 − 0.25
    # Una altura a mano manda sobre el nivel.
    a_mano = await _muro(control, hoja, "LINESTRING(0 6, 10 6)", nivel_piso_techo_id=z["n"][2]["id"])
    assert (await control.put(f"{API}/trazos/{a_mano}/muro", json={"altura_m": "2.50", "caras": 2})).status_code == 200
    assert await _altura(control, a_mano) == 2.5
    # Corregir el nivel después no cambia lo ya guardado: dice a qué nivel pertenece el muro.
    r = await control.put(f"{API}/trazos/{en_2}/muro/contexto", json={"nivel_piso_techo_id": z["n"][1]["id"]})
    assert r.status_code == 200 and r.json()["nivel_piso_techo_id"] == z["n"][1]["id"]


async def test_muro_entre_dos_niveles_se_mide_desde_el_piso_mas_alto(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    z = await _zafiro(control, escenario, presupuesto)
    niveles = await _niveles(control, escenario)
    assert [float(niveles[n]["piso_m"]) for n in ("Entrepiso 3.00", "Entrepiso 4.20", "Azotea sobre 3.00", "Azotea sobre 4.20")] == [0.0, 0.0, 3.25, 4.45]
    borde = "LINESTRING(20 -10, 20 0)"
    # En la planta alta, entre el nivel 3 y el 4 (3.00 libres en los dos): antes 4.20 (desde el piso 3.25), ahora 3.00 (desde el piso 4.45).
    assert await _altura(control, await _muro(control, z["hoja_pa"], borde)) == pytest.approx(3.0)
    # Un muro dentro de un nivel mide la altura de ese nivel.
    assert await _altura(control, await _muro(control, z["hoja_pa"], "LINESTRING(25 -5, 35 -5)")) == pytest.approx(3.0)
    # En PB, entre dos niveles que arrancan igual (sin arranque: son los de abajo), se mide como siempre: cuerpo de 3.00 y enrase hasta 4.20.
    muro_pb = await _muro(control, z["hoja_pb"], borde)
    t = (await control.get(f"{API}/trazos/{muro_pb}/zonas-de-losa")).json()["tramos"][0]
    assert [p["rol"] for p in t["partes"]] == ["cuerpo", "enrase"] and (float(t["enrase"]["desde_m"]), float(t["enrase"]["hasta_m"])) == (3.0, 4.2)
    # Y en la planta alta el muro del borde ya no lleva enrase: sube parejo desde el piso más alto.
    muro_pa = await _muro(control, z["hoja_pa"], borde)
    t = (await control.get(f"{API}/trazos/{muro_pa}/zonas-de-losa")).json()["tramos"][0]
    assert float(t["altura_m"]) == pytest.approx(3.0)


async def test_la_planta_sigue_eligiendo_los_conceptos(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Un muro del nivel 3 o 4 está en la planta alta (nivel 2 del catálogo): sigue en EST-02010, no pasa a EST-02011 (el 3.er nivel del catálogo)."""
    z = await _zafiro(control, escenario, presupuesto)
    assert (await _niveles(control, escenario))["Azotea sobre 4.20"]["numero"] == 4
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    muro = await _muro(control, z["hoja_pa"], "LINESTRING(25 -5, 35 -5)", muro_plantilla_id=plantilla)
    await _sincronizar(control, escenario)
    r = await _rastro(control, escenario)
    assert muro and _cantidad(r, "EST-02010") > 0 and _cantidad(r, "EST-02011") == 0


async def _arbol_de_losas(escenario: Escenario, presupuesto: dict[str, Any]) -> dict[str, str]:
    """Como Zafiro: el acero EST-10010 está en la LOSA de abajo (lo que arranca para el nivel de arriba) y no en la etapa de la planta alta."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    concepto = str((await _sql("select id from concepto where org_id = :o and clave = 'EST-10010'", o=org))[0]["id"])
    nodo = (await _sql("select prototipo_nodo_id from actividad where id = :i", i=presupuesto["a"][(2, "EST-10010")]))[0]["prototipo_nodo_id"]
    await _sql("delete from actividad where id = :i", i=presupuesto["a"][(2, "EST-10010")])
    await _sql("delete from prototipo_nodo where id = :i", i=str(nodo))
    etapa = str((await _sql("select id from prototipo_nodo where prototipo_id = :p and tipo = 'etapa' and nombre = 'Estructura-1'", p=proto))[0]["id"])
    losa, concepto_nodo, actividad = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', 'LOSA ENTREPISO 3.00', 'LOSA3', 9)",
        i=losa, o=org, p=proto, pa=etapa,
    )
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', 'EST-10010 en la losa', 'A-LOSA', :c, 0)",
        i=concepto_nodo, o=org, p=proto, pa=losa, c=concepto,
    )
    await _sql(
        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
        "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)",
        i=actividad, o=org, ob=obra, c=concepto, n=presupuesto["nivel"][1], e=presupuesto["etapa"], nodo=concepto_nodo,
    )
    return {"losa": losa, "actividad": actividad}


async def test_el_acero_del_castillo_va_a_la_losa_donde_arranca_el_nivel(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    arbol = await _arbol_de_losas(escenario, presupuesto)
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    pb = await _planta(control, escenario, presupuesto["nivel"][1], cota_piso_m="0", altura_entrepiso_m="3.25", espesor_losa_m="0.25")
    pa = await _planta(control, escenario, presupuesto["nivel"][2], cota_piso_m="3.25", altura_entrepiso_m="3.12", espesor_losa_m="0.12")
    hoja_pa = await _plano(control, escenario, "PA")
    assert (await control.put(f"{API}/planos/{hoja_pa}/nivel", json={"nivel_de_obra_id": pa})).status_code == 200
    # Hoy: el acero no está en la planta alta y no cuenta.
    muro = await _muro(control, hoja_pa, "LINESTRING(0 0, 10 0)", muro_plantilla_id=plantilla, muro_nivel_id=presupuesto["nivel"][2])
    await _sincronizar(control, escenario)
    r = await _rastro(control, escenario)
    assert _cantidad(r, "EST-10010") == 0 and any((f["concepto"] or {}).get("clave") == "EST-10010" for f in _filas(r, "falta_partida"))
    # Con los niveles dados de alta, el acero va a la rama de la losa donde arranca el nivel del muro.
    n1 = await _nivel(control, escenario, pb, nombre="Entrepiso 3.00", altura_libre_m="3.00", espesor_m="0.25", nodo_id=arbol["losa"])
    await _nivel(control, escenario, pa, nombre="Planta alta", altura_libre_m="3.00", espesor_m="0.12")
    assert n1["partida"] and "LOSA ENTREPISO 3.00" in n1["partida"]
    await _sincronizar(control, escenario)
    r = await _rastro(control, escenario)
    assert _cantidad(r, "EST-10010") == 5, r["sin_sumar"]
    assert not [f for f in _filas(r, "falta_partida") if (f["concepto"] or {}).get("clave") == "EST-10010"]
    assert muro


async def test_cambiar_la_altura_avisa_y_actualiza_los_muros_sin_tocar_los_de_alto_a_mano(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    pb = await _planta(control, escenario, presupuesto["nivel"][1], cota_piso_m="0", altura_entrepiso_m="3.25", espesor_losa_m="0.25")
    hoja = await _plano(control, escenario, "PB")
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": pb})).status_code == 200
    n = await _nivel(control, escenario, pb, plano_id=hoja, nombre="Entrepiso", altura_libre_m="3.00", espesor_m="0.25")
    enl = [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "area", "mide": "eje", "alt": 3}}]
    de_nivel = await _muro(control, hoja, "LINESTRING(0 0, 10 0)", nivel_piso_techo_id=n["id"], enlaces=enl)
    a_mano = await _muro(control, hoja, "LINESTRING(0 2, 10 2)", nivel_piso_techo_id=n["id"], enlaces=enl)
    assert (await control.put(f"{API}/trazos/{a_mano}/muro", json={"altura_m": "2.50", "caras": 2})).status_code == 200
    r = await control.put(f"{API}/niveles-de-piso-a-techo/{n['id']}", json={"altura_libre_m": "4.20"})
    assert r.status_code == 200, r.text
    # No cambió nada medido en silencio, pero lo dice.
    assert await _altura(control, de_nivel) == 3.0
    previa = (await control.get(f"{API}/niveles-de-piso-a-techo/{n['id']}/muros")).json()
    assert [(float(m["altura_antes_m"]), float(m["altura_despues_m"]), float(m["m2_por_cara_antes"]), float(m["m2_por_cara_despues"])) for m in previa["con_cambio"]] == [
        (3.0, 4.2, 30.0, 42.0)
    ]
    assert previa["con_alto_a_mano"] == 1
    # Una sola acción los actualiza; el de alto a mano no se toca.
    hecho = (await control.post(f"{API}/niveles-de-piso-a-techo/{n['id']}/muros/actualizar")).json()
    assert hecho["actualizados"] == 1 and hecho["con_alto_a_mano"] == 1
    assert await _altura(control, a_mano) == 2.5 and a_mano


async def test_quitar_un_nivel_avisa_si_otro_arranca_sobre_su_losa(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    z = await _zafiro(control, escenario, presupuesto)
    r = await control.delete(f"{API}/niveles-de-piso-a-techo/{z['n'][1]['id']}")
    assert r.status_code == 422 and "arranca" in r.text
    assert (await control.delete(f"{API}/niveles-de-piso-a-techo/{z['n'][1]['id']}", params={"confirmar": "true"})).status_code == 204
    assert "Entrepiso 3.00" not in await _niveles(control, escenario)


async def test_los_castillos_del_muro_en_el_desnivel_suben_lo_que_sube_el_muro(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    """5 castillos en un muro de 10 m entre la losa de 3.00 y la de 4.20 (cuerpo de 3.00 y enrase hasta 4.20): suben 4.20 cada uno, 21 ml (antes 15: contaban el cuerpo)."""
    z = await _zafiro(control, escenario, presupuesto)
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    muro = await _muro_con_plantilla(control, z["hoja_pb"], plantilla, nivel=presupuesto["nivel"][1], wkt="LINESTRING(20 -10, 20 0)", en_la_red=True)
    await _sincronizar(control, escenario)
    r = await _rastro(control, escenario)
    assert muro and _cantidad(r, "EST-02110") == pytest.approx(21.0)


async def test_el_concreto_de_cada_losa_va_a_la_partida_de_su_nivel(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Dos losas del mismo nivel de planta con el mismo concepto y sin espacios: sin partida de nivel hay dos actividades que lo reciben y no se suma (queda ambiguo). Con la partida de
    cada nivel (su rama del árbol), cada losa paga en la suya."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    unidad = (await _sql("select id from unidad where org_id = :o and clave = 'm2'", o=org))[0]["id"]
    concepto = str(uuid.uuid4())
    await _sql("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, 'EJ-800', 'Losa maciza', :u)", i=concepto, o=org, u=str(unidad))
    etapa = str((await _sql("select id from prototipo_nodo where prototipo_id = :p and tipo = 'etapa' and nombre = 'Estructura-1'", p=proto))[0]["id"])
    ramas, actividades = {}, {}
    for clave in ("3.00", "4.20"):
        rama, nodo, act = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        await _sql(
            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', :n, :n, 9)",
            i=rama, o=org, p=proto, pa=etapa, n=f"LOSA ENTREPISO {clave}",
        )
        await _sql(
            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', :n, :n, :c, 0)",
            i=nodo, o=org, p=proto, pa=rama, n=f"EJ-800 {clave}", c=concepto,
        )
        await _sql(
            "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
            "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)",
            i=act, o=org, ob=obra, c=concepto, n=presupuesto["nivel"][1], e=presupuesto["etapa"], nodo=nodo,
        )
        ramas[clave], actividades[clave] = rama, act
    pb = await _planta(control, escenario, presupuesto["nivel"][1], cota_piso_m="0", altura_entrepiso_m="3.25", espesor_losa_m="0.25")
    hoja = await _plano(control, escenario, "PB")
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": pb})).status_code == 200
    n1 = await _nivel(control, escenario, pb, plano_id=hoja, nombre="Entrepiso 3.00", altura_libre_m="3.00", espesor_m="0.25")
    n2 = await _nivel(control, escenario, pb, plano_id=hoja, nombre="Entrepiso 4.20", altura_libre_m="4.20", espesor_m="0.25")
    await _dibujar(control, hoja, n1["id"], "POLYGON((0 0, 4 0, 4 5, 0 5, 0 0))")  # 20 m²
    await _dibujar(control, hoja, n2["id"], "POLYGON((10 0, 13 0, 13 5, 10 5, 10 0))")  # 15 m²
    await _sincronizar(control, escenario)

    async def medido(actividad: str) -> float | None:
        estado = (await control.get(f"{API}/obras/{escenario.obra_id}/cuantificacion")).json()
        nodo = next((n for n in estado if n["nodo_id"] == actividad), None)
        return float(nodo["cantidad_medida"]) if nodo and nodo["cantidad_medida"] is not None else None

    assert (await medido(actividades["3.00"]), await medido(actividades["4.20"])) == (None, None) or all(
        v in (None, 0.0) for v in (await medido(actividades["3.00"]), await medido(actividades["4.20"]))
    )
    for nivel, clave in ((n1, "3.00"), (n2, "4.20")):
        assert (await control.put(f"{API}/niveles-de-piso-a-techo/{nivel['id']}", json={"nodo_id": ramas[clave]})).status_code == 200
    await _sincronizar(control, escenario)
    assert (await medido(actividades["3.00"]), await medido(actividades["4.20"])) == (20.0, 15.0)
