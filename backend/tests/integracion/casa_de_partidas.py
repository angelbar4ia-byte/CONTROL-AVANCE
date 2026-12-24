"""La casa de prueba de «cada cosa en su partida» (A1f): la casa de `casa_de_capas` con los capítulos del presupuesto real de Zafiro Plus, donde la
CANCELERÍA, la CARPINTERÍA, los MUEBLES y los ACABADOS son capítulos propios y la planta la dice la rama («ACABADOS PB»)."""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from tests.integracion.casa_de_capas import API, Casa, ok
from tests.integracion.conftest import Escenario
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _rastro,
    _sincronizar,
    _sql,
)

# (capítulo, ramas, concepto, unidad), copiado del árbol de Zafiro Plus (y «LOSA INCLINADA» de Diamante, para la duda).
RAMAS = (
    ("CANCELERÍA", ("CANCELERÍA PB",), "CAN-01", "pza"), ("CANCELERÍA", ("CANCELERÍA PA",), "CAN-01", "pza"),
    ("CARPINTERÍA", ("CARPINTERÍA PB", "CARPINTERÍA PUERTAS"), "CAR-02020", "pza"),
    ("MUEBLES / ILUMINACIÓN", ("HIDRO-SANITARIOS",), "MSA-01010", "pza"),
    ("CIMENTACION", ("INSTALACIONES ELÉCTRICAS CIM",), "IEC-01010", "pza"),
    ("PLANTA BAJA", ("INSTALACIONES ELÉCTRICAS PB", "ELÉCTRICA LOSA ENTREPISO 3.00"), "IEC-01010", "pza"),
    ("PLANTA BAJA", ("INSTALACIONES ELÉCTRICAS PB", "ELÉCTRICA LOSA ENTREPISO 4.20"), "IEC-01010", "pza"),
    ("PLANTA ALTA", ("INSTALACIONES ELÉCTRICAS PA", "ELÉCTRICA LOSA PA"), "IEC-01010", "pza"),
    ("PLANTA BAJA", ("INSTALACIONES ELÉCTRICAS PB", "ELÉCTRICAS LOSA INCLINADA"), "IEC-01210", "pza"),
    ("PLANTA BAJA", ("INSTALACIONES ELÉCTRICAS PB", "ELÉCTRICA LOSA ENTREPISO 4.20"), "IEC-01210", "pza"),
    ("ACABADOS", ("ACABADOS PB",), "ACA-02010", "m2"), ("ACABADOS", ("ACABADOS PA",), "ACA-02010", "m2"),
    ("ACABADOS", ("ACABADOS PB",), "ACA-02050", "m2"), ("ACABADOS", ("ACABADOS PA",), "ACA-02050", "m2"),
)


