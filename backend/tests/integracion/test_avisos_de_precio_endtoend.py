"""Quién se entera de un precio pedido y de su respuesta, contra Postgres real (0228).

Se guarda cada correo que saldría y a quién. Lo que se cuida: que llegue a quien le toca, una sola vez, y que salga sin importar por
dónde entró el precio al catálogo.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from obractrl.application.puertos.notificaciones import Aviso, Correo
from tests.integracion.conftest import Escenario
from tests.integracion.test_catalogo_global_endtoend import _con_rol, _sql
from tests.integracion.test_hojas_de_presupuesto_endtoend import (  # noqa: F401 — `base` es un fixture
    H,
    P,
    _agregar,
    _crear,
    _de,
    _ver,
    base,
)


@pytest.fixture
async def proyectos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "proyectos") as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "costos") as c:
        yield c


@pytest.fixture
async def control(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "control_obra") as c:
        yield c


class Buzon:
    def __init__(self) -> None:
        self.correos: list[Correo] = []

    async def enviar(self, mensaje: Correo | Aviso) -> bool:
        assert isinstance(mensaje, Correo), "nadie tiene un teléfono registrado en estas pruebas"
        self.correos.append(mensaje)
        return True

    def recoger(self) -> list[tuple[str, list[str], str]]:
        """Asunto, roles de quienes lo reciben y texto. Vacía el buzón. El escenario trae otro usuario de Control de obra: `ctrl-…`."""
        salida = [(c.asunto, sorted({p.split("-")[0].replace("ctrl", "control_obra") for p in c.para}), c.texto) for c in self.correos]
        self.correos.clear()
        return salida


@pytest.fixture
def buzon(monkeypatch: pytest.MonkeyPatch) -> Buzon:
    buzon = Buzon()
    for cliente in ("ClienteResend", "ClienteExpoPush"):
        monkeypatch.setattr(f"obractrl.adapters.api.casos_uso.{cliente}", lambda: buzon)
    return buzon


async def _resumen(c: httpx.AsyncClient) -> dict[str, int]:
    r = await c.get(f"{P}/resumen")
    assert r.status_code == 200, r.text
    cuerpo: dict[str, int] = r.json()
    return cuerpo


async def _preparar(c: httpx.AsyncClient, concepto_id: str) -> str:
    r = await c.post(
        f"/api/v1/catalogo-global/{concepto_id}/versiones", json={"motivo": "Lo pidieron", "enviar": True, "precio_unitario": "50", "precio_destajo": "0"}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def test_de_lo_que_falta_sale_un_solo_aviso_y_la_respuesta_le_llega_a_quien_pidio(
    escenario: Escenario, base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient, control: httpx.AsyncClient, buzon: Buzon,  # noqa: F811
) -> None:
    await _sql(
        "insert into usuario (org_id, nombre, email, rol, estatus) values (:o, 'Se fue', :e, 'costos', 'inactivo')",
        o=str(escenario.org_id), e=f"inactivo-{uuid.uuid4().hex[:8]}@test.mx",
    )
    hoja = await _crear(proyectos, presupuesto_id=base["presupuesto"])
    await _agregar(proyectos, hoja, tipo="concepto", concepto_id=base["firme"], cantidad="1")
    for nombre in ("Cisterna", "Portón"):
        await _agregar(proyectos, hoja, tipo="concepto", descripcion=nombre, unidad="pza", cantidad="1")
    # MURO tiene precio y FIRME está dos veces: son tres.
    assert (await _ver(proyectos, hoja))["por_pedir"] == 3
    faltan = f"{H}/{hoja}/solicitudes-de-precio"
    r = await proyectos.post(faltan, json={"nota": "Es para el viernes"})
    assert (r.status_code, r.json()) == (201, {"pedidos": 3})
    [(asunto, para, texto)] = buzon.recoger()
    assert (asunto, para) == ("3 precios pedidos", ["control_obra", "costos"])
    assert "Los pidió proyectos Test, para PRE-0001 · Casa Robles." in texto
    assert "FIRME · FIRME" in texto and "Fuera de catálogo · Cisterna" in texto and texto.count("Es para el viernes") == 1

    # Lo que ya está pedido no se vuelve a pedir ni se vuelve a avisar, de una vez o por renglón.
    assert (await proyectos.post(faltan, json={})).json() == {"pedidos": 0}
    firme = _de(await _ver(proyectos, hoja), "FIRME")["id"]
    assert (await proyectos.post(f"{H}/{hoja}/renglones/{firme}/solicitud-de-precio", json={})).status_code == 201
    assert buzon.recoger() == []
    assert (await _resumen(costos))["pedidos"] == 3

    version = await _preparar(costos, base["firme"])
    [(asunto, para, texto)] = buzon.recoger()
    assert (asunto, para) == ("Precio por autorizar: FIRME", ["control_obra"])
    assert "Lo espera proyectos Test, para PRE-0001 · Casa Robles." in texto
    assert (await _resumen(control)) == {"pedidos": 3, "por_autorizar": 1, "resueltos": 0}

    api = "/api/v1/catalogo-global/versiones"
    assert (await control.post(f"{api}/{version}/devolver", json={"nota": "Falta la malla"})).status_code == 204
    [(asunto, para, texto)] = buzon.recoger()
    assert (asunto, para) == ("Precio devuelto: FIRME", ["costos"]) and "Qué hay que corregir: Falta la malla" in texto

    version = await _preparar(costos, base["firme"])
    buzon.recoger()
    assert (await control.post(f"{api}/{version}/autorizar")).status_code == 204
    [(asunto, para, texto)] = buzon.recoger()
    assert (asunto, para) == ("Ya hay precio: FIRME", ["proyectos"])
    assert "«Actualizar precios»" in texto and "Otros 2 que pediste siguen pendientes." in texto
    assert (await _resumen(proyectos)) == {"pedidos": 2, "por_autorizar": 0, "resueltos": 1}

    # Al tomar el precio ya no hay nada que ver ahí.
    assert (await proyectos.post(f"{H}/{hoja}/precios", json={})).json() == {"cambiados": 2}
    assert (await _resumen(proyectos))["resueltos"] == 0


async def test_lo_que_se_rechaza_dice_por_que_en_el_correo_y_en_la_hoja(
    base: dict[str, str], proyectos: httpx.AsyncClient, costos: httpx.AsyncClient, buzon: Buzon,  # noqa: F811
) -> None:
    hoja = await _crear(proyectos)
    renglon = await _agregar(proyectos, hoja, tipo="concepto", descripcion="Domo", unidad="pza", cantidad="1")
    pedir = f"{H}/{hoja}/renglones/{renglon}/solicitud-de-precio"
    primera = (await proyectos.post(pedir, json={})).json()["id"]
    assert [x[0] for x in buzon.recoger()] == ["Precio pedido: Domo"]
    assert (await costos.post(f"{P}/{primera}/rechazar", json={"respuesta": "Va incluido en la losa"})).status_code == 204
    [(asunto, para, texto)] = buzon.recoger()
    assert (asunto, para) == ("Precio rechazado: Domo", ["proyectos"]) and "Va incluido en la losa" in texto

    vista = await _ver(proyectos, hoja)
    domo = _de(vista, "Domo")
    assert (domo["rechazo"], domo["solicitud_id"], vista["por_pedir"]) == ("Va incluido en la losa", None, 0)
    assert (await _resumen(proyectos))["resueltos"] == 1
    # Se puede volver a pedir, a propósito: ya no dice que se rechazó.
    assert (await proyectos.post(pedir, json={"nota": "No, es aparte"})).status_code == 201
    domo = _de(await _ver(proyectos, hoja), "Domo")
    assert domo["rechazo"] is None and domo["solicitud_id"] is not None
    assert (await _resumen(proyectos)) == {"pedidos": 1, "por_autorizar": 0, "resueltos": 0}


async def test_se_avisa_aunque_el_precio_entre_por_otro_lado_y_no_a_quien_lo_puso(
    base: dict[str, str], proyectos: httpx.AsyncClient, control: httpx.AsyncClient, buzon: Buzon,  # noqa: F811
) -> None:
    pedido: dict[str, Any] = {"concepto_id": base["firme"]}
    assert (await proyectos.post(P, json=pedido)).status_code == 201
    buzon.recoger()
    r = await control.post(f"/api/v1/conceptos/{base['firme']}/cpu", json={"precio_unitario": "60", "precio_destajo": "0"})
    assert r.status_code == 201, r.text
    [(asunto, para, texto)] = buzon.recoger()
    assert (asunto, para) == ("Ya hay precio: FIRME", ["proyectos"]) and "Actualizar precios" not in texto

    # Control de obra lo pide y lo pone: no se escribe a sí mismo.
    otro = await control.post("/api/v1/conceptos", json={"tipo": "concepto", "clave": "ZOCLO", "descripcion": "Zoclo"})
    assert otro.status_code == 201, otro.text
    concepto = otro.json()["id"]
    assert (await control.post(P, json={"concepto_id": concepto})).status_code == 201
    buzon.recoger()
    assert (await control.post(f"/api/v1/conceptos/{concepto}/cpu", json={"precio_unitario": "9", "precio_destajo": "0"})).status_code == 201
    assert buzon.recoger() == []
    assert (await _sql("select count(*) as n from solicitud_precio where concepto_id = :c and avisada_en is null", c=concepto))[0]["n"] == 0
