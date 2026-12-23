# ruff: noqa: E701, E702, B007
"""La casa Zafiro Plus completa (niveles 0 a 5 con sus partidas LOSA …) para las pruebas de niveles de piso a techo: se arma como la pondría el usuario."""
from __future__ import annotations

import uuid

from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _rastro,
    _sincronizar,
    _sql,
)

API = "/api/v1"
IZQ, DER = "POLYGON((0 -10, 20 -10, 20 0, 0 0, 0 -10))", "POLYGON((20 -10, 40 -10, 40 0, 20 0, 20 -10))"
TODO = "POLYGON((0 -10, 40 -10, 40 0, 0 0, 0 -10))"


async def _catalogo_real(escenario, presupuesto):
    """El catálogo `nivel` como lo deja la carga de un presupuesto real: NIV-00001 CIMENTACIÓN … NIV-00004 AZOTEA, `orden` 1, 2, 3… y SIN número explícito."""
    org = str(escenario.org_id)
    await _sql("update nivel set numero_de_nivel = null where org_id = :o", o=org)
    for n, (clave, descripcion) in {1: ("NIV-00002", "PLANTA BAJA"), 2: ("NIV-00003", "PLANTA ALTA"), 3: ("NIV-00004", "AZOTEA")}.items():
        await _sql("update nivel set clave = :c, descripcion = :d, orden = :r where id = :i", c=clave, d=descripcion, r=n + 1, i=presupuesto["nivel"][n])


