"""Cada castillo de la red mide y se paga por el lugar donde está parado (D-662): la casa de Zafiro Plus con PB (niveles 1 de 3.00 y 2 de 4.20 desde el mismo piso) y PA (niveles 3 y 4 de 3.00 sobre
cada uno), el acero de K-1 y K-2 en sus losas reales y muros trazados en la red con un artefacto. Una prueba por renglón de la tabla de lo que debe salir, y el mismo resultado con otro orden de trazo."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _rastro,
    _sincronizar,
    _sql,
)

API = "/api/v1"
IZQ, DER = (
    "POLYGON((0 -10, 20 -10, 20 0, 0 0, 0 -10))",
    "POLYGON((20 -10, 40 -10, 40 0, 20 0, 20 -10))",
)
ACERO = ("EST-10010", "EST-10011", "EST-10012", "EST-10020", "EST-10021")
REAL = (
    (
        0,
        "ESTRUCTURA CIM",
        {"LOSA CIMENTACIÓN": ["EST-10010", "EST-10011", "EST-10020", "EST-10021"]},
    ),
    (
        1,
        "LOSAS PB",
        {
            "LOSA ENTREPISO - 3.00": ["EST-10010", "EST-10020"],
            "LOSA ENTREPISO - 4.20": ["EST-10010", "EST-10020", "EST-10012"],
        },
    ),
    (2, "LOSAS PA", {"LOSA AZOTEA": ["EST-10012"]}),
)

PARTES = [{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "3", "rol": "cuerpo"}]


async def _casa(escenario, presupuesto):
    org, proto, obra = (
        str(escenario.org_id),
        str(escenario.prototipo_id),
        str(escenario.obra_id),
    )
    u = {
        r["clave"]: str(r["id"])
        for r in await _sql("select id, clave from unidad where org_id = :o", o=org)
    }
    con = {
        r["clave"]: str(r["id"])
        for r in await _sql("select id, clave from concepto where org_id = :o", o=org)
    }
    for clave, un in (("EST-10020", "pza"), ("EST-10021", "pza"), ("EST-02120", "ml")):
        con[clave] = str(uuid.uuid4())
        await _sql(
            "insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)",
            i=con[clave],
            o=org,
            k=clave,
            u=u[un],
        )
    for (_n, clave), act in list(presupuesto["a"].items()):
        if clave == "EST-10010":
            nodo = (
                await _sql("select prototipo_nodo_id from actividad where id = :i", i=act)
            )[0]["prototipo_nodo_id"]
            await _sql("delete from actividad where id = :i", i=act)
            await _sql("delete from prototipo_nodo where id = :i", i=str(nodo))
    cim = str(uuid.uuid4())
    await _sql(
        "insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, 'CIM', 'Cimentación', 0, 0)",
        i=cim,
        o=org,
    )
    raices = {
        n: str(
            (
                await _sql(
                    "select id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel' and nivel_id = :n",
                    p=proto,
                    n=presupuesto["nivel"][n],
                )
            )[0]["id"]
        )
        for n in (1, 2, 3)
    }
    raices[0] = str(uuid.uuid4())
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave, nivel_id, orden) values (:i, :o, :p, 'nivel', 'CIMENTACIÓN', 'CIM', :n, 0)",
        i=raices[0],
        o=org,
        p=proto,
        n=cim,
    )
    niv = {0: cim, **presupuesto["nivel"]}

    async def concepto_en(padre, n, etapa, c, orden=0):
        nodo = str(uuid.uuid4())
        await _sql(
            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', :k, :k, :c, 0)",
            i=nodo,
            o=org,
            p=proto,
            pa=padre,
            k=f"{c} en {padre[:6]}",
            c=con[c],
        )
        await _sql(
            "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)",
            i=str(uuid.uuid4()),
            o=org,
            ob=obra,
            c=con[c],
            n=niv[n],
            e=etapa,
            nodo=nodo,
        )

    for n in (1, 2, 3):  # el colado de K-2 va en ESTRUCTURA, junto al de K-1
        etapa = str(
            (
                await _sql(
                    "select id from prototipo_nodo where parent_id = :r and tipo = 'etapa' order by orden limit 1",
                    r=raices[n],
                )
            )[0]["id"]
        )
        await concepto_en(etapa, n, presupuesto["etapa"], "EST-02120")
    ids = {}
    for n, etapa_nombre, losas in REAL:
        etapa, nodo_e = str(uuid.uuid4()), str(uuid.uuid4())
        await _sql(
            "insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, :k, :k, 5)",
            i=etapa,
            o=org,
            k=etapa_nombre,
        )
        await _sql(
            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, etapa_id, orden) values (:i, :o, :p, :pa, 'etapa', :k, :k, :e, 5)",
            i=nodo_e,
            o=org,
            p=proto,
            pa=raices[n],
            k=etapa_nombre,
            e=etapa,
        )
        for losa, claves in losas.items():
            ids[losa] = str(uuid.uuid4())
            await _sql(
                "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', :k, :k, 0)",
                i=ids[losa],
                o=org,
                p=proto,
                pa=nodo_e,
                k=losa,
            )
            for c in claves:
                await concepto_en(ids[losa], n, etapa, c)
    return ids, niv


async def _plano(c, e, nombre):
    return str(
        (
            await c.post(
                f"{API}/obras/{e.obra_id}/planos",
                json={"nombre": nombre, "archivo_url": "e2e/p.pdf"},
            )
        ).json()["id"]
    )


async def _obra(c, e, presupuesto, *, dibujar=("pb", "pa")):
    """Da de alta la casa como la pondría el usuario: en main con zonas de losa; en la rama con los niveles 0 a 5."""
    ramas, niv = await _casa(e, presupuesto)
    nuevo = True
    cotas = {
        "cim": (0, {"tipo": "cimentacion"}),
        "pb": (
            1,
            {
                "tipo": "planta",
                "cota_piso_m": "0",
                "altura_entrepiso_m": "3.25",
                "espesor_losa_m": "0.25",
            },
        ),
        "pa": (
            2,
            {
                "tipo": "planta",
                "cota_piso_m": "3.25",
                "altura_entrepiso_m": "3.12",
                "espesor_losa_m": "0.12",
            },
        ),
        "az": (3, {"tipo": "azotea"}),
    }
    planta, hoja, n = {}, {}, {}
    for k, (num, cuerpo) in cotas.items():
        r = await c.put(f"{API}/obras/{e.obra_id}/niveles/{niv[num]}", json=cuerpo)
        assert r.status_code == 200, r.text
        planta[k] = r.json()["id"]
        hoja[k] = await _plano(c, e, k.upper())
        assert (
            await c.put(
                f"{API}/planos/{hoja[k]}/nivel", json={"nivel_de_obra_id": planta[k]}
            )
        ).status_code == 200

    async def nivel(k, nombre, **x):
        if nuevo:
            r = await c.post(
                f"{API}/obras/{e.obra_id}/niveles-de-piso-a-techo",
                json={"planta_id": planta[k], "plano_id": hoja[k], "nombre": nombre, **x},
            )
        else:
            for q in ("arranca_en_id", "nodo_id"):
                x.pop(q, None)
            r = await c.post(
                f"{API}/planos/{hoja[k]}/zonas-de-losa", json={"nombre": nombre, **x}
            )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def dibuja(k, ident, wkt):
        t = (
            await c.post(
                f"{API}/planos/{hoja[k]}/trazos",
                json={
                    "version_plano": 1,
                    "fuente": "pdf",
                    "geometria_wkt": wkt,
                    "enlaces": [],
                },
            )
        ).json()["trazo_id"]
        r = await c.put(f"{API}/trazos/{t}/losa", json={"zona_id": ident})
        assert r.status_code == 200, r.text

    if nuevo:
        n[0] = await nivel(
            "cim", "Losa de cimentación", nodo_id=ramas["LOSA CIMENTACIÓN"]
        )
    n[1] = await nivel(
        "pb",
        "Losa 3.00",
        altura_libre_m="3.00",
        espesor_m="0.25",
        nodo_id=ramas["LOSA ENTREPISO - 3.00"],
    )
    n[2] = await nivel(
        "pb",
        "Losa 4.20",
        altura_libre_m="4.20",
        espesor_m="0.25",
        nodo_id=ramas["LOSA ENTREPISO - 4.20"],
    )
    if "pb" in dibujar:
        await dibuja("pb", n[1], IZQ)
        await dibuja("pb", n[2], DER)
    n[3] = await nivel(
        "pa",
        "Azotea sobre 3.00",
        altura_libre_m="3.00",
        espesor_m="0.12",
        arranca_en_id=n[1],
        nodo_id=ramas["LOSA AZOTEA"],
    )
    n[4] = await nivel(
        "pa",
        "Azotea sobre 4.20",
        altura_libre_m="3.00",
        espesor_m="0.12",
        arranca_en_id=n[2],
        nodo_id=ramas["LOSA AZOTEA"],
    )
    if "pa" in dibujar:
        await dibuja("pa", n[3], IZQ)
        await dibuja("pa", n[4], DER)
    if nuevo:
        n[5] = await nivel("az", "Azotea")
    return {"nuevo": nuevo, "hoja": hoja, "n": n, "niv": niv, "ramas": ramas}


async def _muro(c, o, k, a, b, plantilla, *, red, nivel=None):
    x = {
        "version_plano": 1,
        "grosor_m": "0.15",
        "alineacion": "centro",
        "enlaces": [],
        "muro_plantilla_id": plantilla,
    }
    if o["nuevo"] and nivel is not None:
        x["nivel_piso_techo_id"] = o["n"][nivel]
    if red:
        r = await c.post(
            f"{API}/planos/{o['hoja'][k]}/red-de-muros/tramos",
            json={**x, "desde": {"x": a[0], "y": a[1]}, "hasta": {"x": b[0], "y": b[1]}},
        )
    else:
        r = await c.post(
            f"{API}/planos/{o['hoja'][k]}/trazos",
            json={
                **x,
                "fuente": "pdf",
                "geometria_wkt": f"LINESTRING({a[0]} {a[1]}, {b[0]} {b[1]})",
            },
        )
    assert r.status_code == 201, r.text
    return r.json()["trazo_id"]


async def _art(c, nombre, elementos, tipo="confinado", autorizar=True) -> str:
    r = await c.post(
        f"{API}/muro-plantillas",
        json={
            "nombre": nombre,
            "tipo": tipo,
            "material": "tabique_rojo",
            "ubicacion": "interior",
            "partes": PARTES,
            "elementos": elementos,
        },
    )
    assert r.status_code == 201, r.text
    if autorizar:
        await _sql(
            "update muro_plantilla set validacion = 'validada', clave = :k, validada_por = (select u.id from usuario u where u.org_id = muro_plantilla.org_id order by u.id limit 1), validada_en = now() where id = :i",
            i=r.json()["id"],
            k="T-" + r.json()["id"][:8],
        )
    return r.json()["id"]


async def _mide(c, e, o: dict[str, Any], trazos: list[str]) -> dict[str, Any]:
    """Lo que dice el rastro de la obra: m² brutos del artefacto, mampostería, ml de castillos y el acero con la losa donde se paga. Borra los muros al terminar."""
    await _sincronizar(c, e)
    r = await _rastro(c, e)
    por_rama = {rama[:6]: losa for losa, rama in o["ramas"].items()}
    q: dict[str, float] = {}
    donde: dict[str, dict[str, float]] = {}
    for a in r["artefactos"]:
        for x in a["conceptos"]:
            q[x["clave"]] = round(q.get(x["clave"], 0) + float(x["cantidad"]), 3)
            for p in x["partidas"]:
                losa = por_rama.get(p["nombre"].rsplit(" en ", 1)[-1], p["nombre"])
                donde.setdefault(x["clave"], {})
                donde[x["clave"]][losa] = round(
                    donde[x["clave"]].get(losa, 0) + float(p.get("cantidad") or 0), 3
                )
    salida = {
        "bruto": round(sum(float(a["m2"]) for a in r["artefactos"]), 2),
        "muro": round(q.get("EST-02010", 0) + q.get("EST-02011", 0), 3),
        "k1": q.get("EST-02110", 0),
        "k2": q.get("EST-02120", 0),
        "acero": {k: q[k] for k in ACERO if k in q},
        "donde": {k: donde[k] for k in ACERO if k in donde},
    }
    for t in trazos:
        assert (await c.delete(f"{API}/trazos/{t}")).status_code in (200, 204)
    return salida


async def _prepara(c, e, presupuesto, **x):
    o = await _obra(c, e, presupuesto, **x)
    assert (await c.post(f"{API}/semilla-de-confinado")).status_code == 200
    a = {
        "k1": await _art(
            c,
            "Confinado K-1",
            [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
        ),
        "k2": await _art(
            c,
            "Confinado K-2",
            [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
        ),
        "tab": await _art(c, "Tabique", [{"ref": "CE-1"}]),
    }
    return o, a


CIM, L3, L42, AZ = (
    "LOSA CIMENTACIÓN",
    "LOSA ENTREPISO - 3.00",
    "LOSA ENTREPISO - 4.20",
    "LOSA AZOTEA",
)
# (título, [(hoja, desde, hasta, artefacto, nivel)], mampostería, ml K-1, ml K-2, acero {clave: {losa: piezas}})
RENGLONES = [
    (
        "PB nivel 1, 9 m, K-2",
        [("pb", (5, -5), (14, -5), "k2", 1)],
        25.2,
        0,
        12.0,
        {"EST-10020": {CIM: 4}},
    ),
    (
        "PB nivel 2, 9 m, K-2",
        [("pb", (25, -5), (34, -5), "k2", 2)],
        35.28,
        0,
        16.8,
        {"EST-10021": {CIM: 4}},
    ),
    (
        "PB entre 1 y 2, 10 m, K-1",
        [("pb", (20, -10), (20, 0), "k1", 1)],
        38.85,
        21.0,
        0,
        {"EST-10011": {CIM: 5}},
    ),
    (
        "PB 18 m que cruza del 1 al 2, K-1",
        [("pb", (11, -5), (29, -5), "k1", 1)],
        60.93,
        25.8,
        0,
        {"EST-10010": {CIM: 3}, "EST-10011": {CIM: 4}},
    ),
    (
        "PA nivel 3, 9 m, K-2",
        [("pa", (5, -5), (14, -5), "k2", 3)],
        25.2,
        0,
        12.0,
        {"EST-10020": {L3: 4}},
    ),
    (
        "PA nivel 4, 9 m, K-2",
        [("pa", (25, -5), (34, -5), "k2", 4)],
        25.2,
        0,
        12.0,
        {"EST-10020": {L42: 4}},
    ),
    (
        "PA entre 3 y 4, 10 m, K-1",
        [("pa", (20, -10), (20, 0), "k1", 3)],
        27.75,
        15.0,
        0,
        {"EST-10010": {L42: 5}},
    ),
    (
        "PA 18 m que cruza del 3 al 4, K-1",
        [("pa", (11, -5), (29, -5), "k1", 3)],
        50.85,
        21.0,
        0,
        {"EST-10010": {L3: 3, L42: 4}},
    ),
]


@pytest.mark.parametrize("renglon", RENGLONES, ids=[r[0] for r in RENGLONES])
async def test_cada_renglon_de_la_tabla(
    control, escenario: Escenario, presupuesto, renglon
) -> None:
    _titulo, muros, muro_m2, k1, k2, acero = renglon
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    trazos = [
        await _muro(c, o, h, p, q, a[art], red=True, nivel=niv)
        for h, p, q, art, niv in muros
    ]
    r = await _mide(c, e, o, trazos)
    assert (r["muro"], r["k1"], r["k2"]) == (
        pytest.approx(muro_m2, abs=0.006),
        pytest.approx(k1),
        pytest.approx(k2),
    )
    assert r["acero"] == {k: pytest.approx(sum(v.values())) for k, v in acero.items()}
    assert {
        k: {losa: pytest.approx(n) for losa, n in v.items()} for k, v in acero.items()
    } == r["donde"]


async def test_el_rastro_dice_los_m2_del_artefacto_por_tramos_en_el_muro_que_cruza(
    control, escenario: Escenario, presupuesto
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    t = await _muro(c, o, "pb", (11, -5), (29, -5), a["k1"], red=True, nivel=1)
    assert (await _mide(c, e, o, [t]))["bruto"] == pytest.approx(64.8)


@pytest.mark.parametrize("fachada_primero", [True, False])
async def test_esquina_de_dos_niveles_el_castillo_compartido_mide_4_20_y_no_depende_del_orden(
    control, escenario: Escenario, presupuesto, fachada_primero
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    fachada, divisorio = (
        ("pb", (11, -10), (20, -10), "k1", 1),
        ("pb", (20, -10), (20, 0), "k1", 1),
    )[::1]
    orden = [fachada, divisorio] if fachada_primero else [divisorio, fachada]
    trazos = [
        await _muro(c, o, h, p, q, a[art], red=True, nivel=niv)
        for h, p, q, art, niv in orden
    ]
    r = await _mide(c, e, o, trazos)
    assert r["k1"] == pytest.approx(30.0)
    assert r["acero"] == {"EST-10010": pytest.approx(3), "EST-10011": pytest.approx(5)}
    # La mampostería cambia 0.09 m² con el orden (D-659: a igual grosor pasa el primero y el otro recorta medio grosor).
    assert r["muro"] == pytest.approx(64.365 if fachada_primero else 64.275, abs=0.006)


async def test_casa_completa_de_13_por_10(
    control, escenario: Escenario, presupuesto
) -> None:
    """PB y PA de 13 × 10: fachadas K-2, un divisorio K-1 y un tabique por planta (el nivel 1 y el 3 a la izquierda, el 2 y el 4 a la derecha)."""
    import tests.integracion.test_castillos_por_nivel_endtoend as este

    antes = (este.IZQ, este.DER)
    este.IZQ, este.DER = (
        "POLYGON((0 -10, 9 -10, 9 0, 0 0, 0 -10))",
        "POLYGON((9 -10, 13 -10, 13 0, 9 0, 9 -10))",
    )
    try:
        c, e = control, escenario
        o, a = await _prepara(c, e, presupuesto)
        trazos = []
        for k, bajo, alto in (("pb", 1, 2), ("pa", 3, 4)):
            for p, q, art, niv in (
                ((0, -10), (9, -10), "k2", bajo),
                ((9, -10), (13, -10), "k2", alto),
                ((13, -10), (13, 0), "k2", alto),
                ((13, 0), (9, 0), "k2", alto),
                ((9, 0), (0, 0), "k2", bajo),
                ((0, 0), (0, -10), "k2", bajo),
                ((9, -10), (9, 0), "k1", bajo),
                ((0, -5), (9, -5), "tab", bajo),
            ):
                trazos.append(await _muro(c, o, k, p, q, a[art], red=True, nivel=niv))
        r = await _mide(c, e, o, trazos)
    finally:
        este.IZQ, este.DER = antes
    assert (r["k2"], r["k1"]) == (pytest.approx(118.8), pytest.approx(21.6))
    assert r["donde"]["EST-10020"] == {
        CIM: pytest.approx(9),
        L3: pytest.approx(9),
        L42: pytest.approx(9),
    }
    assert r["donde"]["EST-10021"] == {CIM: pytest.approx(9)}
    assert r["donde"]["EST-10011"] == {CIM: pytest.approx(3)}
    assert r["donde"]["EST-10010"] == {L42: pytest.approx(3)}
