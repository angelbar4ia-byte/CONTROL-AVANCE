"""«Cuánto cuesta un artefacto» por HTTP contra Postgres real: de dónde sale cada precio, qué pasa cuando falta y quién puede verlo (el servidor manda).

Muro de muestra de 6 × 3 m del confinado con K-1 cada 3.00 m y CE-1: mampostería 16.65 m² (18 − 3 castillos), K-1 3 pza y 9 ml, cadena 6 ml.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.infrastructure.db import sesion as sesion_db
from obractrl.infrastructure.db.sesion import ContextoSesion
from tests.integracion import test_presupuesto_por_artefacto_endtoend as presu
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

control, presupuesto = presu.control, presu.presupuesto  # fixtures
_cliente, _plano = presu._cliente, presu._plano

COMPOSICION = "/api/v1/muro-artefacto/composicion"
COSTOS = "/api/v1/muro-plantillas/costos"
PLANTILLA = {
    "nombre": "Confinado de tabique", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": presu.PARTES,
    "elementos": [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
}


async def _admin(*sentencias: tuple[str, dict[str, Any]]) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            for sql, valores in sentencias:
                await c.execute(text(sql), valores)
    finally:
        await motor.dispose()


def _precio_de_obra(actividad: str, precio: str) -> tuple[str, dict[str, Any]]:
    return "update actividad set precio_unitario = :p where id = :a", {"p": Decimal(precio), "a": actividad}


def _cpu(escenario: Escenario, clave: str, precio: str, *, version: int = 1, vigente: bool = True, variante: str | None = None) -> tuple[str, dict[str, Any]]:
    return (
        "insert into cpu (org_id, concepto_id, version, variante, precio_unitario, vigente) select :o, id, :v, :va, :p, :g from concepto where org_id = :o and clave = :k",
        {"o": str(escenario.org_id), "k": clave, "v": version, "va": variante, "p": Decimal(precio), "g": vigente},
    )


@pytest.fixture
async def precios(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> dict[str, Any]:
    """EST-02010: precio de obra 200. EST-10010: la partida en 0, vale el catálogo (50; ni la versión vieja ni la variante). EST-02110: obra 90 (no 100 del
    catálogo). EST-02310: ni obra ni catálogo: sin precio."""
    assert (await control.post(presu.SEMILLA)).status_code in (200, 201)
    a = presupuesto["a"]
    await _admin(
        _precio_de_obra(a["EST-02010"], "200"), _precio_de_obra(a["EST-10010"], "0"), _precio_de_obra(a["EST-02110"], "90"),
        _precio_de_obra(a["EST-02310"], "0"),
        _cpu(escenario, "EST-10010", "1", version=1, vigente=False), _cpu(escenario, "EST-10010", "50", version=2),
        _cpu(escenario, "EST-10010", "999", version=3, variante="alterna"),
        _cpu(escenario, "EST-02010", "150"), _cpu(escenario, "EST-02110", "100"),
    )
    return presupuesto


async def _componer(cliente: httpx.AsyncClient, escenario: Escenario, *, obra: bool = True) -> dict[str, Any]:
    r = await cliente.post(
        COMPOSICION,
        json={"plantilla": PLANTILLA, "largo_m": "6", "altura_m": "3", "nivel": 1, "obra_id": str(escenario.obra_id) if obra else None},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _renglones(c: dict[str, Any]) -> dict[str, tuple[Decimal | None, Decimal | None, str | None]]:
    filas = {c["mamposteria"]["concepto_clave"]: c["mamposteria"]} | {x["clave"]: x for e in c["elementos"] for x in e["conceptos"]}
    return {
        k: (Decimal(v["precio"]) if v["precio"] is not None else None, Decimal(v["importe"]) if v["importe"] is not None else None, v["origen_precio"])
        for k, v in filas.items()
    }


async def test_el_costo_sale_de_la_partida_de_la_obra_y_si_no_del_catalogo_y_lo_que_falta_se_dice(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    c = await _componer(control, escenario)
    assert _renglones(c) == {
        "EST-02010": (Decimal(200), Decimal("3330.00"), "obra"),
        "EST-10010": (Decimal(50), Decimal("150.00"), "catalogo"),
        "EST-02110": (Decimal(90), Decimal("810.00"), "obra"),
        "EST-02310": (None, None, None),
    }
    costo = c["costo"]
    assert (Decimal(costo["total"]), Decimal(costo["costo_m2"]), costo["completo"], costo["sin_precio"], costo["no_admitidos"]) == (
        Decimal("4290.00"), Decimal("238.33"), False, ["EST-02310"], [],
    )


async def test_sin_obra_se_cuesta_con_el_catalogo_y_salen_los_castillos_y_la_cadena(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    c = await _componer(control, escenario, obra=False)
    assert _renglones(c) == {
        "EST-02010": (Decimal(150), Decimal("2497.50"), "catalogo"),
        "EST-10010": (Decimal(50), Decimal("150.00"), "catalogo"),
        "EST-02110": (Decimal(100), Decimal("900.00"), "catalogo"),
        "EST-02310": (None, None, None),
    }
    assert {x["estado"] for e in c["elementos"] for x in e["conceptos"]} == {"sin_obra"}
    assert not any("no cuenta" in a for a in c["avisos"])


async def test_partidas_del_mismo_nivel_con_precios_distintos_usan_el_catalogo_y_lo_avisan(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    await _admin(
        (
            "insert into actividad (org_id, obra_id, concepto_id, nivel_id, etapa_id, cant_base, cant_programada, precio_unitario) "
            "select org_id, obra_id, concepto_id, nivel_id, etapa_id, 1, 1, 300 from actividad where id = :a",
            {"a": precios["a"]["EST-02010"]},
        )
    )
    c = await _componer(control, escenario)
    assert _renglones(c)["EST-02010"] == (Decimal(150), Decimal("2497.50"), "catalogo")
    assert any("EST-02010" in a and "precios distintos" in a for a in c["costo"]["avisos"])


async def test_una_partida_sin_su_concepto_en_el_arbol_cuesta_lo_mismo(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    await _admin(("delete from actividad where id = :a", {"a": precios["a"]["EST-02110"]}), ("delete from prototipo_nodo where nombre = 'EST-02110@1'", {}))
    c = await _componer(control, escenario)
    assert _renglones(c)["EST-02110"] == (Decimal(100), Decimal("900.00"), "catalogo")


@pytest.mark.parametrize(("rol", "ve"), [("control_obra", True), ("costos", True), ("super_intendente", True), ("residente", False), ("supervisor", False)])
async def test_solo_control_costos_y_super_intendente_ven_precios(
    rol: str, ve: bool, control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    usuarios = {
        "control_obra": escenario.control_id, "costos": escenario.control_id, "super_intendente": escenario.superintendente_id,
        "residente": escenario.residente_id, "supervisor": escenario.supervisor_id,
    }
    assert (await control.post(presu.PLANTILLAS, json=PLANTILLA)).status_code == 201
    plano = await _plano(control, escenario, precios)
    async with _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=usuarios[rol], rol=rol)) as cliente:
        c = await _componer(cliente, escenario)
        assert Decimal(c["mamposteria"]["cantidad"]) == Decimal("16.65")  # las cantidades las ven todos
        lista = await cliente.get(COSTOS, params={"plano_id": plano})
        if ve:
            assert c["costo"] is not None and c["mamposteria"]["precio"] is not None
            assert lista.status_code == 200, lista.text
        else:
            assert c["costo"] is None
            assert all(v == (None, None, None) for v in _renglones(c).values())
            assert lista.status_code == 403, lista.text
            assert (await cliente.get(COSTOS)).status_code == 403


async def test_los_costos_de_todos_los_artefactos_salen_de_un_solo_pedido_sin_una_consulta_por_plantilla(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    plano = await _plano(control, escenario, precios)
    assert (await control.post(presu.PLANTILLAS, json=PLANTILLA)).status_code == 201

    async def consultas() -> tuple[int, dict[str, Any]]:
        cuantas = [0]

        def contar(*_: object) -> None:
            cuantas[0] += 1

        motor = sesion_db.crear_engine().sync_engine
        event.listen(motor, "before_cursor_execute", contar)
        try:
            r = await control.get(COSTOS, params={"plano_id": plano})
        finally:
            event.remove(motor, "before_cursor_execute", contar)
        assert r.status_code == 200, r.text
        return cuantas[0], r.json()

    con_una, _ = await consultas()
    for nombre in ("Alto de 4", "Sin elementos"):
        cuerpo = PLANTILLA | ({"nombre": nombre, "altura_m": "4"} if nombre == "Alto de 4" else {"nombre": nombre, "elementos": []})
        assert (await control.post(presu.PLANTILLAS, json=cuerpo)).status_code == 201
    con_tres, d = await consultas()
    assert con_tres == con_una

    assert (Decimal(d["largo_m"]), d["nivel"]) == (Decimal(6), "Planta baja")
    assert len(d["plantillas"]) == 3
    por_m2 = sorted((Decimal(p["altura_m"]), Decimal(p["costo_m2"])) for p in d["plantillas"])
    assert [altura for altura, _ in por_m2] == [Decimal(3), Decimal(3), Decimal(4)] and (Decimal(3), Decimal("238.33")) in por_m2
    # Sin elementos: solo mampostería (18 m² × 200), completa: 200.00 por m².
    (completa,) = [p for p in d["plantillas"] if p["completo"]]
    assert (Decimal(completa["total"]), Decimal(completa["costo_m2"])) == (Decimal("3600.00"), Decimal("200.00"))


async def test_los_costos_sin_hoja_son_del_catalogo_y_una_hoja_ajena_es_404(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    assert (await control.post(presu.PLANTILLAS, json=PLANTILLA | {"elementos": []})).status_code == 201
    r = await control.get(COSTOS)
    assert r.status_code == 200, r.text
    (p,) = r.json()["plantillas"]
    assert (r.json()["nivel"], Decimal(p["costo_m2"])) == (None, Decimal("150.00"))
    assert (await control.get(COSTOS, params={"plano_id": str(uuid.uuid4())})).status_code == 404


async def test_el_extra_del_que_solo_se_sabe_el_destajo_no_pone_precio(
    control: httpx.AsyncClient, escenario: Escenario, precios: dict[str, Any]
) -> None:
    """Su total guardado es el destajo (0217): usarlo daría por completo un costo al que le faltan los materiales."""
    a = precios["a"]
    solo_destajo = "update actividad set extra = true, orden_cambio = 'OC-1', precio_unitario = 7, precio_destajo = 7 where id = :a"
    await _admin((solo_destajo, {"a": a["EST-02310"]}), (solo_destajo, {"a": a["EST-02110"]}))
    c = await _componer(control, escenario)
    renglones = _renglones(c)
    assert renglones["EST-02310"] == (None, None, None)
    assert renglones["EST-02110"] == (Decimal(100), Decimal("900.00"), "catalogo")
    assert c["costo"]["completo"] is False