async def _casa(escenario, presupuesto, *, real=False):
    """El acero de K-1 solo está en las losas: CIMENTACIÓN (10010 y 10011), 3.00 (10010), 4.20 (10010) y AZOTEA (10012), como en Zafiro Plus."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    con = {r["clave"]: str(r["id"]) for r in await _sql("select id, clave from concepto where org_id = :o", o=org)}
    for (n, clave), act in list(presupuesto["a"].items()):
        if clave == "EST-10010":
            nodo = (await _sql("select prototipo_nodo_id from actividad where id = :i", i=act))[0]["prototipo_nodo_id"]
            await _sql("delete from actividad where id = :i", i=act)
            await _sql("delete from prototipo_nodo where id = :i", i=str(nodo))
    ids = {}
    cim = str(uuid.uuid4())
    if real:
        await _catalogo_real(escenario, presupuesto)
        await _sql("insert into nivel (id, org_id, clave, descripcion, orden) values (:i, :o, 'NIV-00001', 'CIMENTACIÓN', 1)", i=cim, o=org)
    else:
        await _sql("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, 'CIM', 'Cimentación', 0, 0)", i=cim, o=org)
    raices = {n: str((await _sql("select id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel' and nivel_id = :n", p=proto, n=presupuesto["nivel"][n]))[0]["id"]) for n in (1, 2, 3)}
    raices[0] = str(uuid.uuid4())
    await _sql("insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave, nivel_id, orden) values (:i, :o, :p, 'nivel', 'CIMENTACIÓN', 'CIM', :n, 0)", i=raices[0], o=org, p=proto, n=cim)
    niv = {0: cim, **presupuesto["nivel"]}
    for n, etapa_nombre, losas in ((0, "ESTRUCTURA CIM", {"LOSA CIMENTACIÓN": ["EST-10010", "EST-10011"]}), (1, "LOSAS PB", {"LOSA ENTREPISO - 3.00": ["EST-10010"], "LOSA ENTREPISO - 4.20": ["EST-10010", "EST-10012"]}),
                                   (2, "LOSAS PA", {"LOSA AZOTEA": ["EST-10012"]})):
        etapa, nodo_e = str(uuid.uuid4()), str(uuid.uuid4())
        await _sql("insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, :k, :k, 5)", i=etapa, o=org, k=etapa_nombre)
        await _sql("insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, etapa_id, orden) values (:i, :o, :p, :pa, 'etapa', :k, :k, :e, 5)", i=nodo_e, o=org, p=proto, pa=raices[n], k=etapa_nombre, e=etapa)
        for losa, claves in losas.items():
            rama = str(uuid.uuid4()); ids[losa] = rama
            await _sql("insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', :k, :k, 0)", i=rama, o=org, p=proto, pa=nodo_e, k=losa)
            for c in claves:
                nodo = str(uuid.uuid4())
                await _sql("insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', :k, :k, :c, 0)", i=nodo, o=org, p=proto, pa=rama, k=f"{c} en {losa}", c=con[c])
                await _sql("insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)",
                           i=str(uuid.uuid4()), o=org, ob=obra, c=con[c], n=niv[n], e=etapa, nodo=nodo)
    return ids, niv


async def _plano(c, e, nombre):
    return str((await c.post(f"{API}/obras/{e.obra_id}/planos", json={"nombre": nombre, "archivo_url": "e2e/p.pdf"})).json()["id"])


async def _obra(c, e, presupuesto, *, techo_parejo=False, dibujar=("pb", "pa"), real=False):
    """Da de alta la casa como la pondría el usuario: en main con zonas de losa; en la rama con los niveles 0 a 5."""
    ramas, niv = await _casa(e, presupuesto, real=real)
    nuevo = (await c.get(f"{API}/obras/{e.obra_id}/niveles-de-piso-a-techo")).status_code == 200
    cotas = {"cim": (0, {"tipo": "cimentacion"}), "pb": (1, {"tipo": "planta", "cota_piso_m": "0", "altura_entrepiso_m": "3.25", "espesor_losa_m": "0.25"}),
             "pa": (2, {"tipo": "planta", "cota_piso_m": "3.25", "altura_entrepiso_m": "3.12", "espesor_losa_m": "0.12"}), "az": (3, {"tipo": "azotea"})}
    planta, hoja, n = {}, {}, {}
    for k, (num, cuerpo) in cotas.items():
        r = await c.put(f"{API}/obras/{e.obra_id}/niveles/{niv[num]}", json=cuerpo); assert r.status_code == 200, r.text
        planta[k] = r.json()["id"]
        hoja[k] = await _plano(c, e, k.upper())
        assert (await c.put(f"{API}/planos/{hoja[k]}/nivel", json={"nivel_de_obra_id": planta[k]})).status_code == 200

    async def nivel(k, nombre, **x):
        if nuevo:
            r = await c.post(f"{API}/obras/{e.obra_id}/niveles-de-piso-a-techo", json={"planta_id": planta[k], "plano_id": hoja[k], "nombre": nombre, **x})
        else:
            for q in ("arranca_en_id", "nodo_id"): x.pop(q, None)
            r = await c.post(f"{API}/planos/{hoja[k]}/zonas-de-losa", json={"nombre": nombre, **x})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def dibuja(k, ident, wkt):
        t = (await c.post(f"{API}/planos/{hoja[k]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []})).json()["trazo_id"]
        r = await c.put(f"{API}/trazos/{t}/losa", json={"zona_id": ident}); assert r.status_code == 200, r.text

    if nuevo:
        n[0] = await nivel("cim", "Losa de cimentación", nodo_id=ramas["LOSA CIMENTACIÓN"])
    n[1] = await nivel("pb", "Losa 3.00", altura_libre_m="3.00", espesor_m="0.25", nodo_id=ramas["LOSA ENTREPISO - 3.00"])
    n[2] = await nivel("pb", "Losa 4.20", altura_libre_m="4.20", espesor_m="0.25", nodo_id=ramas["LOSA ENTREPISO - 4.20"])
    if "pb" in dibujar:
        await dibuja("pb", n[1], IZQ); await dibuja("pb", n[2], DER)
    if techo_parejo and not nuevo:
        n[3] = n[4] = await nivel("pa", "Azotea pareja", altura_libre_m="4.20", espesor_m="0.12")
        if "pa" in dibujar: await dibuja("pa", n[3], TODO)
    else:
        n[3] = await nivel("pa", "Azotea sobre 3.00", altura_libre_m="4.20" if techo_parejo else "3.00", espesor_m="0.12", arranca_en_id=n[1], nodo_id=ramas["LOSA AZOTEA"], **({} if nuevo else {"cota_piso_m": "3.25"}))
        n[4] = await nivel("pa", "Azotea sobre 4.20", altura_libre_m="3.00", espesor_m="0.12", arranca_en_id=n[2], nodo_id=ramas["LOSA AZOTEA"], **({} if nuevo else {"cota_piso_m": "4.45"}))
        if "pa" in dibujar:
            await dibuja("pa", n[3], IZQ); await dibuja("pa", n[4], DER)
    if nuevo:
        n[5] = await nivel("az", "Azotea")
    return {"nuevo": nuevo, "hoja": hoja, "n": n, "niv": niv, "ramas": ramas}


async def _muro(c, o, k, a, b, plantilla, *, red, nivel=None):
    x = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "muro_plantilla_id": plantilla}
    if o["nuevo"] and nivel is not None: x["nivel_piso_techo_id"] = o["n"][nivel]
    if red:
        r = await c.post(f"{API}/planos/{o['hoja'][k]}/red-de-muros/tramos", json={**x, "desde": {"x": a[0], "y": a[1]}, "hasta": {"x": b[0], "y": b[1]}})
    else:
        r = await c.post(f"{API}/planos/{o['hoja'][k]}/trazos", json={**x, "fuente": "pdf", "geometria_wkt": f"LINESTRING({a[0]} {a[1]}, {b[0]} {b[1]})"})
    assert r.status_code == 201, r.text
    return r.json()["trazo_id"]


async def _mide(c, e, titulo, trazos):
    await _sincronizar(c, e)
    r = await _rastro(c, e)
    altos = [(await c.get(f"{API}/trazos/{t}/muro")).json()["altura_efectiva_m"] for t in trazos]
    print(f"{titulo:58}| alto {altos}")
    for a in r["artefactos"]:
        print(f"{'':10}bruto {a['m2']} m²", {x["clave"]: (float(x["cantidad"]), [p["nombre"] for p in x["partidas"]]) for x in a["conceptos"] if x["clave"] in ("EST-02010", "EST-02011", "EST-02110") or x["clave"].startswith("EST-100")})
    for f in r["sin_sumar"]:
        if ((f["concepto"] or {}).get("clave") or "").startswith("EST-100"):
            print(f"{'':10}SIN SUMAR {(f['concepto'] or {}).get('clave')} {f['cantidad']} {f['unidad']} · {f['texto'][:190]}")
    for t in trazos:
        assert (await c.delete(f"{API}/trazos/{t}")).status_code in (200, 204)



async def mide(c, e, trazos, *, borrar=False):
    """Lo que el rastro de artefactos dice de los muros, sin imprimir: altos, m² brutos, y por concepto de acero y colado (cantidad, partidas donde se suma) y lo que queda sin sumar."""
    await _sincronizar(c, e)
    r = await _rastro(c, e)
    altos = [float((await c.get(f"{API}/trazos/{t}/muro")).json()["altura_efectiva_m"]) for t in trazos]
    conceptos = {}
    for a in r["artefactos"]:
        for x in a["conceptos"]:
            if x["clave"] in ("EST-02010", "EST-02011", "EST-02110") or x["clave"].startswith("EST-100"):
                conceptos[x["clave"]] = (float(x["cantidad"]), sorted(p["nombre"].split(" en ", 1)[-1] for p in x["partidas"]))
    sin_sumar = [(f["concepto"] or {}).get("clave") for f in r["sin_sumar"] if ((f["concepto"] or {}).get("clave") or "").startswith("EST-100")]
    if borrar:
        for t in trazos:
            assert (await c.delete(f"{API}/trazos/{t}")).status_code in (200, 204)
    return {"altos": altos, "m2": [float(a["m2"]) for a in r["artefactos"]], "conceptos": conceptos, "sin_sumar": sin_sumar}
