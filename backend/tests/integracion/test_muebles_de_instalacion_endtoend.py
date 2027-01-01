"""Los muebles de instalación completos (I1) por HTTP: cargarlos, validar varios, colocarlos, sus recorridos y los juegos.

Un punto pone agua, drenaje, gas, eléctrica y el aparato, y da lo mismo que las salidas de hoy, en las mismas partidas.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import collections
import os
import time
import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, event

from obractrl.domain.cuantificacion.circuitos_electricos import largo_del_arco
from obractrl.infrastructure.db.sesion import ContextoSesion
from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
    costos,
    residente,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import presupuesto  # noqa: F401
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql
from tests.integracion.test_reiniciar_organizacion import _reiniciar
from tests.integracion.test_zapata_corrida_endtoend import _calibrar, _zona

# Lo que hoy es un WC, un contacto, un centro y una estufa: cada clave con su partida.
CLAVES = (
    "IHD-01040", "IHD-02040", "MSA-01010", "ISN-01040", "ISN-01041", "ISN-01042", "ISN-01043",
    "IEC-01010", "IEC-01011", "IEC-01012", "IEC-02010", "IEC-10040", "IEC-10041", "IEC-10130", "IEC-10150", "IEC-11040", "IEC-11041", "IEC-11130", "IEC-11150",
    "IEC-01210", "IEC-20010", "IGAS-01030", "IGAS-02030", "EQU-02010", "EQU-02020",
)
BASE_CLAVE = {"MUE-WC": "WC1", "SAL-CON": "CON1", "SAL-CEN": "CEN1", "MUE-EST": "EST1"}


class Obra:
    def __init__(self, c: httpx.AsyncClient, e: Escenario, presupuesto: dict[str, Any]) -> None:
        self.c, self.e = c, e
        self.casa = CasaDePartidas(c, e, presupuesto)
        self.plano, self.zona = "", ""
        self.muebles: dict[str, dict[str, Any]] = {}

    async def armar(self, *claves: str) -> Obra:
        await self.casa.arbol(tuple(("PLANTA BAJA", ("INSTALACIONES",), k, "pza") for k in (claves or CLAVES)))
        self.plano, zona = await _zona(self.c, self.e)
        await _calibrar(self.c, self.plano)  # 1 m por unidad
        self.zona = zona["id"]
        return self

    async def cargar(self) -> dict[str, Any]:
        r = await ok(await self.c.post(f"{API}/artefactos/muebles"), 201)
        self.muebles = {a["clave_propuesta"]: a for a in await ok(await self.c.get(f"{API}/artefactos"))}
        return r

    async def validar(self, *propuestas: str, claves: dict[str, str] | None = None) -> httpx.Response:
        claves = claves or {}
        cuerpo = {"artefactos": [{"id": self.muebles[p]["id"], "clave": claves.get(p, p)} for p in propuestas], "aceptar_avisos": True}
        return await self.c.post(f"{API}/artefactos/validaciones", json=cuerpo)

    async def colocar(self, propuesta: str, *puntos: str, **extra: Any) -> list[dict[str, Any]]:
        cuerpo = {"artefacto_id": self.muebles[propuesta]["id"], "version_plano": 1, "instancias": [{"geometria_wkt": p, **extra} for p in puntos]}
        return await ok(await self.c.post(f"{API}/planos/{self.plano}/artefactos", json=cuerpo), 201)

    async def origen(self, servicio: str, punto: str) -> str:
        trazo = await _trazo(self.c, self.plano, punto)
        r = await self.c.post(f"{API}/planos/{self.plano}/origenes-de-instalacion", json={"servicio": servicio, "trazo_id": trazo, "nombre": ""})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def medido(self) -> dict[str, float]:
        """``clave`` → lo medido, solo lo que no está en cero."""
        filas = await ok(await self.c.get(f"{API}/obras/{self.e.obra_id}/cuantificacion"))
        por_nodo = {f["nodo_id"]: f["cantidad_medida"] for f in filas}
        return {
            llave.split("|")[1]: round(float(por_nodo[a]), 3) for llave, a in self.casa.actividad.items() if por_nodo.get(a) not in (None, 0)
        }

    async def recorridos(self) -> dict[str, list[dict[str, Any]]]:
        """``"REC-…"`` → lo que da el cálculo de la zona de cada recorrido: largo, resta y exceso."""
        salida: dict[str, list[dict[str, Any]]] = {}
        for ruta in ("instalaciones-electricas", "instalaciones-hidrosanitarias", "instalaciones-de-gas"):
            calculo = await ok(await self.c.get(f"{API}/zonas-de-losa/{self.zona}/{ruta}/calculo"))
            for i in calculo["instalaciones"]:
                if i["elemento_clave"].startswith("REC-"):
                    c = i["calculo"]
                    salida.setdefault(i["elemento_clave"], []).append(
                        {"largo": i["longitud_m"], "medido": c["medido_m"], "resta": c["resta_m"], "exceso": c["exceso_m"], "trazo": i["trazo_id"], "id": i["id"]}
                    )
        return salida

    async def lineas(self) -> set[str]:
        """Las líneas dibujadas en la hoja: los recorridos no dejan trazos sueltos."""
        filas = await _sql("select id from trazo where plano_id = :p and geometrytype(geometria) = 'LINESTRING'", p=self.plano)
        return {str(f["id"]) for f in filas}


async def _obra(c: httpx.AsyncClient, e: Escenario, presupuesto: dict[str, Any], *claves: str) -> Obra:
    return await Obra(c, e, presupuesto).armar(*claves)


async def _salida(o: Obra, ruta: str, clave: str, punto: str, **cuerpo: Any) -> dict[str, Any]:
    trazo = await _trazo(o.c, o.plano, punto)
    r = await o.c.post(f"{API}/zonas-de-losa/{o.zona}/{ruta}", json={"elemento_clave": clave, "trazo_id": trazo, **cuerpo})
    assert r.status_code == 201, r.text
    return r.json()


# -- Cargar y validar -------------------------------------------------------------------------------------------------------------------------


async def test_cargar_los_muebles_los_da_de_alta_una_sola_vez_por_validar_y_omite_lo_que_no_esta_en_el_catalogo(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await _sql("update concepto set estatus = 'inactivo' where org_id = :o and clave = 'ISN-01041'", o=str(escenario.org_id))
    assert (await residente.post(f"{API}/artefactos/muebles")).status_code == 403
    r = await obra.cargar()
    nombres = {a["nombre"] for a in r["creados"]}
    assert {"WC", "Contacto", "Centro de luz", "Estufa"} <= nombres
    wc = obra.muebles["MUE-WC"]
    assert (wc["familia"], wc["validacion"], wc["clave"], wc["forma"]) == ("Baño", "por_validar", None, "punto")
    drenaje = next(e for e in wc["elementos"] if e["nombre"] == "Drenaje")
    assert [c["clave"] for c in drenaje["conceptos"]] == ["ISN-01040", "ISN-01042", "ISN-01043"]  # el de baja se omite
    # Un elemento sin ninguno se deja fuera y se dice; un mueble sin ningún elemento no se da de alta.
    assert any(x["mueble"] == "Lavamanos" for x in r["omitidos"])
    assert all(x["motivo"] for x in r["omitidos"])
    assert "Lavamanos" not in nombres
    # A un juego al que le falta un mueble no se le arma a medias.
    assert r["juegos_creados"] == 0 and {"Baño completo", "Medio baño"} <= {x["mueble"] for x in r["omitidos"]}
    # Repetir no duplica ni toca lo que alguien cambió; ahora sí caben los que faltaban.
    await ok(await control.put(f"{API}/artefactos/{wc['id']}", json={"nombre": "WC de visitas", "forma": "punto", "elementos": wc["elementos"]}))
    total = len(await ok(await control.get(f"{API}/artefactos")))
    otra = await ok(await costos.post(f"{API}/artefactos/muebles"), 201)
    assert otra["creados"] == [] and otra["juegos_creados"] == 0 and otra["existentes"] == total
    assert len(await ok(await control.get(f"{API}/artefactos"))) == total
    assert {a["nombre"] for a in await ok(await control.get(f"{API}/artefactos"))} >= {"WC de visitas"}


async def test_validar_varios_avisa_una_vez_por_elemento_y_es_todo_o_nada_con_sus_claves(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    wc, contacto = obra.muebles["MUE-WC"], obra.muebles["SAL-CON"]
    revision = await ok(await control.post(f"{API}/artefactos/revisiones", json={"ids": [wc["id"], contacto["id"]]}))
    por_nombre = {x["nombre"]: x for x in revision}
    assert por_nombre["WC"]["avisos"] == []
    await _sql("update actividad set precio_unitario = 0 where obra_id = :o", o=str(escenario.obra_id))
    revision = await ok(await control.post(f"{API}/artefactos/revisiones", json={"ids": [wc["id"], contacto["id"]]}))
    por_nombre = {x["nombre"]: x for x in revision}
    # Ningún concepto tiene precio: un aviso por elemento, no uno por equivalente.
    assert por_nombre["WC"]["clave_propuesta"] == "MUE-WC" and por_nombre["WC"]["bloqueos"] == []
    assert len(por_nombre["WC"]["avisos"]) == 4, por_nombre["WC"]["avisos"]
    # Con que uno de los equivalentes sirva, no se avisa de los demás.
    await _sql("update actividad set precio_unitario = 100 where concepto_id = :c and obra_id = :o", c=obra.casa.ids["ISN-01040"], o=str(escenario.obra_id))
    wc_despues = (await ok(await control.post(f"{API}/artefactos/revisiones", json={"ids": [wc["id"]]})))[0]["avisos"]
    assert not any("ISN-" in a for a in wc_despues), wc_despues

    assert (await obra.validar("MUE-WC", "SAL-CON")).status_code == 200
    estado = {a["id"]: a for a in await ok(await control.get(f"{API}/artefactos"))}
    assert (estado[wc["id"]]["validacion"], estado[wc["id"]]["clave"]) == ("validada", "MUE-WC")
    assert estado[contacto["id"]]["clave"] == "SAL-CON"
    # Una clave repetida o que falta: no se valida ninguno y se dice cuál.
    r = await obra.validar("SAL-CEN", "MUE-EST", claves={"SAL-CEN": "IGUAL", "MUE-EST": "IGUAL"})
    assert r.status_code == 422 and "IGUAL" in r.json()["detail"], r.text
    r = await obra.validar("SAL-CEN", "MUE-EST", claves={"MUE-EST": "mue-wc"})
    assert r.status_code == 422 and "Estufa" in r.json()["detail"], r.text
    r = await obra.validar("SAL-CEN", "MUE-EST", claves={"SAL-CEN": ""})
    assert r.status_code == 422 and "Centro de luz" in r.json()["detail"], r.text
    assert {a["validacion"] for a in await ok(await control.get(f"{API}/artefactos")) if a["clave_propuesta"] in ("SAL-CEN", "MUE-EST")} == {"por_validar"}
    assert (await obra.validar("SAL-CEN")).status_code == 200
    assert (await costos.post(f"{API}/artefactos/validaciones", json={"artefactos": [{"id": wc["id"], "clave": "X"}]})).status_code == 403


# -- Colocar contra las salidas de hoy -------------------------------------------------------------------------------------------------------


async def test_un_wc_da_lo_mismo_que_sus_dos_salidas_en_las_mismas_partidas(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC", "SAL-CON", "SAL-CEN", "MUE-EST")
    hid = await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(1 1)", aparato="wc", con_mueble=True)
    san = await _salida(obra, "instalaciones-hidrosanitarias", "SAL-SAN", "POINT(1.2 1)", aparato="wc")
    hoy = await obra.medido()
    assert hoy == {"IHD-01040": 1, "IHD-02040": 1, "MSA-01010": 1, "ISN-01040": 1}
    for x in (hid, san):
        assert (await control.delete(f"{API}/instalaciones-hidrosanitarias-de-zona/{x['id']}")).status_code in (200, 204)
    assert await obra.medido() == {}
    [wc] = await obra.colocar("MUE-WC", "POINT(1 1)")
    assert await obra.medido() == hoy
    assert (await control.delete(f"{API}/trazos/{wc['trazo_id']}")).status_code in (200, 204)
    assert await obra.medido() == {}

    ele = await _salida(obra, "instalaciones-electricas", "SAL-ELE", "POINT(2 2)", aparato="contacto", tipo="intemperie")
    centro = await _salida(obra, "instalaciones-electricas", "SAL-ELE", "POINT(3 2)", aparato="centro")
    gas = await _salida(obra, "instalaciones-de-gas", "SAL-GAS", "POINT(4 2)", aparato="estufa", con_mueble=True)
    hoy = await obra.medido()
    for ruta, x in (("instalaciones-electricas", ele), ("instalaciones-electricas", centro), ("instalaciones-de-gas", gas)):
        assert (await control.delete(f"{API}/{ruta}-de-zona/{x['id']}")).status_code in (200, 204)
    await obra.colocar("SAL-CON", "POINT(2 2)", tipo="intemperie")
    await obra.colocar("SAL-CEN", "POINT(3 2)")
    await obra.colocar("MUE-EST", "POINT(4 2)")
    medido = await obra.medido()
    assert medido.pop("EQU-02020") == 1  # la campana es lo que el mueble suma a la salida
    assert medido == hoy


# -- Recorridos -----------------------------------------------------------------------------------------------------------------------------


async def _origenes(obra: Obra) -> None:
    for servicio, punto in (("hidraulica", "POINT(10 0)"), ("sanitaria", "POINT(0 10)"), ("gas", "POINT(10 10)"), ("electrica", "POINT(0 0)")):
        await obra.origen(servicio, punto)


def _sin_ids(recorridos: dict[str, list[dict[str, Any]]]) -> dict[str, list[tuple[float, float, float]]]:
    return {k: sorted((round(x["medido"], 3), round(x["resta"], 3), round(x["exceso"], 3)) for x in v) for k, v in recorridos.items()}


async def test_el_recorrido_del_mueble_mide_y_resta_lo_mismo_que_el_de_la_salida(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC", "SAL-CON", "MUE-EST")
    await _origenes(obra)
    salidas = [
        ("instalaciones-hidrosanitarias", await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(20 30)", aparato="wc", con_mueble=True)),
        ("instalaciones-hidrosanitarias", await _salida(obra, "instalaciones-hidrosanitarias", "SAL-SAN", "POINT(20 30)", aparato="wc")),
        ("instalaciones-electricas", await _salida(obra, "instalaciones-electricas", "SAL-ELE", "POINT(12 14)", aparato="contacto", tipo="usb")),
        ("instalaciones-de-gas", await _salida(obra, "instalaciones-de-gas", "SAL-GAS", "POINT(22 24)", aparato="estufa", con_mueble=True)),
    ]
    hoy = _sin_ids(await obra.recorridos())
    assert set(hoy) == {"REC-HID", "REC-SAN", "REC-GAS", "REC-DUC", "REC-CAB"} and all(x[1] > 0 for v in hoy.values() for x in v)
    for ruta, x in salidas:
        assert (await control.delete(f"{API}/{ruta}-de-zona/{x['id']}")).status_code in (200, 204)
    assert await obra.recorridos() == {} and await obra.lineas() == set()

    [wc] = await obra.colocar("MUE-WC", "POINT(20 30)")
    [con] = await obra.colocar("SAL-CON", "POINT(12 14)", tipo="usb")
    [est] = await obra.colocar("MUE-EST", "POINT(22 24)")
    assert (len(wc["recorridos"]), len(con["recorridos"]), len(est["recorridos"])) == (2, 2, 1)
    assert _sin_ids(await obra.recorridos()) == hoy
    for x in (wc, con, est):
        assert (await control.delete(f"{API}/trazos/{x['trazo_id']}")).status_code in (200, 204)
    assert await obra.recorridos() == {} and await obra.lineas() == set() and await obra.medido() == {}


async def test_sin_origen_no_hay_recorrido_y_se_avisa_con_palabras_de_obra_y_al_marcarlo_sale_solo(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("SAL-CON")
    [con] = await obra.colocar("SAL-CON", "POINT(2 3)")
    assert con["recorridos"] == [] and "Falta marcar el centro de carga en esta hoja" in con["aviso_de_recorrido"]
    salida = await _salida(obra, "instalaciones-electricas", "SAL-ELE", "POINT(5 5)", aparato="contacto")
    assert "Falta marcar el centro de carga en esta hoja" in salida["autotrazo"]["aviso"]
    assert (await control.delete(f"{API}/instalaciones-electricas-de-zona/{salida['id']}")).status_code in (200, 204)
    await obra.origen("electrica", "POINT(10 0)")
    r = await obra.recorridos()
    # La eléctrica ya no va con un codo: el ducto y el cable son el mismo arco por la losa hasta el centro de carga (0243).
    arco = pytest.approx(largo_del_arco((2, 3), (10, 0), 1.0), abs=0.01)
    assert {k: [x["largo"] for x in v] for k, v in r.items()} == {"REC-DUC": [arco], "REC-CAB": [arco]}


async def test_mover_ajustar_a_mano_volver_a_trazar_y_rehacer_la_hoja_tambien_alcanzan_al_mueble(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    hid = await obra.origen("hidraulica", "POINT(10 0)")
    await obra.origen("sanitaria", "POINT(0 10)")
    [wc] = await obra.colocar("MUE-WC", "POINT(2 3)")
    largo = lambda r: {k: v[0]["largo"] for k, v in r.items()}  # noqa: E731
    assert largo(await obra.recorridos()) == {"REC-HID": 11.0, "REC-SAN": 9.0}
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [wc["trazo_id"]], "dx": "0", "dy": "-3"})
    assert r.status_code == 200, r.text
    assert largo(await obra.recorridos()) == {"REC-HID": 8.0, "REC-SAN": 12.0}
    # Un origen más cercano: el recorrido se rehace hacia él.
    cercano = await obra.origen("hidraulica", "POINT(3 0)")
    assert largo(await obra.recorridos())["REC-HID"] == 1.0
    assert (await control.delete(f"{API}/origenes-de-instalacion/{cercano}")).status_code == 204
    assert largo(await obra.recorridos())["REC-HID"] == 8.0
    # Ajustado a mano: nadie lo toca hasta «volver a trazar».
    rec = (await obra.recorridos())["REC-HID"][0]
    r = await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[2, 0], [2, 8], [10, 8], [10, 0]]})
    assert r.status_code == 200 and r.json()["trazado"] == "manual", r.text
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [wc["trazo_id"]], "dx": "1", "dy": "0"})
    assert largo(await obra.recorridos())["REC-HID"] == 24.0
    assert (await control.delete(f"{API}/origenes-de-instalacion/{hid}")).status_code == 204
    assert largo(await obra.recorridos())["REC-HID"] == 24.0
    await obra.origen("hidraulica", "POINT(10 0)")
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={})
    assert r.status_code == 200 and r.json()["trazado"] == "auto", r.text
    assert largo(await obra.recorridos())["REC-HID"] == 7.0
    # Quitar el mueble: el automático se va con él y el hecho a mano se queda sin conexión.
    await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[2, 0], [2, 8]]})
    assert (await control.delete(f"{API}/trazos/{wc['trazo_id']}/artefacto")).status_code == 204
    queda = await obra.recorridos()
    assert set(queda) == {"REC-HID"} and queda["REC-HID"][0]["resta"] == 0
    assert await obra.lineas() == {queda["REC-HID"][0]["trazo"]}


async def test_apagar_un_elemento_cambiar_de_tipo_de_equivalente_o_de_version_rehace_sus_recorridos(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC", "SAL-CON")
    await _origenes(obra)
    [wc] = await obra.colocar("MUE-WC", "POINT(20 30)")
    drenaje = next(e for e in obra.muebles["MUE-WC"]["elementos"] if e["nombre"] == "Drenaje")
    await ok(await control.put(f"{API}/artefactos-colocados/{wc['id']}", json={"opciones": {drenaje["uid"]: {"va": False}}}))
    assert set(await obra.recorridos()) == {"REC-HID"} and len(await obra.lineas()) == 1
    await ok(await control.put(f"{API}/artefactos-colocados/{wc['id']}", json={"opciones": {}}))
    assert set(await obra.recorridos()) == {"REC-HID", "REC-SAN"}

    [con] = await obra.colocar("SAL-CON", "POINT(12 14)")
    duplex = (await obra.recorridos())["REC-CAB"][0]
    tuberia = next(e for e in obra.muebles["SAL-CON"]["elementos"] if e["nombre"] == "Tubería")
    ducto = (await obra.recorridos())["REC-DUC"][0]
    largo = next(c["concepto_id"] for c in tuberia["conceptos"] if c["clave"] == "IEC-01012")
    await ok(await control.put(f"{API}/artefactos-colocados/{con['id']}", json={"opciones": {tuberia["uid"]: {"concepto_id": largo}}}))
    otro = (await obra.recorridos())["REC-DUC"][0]
    assert otro["resta"] != ducto["resta"] and otro["id"] == ducto["id"]
    await ok(await control.put(f"{API}/artefactos-colocados/{con['id']}", json={"tipo": "fuerza"}))
    fuerza = (await obra.recorridos())["REC-CAB"][0]
    assert fuerza["resta"] != duplex["resta"] and len((await obra.recorridos())["REC-CAB"]) == 1

    # Versión nueva sin el drenaje: al actualizar, su recorrido se va.
    mueble = obra.muebles["MUE-WC"]
    sin = [e for e in mueble["elementos"] if e["nombre"] != "Drenaje"]
    v2 = await ok(await control.put(f"{API}/artefactos/{mueble['id']}", json={"nombre": "WC", "forma": "punto", "clave": "MUE-WC", "elementos": sin}))
    await ok(await control.post(f"{API}/artefactos/{v2['id']}/validacion", json={"aceptar_avisos": True}))
    await ok(await control.post(f"{API}/obras/{escenario.obra_id}/artefactos/{mueble['raiz_id']}/actualizar"))
    assert "REC-SAN" not in await obra.recorridos()
    assert len(await obra.lineas()) == 4 - 1


async def test_un_residente_pone_mueve_y_borra_un_mueble_con_sus_recorridos_como_control_de_obra(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("SAL-CON")
    await obra.origen("electrica", "POINT(10 0)")
    cuerpo = {"artefacto_id": obra.muebles["SAL-CON"]["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(2 3)"}]}
    [de_control] = await obra.colocar("SAL-CON", "POINT(2 3)")
    esperado = (await obra.medido(), _sin_ids(await obra.recorridos()))
    assert (await control.delete(f"{API}/trazos/{de_control['trazo_id']}")).status_code in (200, 204)
    [con] = await ok(await residente.post(f"{API}/planos/{obra.plano}/artefactos", json=cuerpo), 201)
    assert len(con["recorridos"]) == 2 and (await obra.medido(), _sin_ids(await obra.recorridos())) == esperado
    r = await residente.post(f"{API}/trazos/transformar", json={"trazo_ids": [con["trazo_id"]], "dx": "3", "dy": "0"})
    assert r.status_code == 200, r.text
    assert [x["largo"] for x in (await obra.recorridos())["REC-DUC"]] == [pytest.approx(largo_del_arco((5, 3), (10, 0), 1.0), abs=0.01)]
    # Ajustar una línea a mano sigue siendo de Control de obra, también moviéndola.
    rec = (await obra.recorridos())["REC-DUC"][0]
    r = await residente.post(f"{API}/trazos/transformar", json={"trazo_ids": [rec["trazo"]], "dx": "1", "dy": "0"})
    assert r.status_code == 403 and "Solo Control de obra ajusta un recorrido a mano" in r.json()["detail"], r.text
    r = await residente.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[0, 0], [1, 1]]})
    assert r.status_code == 403, r.text
    assert (await residente.delete(f"{API}/trazos/{con['trazo_id']}")).status_code in (200, 204)
    assert await obra.medido() == {} and await obra.recorridos() == {} and await obra.lineas() == set()


async def test_el_aviso_de_orden_de_la_electrica_mira_los_muebles(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    # La cadena de cerramiento, en una etapa anterior a la de la ranura.
    cadena = await _sql("select id from concepto where org_id = :o and clave = 'EST-02310'", o=str(escenario.org_id))
    obra.casa.ids["EST-02310"] = str(cadena[0]["id"])
    await obra.casa.arbol((("PLANTA BAJA", ("ESTRUCTURA",), "EST-02310", "ml"),))
    await _sql("update etapa_constructiva set orden = 1 where org_id = :o and descripcion = 'ESTRUCTURA'", o=str(escenario.org_id))
    await obra.cargar()
    await obra.validar("SAL-CON")
    await obra.colocar("SAL-CON", "POINT(2 3)")
    calculo = await ok(await control.get(f"{API}/zonas-de-losa/{obra.zona}/instalaciones-electricas/calculo"))
    assert [p["ranura"] for p in calculo["precedencias"]] == ["IEC-02010"], calculo["precedencias"]


# -- Un solo nombre para cada cosa ----------------------------------------------------------------------------------------------------------


async def test_un_punto_que_ya_es_salida_se_dice_con_su_nombre(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    salida = await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(1 1)", aparato="hidroneumatico")
    r = await control.put(f"{API}/trazos/{salida['trazo_id']}/artefacto", json={"artefacto_id": obra.muebles["MUE-WC"]["id"]})
    assert r.status_code == 409 and "Este punto ya es una salida hidráulica de hidroneumático" in r.json()["detail"], r.text


# -- Juegos ----------------------------------------------------------------------------------------------------------------------------------


async def _cuarto(c: httpx.AsyncClient, e: Escenario, plano: str, esquina: tuple[float, float] = (0, 0), ancho: float = 2.5, largo: float = 2.0) -> str:
    x, y = esquina
    wkt = f"POLYGON(({x} {y}, {x + ancho} {y}, {x + ancho} {y + largo}, {x} {y + largo}, {x} {y}))"
    nivel = await _sql("select nivel_de_obra_id from plano where id = :p", p=plano)
    n = await _sql("select nivel_id from nivel_de_obra where id = :i", i=str(nivel[0]["nivel_de_obra_id"]))
    fila = await _sql(
        "insert into espacio (org_id, obra_id, plano_id, nivel_id, nombre, geometria_ejes) "
        "values (:o, :b, :p, :n, :nm, ST_GeomFromText(:w, 0)) returning id",
        o=str(e.org_id), b=str(e.obra_id), p=plano, n=str(n[0]["nivel_id"]), nm=f"Baño {uuid.uuid4().hex[:4]}", w=wkt,
    )
    return str(fila[0]["id"])


JUEGO = ("MUE-WC", "MUE-LAV", "MUE-REG", "MUE-ACB", "SAL-CON", "SAL-APA", "SAL-CEN")


async def test_un_clic_pone_el_bano_entero_dentro_del_cuarto_y_sin_encimarse(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    faltan = ("IHD-01030", "IHD-02030", "MSA-01030", "ISN-01030", "ISN-02030", "IHD-01050", "IHD-02050", "MSA-01021", "ISN-01053", "ISN-02050", "EQU-01040", "IEC-01050", "IEC-02050", "IEC-10010", "IEC-11010")
    await obra.casa.arbol(tuple(("PLANTA BAJA", ("INSTALACIONES",), k, "pza") for k in faltan))
    await obra.cargar()
    cuarto = await _cuarto(control, escenario, obra.plano)
    juegos = {j["nombre"]: j for j in await ok(await control.get(f"{API}/juegos"))}
    assert [p["nombre"] for p in juegos["Baño completo"]["piezas"]] == ["WC", "Lavamanos", "Regadera", "Accesorios de baño", "Contacto", "Apagador", "Centro de luz"]
    cuerpo = {"juego_id": juegos["Baño completo"]["id"], "version_plano": 1, "geometria_wkt": "POINT(0.4 0.4)"}
    # Sin validar no se coloca nada y se dice cuál.
    assert not juegos["Baño completo"]["listo"]
    await obra.validar(*JUEGO[:-1])
    r = await control.post(f"{API}/planos/{obra.plano}/juegos", json=cuerpo)
    assert r.status_code == 422 and "Centro de luz" in r.json()["detail"], r.text
    assert await obra.medido() == {} and await ok(await control.get(f"{API}/planos/{obra.plano}/artefactos")) == []
    await obra.validar("SAL-CEN")
    puesto = await ok(await control.post(f"{API}/planos/{obra.plano}/juegos", json=cuerpo), 201)
    assert [c["nombre"] for c in puesto["colocados"]] == ["WC", "Lavamanos", "Regadera", "Accesorios de baño", "Contacto", "Apagador", "Centro de luz"]
    assert all(c["espacio_id"] == cuarto for c in puesto["colocados"])
    puntos = await _sql("select ST_X(t.geometria) x, ST_Y(t.geometria) y from trazo t join artefacto_colocado a on a.trazo_id = t.id where a.obra_id = :o", o=str(escenario.obra_id))
    xy = [(float(p["x"]), float(p["y"])) for p in puntos]
    assert all(0 < x < 2.5 and 0 < y < 2.0 for x, y in xy)
    assert min(((a - c) ** 2 + (b - d) ** 2) ** 0.5 for i, (a, b) in enumerate(xy) for c, d in xy[i + 1:]) >= 0.3
    medido = await obra.medido()
    assert medido["MSA-01010"] == 1 and medido["EQU-01040"] == 1 and medido["IHD-01050"] == 1

    # «Guardar como juego» conserva el acomodo.
    r = await ok(await control.post(f"{API}/juegos", json={"nombre": "Mi baño", "colocado_ids": [c["id"] for c in puesto["colocados"][:3]]}), 201)
    assert [p["nombre"] for p in r["piezas"]] == ["WC", "Lavamanos", "Regadera"] and r["listo"]
    otro = await _cuarto(control, escenario, obra.plano, (10, 10), 4, 4)
    segundo = await ok(await control.post(f"{API}/planos/{obra.plano}/juegos", json={"juego_id": r["id"], "version_plano": 1, "geometria_wkt": "POINT(12 12)"}), 201)
    assert [c["espacio_id"] for c in segundo["colocados"]] == [otro] * 3
    nuevos = await _sql(
        "select ST_X(t.geometria) x, ST_Y(t.geometria) y, ac.id from trazo t join artefacto_colocado ac on ac.trazo_id = t.id where ac.id = any(cast(:i as uuid[])) order by ac.id",
        i=[c["id"] for c in segundo["colocados"]],
    )
    viejos = await _sql(
        "select ST_X(t.geometria) x, ST_Y(t.geometria) y, ac.id from trazo t join artefacto_colocado ac on ac.trazo_id = t.id where ac.id = any(cast(:i as uuid[])) order by ac.id",
        i=[c["id"] for c in puesto["colocados"][:3]],
    )
    pos = lambda filas, ids: [next((float(f["x"]), float(f["y"])) for f in filas if str(f["id"]) == i) for i in ids]  # noqa: E731
    a = pos(viejos, [c["id"] for c in puesto["colocados"][:3]])
    b = pos(nuevos, [c["id"] for c in segundo["colocados"]])
    for i in (1, 2):
        assert b[i][0] - b[0][0] == pytest.approx(a[i][0] - a[0][0], abs=0.02) and b[i][1] - b[0][1] == pytest.approx(a[i][1] - a[0][1], abs=0.02)
    assert (await control.delete(f"{API}/juegos/{r['id']}")).status_code == 204


async def test_la_suma_no_cambia_lo_guardado_como_salida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await _salida(obra, "instalaciones-electricas", "SAL-ELE", "POINT(1 1)", aparato="contacto")
    antes = await obra.medido()
    await obra.cargar()
    assert await obra.medido() == antes
    assert Decimal(1) == Decimal(str(antes["IEC-01011"]))


async def test_reiniciar_la_organizacion_con_muebles_cargados_y_juegos(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], contexto_control: ContextoSesion
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("SAL-CON")
    await obra.origen("electrica", "POINT(10 0)")
    await obra.colocar("SAL-CON", "POINT(2 3)")
    await ok(await control.post(f"{API}/juegos", json={"nombre": "J", "colocado_ids": [(await ok(await control.get(f"{API}/planos/{obra.plano}/artefactos")))[0]["id"]]}), 201)
    await _reiniciar(contexto_control)
    for tabla in ("artefacto", "juego_de_muebles", "juego_de_muebles_pieza", "recorrido_de_artefacto", "concepto"):
        [fila] = await _sql(f"select count(*) as n from {tabla} where org_id = :o", o=str(escenario.org_id))  # noqa: S608
        assert fila["n"] == 0, tabla


async def test_poner_uno_cuesta_lo_mismo_con_uno_que_con_doscientos_y_cien_no_cuestan_cien(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    # Con sus orígenes, cada mueble trae sus recorridos: lo más caro de poner.
    await obra.origen("hidraulica", "POINT(0 0)")
    await obra.origen("sanitaria", "POINT(12 0)")
    consultas: list[str] = []

    def anota(_c: Any, _cu: Any, sql: str, *_: Any) -> None:
        consultas.append(sql)

    async def contar(puntos: list[str]) -> tuple[int, int, float]:
        event.listen(Engine, "before_cursor_execute", anota)
        try:
            consultas.clear()
            t0 = time.perf_counter()
            await obra.colocar("MUE-WC", *puntos)
            segundos = time.perf_counter() - t0
            if os.environ.get("TOP"):
                for q, n in collections.Counter(" ".join(x.split())[:170] for x in consultas).most_common(16):
                    print(n, q)
            return len(consultas), sum(1 for s in consultas if s.lstrip().lower().startswith(("select", "with"))), segundos
        finally:
            event.remove(Engine, "before_cursor_execute", anota)

    uno = await contar(["POINT(1 1)"])
    cien = await contar([f"POINT({i % 10} {i // 10 + 2})" for i in range(100)])
    await contar([f"POINT({i % 10} {i // 10 + 14})" for i in range(99)])
    con_doscientos = await contar(["POINT(2 30)"])
    print(f"\nconsultas (todas, lecturas, s): con 1 = {uno}; 100 de una vez = {cien}; uno más con 200 = {con_doscientos}")
    assert con_doscientos[0] <= uno[0] + 3
    # Las escrituras crecen con lo que se pone; las lecturas son unas cuantas por recorrido nuevo, lejos de cien veces las de uno.
    assert cien[1] <= uno[1] * 12


# -- Correcciones de la revisión --------------------------------------------------------------------------------------------------------------


async def _linea(trazo: str) -> list[tuple[float, float]]:
    [f] = await _sql(
        "select ST_X(ST_StartPoint(geometria)) x0, ST_Y(ST_StartPoint(geometria)) y0, ST_X(ST_EndPoint(geometria)) x1, ST_Y(ST_EndPoint(geometria)) y1 "
        "from trazo where id = :i",
        i=trazo,
    )
    return [(round(float(f["x0"]), 3), round(float(f["y0"]), 3)), (round(float(f["x1"]), 3), round(float(f["y1"]), 3))]


async def _trazados(obra: Obra) -> dict[str, str]:
    filas = await _sql("select trazo_id, trazado from instalacion_hidrosanitaria_zona where obra_id = :o and elemento_clave like 'REC-%'", o=str(obra.e.obra_id))
    return {str(f["trazo_id"]): f["trazado"] for f in filas}


@pytest.mark.parametrize("quien", ["control", "residente"])
async def test_mover_el_mueble_junto_con_su_tuberia_la_rehace_desde_el_punto(
    quien: str, control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    await obra.origen("hidraulica", "POINT(10 0)")
    await obra.origen("sanitaria", "POINT(0 10)")
    # Cada quien mueve lo suyo: el que mueve es quien lo pone.
    cliente = control if quien == "control" else residente
    cuerpo = {"artefacto_id": obra.muebles["MUE-WC"]["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(2 3)"}]}
    [wc] = await ok(await cliente.post(f"{API}/planos/{obra.plano}/artefactos", json=cuerpo), 201)
    lineas = list(await _trazados(obra))
    pedidos = [wc["trazo_id"], *lineas]
    r = await cliente.post(f"{API}/trazos/transformar", json={"trazo_ids": pedidos, "dx": "5", "dy": "0"})
    assert r.status_code == 200, r.text
    assert sorted(x["trazo_id"] for x in r.json()["trazos"]) == sorted(pedidos)
    assert await _trazados(obra) == dict.fromkeys(lineas, "auto")
    extremos = [await _linea(t) for t in lineas]
    assert sorted(x[0] for x in extremos) == [(7, 3)] * 2 and sorted(x[1] for x in extremos) == [(0, 10), (10, 0)]
    assert (await control.delete(f"{API}/trazos/{wc['trazo_id']}")).status_code in (200, 204)
    assert await obra.lineas() == set() and await obra.medido() == {}


async def test_mover_una_salida_junto_con_su_linea_no_la_mueve_dos_veces(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.origen("hidraulica", "POINT(10 0)")
    salida = await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(4 4)", aparato="wc", con_mueble=True)
    [linea] = list(await _trazados(obra))
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"], linea], "dx": "5", "dy": "0"})
    assert r.status_code == 200, r.text
    assert await _linea(linea) == [(9, 4), (10, 0)] and (await _trazados(obra))[linea] == "auto"


async def test_al_mover_dos_origenes_juntos_cada_mueble_llega_al_suyo_ya_movido(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    for p in ("POINT(10 0)", "POINT(30 0)"):
        await obra.origen("hidraulica", p)
    await obra.colocar("MUE-WC", "POINT(12 3)", "POINT(28 3)")
    origenes = await _sql("select trazo_id from origen_de_instalacion where plano_id = :p", p=obra.plano)
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [str(f["trazo_id"]) for f in origenes], "dx": "0", "dy": "-4"})
    assert r.status_code == 200, r.text
    assert sorted([(await _linea(t))[1] for t in await _trazados(obra)]) == [(10, -4), (30, -4)]


async def test_un_nombre_que_ya_existe_omite_ese_mueble_y_los_demas_entran(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await ok(await control.post(f"{API}/artefactos", json={"nombre": "wc", "forma": "punto"}), 201)
    for vuelta in range(2):
        r = await obra.cargar()
        assert any(o["mueble"] == "WC" and "Ya hay un artefacto llamado" in o["motivo"] for o in r["omitidos"]), r["omitidos"]
        assert bool(r["creados"]) is (vuelta == 0)


async def test_validar_varios_le_pone_su_clave_a_uno_ya_validado_sin_ella(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    uno = obra.muebles["SAL-CON"]["id"]
    await ok(await control.post(f"{API}/artefactos/{uno}/validacion", json={"aceptar_avisos": True}))
    await ok(await obra.validar("SAL-CON", "SAL-CEN"))
    assert (await ok(await control.get(f"{API}/artefactos/{uno}")))["clave"] == "SAL-CON"
    await obra.colocar("SAL-CON", "POINT(1 1)")


async def test_el_giro_del_simbolo_se_conserva_y_cambiarlo_no_rehace_la_obra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    [wc] = await obra.colocar("MUE-WC", "POINT(2 3)", giro_grados="90")
    assert wc["giro_grados"] == 90
    trazo = await _trazo(control, obra.plano, "POINT(4 3)")
    cuerpo = {"artefacto_id": obra.muebles["MUE-WC"]["id"], "giro_grados": "270"}
    assert (await ok(await control.put(f"{API}/trazos/{trazo}/artefacto", json=cuerpo)))["giro_grados"] == 270

    consultas: list[str] = []

    def anota(_c: Any, _cu: Any, sql: str, *_: Any) -> None:
        consultas.append(sql)

    event.listen(Engine, "before_cursor_execute", anota)
    try:
        r = await ok(await control.put(f"{API}/artefactos-colocados/{wc['id']}", json={"giro_grados": "180"}))
    finally:
        event.remove(Engine, "before_cursor_execute", anota)
    assert r["giro_grados"] == 180 and len(consultas) < 25, len(consultas)

    juego = await ok(await control.post(f"{API}/juegos", json={"nombre": "Girado", "colocado_ids": [wc["id"]]}), 201)
    puesto = await ok(await control.post(f"{API}/planos/{obra.plano}/juegos", json={"juego_id": juego["id"], "version_plano": 1, "geometria_wkt": "POINT(8 8)"}), 201)
    assert [c["giro_grados"] for c in puesto["colocados"]] == [180]


async def test_borrar_varios_de_una_vez_es_todo_o_nada_y_recalcula_una_sola_vez(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC", "SAL-CON")
    await obra.origen("hidraulica", "POINT(0 0)")
    await obra.origen("sanitaria", "POINT(20 0)")
    puestos = await obra.colocar("MUE-WC", *[f"POINT({i} 5)" for i in range(1, 11)])
    trazos = [x["trazo_id"] for x in puestos]
    lineas = await obra.lineas()
    antes = (await obra.medido(), lineas)
    # Con las mismas reglas que uno por uno: un residente no borra lo ajeno, y si uno falla no se borra ninguno.
    r = await residente.post(f"{API}/trazos/eliminar", json={"trazo_ids": trazos})
    assert r.status_code == 403, r.text
    r = await control.post(f"{API}/trazos/eliminar", json={"trazo_ids": [*trazos, str(uuid.uuid4())]})
    assert r.status_code == 404, r.text
    assert (await obra.medido(), await obra.lineas()) == antes

    consultas: list[str] = []

    def anota(_c: Any, _cu: Any, sql: str, *_: Any) -> None:
        consultas.append(sql)

    event.listen(Engine, "before_cursor_execute", anota)
    try:
        assert (await control.delete(f"{API}/trazos/{trazos[0]}")).status_code == 200
        una = len(consultas)
        consultas.clear()
        # Con sus líneas en la selección, como al encerrar el baño.
        pedidos = [*trazos[1:], *(await obra.lineas())]
        r = await ok(await control.post(f"{API}/trazos/eliminar", json={"trazo_ids": pedidos}))
        nueve = len(consultas)
    finally:
        event.remove(Engine, "before_cursor_execute", anota)
    assert sorted(r["eliminados"]) == sorted(trazos[1:]) and sorted([*r["eliminados"], *r["con_su_mueble"]]) == sorted(pedidos)
    assert await obra.medido() == {} and await obra.lineas() == set()
    assert nueve < 4 * una, (una, nueve)


async def test_deshacer_un_movimiento_no_nombra_las_lineas_que_se_rehacen(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    await obra.origen("hidraulica", "POINT(10 0)")
    await obra.origen("sanitaria", "POINT(0 10)")
    [wc] = await obra.colocar("MUE-WC", "POINT(2 3)")
    pedidos = [wc["trazo_id"], *await _trazados(obra)]
    # El mueble cae sobre el origen de agua: esa línea se quita.
    r = await ok(await control.post(f"{API}/trazos/transformar", json={"trazo_ids": pedidos, "dx": "8", "dy": "-3"}))
    assert len(await obra.lineas()) == 1
    movidos = [x["trazo_id"] for x in r["trazos"] if not x["rehecho"]]
    assert movidos == [wc["trazo_id"]] and len(r["trazos"]) == 3
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": movidos, "dx": "-8", "dy": "3"})
    assert r.status_code == 200, r.text
    assert sorted([(await _linea(t))[0] for t in await _trazados(obra)]) == [(2, 3), (2, 3)]
