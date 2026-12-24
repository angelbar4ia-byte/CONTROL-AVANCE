"""La casa de prueba de las capas de acabado (A1e): 13 × 10 m en dos plantas, muros de 0.15 al centro, niveles 1 (+3.00), 2 (+4.20), 3 y 4 (+3.00), con sus
partidas de albañilería y pintura por planta y las de fachada, armada por HTTP como la armaría quien traza."""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    SEMILLA,
    _plantilla_confinada,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _rastro,
    _sincronizar,
    _sql,
)

API = "/api/v1"
CONCEPTOS_DE_ACABADO = (
    "ALB-01010", "ALB-01012", "ALB-01210", "ALB-01212", "ACA-01010", "ACA-01020", "ACA-20011", "ACA-20020", "ACA-03025", "ACA-03047",
    "ACA-30010", "ACA-30011", "ACA-30012", "ACA-30031", "ACA-30032", "ACA-20012", "ACA-05010", "ACA-02050", "ACA-10010", "REV-01",
)
INTERIORES = ["ALB-01010", "ALB-01012", "ACA-01010", "ACA-01020"]
PARTIDAS = (
    (1, "ALBAÑILERÍAS PB", [*INTERIORES, "ALB-01210"]),
    (1, "PINTURA PB", ["ACA-03025"]),
    (2, "ALBAÑILERÍAS PA", INTERIORES),
    (2, "PINTURA PA", ["ACA-03025"]),
    (2, "OBRA GRIS FACHADA", ["ACA-20011", "ACA-20020"]),
    (2, "PINTURA FACHADA", ["ACA-03047"]),
    (3, "ALBAÑILERÍA AZ", ["ALB-01212", "ALB-01010", "ACA-20012"]),
    (3, "PINTURA AZ", ["ACA-03047"]),
)
# Cada muro: de, a y el nivel de la planta baja ('bajo' es el de +3.00, 'alto' el de +4.20; arriba, los que arrancan en ellos).
MUROS = (
    ((0, -10), (9, -10), "bajo"), ((9, -10), (13, -10), "alto"), ((13, -10), (13, 0), "alto"), ((13, 0), (9, 0), "alto"),
    ((9, 0), (0, 0), "bajo"), ((0, 0), (0, -10), "bajo"), ((9, -10), (9, 0), "bajo"), ((0, -5), (9, -5), "bajo"),
)
IZQUIERDA = "POLYGON((0 -10, 9 -10, 9 0, 0 0, 0 -10))"
DERECHA = "POLYGON((9 -10, 13 -10, 13 0, 9 0, 9 -10))"


async def conceptos(escenario: Escenario, claves: tuple[str, ...] = CONCEPTOS_DE_ACABADO) -> dict[str, str]:
    org = str(escenario.org_id)
    unidad = await _sql("select id from unidad where org_id = :o and clave = 'm2'", o=org)
    if not unidad:
        unidad = await _sql("insert into unidad (org_id, clave, nombre) values (:o, 'm2', 'm2') returning id", o=org)
    for clave in claves:
        await _sql(
            "insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) on conflict (org_id, clave) do nothing",
            o=org, k=clave, u=str(unidad[0]["id"]),
        )
    return {f["clave"]: str(f["id"]) for f in await _sql("select id, clave from concepto where org_id = :o", o=org)}


async def partida(escenario: Escenario, presupuesto: dict[str, Any], nivel: int, rama: str, claves: list[str], ids: dict[str, str]) -> str:
    """Una rama del árbol en el capítulo de la planta, con la partida y la actividad de cada concepto. Devuelve la rama."""
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    raiz = await _sql(
        "select id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel' and nivel_id = :n", p=proto, n=presupuesto["nivel"][nivel]
    )
    nodo_rama = str(uuid.uuid4())
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', :k, :k, 9)",
        i=nodo_rama, o=org, p=proto, pa=str(raiz[0]["id"]), k=rama,
    )
    for clave in claves:
        nodo = str(uuid.uuid4())
        await _sql(
            "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', :k, :k, :c, 0)",
            i=nodo, o=org, p=proto, pa=nodo_rama, k=f"{clave} {rama}", c=ids[clave],
        )
        await _sql(
            "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
            "values (:i, :o, :ob, :c, :n, :e, :nodo, 100, 100, 10)",
            i=str(uuid.uuid4()), o=org, ob=obra, c=ids[clave], n=presupuesto["nivel"][nivel], e=presupuesto["etapa"], nodo=nodo,
        )
    return nodo_rama


async def ok(r: httpx.Response, estado: int = 200) -> Any:
    assert r.status_code == estado, r.text
    return r.json()


