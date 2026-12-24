"""El artefacto general (A2) por HTTP, con el asador, el pergolado, la cisterna y el murete del presupuesto real de Zafiro Plus."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import ContextoSesion, Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    SEMILLA,
    _cliente,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _rastro, _sql

__all__ = ["control", "presupuesto"]

# (clave, unidad, cantidad, precio unitario), por la rama donde está cada uno en el presupuesto de Zafiro Plus.
ESTRUCTURA_ASADOR = (
    ("EST-01151", "m2", "16", "321.45"), ("EST-03020", "pza", "2", "800.59"), ("ACA-09020", "pza", "2", "1799.36"), ("ACA-07060", "pza", "1", "3232.01"),
    ("ACA-07061", "pza", "1", "3346.44"), ("ALB-03021", "m", "9.42", "88.54"),
)
PERGOLA_ASADOR = (("CAR-11030", "pza", "1", "27472.90"),)
PERGOLADO = (
    ("EST-03020", "pza", "3", "800.59"), ("ACA-07040", "pza", "2", "4333.40"), ("ACA-09020", "pza", "1", "1799.36"), ("ALB-03021", "m", "8.58", "88.54"),
    ("CAR-11031", "pza", "1", "52609.80"),
)
ENCOFRADO = (
    ("OBE-01011", "pza", "1", "550.00"), ("OBE-01012", "m2", "5", "421.20"), ("EST-02010", "m2", "10", "387.00"), ("ALB-01010", "m2", "10", "128.22"),
    ("ACA-20010", "m2", "10", "72.64"), ("OBE-01013", "m2", "5", "662.03"), ("OBE-01014", "pza", "1", "1800.00"), ("OBE-01015", "m", "2.4", "101.61"),
)
PREFABRICADA = (("EQU-01011", "pza", "1", "8214.18"),)
FORJADO_DE_MURETE = (("OBE-04010", "pza", "1", "8715.87"),)
INSTALACIONES_MURETE = (("IEC-01070", "sal", "1", "2148.68"),)

PARTIDAS = (
    ("ASADOR", ("ESTRUCTURA / ACABADOS",), ESTRUCTURA_ASADOR),
    ("ASADOR", ("PERGOLA ASADOR",), PERGOLA_ASADOR),
    ("PERGOLADO COCHERA", ("ESTRUCTURA / ACABADO",), PERGOLADO),
    ("OBRAS EXTERIORES", ("ALBANILERIA OE", "ENCOFRADO DE CISTERNA 3000 LTS"), ENCOFRADO),
    ("OBRAS EXTERIORES", ("ALBANILERIA OE",), FORJADO_DE_MURETE),
    ("OBRAS EXTERIORES", ("INSTALACIONES OE", "CISTERNA PREFABRICADA 3000"), PREFABRICADA),
    ("OBRAS EXTERIORES", ("INSTALACIONES OE", "INSTALACIONES MURETE"), INSTALACIONES_MURETE),
)
CONJUNTOS = {
    "Asador": (*ESTRUCTURA_ASADOR, *PERGOLA_ASADOR),
    "Pergolado de cochera": PERGOLADO,
    "Cisterna": (*ENCOFRADO, *PREFABRICADA),
    "Murete de CFE": (*FORJADO_DE_MURETE, *INSTALACIONES_MURETE),
}
RAMA = {"Asador": "ASADOR", "Pergolado de cochera": "PERGOLADO COCHERA", "Cisterna": "OBRAS EXTERIORES", "Murete de CFE": "OBRAS EXTERIORES"}


def _importe(filas: tuple[tuple[str, str, str, str], ...], veces: int = 1) -> Decimal:
    return sum((Decimal(c) * Decimal(p) * veces for _, _, c, p in filas), Decimal(0)).quantize(Decimal("0.01"))


class Obra:
    def __init__(self, c: httpx.AsyncClient, e: Escenario, presupuesto: dict[str, Any]) -> None:
        self.c, self.e = c, e
        self.casa = CasaDePartidas(c, e, presupuesto)
        self.plano = ""

    async def armar(self) -> Obra:
        self.casa.ids = {f["clave"]: str(f["id"]) for f in await _sql("select id, clave from concepto where org_id = :o", o=str(self.e.org_id))}
        for capitulo, ramas, filas in PARTIDAS:
            for clave, unidad, cantidad, precio in filas:
                await self.casa.arbol(((capitulo, ramas, clave, unidad),))
                await _sql(
                    "update actividad set cant_base = :c, cant_programada = :c, precio_unitario = :p where id = :i",
                    c=Decimal(cantidad), p=Decimal(precio), i=self.casa.actividad[f"{ramas[-1]}|{clave}"],
                )
        self.plano = str((await ok(await self.c.post(f"{API}/obras/{self.e.obra_id}/planos", json={"nombre": "Exteriores", "archivo_url": "e2e/x.pdf"}), 201))["id"])
        return self

    async def artefacto(self, nombre: str, *, clave: str | None = None, forma: str = "punto", elementos: list[dict[str, Any]] | None = None, rama: str | None = None) -> dict[str, Any]:
        if elementos is None:
            elementos = [
                {"regla": "por_pieza", "cantidad": c, "conceptos": [{"concepto_id": self.casa.ids[k]}]} for k, _, c, _ in CONJUNTOS[nombre]
            ]
            rama = RAMA[nombre]
        cuerpo = {"nombre": nombre, "forma": forma, "clave": clave or f"ART-{uuid.uuid4().hex[:6]}", "rama": rama, "elementos": elementos}
        a = await ok(await self.c.post(f"{API}/artefactos", json=cuerpo), 201)
        await ok(await self.c.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))
        return a

    async def colocar(self, artefacto: dict[str, Any], *puntos: str) -> list[dict[str, Any]]:
        return await ok(
            await self.c.post(
                f"{API}/planos/{self.plano}/artefactos",
                json={"artefacto_id": artefacto["id"], "version_plano": 1, "instancias": [{"geometria_wkt": p} for p in puntos]},
            ),
            201,
        )

    async def medido(self) -> dict[str, Decimal]:
        """``"rama|clave"`` → lo medido, solo lo que no está en cero."""
        filas = await ok(await self.c.get(f"{API}/obras/{self.e.obra_id}/cuantificacion"))
        por_nodo = {f["nodo_id"]: f["cantidad_medida"] for f in filas}
        return {
            llave: Decimal(str(por_nodo[a])).quantize(Decimal("0.01"))
            for llave, a in self.casa.actividad.items()
            if Decimal(str(por_nodo.get(a) or 0)) != 0
        }

    async def importe_medido(self) -> Decimal:
        medido = await self.medido()
        precios = {
            f"{ramas[-1]}|{k}": Decimal(p) for _, ramas, filas in PARTIDAS for k, _, _, p in filas
        }
        return sum((q * precios[llave] for llave, q in medido.items()), Decimal(0)).quantize(Decimal("0.01"))

    def esperado(self, nombre: str, veces: int = 1) -> dict[str, Decimal]:
        claves = {(k, c) for k, _, c, _ in CONJUNTOS[nombre]}
        salida = {}
        for capitulo, ramas, filas in PARTIDAS:
            if capitulo != RAMA[nombre]:
                continue
            for k, _, c, _ in filas:
                if (k, c) in claves:
                    salida[f"{ramas[-1]}|{k}"] = (Decimal(c) * veces).quantize(Decimal("0.01"))
        return salida


async def _obra(c: httpx.AsyncClient, e: Escenario, presupuesto: dict[str, Any]) -> Obra:
    return await Obra(c, e, presupuesto).armar()


@pytest.mark.parametrize(
    ("nombre", "conceptos", "total"),
    [("Asador", 7, "45228.50"), ("Pergolado de cochera", 5, "66237.40"), ("Cisterna", 9, "22102.79"), ("Murete de CFE", 2, "10864.55")],
)
async def test_un_artefacto_deja_el_presupuesto_de_su_conjunto_dos_dejan_el_doble_y_quitar_lo_regresa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], nombre: str, conceptos: int, total: str
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto(nombre)
    assert len(a["elementos"]) == conceptos and await obra.medido() == {}

    uno = await obra.colocar(a, "POINT(1 1)")
    assert uno[0]["nombre"] == nombre
    assert await obra.medido() == obra.esperado(nombre)
    assert await obra.importe_medido() == Decimal(total) == _importe(CONJUNTOS[nombre])
    assert (await _rastro(control, escenario))["sin_sumar"] == []

    dos = await obra.colocar(a, "POINT(4 4)")
    assert await obra.medido() == obra.esperado(nombre, 2)
    assert await obra.importe_medido() == _importe(CONJUNTOS[nombre], 2)

    for c in (*uno, *dos):
        assert (await control.delete(f"{API}/trazos/{c['trazo_id']}/artefacto")).status_code == 204
    assert await obra.medido() == {}


async def test_desde_la_rama_sale_el_borrador_con_las_cantidades_del_presupuesto(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    ramas = await ok(await control.get(f"{API}/obras/{escenario.obra_id}/ramas-para-artefacto"))
    por_ruta = {" > ".join(r["ruta"]): r for r in ramas}
    assert por_ruta["ASADOR"]["conceptos"] == 7 and Decimal(por_ruta["ASADOR"]["importe"]) == Decimal("45228.50")
    assert Decimal(por_ruta["PERGOLADO COCHERA"]["importe"]) == Decimal("66237.40")
    assert "OBRAS EXTERIORES > INSTALACIONES OE > INSTALACIONES MURETE" not in por_ruta  # un solo concepto no es un conjunto

    a = await ok(await control.post(f"{API}/obras/{escenario.obra_id}/artefactos-desde-rama", json={"rama_id": por_ruta["ASADOR"]["rama_id"]}), 201)
    assert (a["nombre"], a["forma"], a["rama"], a["validacion"], a["clave"]) == ("ASADOR", "punto", "ASADOR", "por_validar", None)
    assert {(e["conceptos"][0]["clave"], Decimal(e["cantidad"])) for e in a["elementos"]} == {(k, Decimal(c)) for k, _, c, _ in CONJUNTOS["Asador"]}
    # Sin validar no se traza (D-661).
    r = await control.post(
        f"{API}/planos/{obra.plano}/artefactos", json={"artefacto_id": a["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(1 1)"}]}
    )
    assert r.status_code == 422, r.text
    await ok(await control.put(f"{API}/artefactos/{a['id']}", json={"nombre": a["nombre"], "forma": "punto", "clave": "ART-ASADOR", "rama": "ASADOR", "elementos": a["elementos"]}))
    await ok(await control.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))
    await obra.colocar(a, "POINT(1 1)")
    assert await obra.importe_medido() == Decimal("45228.50")

    costos = {c["artefacto_id"]: c for c in await ok(await control.get(f"{API}/artefactos/costos", params={"obra_id": str(escenario.obra_id)}))}
    assert Decimal(costos[a["id"]]["costo"]).quantize(Decimal("0.01")) == Decimal("45228.50")
    assert all(e["partida"] for e in costos[a["id"]]["elementos"])
    alcance = await ok(await control.get(f"{API}/artefactos/{a['id']}/alcance", params={"plano_id": obra.plano}))
    assert len(alcance["conceptos"]) == 7 and all(c["cuenta"] for c in alcance["conceptos"])


async def test_quitar_un_elemento_de_uno_y_la_version_nueva(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Murete de CFE", clave="ART-MURETE")
    uno, _ = await obra.colocar(a, "POINT(1 1)", "POINT(3 3)")
    accesorios = next(e for e in a["elementos"] if e["conceptos"][0]["clave"] == "IEC-01070")
    cambiado = await ok(await control.put(f"{API}/artefactos-colocados/{uno['id']}", json={"opciones": {accesorios["uid"]: {"va": False}}}))
    assert list(cambiado["opciones"]) == [accesorios["uid"]] and cambiado["opciones"][accesorios["uid"]]["va"] is False
    assert await obra.medido() == {"ALBANILERIA OE|OBE-04010": Decimal("2.00"), "INSTALACIONES MURETE|IEC-01070": Decimal("1.00")}

    # Editar el validado crea la versión 2; lo puesto conserva la 1 hasta pedir la nueva.
    elementos = [dict(e, cantidad="2") if e["uid"] != accesorios["uid"] else e for e in a["elementos"]]
    nueva = await ok(await control.put(f"{API}/artefactos/{a['id']}", json={"nombre": a["nombre"], "forma": "punto", "rama": a["rama"], "elementos": elementos}))
    assert (nueva["version"], nueva["version_nueva"], nueva["validacion"]) == (2, True, "por_validar")
    assert len(await ok(await control.get(f"{API}/artefactos/{nueva['id']}/versiones"))) == 2
    assert await obra.medido() == {"ALBANILERIA OE|OBE-04010": Decimal("2.00"), "INSTALACIONES MURETE|IEC-01070": Decimal("1.00")}
    await ok(await control.post(f"{API}/artefactos/{nueva['id']}/validacion", json={"aceptar_avisos": True}))
    puestos = await ok(await control.get(f"{API}/planos/{obra.plano}/artefactos"))
    assert {p["version_para_actualizar"] for p in puestos} == {2}
    r = await ok(await control.post(f"{API}/obras/{escenario.obra_id}/artefactos/{a['raiz_id']}/actualizar"))
    assert r == {"actualizados": 2, "version": 2}
    assert await obra.medido() == {"ALBANILERIA OE|OBE-04010": Decimal("4.00"), "INSTALACIONES MURETE|IEC-01070": Decimal("1.00")}
    assert (await control.delete(f"{API}/artefactos/{nueva['id']}")).status_code == 422  # está puesto


async def test_un_trazo_medido_en_una_partida_no_recibe_artefacto_sin_reemplazar_y_al_reemplazar_la_partida_se_recalcula(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Murete de CFE")
    enlazada = obra.casa.actividad["INSTALACIONES MURETE|IEC-01070"]
    t = await ok(
        await control.post(
            f"{API}/planos/{obra.plano}/trazos",
            json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(2 2)", "enlaces": [{"tipo_nodo": "actividad", "actividad_id": enlazada, "medida": "conteo", "factor": "1"}]},
        ),
        201,
    )
    assert await obra.medido() == {"INSTALACIONES MURETE|IEC-01070": Decimal("1.00")}
    ruta = f"{API}/trazos/{t['trazo_id']}/artefacto"
    r = await control.put(ruta, json={"artefacto_id": a["id"]})
    assert r.status_code == 409 and "ya cuenta en «" in r.text, r.text
    assert await obra.medido() == {"INSTALACIONES MURETE|IEC-01070": Decimal("1.00")}

    await ok(await control.put(ruta, json={"artefacto_id": a["id"], "reemplazar": True}))
    assert await obra.medido() == obra.esperado("Murete de CFE")  # una sola vez, no la del enlace además
    assert (await control.delete(ruta)).status_code == 204
    assert await obra.medido() == {}


@pytest.mark.parametrize(
    ("ruta", "geometria", "cuerpo", "forma", "texto"),
    [
        ("instalaciones-electricas", "POINT(2 -2)", {"elemento_clave": "SAL-ELE", "aparato": "contacto"}, "punto", "ya es una salida de contacto"),
        ("instalaciones-electricas", "LINESTRING(1 -2, 5 -2)", {"elemento_clave": "REC-DUC"}, "linea", "ya es un recorrido eléctrico"),
    ],
)
async def test_una_salida_o_un_recorrido_no_reciben_artefacto_ni_al_reves(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], ruta: str, geometria: str, cuerpo: dict[str, str], forma: str, texto: str
) -> None:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    plano, zona = casa.hoja["pb"], casa.nivel[1]
    await ok(await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"}))
    regla = "por_pieza" if forma == "punto" else "por_metro"
    a = await ok(
        await control.post(
            f"{API}/artefactos",
            json={"nombre": "Lámpara", "forma": forma, "clave": "ART-LAMP", "elementos": [{"regla": regla, "cantidad": "1", "conceptos": [{"concepto_id": casa.ids["REV-01"]}]}]},
        ),
        201,
    )
    await ok(await control.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))

    async def trazo() -> str:
        r = await control.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": geometria, "enlaces": []})
        return str((await ok(r, 201))["trazo_id"])

    # Primero la instalación: el artefacto responde 409 y dice qué es, también con «reemplazar».
    ya = await trazo()
    await ok(await control.post(f"{API}/zonas-de-losa/{zona}/{ruta}", json={**cuerpo, "trazo_id": ya}), 201)
    for reemplazar in (False, True):
        r = await control.put(f"{API}/trazos/{ya}/artefacto", json={"artefacto_id": a["id"], "reemplazar": reemplazar})
        assert r.status_code == 409 and texto in r.text, r.text
    # Primero el artefacto: la instalación responde 409, no 500.
    con = await trazo()
    await ok(await control.put(f"{API}/trazos/{con}/artefacto", json={"artefacto_id": a["id"]}))
    r = await control.post(f"{API}/zonas-de-losa/{zona}/{ruta}", json={**cuerpo, "trazo_id": con})
    assert r.status_code == 409 and "lleva un artefacto" in r.text, r.text
    filas = await _sql("select count(*) as n from instalacion_electrica_zona where trazo_id = :t", t=con)
    assert filas[0]["n"] == 0


async def test_colocar_uno_o_cien_hace_las_mismas_consultas_al_sincronizar(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Cisterna")
    consultas = [0]

    def anota(*_: Any) -> None:
        consultas[0] += 1

    async def contar(peticion: Any) -> int:
        event.listen(Engine, "before_cursor_execute", anota)
        try:
            consultas[0] = 0
            r = await peticion()
            assert r.status_code < 300, r.text
            return consultas[0]
        finally:
            event.remove(Engine, "before_cursor_execute", anota)

    async def sincronizar() -> Any:
        return await control.post(f"{API}/obras/{escenario.obra_id}/tomas/sincronizar")

    await obra.colocar(a, "POINT(1 1)")
    con_uno = await contar(sincronizar)
    await obra.colocar(a, *[f"POINT({i % 10} {i // 10 + 2})" for i in range(9)])
    con_diez = await contar(sincronizar)
    await obra.colocar(a, *[f"POINT({i % 10} {i // 10 + 4})" for i in range(90)])
    con_cien = await contar(sincronizar)
    print(f"consultas al sincronizar: 1 colocado = {con_uno}, 10 = {con_diez}, 100 = {con_cien}")
    assert con_uno == con_diez == con_cien
    assert await obra.medido() == obra.esperado("Cisterna", 100)


async def test_quien_edita_quien_valida_la_clave_y_la_otra_organizacion(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], contexto_residente: ContextoSesion, contexto_ajeno: ContextoSesion
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Asador", clave="ART-UNICA")
    costos = ContextoSesion(org_id=escenario.org_id, usuario_id=escenario.control_id, rol="costos")
    cuerpo = {"nombre": "Otro", "forma": "punto", "elementos": [{"regla": "por_pieza", "cantidad": "1", "conceptos": [{"concepto_id": obra.casa.ids["EST-03020"]}]}]}
    async with _cliente(contexto_residente) as residente:
        assert (await residente.post(f"{API}/artefactos", json=cuerpo)).status_code == 403
        assert (await residente.delete(f"{API}/artefactos/{a['id']}")).status_code == 403
    async with _cliente(costos) as de_costos:
        b = await ok(await de_costos.post(f"{API}/artefactos", json=cuerpo), 201)
        assert (await de_costos.post(f"{API}/artefactos/{b['id']}/validacion", json={"aceptar_avisos": True})).status_code == 403
        assert (await de_costos.post(f"{API}/artefactos", json={**cuerpo, "nombre": "Con clave", "clave": "ART-X"})).status_code in (403, 422)
    async with _cliente(contexto_ajeno) as ajeno:
        assert (await ajeno.get(f"{API}/artefactos/{a['id']}")).status_code == 404
        assert await ok(await ajeno.get(f"{API}/artefactos")) == []
        r = await ajeno.post(f"{API}/planos/{obra.plano}/artefactos", json={"artefacto_id": a["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(1 1)"}]})
        assert r.status_code == 404, r.text
    # La clave es única entre artefactos generales y de muro, en las dos direcciones.
    r = await control.post(f"{API}/artefactos", json={**cuerpo, "nombre": "Repetida", "clave": "art-unica"})
    assert r.status_code == 422 and "clave" in r.text, r.text
    await ok(await control.post(SEMILLA))
    muro = await control.post(f"{API}/muro-plantillas", json={"nombre": "Muro", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "clave": "ART-UNICA"})
    assert muro.status_code == 422 and "clave" in muro.text, muro.text


async def test_en_linea_en_area_y_en_una_puerta_mide_con_el_trazo_y_sigue_al_hueco_y_a_la_escala(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    concreto = obra.casa.ids
    await ok(await control.put(f"{API}/planos/{obra.plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"}))

    async def general(nombre: str, forma: str, *elementos: dict[str, Any]) -> dict[str, Any]:
        return await obra.artefacto(nombre, forma=forma, rama="OBRAS EXTERIORES", elementos=list(elementos))

    def de(clave: str, regla: str, cantidad: str = "1", **mas: Any) -> dict[str, Any]:
        return {"regla": regla, "cantidad": cantidad, "conceptos": [{"concepto_id": concreto[clave]}], **mas}

    linea = await general("Boquilla", "linea", de("OBE-01015", "por_metro"), de("OBE-01014", "uno_cada", cada_m="2", con_extremos=True))
    area = await general("Firme", "area", de("OBE-01012", "por_m2"), de("OBE-01015", "por_metro_de_perimetro"))
    puntos = await obra.colocar(linea, "LINESTRING(0 0, 10 0)")
    piso = (await obra.colocar(area, "POLYGON((0 1, 3 1, 3 3, 0 3, 0 1))"))[0]["trazo_id"]
    rama = "ENCOFRADO DE CISTERNA 3000 LTS|"
    assert await obra.medido() == {rama + "OBE-01012": Decimal("6.00"), rama + "OBE-01014": Decimal("6.00"), rama + "OBE-01015": Decimal("20.00")}

    # Un hueco resta del área y suma a su perímetro; al quitarlo, regresa.
    hueco = await ok(
        await control.post(f"{API}/trazos/{piso}/huecos", json={"geometria_wkt": "POLYGON((1 1.5, 2 1.5, 2 2.5, 1 2.5, 1 1.5))"}), 201
    )
    con_hueco = await obra.medido()
    assert (con_hueco[rama + "OBE-01012"], con_hueco[rama + "OBE-01015"]) == (Decimal("5.00"), Decimal("24.00"))
    await ok(await control.delete(f"{API}/trazos/{piso}/huecos/{hueco['hueco_id']}"))
    assert (await obra.medido())[rama + "OBE-01012"] == Decimal("6.00")

    # La escala cambia: lo medido la sigue en la misma petición.
    await ok(await control.put(f"{API}/planos/{obra.plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "8"}))
    assert await obra.medido() == {rama + "OBE-01012": Decimal("24.00"), rama + "OBE-01014": Decimal("11.00"), rama + "OBE-01015": Decimal("40.00")}
    assert (await control.delete(f"{API}/trazos/{puntos[0]['trazo_id']}/artefacto")).status_code == 204
    assert await obra.medido() == {rama + "OBE-01012": Decimal("24.00"), rama + "OBE-01015": Decimal("20.00")}

    # La geometría no es la de su forma, o el artefacto va en una puerta.
    for forma_mala, geometria in ((linea, "POINT(1 1)"), (area, "LINESTRING(0 0, 1 1)")):
        r = await control.post(
            f"{API}/planos/{obra.plano}/artefactos", json={"artefacto_id": forma_mala["id"], "version_plano": 1, "instancias": [{"geometria_wkt": geometria}]}
        )
        assert r.status_code == 422 and "se traza con" in r.text, r.text


async def test_lo_que_da_la_cantidad_del_prototipo_no_se_quita_al_poner_un_artefacto(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Murete de CFE")
    nodo = obra.casa.nodo["INSTALACIONES MURETE|IEC-01070"]
    t = await ok(
        await control.post(
            f"{API}/planos/{obra.plano}/trazos",
            json={
                "version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(2 2)",
                "enlaces": [{"tipo_nodo": "prototipo_nodo", "prototipo_nodo_id": nodo, "medida": "conteo", "factor": "1"}],
            },
        ),
        201,
    )
    r = await control.put(f"{API}/trazos/{t['trazo_id']}/artefacto", json={"artefacto_id": a["id"], "reemplazar": True})
    assert r.status_code == 409 and "prototipo" in r.text, r.text
    assert await _sql("select count(*) as n from enlace_cuantificacion where trazo_id = :t and vigente", t=t["trazo_id"]) == [{"n": 1}]


async def test_en_una_puerta_o_ventana_mide_el_ancho_y_se_va_con_ella(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.bano(azulejo=False, plantas=("pb",))
    ventana = await casa.vano("pb", 0, "ventana", "CAN-01", "4")
    a = await ok(
        await control.post(
            f"{API}/artefactos",
            json={"nombre": "Cortina", "forma": "vano", "clave": "ART-CORT", "elementos": [{"regla": "por_metro_de_ancho", "cantidad": "2", "conceptos": [{"concepto_id": casa.ids["REV-01"]}]}]},
        ),
        201,
    )
    await ok(await control.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))
    puesto = await ok(await control.put(f"{API}/vanos/{ventana}/artefacto", json={"artefacto_id": a["id"]}))
    assert puesto["vano_id"] == ventana and puesto["en_trazo"] == casa.muros[("pb", 0)]

    async def del_artefacto() -> float:
        r = await _rastro(control, escenario)
        filas = [f for seccion in ("partidas", "sin_sumar") for f in r.get(seccion, []) if "Cortina" in str(f)]
        return len(filas)

    assert await del_artefacto() > 0
    await ok(await control.delete(f"{API}/vanos/{ventana}"))
    assert await del_artefacto() == 0
    assert await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/artefactos")) == []


async def test_colocar_cien_de_una_vez_no_hace_mas_consultas_que_colocar_uno_y_dice_cual_esta_mal(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Cisterna")
    await obra.colocar(a, "POINT(1 1)")
    consultas = [0]

    def anota(*_: Any) -> None:
        consultas[0] += 1

    async def contar(puntos: list[str]) -> int:
        event.listen(Engine, "before_cursor_execute", anota)
        try:
            consultas[0] = 0
            await obra.colocar(a, *puntos)
            return consultas[0]
        finally:
            event.remove(Engine, "before_cursor_execute", anota)

    uno = await contar(["POINT(2 2)"])
    cien = await contar([f"POINT({i % 10} {i // 10 + 3})" for i in range(100)])
    print(f"consultas al colocar: 1 = {uno}, 100 = {cien}")
    assert cien <= uno + 10

    for mala, por_que in (("POINT EMPTY", "vacía"), ("esto no es", "WKT"), ("LINESTRING(0 0, 1 1)", "se traza")):
        r = await control.post(
            f"{API}/planos/{obra.plano}/artefactos",
            json={"artefacto_id": a["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(1 20)"}, {"geometria_wkt": mala}]},
        )
        assert r.status_code == 422, r.text
        assert "Instancia 2:" in r.text and por_que in r.text, r.text
    assert await obra.medido() == obra.esperado("Cisterna", 102)


async def test_al_deshacer_un_borrado_vuelve_la_version_que_tenia(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    obra = await _obra(control, escenario, presupuesto)
    v1 = await obra.artefacto("Asador")
    puesto = (await obra.colocar(v1, "POINT(1 1)"))[0]
    cambiado = {
        "nombre": "Asador", "forma": "punto", "clave": v1["clave"], "rama": v1["rama"],
        "elementos": [{"uid": e["uid"], "nombre": e["nombre"], "regla": e["regla"], "cantidad": "1", "conceptos": [{"concepto_id": e["conceptos"][0]["concepto_id"]}]} for e in v1["elementos"]],
    }
    v2 = await ok(await control.put(f"{API}/artefactos/{v1['id']}", json=cambiado))
    await ok(await control.post(f"{API}/artefactos/{v2['id']}/validacion", json={"aceptar_avisos": True}))
    assert (await control.delete(f"{API}/trazos/{puesto['trazo_id']}")).status_code < 300
    assert await obra.medido() == {}

    cuerpo = {"artefacto_id": v1["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(1 1)"}]}
    assert (await control.post(f"{API}/planos/{obra.plano}/artefactos", json=cuerpo)).status_code == 422
    vuelto = (await ok(await control.post(f"{API}/planos/{obra.plano}/artefactos", json={**cuerpo, "restaurar": True}), 201))[0]
    assert vuelto["version"] == 1
    assert await obra.medido() == obra.esperado("Asador")

    # Restaurar no abre la puerta a lo que nunca se pudo trazar.
    sin_validar = await ok(await control.put(f"{API}/artefactos/{v2['id']}", json={**cambiado, "nombre": "Asador nuevo"}))
    r = await control.post(f"{API}/planos/{obra.plano}/artefactos", json={**cuerpo, "artefacto_id": sin_validar["id"], "restaurar": True})
    assert r.status_code == 422, r.text


async def test_el_costo_dice_lo_que_el_presupuesto_trae_en_cada_partida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    obra = await _obra(control, escenario, presupuesto)
    a = await obra.artefacto("Asador")
    costos = await ok(await control.get(f"{API}/artefactos/costos?obra_id={escenario.obra_id}"))
    elementos = next(c for c in costos if c["artefacto_id"] == a["id"])["elementos"]
    por_partida = {e["partida_id"]: Decimal(e["presupuestado"]) for e in elementos}
    assert sum(por_partida.values()) == sum(Decimal(e["importe"]) for e in elementos) == _importe(CONJUNTOS["Asador"])


async def test_una_ventana_no_cuenta_dos_veces_la_pieza_que_ya_cuenta_su_tipo(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.arbol((("CANCELERÍA", ("CANCELERÍA PB",), "BOQ-01", "m"),))
    await casa.bano(azulejo=False, plantas=("pb",))
    ventana = await casa.vano("pb", 0, "ventana", "CAN-01", "4")
    muro = casa.muros[("pb", 0)]
    tipo = next(v for v in await ok(await control.get(f"{API}/vanos-version?tipo=ventana")))
    version = tipo["id"]
    await ok(await control.patch(f"{API}/vanos-version/{version}", json={"concepto_id": casa.ids["CAN-01"]}))
    await ok(await control.patch(f"{API}/vanos/{ventana}/tipo", json={"version_id": version}))
    puesta = (await ok(await control.get(f"{API}/trazos/{muro}/vanos")))[0]
    perimetro = (2 * (Decimal(str(puesta["ancho_m"])) + Decimal(str(puesta["alto_m"])))).quantize(Decimal("0.01"))

    async def medido(clave: str) -> Decimal:
        filas = await ok(await control.get(f"{API}/obras/{escenario.obra_id}/cuantificacion"))
        por_nodo = {f["nodo_id"]: Decimal(str(f["cantidad_medida"] or 0)) for f in filas}
        return sum((por_nodo.get(a, Decimal(0)) for llave, a in casa.actividad.items() if llave.endswith(f"|{clave}")), Decimal(0)).quantize(Decimal("0.01"))

    antes = await medido("BOQ-01")
    assert await medido("CAN-01") == Decimal("1.00")
    a = await ok(
        await control.post(
            f"{API}/artefactos",
            json={
                "nombre": "Ventana armada", "forma": "vano", "clave": "ART-VEN",
                "elementos": [
                    {"regla": "por_pieza", "cantidad": "1", "conceptos": [{"concepto_id": casa.ids["CAN-01"]}]},
                    {"regla": "por_metro_de_perimetro", "cantidad": "1", "conceptos": [{"concepto_id": casa.ids["BOQ-01"]}]},
                ],
            },
        ),
        201,
    )
    await ok(await control.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))
    puesto = await ok(await control.put(f"{API}/vanos/{ventana}/artefacto", json={"artefacto_id": a["id"]}))
    pieza = next(e["uid"] for e in a["elementos"] if e["conceptos"][0]["clave"] == "CAN-01")
    assert puesto["ya_contados"] == {pieza: "ya lo cuenta la ventana"}
    assert await medido("CAN-01") == Decimal("1.00")
    assert await medido("BOQ-01") - antes == perimetro  # la boquilla, con el perímetro de la ventana

    # El tipo deja de contarla: al recalcular vuelve a contar, ahora por el artefacto.
    await ok(await control.patch(f"{API}/vanos-version/{version}", json={"concepto_id": None}))
    assert await medido("CAN-01") == Decimal("1.00")
    assert (await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/artefactos")))[0]["ya_contados"] == {}
    assert await medido("BOQ-01") - antes == perimetro
    assert (await control.delete(f"{API}/vanos/{ventana}/artefacto")).status_code == 204
    assert await medido("CAN-01") == Decimal("0.00")
