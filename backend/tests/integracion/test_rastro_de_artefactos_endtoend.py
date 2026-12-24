"""El rastro por artefacto contra Postgres real: cada motivo de «sin sumar» provocado, con su cantidad, y cómo desaparece al resolverlo; los importes por rol y el
aislamiento. Parte del presupuesto del primer artefacto muro (tres niveles, muro de 10 m × 3.00 m con K-1 cada 3.00 m y la cadena CE-1)."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.infrastructure.db.sesion import ContextoSesion
from tests.integracion.conftest import (
    DATABASE_URL_ADMIN,
    Escenario,
    desautorizar_artefacto,
    nivel_de_la_hoja,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    SEMILLA,
    _cliente,
    _muro_con_plantilla,
    _plano,
    _plantilla_confinada,
    control,  # noqa: F401
    presupuesto,  # noqa: F401
)

API = "/api/v1"


async def _sql(sql: str, **p: Any) -> Any:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            r = await c.execute(text(sql), p)
            return r.mappings().all() if r.returns_rows else None
    finally:
        await motor.dispose()


async def _agregar_partida(escenario: Escenario, presupuesto: dict[str, Any], nivel: int, clave: str, *, precio: int = 10) -> str:
    """El concepto en el presupuesto de la obra en ese nivel: su nodo en el árbol (bajo la etapa del nivel) y su actividad."""
    nodo, actividad = str(uuid.uuid4()), str(uuid.uuid4())
    concepto = (await _sql("select id from concepto where org_id = :o and clave = :k", o=str(escenario.org_id), k=clave))[0]["id"]
    etapa = (
        await _sql(
            "select id from prototipo_nodo where prototipo_id = :p and tipo = 'etapa' and nombre = :n", p=str(escenario.prototipo_id), n=f"Estructura-{nivel}"
        )
    )[0]["id"]
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', :k, :k, :c, 9)",
        i=nodo, o=str(escenario.org_id), p=str(escenario.prototipo_id), pa=str(etapa), k=f"{clave}+{nivel}-{nodo[:4]}", c=str(concepto),
    )
    await _sql(
        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
        "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, :pu)",
        i=actividad, o=str(escenario.org_id), ob=str(escenario.obra_id), c=str(concepto), n=presupuesto["nivel"][nivel], e=presupuesto["etapa"], nodo=nodo, pu=precio,
    )
    return actividad


async def _rastro(c: httpx.AsyncClient, escenario: Escenario) -> dict[str, Any]:
    r = await c.get(f"{API}/obras/{escenario.obra_id}/artefactos/rastro")
    assert r.status_code == 200, r.text
    return r.json()


def _filas(rastro: dict[str, Any], motivo: str) -> list[dict[str, Any]]:
    return [f for f in rastro["sin_sumar"] if f["motivo"] == motivo]


def _una(rastro: dict[str, Any], motivo: str, **que: str) -> dict[str, Any]:
    filas = [f for f in _filas(rastro, motivo) if all((f["concepto"] or {}).get(k) == v if k == "clave" else f[k] == v for k, v in que.items())]
    assert len(filas) == 1, f"{motivo} {que}: {rastro['sin_sumar']}"
    return filas[0]


def _cantidad(rastro: dict[str, Any], clave: str) -> float:
    return sum(float(c["cantidad"]) for a in rastro["artefactos"] for c in a["conceptos"] if c["clave"] == clave)


async def _sincronizar(c: httpx.AsyncClient, escenario: Escenario) -> None:
    assert (await c.post(f"{API}/obras/{escenario.obra_id}/tomas/sincronizar")).status_code in (200, 204)


async def _armar(c: httpx.AsyncClient, escenario: Escenario, **plantilla: Any) -> tuple[str, str]:
    assert (await c.post(SEMILLA)).status_code == 200
    return await _plano(c, escenario), await _plantilla_confinada(c, **plantilla)


async def test_lo_que_suma_y_los_datos_del_artefacto(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    plano, plantilla = await _armar(control, escenario, nombre="Confinado de prueba")
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
    r = await _rastro(control, escenario)
    assert r["resumen"] == {"artefactos": 1, "muros_con_artefacto": 1, "muros_sin_artefacto": 0, "pendientes": 0}
    (a,) = r["artefactos"]
    assert (a["nombre"], a["por_validar"], a["versiones"], a["muros_total"], float(a["metros"]), float(a["m2"])) == (
        "Confinado de prueba", False, [{"version": 1, "validacion": a["versiones"][0]["validacion"], "muros": 1}], 1, 10, 30
    )
    assert a["muros"][0]["trazo_id"] == muro and a["muros"][0]["nombre"] == "Muro 1" and a["muros"][0]["nivel"] == "Nivel 1"
    # 30 − 5 castillos × 0.15 × 3.00 = 27.75 m²; 5 pza y 15 ml de castillo; 10 ml de cadena. Precio 10 en cada partida.
    assert {c["clave"]: (float(c["cantidad"]), float(c["importe"])) for c in a["conceptos"]} == {
        "EST-02010": (27.75, 277.5), "EST-02110": (15, 150), "EST-02310": (10, 100), "EST-10010": (5, 50)
    }
    assert float(a["importe"]) == 577.5 and r["importes"] == "visibles"
    assert all(c["partidas"][0]["nombre"].startswith("Nivel 1 · ") for c in a["conceptos"])


async def test_falta_la_partida_y_desaparece_al_agregarla(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    plano, plantilla = await _armar(control, escenario)
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][3])  # el nivel 3 no trae la cadena EST-02310
    r = await _rastro(control, escenario)
    f = _una(r, "falta_partida", clave="EST-02310")
    assert (float(f["cantidad"]), f["unidad"], f["parte"], f["nivel"], f["origen"]) == (10, "ml", "Cadena CE-1", "Nivel 3", "muro")
    assert f["que_hacer"] and f["trazo_id"] and f["artefacto"]
    assert _cantidad(r, "EST-02310") == 0
    await _agregar_partida(escenario, presupuesto, 3, "EST-02310")
    await _sincronizar(control, escenario)
    r = await _rastro(control, escenario)
    assert not _filas(r, "falta_partida") and _cantidad(r, "EST-02310") == 10


async def test_mamposteria_sin_partida_sin_concepto_y_muro_sin_nivel(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    plano, _ = await _armar(control, escenario)
    sillar = await _plantilla_confinada(control, nombre="Sillar", material="sillar_amarillo")
    muro = await _muro_con_plantilla(control, plano, sillar, nivel=presupuesto["nivel"][1])  # BAP-01010 no está en el presupuesto
    f = _una(await _rastro(control, escenario), "mamposteria_sin_partida", trazo_id=muro)
    assert (f["concepto"]["clave"], float(f["cantidad"]), f["unidad"], f["parte"]) == ("BAP-01010", 27.75, "m2", "Mampostería")
    # Con la partida ya en el presupuesto el muro sigue sin enlace: se dice que se vuelva a elegir el artefacto; al hacerlo, suma.
    u = (await _sql("select id from unidad where org_id = :o and clave = 'm2'", o=str(escenario.org_id)))[0]["id"]
    await _sql(
        "insert into concepto (org_id, clave, descripcion, unidad_id) select :o, 'BAP-01010', 'Sillar', :u where not exists "
        "(select 1 from concepto where org_id = :o and clave = 'BAP-01010')", o=str(escenario.org_id), u=str(u),
    )
    await _agregar_partida(escenario, presupuesto, 1, "BAP-01010")
    f = _una(await _rastro(control, escenario), "mamposteria_sin_partida", trazo_id=muro)
    assert "vuelve a elegir" in f["texto"]
    assert (await control.put(f"{API}/trazos/{muro}/muro/plantilla", json={"plantilla_id": sillar})).status_code == 200
    r = await _rastro(control, escenario)
    assert not _filas(r, "mamposteria_sin_partida") and _cantidad(r, "BAP-01010") == pytest.approx(27.75)

    block = await _plantilla_confinada(control, nombre="Block", material="block_hueco")
    muro_block = await _muro_con_plantilla(control, plano, block, nivel=presupuesto["nivel"][1], wkt="LINESTRING(0 5, 10 5)")
    f = _una(await _rastro(control, escenario), "mamposteria_sin_concepto", trazo_id=muro_block)
    assert f["concepto"] is None and float(f["cantidad"]) == 27.75

    tabique = await _plantilla_confinada(control, nombre="Sin nivel")
    suelto = await _muro_con_plantilla(control, plano, tabique, nivel=None, wkt="LINESTRING(0 9, 10 9)")  # EST-02010 en dos niveles
    f = _una(await _rastro(control, escenario), "muro_sin_nivel", trazo_id=suelto)
    assert f["concepto"]["clave"] == "EST-02010" and float(f["cantidad"]) == 27.75
    assert (await control.put(f"{API}/trazos/{suelto}/muro/contexto", json={"nivel_id": presupuesto["nivel"][2]})).status_code == 200
    assert (await control.put(f"{API}/trazos/{suelto}/muro/plantilla", json={"plantilla_id": tabique})).status_code == 200
    assert not _filas(await _rastro(control, escenario), "muro_sin_nivel")


async def test_lo_medido_manda_y_desaparece_al_quitar_el_trazo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    plano, plantilla = await _armar(control, escenario)
    propio = await control.post(
        f"{API}/planos/{plano}/trazos",
        json={
            "version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 7, 4 7)",
            "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": presupuesto["a"][(1, "EST-02310")]}],
        },
    )
    assert propio.status_code == 201, propio.text
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
    r = await _rastro(control, escenario)
    f = _una(r, "lo_medido_manda", clave="EST-02310")
    assert (float(f["cantidad"]), f["unidad"], f["parte"]) == (10, "ml", "Cadena CE-1") and _cantidad(r, "EST-02310") == 0
    assert (await control.delete(f"{API}/trazos/{propio.json()['trazo_id']}")).status_code in (200, 204)
    await _sincronizar(control, escenario)
    r = await _rastro(control, escenario)
    assert not _filas(r, "lo_medido_manda") and _cantidad(r, "EST-02310") == 10


async def test_concepto_en_solicitud_unidad_no_admitida_y_sin_concepto(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    plano, plantilla = await _armar(control, escenario)
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
    org = str(escenario.org_id)
    colado = "select ec.id from elemento_concepto ec join concepto c on c.id = ec.concepto_id where ec.org_id = :o and c.clave = :k"

    # El colado del K-1 pasa a una unidad que un castillo no admite.
    fila = (await _sql(colado, o=org, k="EST-02110"))[0]["id"]
    await _sql("update elemento_concepto set unidad = 'm²' where id = :i", i=fila)
    f = _una(await _rastro(control, escenario), "unidad_no_admitida", clave="EST-02110")
    assert (float(f["cantidad"]), f["unidad"], f["parte"]) == (5, "pza", "Castillo K-1")
    await _sql("update elemento_concepto set unidad = 'ml' where id = :i", i=fila)

    # La cadena CE-1 con un concepto en solicitud (sin autorizar).
    cadena = (await _sql(colado, o=org, k="EST-02310"))[0]["id"]
    antes = (await _sql("select concepto_id from elemento_concepto where id = :i", i=cadena))[0]["concepto_id"]
    await _sql("update elemento_concepto set concepto_id = null, estado = 'propuesto', clave_propuesta = 'EJ-999', descripcion = 'Nueva' where id = :i", i=cadena)
    f = _una(await _rastro(control, escenario), "concepto_en_solicitud")
    assert (float(f["cantidad"]), f["unidad"], f["concepto"]["clave"]) == (10, "ml", "EJ-999")
    await _sql("update elemento_concepto set concepto_id = :c, estado = 'autorizado', clave_propuesta = null, descripcion = null where id = :i", i=cadena, c=str(antes))

    # La cadena con un concepto que solo aplica desde el nivel 3: en este muro de planta baja nadie la paga.
    await _sql("update elemento_concepto set nivel_min = 3 where id = :i", i=cadena)
    r = await _rastro(control, escenario)
    filas = [x for x in _filas(r, "sin_concepto") if x["parte"] == "Cadena CE-1"]
    assert len(filas) == 1 and (float(filas[0]["cantidad"]), filas[0]["unidad"]) == (10, "ml") and filas[0]["concepto"] is None
    await _sql("update elemento_concepto set nivel_min = null where id = :i", i=cadena)
    r = await _rastro(control, escenario)
    assert r["sin_sumar"] == [], r["sin_sumar"]


async def test_la_plantilla_no_cabe_el_elemento_no_esta_y_el_castillo_sin_altura(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    plano, plantilla = await _armar(control, escenario)
    alto = await _plantilla_confinada(control, nombre="Arranca arriba", elementos=[{"ref": "K-1", "regla": "separacion", "sep_m": "3", "z_m": "4"}])
    muro = await _muro_con_plantilla(control, plano, alto, nivel=presupuesto["nivel"][1])
    f = _una(await _rastro(control, escenario), "plantilla_no_cabe", trazo_id=muro)
    assert "no cabe en un muro de 3" in f["texto"] and float(f["cantidad"]) == 10

    otro = await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1], wkt="LINESTRING(0 5, 10 5)", en_la_red=True)
    await _sql("update elemento_parametrico set clave = 'CE-X' where org_id = :o and clave = 'CE-1'", o=str(escenario.org_id))
    r = await _rastro(control, escenario)
    f = next(x for x in _filas(r, "elemento_fuera_del_catalogo") if x["trazo_id"] == otro and x["parte"] == "Cadena CE-1")
    assert (float(f["cantidad"]), f["unidad"]) == (10, "ml")
    await _sql("update elemento_parametrico set clave = 'CE-1' where org_id = :o and clave = 'CE-X'", o=str(escenario.org_id))

    # El castillo de la red en un muro sin altura (la API no deja ponerla en cero: se deja así en la base).
    await _sql("""update trazo set muro_partes = '[{"nombre": "Cuerpo", "desde_m": 0, "hasta_m": 0, "rol": "cuerpo"}]' where id = :t""", t=otro)
    f = _una(await _rastro(control, escenario), "castillo_sin_altura", trazo_id=otro)
    assert float(f["cantidad"]) >= 1 and f["unidad"] == "pza"


async def test_el_artefacto_pide_un_castillo_y_en_el_plano_hay_otro(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    plano, _ = await _armar(control, escenario)
    pide_k2 = await _plantilla_confinada(control, nombre="Pide K-2", elementos=[{"ref": "K-2", "regla": "separacion", "sep_m": "3"}])
    await _muro_con_plantilla(control, plano, pide_k2, nivel=presupuesto["nivel"][1], en_la_red=True)
    # D-661: en la red los castillos salen del artefacto: ponen K-2 y el rastro no tiene nada que avisar...
    (a,) = (await _rastro(control, escenario))["artefactos"]
    assert a["avisos"] == []
    # ...hasta que alguien le cambia el tipo a uno en la planta: se suma el que hay y se dice.
    castillos = (await control.get(f"{API}/planos/{plano}/castillos", params={"version_plano": 1})).json()["castillos"]
    assert {c["elemento_ref"] for c in castillos if not c["suprimido"]} == {"K-2"}
    cambio = await control.patch(f"{API}/castillos/{castillos[0]['id']}", json={"elemento_ref": "K-1"})
    assert cambio.status_code == 200, cambio.text
    (a,) = (await _rastro(control, escenario))["artefactos"]
    assert a["avisos"] == ["El artefacto pide K-2 y en el plano hay K-1 en 1 muro: se suma lo que hay en el plano."]
    assert {c["clave"] for c in a["conceptos"]} >= {"EST-02110", "EST-10010"}


async def test_varias_y_ninguna_partida_en_un_elemento_trazado(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Las omisiones de la escritura salen para todas las fuentes: un castillo colocado como elemento, sin nivel."""
    plano, _ = await _armar(control, escenario)
    org = str(escenario.org_id)
    u = (await _sql("select id from unidad where org_id = :o and clave = 'pza'", o=org))[0]["id"]
    madre = (await _sql("insert into concepto (org_id, clave, descripcion) values (:o, 'MAD-K9', 'Castillos') returning id", o=org))[0]["id"]
    hab = (await _sql("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, 'HAB-K9', 'Habilitado', :u) returning id", o=org, u=str(u)))[0]["id"]
    await _sql(
        "insert into explosion (org_id, concepto_id, tipo_hijo, concepto_hijo_id, categoria, cantidad) values (:o, :p, 'concepto', :h, 'matriz', 1)",
        o=org, p=str(madre), h=str(hab),
    )
    k9 = (await control.post(f"{API}/elementos-parametricos", json={"clave": "K-9", "nombre": "Castillo K-9", "tipo": "castillo"})).json()["id"]
    assert (await control.put(f"{API}/elementos-parametricos/{k9}/conceptos/{hab}", json={"unidad": "pza", "toma": {"acero": True}})).status_code == 204
    r = await control.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(1 1)", "enlaces": []})
    assert r.status_code == 201, r.text
    punto = r.json()["trazo_id"]
    assert (await control.put(f"{API}/trazos/{punto}/elemento-parametrico", json={"elemento_id": k9})).status_code == 204

    r = await _rastro(control, escenario)
    f = _una(r, "falta_partida", clave="HAB-K9")
    assert (f["origen"], f["nombre"], float(f["cantidad"]), f["unidad"], f["trazo_id"], f["artefacto"]) == ("elemento", "1 pieza", 1, "pza", punto, None)

    for n in (1, 2):
        await _sql(
            "insert into actividad (org_id, obra_id, concepto_id, nivel_id, cant_base, cant_programada, precio_unitario) values (:o, :ob, :c, :n, 10, 10, 1)",
            o=org, ob=str(escenario.obra_id), c=str(madre), n=presupuesto["nivel"][n],
        )
    f = _una(await _rastro(control, escenario), "varias_partidas", clave="HAB-K9")
    assert "Nivel 1" in f["texto"] and "Nivel 2" in f["texto"] and float(f["cantidad"]) == 1

    async def dice() -> dict[str, Any]:
        (renglon,) = (await control.get(f"{API}/obras/{escenario.obra_id}/donde-cuenta/{punto}")).json()["renglones"]
        return renglon

    renglon = await dice()
    assert renglon["cuenta"] is False and renglon["texto"] == f["texto"]
    await _sql("update trazo set muro_nivel_id = :n where id = :t", n=presupuesto["nivel"][1], t=punto)
    r = await _rastro(control, escenario)
    assert not _filas(r, "varias_partidas") and not _filas(r, "ninguna_partida")
    # Con su nivel entra en la matriz de la actividad de ese nivel: ni «Sin sumar» ni la pieza dicen que falta.
    assert not [f for f in _filas(r, "falta_partida") if f["concepto"]["clave"] == "HAB-K9"] and (await dice())["cuenta"] is True