class CasaDePartidas(Casa):
    def __init__(self, control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
        super().__init__(control, escenario, presupuesto)
        self.nodo: dict[str, str] = {}
        """``"rama|clave"`` → nodo del árbol."""
        self.actividad: dict[str, str] = {}
        self._elementos: dict[str, str] = {}

    async def preparar_partidas(self) -> None:
        await self.preparar()
        for n, nombre in ((1, "PLANTA BAJA"), (2, "PLANTA ALTA")):
            await _sql(
                "update prototipo_nodo set nombre = :d where prototipo_id = :p and tipo = 'nivel' and nivel_id = :n",
                d=nombre, p=str(self.e.prototipo_id), n=self.presupuesto["nivel"][n],
            )
        await self.arbol(RAMAS)
        self.plantilla = await self.artefacto("Tabique", [], [])

    async def concepto(self, clave: str, unidad: str) -> str:
        org = str(self.e.org_id)
        if clave not in self.ids:
            u = await _sql("select id from unidad where org_id = :o and lower(clave) = :u", o=org, u=unidad)
            if not u:
                u = await _sql("insert into unidad (org_id, clave, nombre) values (:o, :u, :u) returning id", o=org, u=unidad)
            self.ids[clave] = str(uuid.uuid4())
            await _sql("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)", i=self.ids[clave], o=org, k=clave, u=str(u[0]["id"]))
        return self.ids[clave]

    async def arbol(self, filas: tuple[tuple[str, tuple[str, ...], str, str], ...], *, con_actividad: bool = True) -> None:
        """Cuelga las ramas y sus partidas; cada capítulo es un nivel del catálogo."""
        org, proto, obra = str(self.e.org_id), str(self.e.prototipo_id), str(self.e.obra_id)
        raices = {
            r["nombre"]: r for r in await _sql("select id, nombre, nivel_id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel'", p=proto)
        }
        for j, (capitulo, ramas, clave, unidad) in enumerate(filas):
            if capitulo not in raices:
                nivel, raiz = str(uuid.uuid4()), str(uuid.uuid4())
                n = 40 + len(raices)
                await _sql("insert into nivel (id, org_id, clave, descripcion, orden) values (:i, :o, :k, :d, :n)", i=nivel, o=org, k=f"NIV-{n:05}", d=capitulo, n=n)
                await _sql(
                    "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave, nivel_id, orden) values (:i, :o, :p, 'nivel', :d, :k, :n, :x)",
                    i=raiz, o=org, p=proto, d=capitulo, k=f"NIV-{n:05}", n=nivel, x=n,
                )
                raices[capitulo] = {"id": raiz, "nivel_id": nivel}
            padre, etapa = str(raices[capitulo]["id"]), None
            for h, nombre in enumerate(ramas):
                ya = await _sql(
                    "select id, etapa_id from prototipo_nodo where prototipo_id = :p and parent_id = :pa and nombre = :n", p=proto, pa=padre, n=nombre
                )
                if ya:
                    padre, etapa = str(ya[0]["id"]), str(ya[0]["etapa_id"]) if ya[0]["etapa_id"] else etapa
                    continue
                nodo = str(uuid.uuid4())
                if h == 0:
                    etapa = str(uuid.uuid4())
                    await _sql(
                        "insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, :k, :d, 9)",
                        i=etapa, o=org, k=f"ECO-{etapa[:8]}", d=nombre,
                    )
                await _sql(
                    "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, etapa_id, orden) values (:i, :o, :p, :pa, :t, :d, :k, :e, :n)",
                    i=nodo, o=org, p=proto, pa=padre, t="etapa" if h == 0 else "agrupador", d=nombre, k=f"R-{nodo[:8]}", e=etapa if h == 0 else None, n=j,
                )
                padre = nodo
            concepto = await self.concepto(clave, unidad)
            nodo, actividad = str(uuid.uuid4()), str(uuid.uuid4())
            await _sql(
                "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', :k, :k2, :c, :n)",
                i=nodo, o=org, p=proto, pa=padre, k=clave, k2=f"{clave}@{nodo[:6]}", c=concepto, n=j,
            )
            llave = f"{ramas[-1]}|{clave}"
            self.nodo[llave] = nodo
            if not con_actividad:
                continue
            await _sql(
                "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
                "values (:i, :o, :ob, :c, :n, :e, :nodo, 10, 10, 100)",
                i=actividad, o=org, ob=obra, c=concepto, n=str(raices[capitulo]["nivel_id"]), e=etapa, nodo=nodo,
            )
            self.actividad[llave] = actividad

    async def pieza(self, k: str, clave: str, *puntos: tuple[float, float], **guia: Any) -> list[str]:
        """Coloca un elemento por pieza (el que paga ``clave``) en cada punto. Devuelve sus trazos."""
        c = self.c
        if clave not in self._elementos:
            elemento = await ok(
                await c.post(f"{API}/elementos-parametricos", json={"clave": f"EL-{clave}", "nombre": clave, "tipo": "castillo", "parametros": {"alto": round(1.1 + len(self._elementos) / 10, 2)}}),
                201,
            )
            r = await c.put(f"{API}/elementos-parametricos/{elemento['id']}/conceptos/{await self.concepto(clave, 'pza')}", json={"unidad": "pza", "toma": {"concreto": True}})
            assert r.status_code == 204, r.text
            self._elementos[clave] = elemento["id"]
        trazos = []
        for x, y in puntos:
            t = await ok(await c.post(f"{API}/planos/{self.hoja[k]}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": f"POINT({x} {y})", "enlaces": []}), 201)
            r = await c.put(f"{API}/trazos/{t['trazo_id']}/elemento-parametrico", json={"elemento_id": self._elementos[clave], **guia})
            assert r.status_code == 204, r.text
            trazos.append(str(t["trazo_id"]))
        return trazos

    async def bano(self, azulejo: bool = True, *, plantas: tuple[str, ...] = ("pb", "pa")) -> dict[str, str]:
        """Un cuarto de 9 × 5 en cada planta, con el tipo «baño» (piso ACA-02010 y azulejo ACA-02050). Devuelve el espacio de cada planta."""
        c = self.c
        bano = next(t for t in await ok(await c.get(f"{API}/tipos-de-espacio")) if t["clave"] == "bano")
        cuerpo = {x: bano[x] for x in ("nombre", "muro_cara_interior", "muro_cara_exterior", "piso", "plafon", "altura_libre_m")}
        cuerpo |= {"piso_concepto_id": self.ids["ACA-02010"]}
        if azulejo:
            cuerpo |= {"azulejo_concepto_id": self.ids["ACA-02050"], "azulejo_altura_m": "2.10"}
        await ok(await c.put(f"{API}/tipos-de-espacio/{bano['id']}", json=cuerpo))
        espacios: dict[str, str] = {}
        for k in plantas:
            alto = (1, 2) if k == "pb" else (3, 4)
            for i, (a, b) in enumerate((((0, -10), (9, -10)), ((9, -10), (9, -5)), ((9, -5), (0, -5)), ((0, -5), (0, -10)))):
                self.muros[(k, i)] = await self.muro(k, a, b, nivel=alto[0])
            recinto = (await ok(await c.get(f"{API}/planos/{self.hoja[k]}/recintos")))["recintos"][0]
            r = await ok(
                await c.post(f"{API}/planos/{self.hoja[k]}/recintos/confirmar", json={"version_plano": 1, "firma": recinto["firma"], "nombre": f"Baño {k.upper()}", "tipo": "bano"}),
                201,
            )
            espacios[k] = str(r.get("espacio_id") or r.get("id"))
        return espacios

    async def vano(self, k: str, muro: int, tipo: str, concepto: str, posicion: str, *, ancho: str = "0.9") -> str:
        cuerpo = {
            "clave": "V-1" if tipo == "ventana" else "P-1", "tipo": tipo, "ancho_m": ancho, "alto_m": "1.2" if tipo == "ventana" else "2.1",
            "antepecho_m": "0.9" if tipo == "ventana" else "0", "piezas": 1, "posicion_m": posicion, "concepto_id": self.ids[concepto],
        }
        return str((await ok(await self.c.post(f"{API}/trazos/{self.muros[(k, muro)]}/vanos", json=cuerpo), 201))["vano_id"])

    async def puertas_y_ventanas(self) -> dict[str, list[str]]:
        """Una ventana en PB y dos en PA; dos puertas en PB y tres en PA."""
        ventanas = [await self.vano("pb", 0, "ventana", "CAN-01", "4"), await self.vano("pa", 0, "ventana", "CAN-01", "2"), await self.vano("pa", 0, "ventana", "CAN-01", "6")]
        puertas = [
            await self.vano(k, i, "puerta", "CAR-02020", x) for k, i, x in (("pb", 2, "2"), ("pb", 2, "6"), ("pa", 2, "2"), ("pa", 2, "5"), ("pa", 1, "2.5"))
        ]
        return {"puertas": puertas, "ventanas": ventanas}

    async def por_partida(self, *claves: str) -> dict[str, float]:
        """``"rama|clave"`` → lo que mide cada partida de esos conceptos (solo las que no están vacías)."""
        await _sincronizar(self.c, self.e)
        filas = await ok(await self.c.get(f"{API}/obras/{self.e.obra_id}/cuantificacion"))
        medido = {n["nodo_id"]: n["cantidad_medida"] for n in filas}
        return {
            llave: round(float(medido[a]), 3)
            for llave, a in self.actividad.items()
            if llave.split("|")[1] in claves and medido.get(a) not in (None, 0)
        }

    async def sin_sumar(self, *claves: str) -> list[dict[str, Any]]:
        return [f for f in (await _rastro(self.c, self.e))["sin_sumar"] if (f["concepto"] or {}).get("clave") in claves]