class Casa:
    def __init__(self, control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
        self.c, self.e, self.presupuesto = control, escenario, presupuesto
        self.ids: dict[str, str] = {}
        self.capas: dict[str, str] = {}
        self.planta: dict[str, str] = {}
        self.hoja: dict[str, str] = {}
        self.nivel: dict[int, str] = {}
        self.muros: dict[tuple[str, int], str] = {}
        self.plantilla = ""

    async def artefacto(self, nombre: str, interior: list[str], fachada: list[str], **cambios: Any) -> str:
        capas = {"interior": [{"capa_id": self.capas[n]} for n in interior], "fachada": [{"capa_id": self.capas[n]} for n in fachada]}
        return await _plantilla_confinada(self.c, nombre=nombre, capas=capas if interior or fachada else None, **cambios)

    async def preparar(self, *, espesor_pb: str = "0.25", espesor_pa: str = "0.12") -> None:
        """El catálogo, las partidas, las capas, las plantas con sus hojas y los niveles 1 a 4 con sus losas."""
        c, e = self.c, self.e
        self.ids = await conceptos(e)
        for n, nombre in ((1, "PLANTA BAJA"), (2, "PLANTA ALTA"), (3, "AZOTEA")):
            await _sql("update nivel set descripcion = :d where id = :i", d=nombre, i=self.presupuesto["nivel"][n])
        for n, rama, claves in PARTIDAS:
            await partida(e, self.presupuesto, n, rama, claves, self.ids)
        await ok(await c.post(SEMILLA))
        await ok(await c.post(f"{API}/semilla-de-capas"))
        self.capas = {x["nombre"]: x["id"] for x in await ok(await c.get(f"{API}/capas-de-acabado"))}
        cota_pa = str(3 + float(espesor_pb))
        plantas = (
            ("pb", 1, {"tipo": "planta", "cota_piso_m": "0", "altura_entrepiso_m": str(3 + float(espesor_pb)), "espesor_losa_m": espesor_pb}),
            ("pa", 2, {"tipo": "planta", "cota_piso_m": cota_pa, "altura_entrepiso_m": str(3 + float(espesor_pa)), "espesor_losa_m": espesor_pa}),
            ("az", 3, {"tipo": "azotea"}),
        )
        for k, n, cuerpo in plantas:
            self.planta[k] = (await ok(await c.put(f"{API}/obras/{e.obra_id}/niveles/{self.presupuesto['nivel'][n]}", json=cuerpo)))["id"]
            self.hoja[k] = str((await c.post(f"{API}/obras/{e.obra_id}/planos", json={"nombre": k.upper(), "archivo_url": "e2e/p.pdf"})).json()["id"])
            await ok(await c.put(f"{API}/planos/{self.hoja[k]}/nivel", json={"nivel_de_obra_id": self.planta[k]}))
        for numero, k, nombre, altura, espesor, arranca, dibujo in (
            (1, "pb", "Losa 3.00", "3.00", espesor_pb, None, IZQUIERDA),
            (2, "pb", "Losa 4.20", "4.20", espesor_pb, None, DERECHA),
            (3, "pa", "Azotea sobre 3.00", "3.00", espesor_pa, 1, IZQUIERDA),
            (4, "pa", "Azotea sobre 4.20", "3.00", espesor_pa, 2, DERECHA),
        ):
            cuerpo = {"planta_id": self.planta[k], "plano_id": self.hoja[k], "nombre": nombre, "altura_libre_m": altura, "espesor_m": espesor}
            if arranca is not None:
                cuerpo["arranca_en_id"] = self.nivel[arranca]
            self.nivel[numero] = (await ok(await c.post(f"{API}/obras/{e.obra_id}/niveles-de-piso-a-techo", json=cuerpo), 201))["id"]
            await self.losa(k, self.nivel[numero], dibujo)
        await ok(await c.post(f"{API}/obras/{e.obra_id}/niveles-de-piso-a-techo", json={"planta_id": self.planta["az"], "plano_id": self.hoja["az"], "nombre": "Azotea"}), 201)

    async def losa(self, k: str, zona: str, wkt: str) -> str:
        t = (await self.c.post(f"{API}/planos/{self.hoja[k]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []})).json()["trazo_id"]
        await ok(await self.c.put(f"{API}/trazos/{t}/losa", json={"zona_id": zona}))
        return str(t)

    async def muro(self, k: str, a: tuple[float, float], b: tuple[float, float], *, nivel: int | None, plantilla: str | None = None) -> str:
        cuerpo: dict[str, Any] = {
            "version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "muro_plantilla_id": plantilla or self.plantilla,
            "desde": {"x": a[0], "y": a[1]}, "hasta": {"x": b[0], "y": b[1]},
        }
        if nivel is not None:
            cuerpo["nivel_piso_techo_id"] = self.nivel[nivel]
        return str((await ok(await self.c.post(f"{API}/planos/{self.hoja[k]}/red-de-muros/tramos", json=cuerpo), 201))["trazo_id"])

    async def levantar(self, *, orden: tuple[int, ...] | None = None, al_reves: bool = False) -> None:
        for k, bajo, alto in (("pb", 1, 2), ("pa", 3, 4)):
            for i in orden or range(len(MUROS)):
                a, b, cual = MUROS[i]
                if al_reves:
                    a, b = b, a
                self.muros[(k, i)] = await self.muro(k, a, b, nivel=bajo if cual == "bajo" else alto)

    async def cantidades(self) -> dict[tuple[str, str], float]:
        """``(concepto, rama)`` → los m² que las capas suman, según el rastro."""
        await _sincronizar(self.c, self.e)
        rastro = await _rastro(self.c, self.e)
        ramas = {
            str(f["id"]): f["rama"]
            for f in await _sql(
                "select a.id, p.nombre as rama from actividad a join prototipo_nodo n on n.id = a.prototipo_nodo_id join prototipo_nodo p on p.id = n.parent_id "
                "where a.obra_id = :o",
                o=str(self.e.obra_id),
            )
        }
        salida: dict[tuple[str, str], float] = {}
        for artefacto in rastro["artefactos"]:
            for x in artefacto["conceptos"]:
                if not x["clave"].startswith(("ALB-", "ACA-")):
                    continue
                for p in x["partidas"]:
                    llave = (x["clave"], ramas.get(str(p["actividad_id"]), "?"))
                    salida[llave] = round(salida.get(llave, 0) + float(p["cantidad"]), 3)
        return salida