async def test_importes_solo_para_costos_control_y_super_y_aislamiento(
    control: httpx.AsyncClient,
    escenario: Escenario,
    presupuesto: dict[str, Any],
    contexto_residente: ContextoSesion,
    contexto_supervisor: ContextoSesion,
    contexto_super_intendente: ContextoSesion,
    contexto_ajeno: ContextoSesion,
) -> None:
    plano, plantilla = await _armar(control, escenario)
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
    costos = uuid.uuid4()
    await _sql(
        "insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, 'Costos', :e, 'costos')", i=str(costos), o=str(escenario.org_id), e=f"c-{costos.hex[:8]}@t.mx"
    )
    vistas = {
        "control_obra": None, "costos": ContextoSesion(org_id=escenario.org_id, usuario_id=costos, rol="costos"), "super_intendente": contexto_super_intendente,
        "residente": contexto_residente, "supervisor": contexto_supervisor,
    }
    cantidades = set()
    for rol, ctx in vistas.items():
        cliente = control if ctx is None else _cliente(ctx)
        r = await _rastro(cliente, escenario)
        (a,) = r["artefactos"]
        cantidades.add(tuple((c["clave"], c["cantidad"]) for c in a["conceptos"]))
        importes = [a["importe"], *(c["importe"] for c in a["conceptos"]), *(p["importe"] for c in a["conceptos"] for p in c["partidas"])]
        if rol in ("residente", "supervisor"):
            assert r["importes"] == "ocultos" and set(importes) == {None}, rol
        else:
            assert r["importes"] == "visibles" and None not in importes and float(a["importe"]) == 577.5, rol
        if ctx is not None:
            await cliente.aclose()
    assert len(cantidades) == 1  # el rol solo cambia los importes

    async with _cliente(contexto_ajeno) as ajeno:
        assert (await ajeno.get(f"{API}/obras/{escenario.obra_id}/artefactos/rastro")).status_code == 404
    assert (await control.get(f"{API}/obras/{uuid.uuid4()}/artefactos/rastro")).status_code == 404
    # Una obra de la organización fuera del alcance del residente.
    otra = uuid.uuid4()
    await _sql(
        "insert into obra (id, org_id, cluster_id, prototipo_id, clave) values (:i, :o, :c, :p, 'OBRA 02')",
        i=str(otra), o=str(escenario.org_id), c=str(escenario.cluster_id), p=str(escenario.prototipo_id),
    )
    async with _cliente(contexto_residente) as residente:
        assert (await residente.get(f"{API}/obras/{otra}/artefactos/rastro")).status_code == 404


async def test_m_y_ml_son_la_misma_unidad_la_cadena_de_la_barda_y_la_de_la_cimentacion_se_suman(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """D-661: el catálogo mide BAP-01100 en «m»; la red de cimentación lo escribe en «m» y la cadena CD-1 de un artefacto de barda en «ml». Son la misma unidad: en el mismo nivel
    se suman (antes entraba solo una y la otra se perdía)."""
    org, obra, proto = str(escenario.org_id), str(escenario.obra_id), str(escenario.prototipo_id)
    for clave in ("m", "ml", "m2", "pza"):
        await _sql("insert into unidad (org_id, clave, nombre) values (:o, :u, :u) on conflict (org_id, clave) do nothing", o=org, u=clave)
    u = (await _sql("select id from unidad where org_id = :o and clave = 'm'", o=org))[0]["id"]
    concepto = (await _sql("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, 'BAP-01100', 'Cadena de desplante', :u) returning id", o=org, u=str(u)))[0]["id"]
    assert (await control.post(SEMILLA)).status_code == 200  # CD-1 toma BAP-01100 en ml (un elemento no admite «m»)

    cim, pb = await _plano(control, escenario), await _plano(control, escenario)
    await nivel_de_la_hoja(cim, tipo="cimentacion", cota_piso_m="-0.60")
    nivel = str((await _sql("select n.nivel_id from plano p join nivel_de_obra n on n.id = p.nivel_de_obra_id where p.id = :p", p=cim))[0]["nivel_id"])
    await _sql("update nivel set numero_de_nivel = 1 where id = :n", n=nivel)
    nodo = str(uuid.uuid4())
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave, concepto_id, nivel_id, orden) values (:i, :o, :p, 'concepto', 'BAP', 'BAP', :c, :n, 0)",
        i=nodo, o=org, p=proto, c=str(concepto), n=nivel,
    )
    await _sql(
        "insert into actividad (org_id, obra_id, concepto_id, nivel_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) values (:o, :ob, :c, :n, :nodo, 100, 100, 10)",
        o=org, ob=obra, c=str(concepto), n=nivel, nodo=nodo,
    )

    async def escrito() -> float:
        return float(sum(f["cantidad_medida"] for f in await _sql("select cantidad_medida from actividad_matriz where obra_id = :o and origen = 'elemento'", o=obra)))

    barda = await _plantilla_confinada(control, nombre="Barda con desplante", ubicacion="barda", elementos=[{"ref": "CD-1"}])
    await _muro_con_plantilla(control, pb, barda, nivel=nivel, wkt="LINESTRING(0 0, 6 0)")
    assert await escrito() == 6  # sola, la barda suma sus 6 m

    tramo = await control.post(f"{API}/planos/{cim}/red-de-muros/tramos", json={"version_plano": 1, "desde": {"x": 0, "y": 5}, "hasta": {"x": 10, "y": 5}, "grosor_m": "0.15"})
    assert tramo.status_code == 201, tramo.text
    assert (await control.put(f"{API}/cimentacion/tramos/{tramo.json()['trazo_id']}/tipo", json={"tipo": "cadena_desplante"})).status_code == 200
    await _sincronizar(control, escenario)

    assert await escrito() == 16  # 10 m de la cimentación + 6 ml de la barda
    assert not _filas(await _rastro(control, escenario), "unidad_distinta")


async def test_un_muro_con_artefacto_sin_autorizar_se_conserva_suma_y_lo_dice_el_rastro(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """D-661: trazar exige un artefacto autorizado, pero un muro que ya lo lleva no se toca: sigue sumando y su rastro avisa que ya no está autorizado."""
    plano, plantilla = await _armar(control, escenario, nombre="Confinado que se desautoriza")
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
    (antes,) = (await _rastro(control, escenario))["artefactos"]
    assert not any("no está autorizado" in x for x in antes["avisos"])
    await desautorizar_artefacto(plantilla)
    (despues,) = (await _rastro(control, escenario))["artefactos"]
    assert despues["avisos"][0].startswith("Este artefacto no está autorizado") and despues["por_validar"] is True
    # Lo que sumaba sigue sumando.
    assert {c["clave"]: float(c["cantidad"]) for c in despues["conceptos"]} == {c["clave"]: float(c["cantidad"]) for c in antes["conceptos"]}
