"""Las láminas de instalaciones de una hoja (HID, SAN): las salidas y los muebles que tiene, los recorridos con lo que mide cada uno (el `medido_m`
de su cálculo: lo dibujado más sus subidas, sin restar lo que ya traen las salidas, que es cuenta de cobro) y las líneas principales con los metros de
sus tramos. Aquí no se vuelve a medir: se agrupa y se dice por dónde dibujar. De la eléctrica solo van sus salidas: sus ductos llegan con los circuitos."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.aportes_de_artefactos import (
    largo_del_tramo,
    por_linea,
)
from obractrl.domain.cuantificacion import instalacion_electrica as ele
from obractrl.domain.cuantificacion import instalacion_hidrosanitaria as hid
from obractrl.domain.cuantificacion.laminas_instalaciones import (
    Segmento,
    juntar_tramos,
    solo_para,
    suma,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["instalaciones_de_la_hoja"]

_AL_MUEBLE_M = 0.3
# Casi todos los muebles llevan agua fría: va antes que la caliente para que quede sobre el eje, donde nacen sus ramales.
_CLASES = ("af", "dr", "ac", "ch", "td")
_TOLERANCIA_M = 0.02
_SERVICIOS = ("electrica", "hidraulica", "sanitaria")
_MOTIVO = {
    "electrica": "No hay salidas eléctricas ni ductos en esta hoja",
    "hidraulica": "No hay muebles de agua ni tubería de agua en esta hoja",
    "sanitaria": "No hay desagües ni drenaje en esta hoja",
}
_PREFIJO = {"IEC": "electrica", "IHD": "hidraulica", "ISN": "sanitaria", "IGA": "gas"}
_DE_LA_SALIDA = {"SAL-ELE": "electrica", "SAL-HID": "hidraulica", "SAL-SAN": "sanitaria", "SAL-GAS": "gas"}
_DEL_RECORRIDO = {"REC-HID": "hidraulica", "REC-SAN": "sanitaria", "REC-GAS": "gas"}
"""Los recorridos que se miden para una lámina. Los eléctricos no: sus metros salen con los circuitos."""
_DEL_SIMBOLO = {
    "CON": "electrica", "APA": "electrica", "CEN": "electrica", "ARB": "electrica", "SPO": "electrica", "SPE": "electrica", "TV": "electrica",
    "TVA": "electrica", "VYD": "electrica", "TIM": "electrica", "ZUM": "electrica", "ACO": "electrica", "CDC": "electrica", "LLN": "hidraulica",
    "BAP": "hidraulica", "COL": "sanitaria", "COLJ": "sanitaria", "RES": "sanitaria", "BAN": "sanitaria",
}
"""A qué instalación pertenece un artefacto sin conceptos que lo digan."""
_ORIGEN = {"electrica": "E", "hidraulica": "A", "sanitaria": "D"}


def _diametro(d: str) -> float:
    n, _, q = d.partition("/")
    return float(n) / float(q or 1)


def _cuantos(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


async def instalaciones_de_la_hoja(
    *, obra_id: UUID, plano_id: UUID, m: float, trazos_de_la_hoja: Sequence[dict[str, Any]], zonas: Any, electricas: Any, hidrosanitarias: Any, gas: Any,
    muebles: Any, repo_muebles: Any, artefactos: Any, origenes: Any,
) -> dict[str, Any]:
    puntos_de = {str(t["trazo_id"]): t["puntos"] for t in trazos_de_la_hoja}
    pendiente = {str(t["trazo_id"]) for t in trazos_de_la_hoja if t.get("pendiente_pct") not in (None, "", "0", "0.00")}

    # ── Lo que mide cada salida y cada recorrido de las zonas de la hoja ─────────────────────────────
    recorridos: list[dict[str, Any]] = []
    sueltas: list[dict[str, Any]] = []
    hay_gas = False
    sin_medir: dict[str, int] = {}
    for zona in await zonas.zonas_de_la_obra(obra_id):
        if str(zona["plano_id"]) != str(plano_id):
            continue
        zona_id = UUID(str(zona["id"]))
        for gestor in (electricas, hidrosanitarias):
            try:
                filas, calculados = await gestor.medido(zona_id)
            except ErrorDeCuantificacion:
                continue
            for f, c in zip(filas, calculados, strict=True):
                clave = str(f["elemento_clave"])
                if clave in _DE_LA_SALIDA:
                    sueltas.append(f)
                    continue
                servicio = _DEL_RECORRIDO.get(clave)
                if servicio is None:
                    continue
                r = c["calculo"]
                if r is None or str(f["trazo_id"]) not in puntos_de:
                    sin_medir[servicio] = sin_medir.get(servicio, 0) + 1
                    continue
                recorridos.append(
                    {
                        "servicio": servicio, "trazo": str(f["trazo_id"]), "medido": Decimal(str(round(r["medido_m"], 6))), "material": r["material"]["nombre"],
                        "material_clave": r["material"]["clave"], "diametro": str(r["parametros"]["diametro"]),
                        "caliente": r["parametros"].get("servicio_de_agua") == "caliente", "automatico": f.get("trazado") == "auto",
                        "llega_a": [str(x["salida_id"]) for x in r["restas"]],
                    }
                )
        hay_gas = hay_gas or bool(await gas.de_la_zona(zona_id))

    # ── Los artefactos de la hoja y las salidas que traen ────────────────────────────────────────────
    colocados = await artefactos.colocados(plano_id=plano_id)
    ids = sorted({str(c["artefacto_id"]) for c in colocados})
    fichas = {str(a["id"]): a for a in await artefactos.por_ids(ids)} if ids else {}
    elementos = await artefactos.elementos_de(ids) if ids else {}
    puestos, salidas, _ = await muebles.elementos(await repo_muebles.colocados_de_la_hoja(plano_id))
    punto_de = {str(p["id"]): p["geojson"]["coordinates"] for p in puestos}

    def servicios_de(c: dict[str, Any]) -> set[str]:
        suyos = {_DE_LA_SALIDA[s.elemento_clave] for s in salidas.get(c["id"], [])}
        suyos |= {_PREFIJO[str(e["clave"])[:3]] for e in elementos.get(str(c["artefacto_id"]), []) if str(e.get("clave") or "")[:3] in _PREFIJO}
        if not suyos:
            s = _DEL_SIMBOLO.get(str(fichas[str(c["artefacto_id"])].get("simbolo") or "").upper())
            suyos = {s} if s else set()
        return suyos

    piezas: list[dict[str, Any]] = []
    for c in sorted(colocados, key=lambda c: str(c["id"])):
        if str(c["id"]) not in punto_de:
            continue
        ficha = fichas[str(c["artefacto_id"])]
        x, y = punto_de[str(c["id"])]
        suyas = salidas.get(c["id"], [])
        piezas.append(
            {
                "id": str(c["id"]), "trazo_id": c["trazo_id"], "x": x, "y": y, "giro": float(c.get("giro_grados") or 0), "simbolo": ficha.get("simbolo"),
                "tipo": c.get("tipo"), "nombre": str(ficha["nombre"]), "aparato": None, "servicios": servicios_de(c),
                "salidas": {s: [x for x in suyas if _DE_LA_SALIDA[x.elemento_clave] == s] for s in _SERVICIOS},
            }
        )
    for f in sueltas:
        servicio = _DE_LA_SALIDA[str(f["elemento_clave"])]
        geojson = f.get("geojson") or {}
        if geojson.get("type") != "Point":
            continue
        if servicio == "electrica":
            aparato = ele.APARATOS.get(str(f["aparato"]), {})
            nombre = str(aparato.get("nombre") or f["aparato"])
            tipo = next((t[1].lower() for t in aparato.get("tipos", ()) if t[0] == f.get("tipo")), None)
        else:
            nombre, tipo = str(hid.APARATOS[servicio].get(str(f["aparato"]), {}).get("nombre") or f["aparato"]), None
        suelta = {"elemento_clave": str(f["elemento_clave"]), "aparato": f["aparato"], "variante": f.get("variante"), "tipo": f.get("tipo")}
        if servicio == "electrica":
            suelta |= {"con_cableado": f.get("con_cableado"), "con_mecanismo": f.get("con_mecanismo")}
        piezas.append(
            {
                "id": str(f["id"]), "trazo_id": f["trazo_id"], "x": geojson["coordinates"][0], "y": geojson["coordinates"][1], "giro": 0.0, "simbolo": None,
                "tipo": tipo, "nombre": nombre, "aparato": str(f["aparato"]), "servicios": {servicio}, "salidas": {servicio: [suelta]},
            }
        )

    lineas = await _lineas_principales(artefactos, obra_id, plano_id, puntos_de)
    hay_gas = hay_gas or any(linea["servicio"] == "gas" for linea in lineas)
    de_origen = await origenes.de_la_hoja(plano_id)

    salida: dict[str, Any] = {"hay_gas": hay_gas}
    for servicio in _SERVICIOS:
        salida[servicio] = _lamina(
            servicio, piezas=[p for p in piezas if servicio in p["servicios"]], recorridos=[r for r in recorridos if r["servicio"] == servicio],
            lineas=[x for x in lineas if x["servicio"] == servicio], puntos_de=puntos_de, m=m,
            origenes=[o for o in de_origen if o["servicio"] == servicio and o.get("geojson")], gestor=electricas if servicio == "electrica" else hidrosanitarias,
            sin_medir=sin_medir.get(servicio, 0), pendiente=pendiente,
        )
    return salida


async def _lineas_principales(artefactos: Any, obra_id: UUID, plano_id: UUID, puntos_de: dict[str, Any]) -> list[dict[str, Any]]:
    """Una por línea (el mismo artefacto y tipo en la planta), con los tramos de esta hoja y lo que miden."""
    medidos = [c for c in await artefactos.medidos(obra_id) if str(c["plano_id"]) == str(plano_id)]
    if not medidos:
        return []
    _, lineas = por_linea(medidos)
    if not lineas:
        return []
    ids = sorted({str(t["artefacto_id"]) for tramos in lineas.values() for t in tramos})
    fichas = {str(a["id"]): a for a in await artefactos.por_ids(ids)}
    elementos = await artefactos.elementos_de(ids)
    salida = []
    for _, tramos in sorted(lineas.items(), key=lambda x: (str(x[0][0]), x[0][1] or "")):
        artefacto_id = str(tramos[0]["artefacto_id"])
        ficha = fichas[artefacto_id]
        simbolo = str(ficha.get("simbolo") or "").upper()
        servicio = next(
            (_PREFIJO[str(e["clave"])[:3]] for e in elementos.get(artefacto_id, []) if str(e.get("clave") or "")[:3] in _PREFIJO),
            "sanitaria" if simbolo == "DR" else "hidraulica",
        )
        salida.append(
            {
                "servicio": servicio, "simbolo": simbolo, "nombre": str(ficha["nombre"]), "metros": suma([largo_del_tramo(t) for t in tramos]),
                "trazos": [str(t["en_trazo"]) for t in tramos if str(t["en_trazo"]) in puntos_de],
            }
        )
    return salida


def _orden(clase: str, principal: bool) -> int:
    """El turno de un tubo para quedar sobre su muro: primero las líneas principales y después los ramales, cada grupo por clase (``_CLASES``)."""
    return _CLASES.index(clase) + (0 if principal else len(_CLASES))


def _clase(servicio: str, caliente: bool) -> str:
    if servicio == "sanitaria":
        return "dr"
    return "ac" if caliente else "af"


def _llega_hasta(puntos: list[Any], pieza: dict[str, Any], tolerancia: float) -> bool:
    return any(math.hypot(x - pieza["x"], y - pieza["y"]) <= tolerancia for x, y, *_ in (puntos[0], puntos[-1]))


def _lamina(
    servicio: str, *, piezas: list[dict[str, Any]], recorridos: list[dict[str, Any]], lineas: list[dict[str, Any]], puntos_de: dict[str, Any], m: float,
    origenes: list[dict[str, Any]], gestor: Any, sin_medir: int, pendiente: set[str],
) -> dict[str, Any]:
    if servicio == "electrica":
        # Solo las salidas y su cuenta: ni ductos ni metros.
        recorridos, lineas = [], []
    if not (piezas or recorridos or lineas or sin_medir):
        return {"motivo": _MOTIVO[servicio], "piezas": [], "tramos": [], "tubos": [], "muebles": [], "origenes": [], "notas": []}
    recorridos = sorted(recorridos, key=lambda r: r["trazo"])

    def alimenta(pieza: dict[str, Any], r: dict[str, Any]) -> bool:
        return any(x == pieza["id"] or x.startswith(f"{pieza['id']}:") for x in r["llega_a"])

    suyos_de = {p["id"]: [r for r in recorridos if alimenta(p, r)] for p in piezas}

    # ── La tabla de tubería o de ductos ──────────────────────────────────────────────────────────────
    llaves = sorted(
        {(r["caliente"], r["material_clave"], r["material"], r["diametro"]) for r in recorridos},
        key=lambda k: (k[0], k[1] == "pvc_hd", _diametro(k[3]) if servicio != "sanitaria" else -_diametro(k[3]), k[1]),
    )
    tubos: list[dict[str, Any]] = []
    for linea in lineas:
        clase = "dr" if servicio == "sanitaria" else linea["simbolo"].lower() if linea["simbolo"] in ("AF", "AC", "CH", "TD") else "af"
        tubos.append(
            {"clase": clase, "principal": True, "estilo": 0, "texto": f"{linea['simbolo']} · {linea['nombre']}", "diametro": None, "metros": linea["metros"]}
        )
    for i, (caliente, material_clave, material, diametro) in enumerate(llaves):
        del_grupo = [r for r in recorridos if (r["caliente"], r["material_clave"], r["diametro"]) == (caliente, material_clave, diametro)]
        if servicio == "hidraulica":
            texto = f'Ramal de {material} de {diametro}", agua {"caliente" if caliente else "fría"}'
        else:
            texto = f'Ramal de {material} de {diametro}"'
        destino = solo_para([[p["nombre"] for p in piezas if alimenta(p, r)] for r in del_grupo])
        if destino and len(llaves) > 1:
            texto = f"{texto}, solo a: {destino}"
        tubos.append(
            {
                "clase": _clase(servicio, caliente), "principal": False, "estilo": i, "texto": texto, "diametro": diametro,
                "metros": suma([r["medido"] for r in del_grupo]),
            }
        )

    # ── Por dónde se dibuja ──────────────────────────────────────────────────────────────────────────
    estilo_de = {(c, mc, d): i for i, (c, mc, _, d) in enumerate(llaves)}
    segmentos: list[Segmento] = []
    for n, r in enumerate(recorridos):
        puntos = puntos_de[r["trazo"]]
        llave = (_clase(servicio, r["caliente"]), False, r["diametro"], r["material_clave"], estilo_de[(r["caliente"], r["material_clave"], r["diametro"])])
        for a, b in itertools.pairwise(puntos):
            segmentos.append(Segmento(llave, (a[0], a[1]), (b[0], b[1]), n, orden=_orden(llave[0], False)))
    for linea, fila in zip(lineas, tubos, strict=False):
        for trazo in linea["trazos"]:
            puntos = puntos_de[trazo]
            for a, b in itertools.pairwise(puntos):
                segmentos.append(Segmento((fila["clase"], True, linea["simbolo"], "", 0), (a[0], a[1]), (b[0], b[1]), -1, orden=_orden(fila["clase"], True)))
    juntos = juntar_tramos(segmentos, _TOLERANCIA_M / m)
    tramos = [
        {
            "x1": t.a[0], "y1": t.a[1], "x2": t.b[0], "y2": t.b[1], "clase": t.llave[0], "principal": t.llave[1],
            "rotulo": t.llave[2] if t.llave[1] else f'{t.llave[2]}"', "estilo": t.llave[4], "carril": t.carril, "recorridos": [r for r in t.recorridos if r >= 0],
        }
        for t in juntos
    ]

    # ── Las salidas y los muebles ────────────────────────────────────────────────────────────────────
    def de_los_recorridos(p: dict[str, Any], caliente: bool) -> str | None:
        """El diámetro de lo que tiene trazado; sin trazar, el del tubo que trae su salida (el mismo con que el sistema la trazaría)."""
        trazados = sorted({r["diametro"] for r in suyos_de[p["id"]] if r["caliente"] == caliente}, key=_diametro)
        if caliente and not trazados:
            # Una salida alimenta a un solo recorrido, que suele ser el de agua fría: el ramal caliente dibujado hasta el mueble también cuenta.
            trazados = sorted({r["diametro"] for r in recorridos if r["caliente"] and _llega_hasta(puntos_de[r["trazo"]], p, _AL_MUEBLE_M / m)}, key=_diametro)
        if trazados:
            return " y ".join(f'{d}"' for d in trazados)
        if caliente:
            return None
        clave = "REC-HID" if servicio == "hidraulica" else "REC-SAN"
        for s in p["salidas"].get(servicio, []):
            de_la_salida = s if isinstance(s, dict) else {"tubos": s.tubos}
            d = gestor._parametros_de_recorrido(clave, de_la_salida).get("diametro")
            if d:
                return f'{d}"'
        return None

    filas: dict[tuple[Any, ...], dict[str, Any]] = {}
    for p in piezas:
        fria = caliente = desague = None
        if servicio == "hidraulica":
            fria, caliente = de_los_recorridos(p, False), de_los_recorridos(p, True)
        elif servicio == "sanitaria":
            desague = de_los_recorridos(p, False)
        nombre = f"{p['nombre']} {p['tipo']}" if p["tipo"] else p["nombre"]
        de_la_fila = (nombre, p["simbolo"], p["aparato"], p["tipo"], fria, caliente, desague)
        fila = filas.setdefault(
            de_la_fila, {"nombre": nombre, "simbolo": p["simbolo"], "aparato": p["aparato"], "tipo": p["tipo"], "fria": fria, "caliente": caliente, "desague": desague, "piezas": 0}
        )
        fila["piezas"] += 1

    # ── Lo que hay que saber ─────────────────────────────────────────────────────────────────────────
    notas: list[str] = []
    letra = _ORIGEN[servicio]
    if origenes:
        que = {"electrica": "de donde sale la instalación eléctrica", "hidraulica": "la entrada de agua", "sanitaria": "a donde llega el drenaje"}[servicio]
        notas.append(f"«{letra}» es {que}.")
    clases = {t["clase"] for t in tramos}
    if servicio == "hidraulica":
        if {"af", "ac"} <= clases:
            notas.append("La línea continua es agua fría y la cortada, agua caliente: se distinguen también en blanco y negro.")
        elif "ac" in clases:
            notas.append("La línea cortada es agua caliente.")
        if any(f["caliente"] is None for f in filas.values()):
            notas.append("«–» en agua caliente: ningún ramal de agua caliente llega hasta ese mueble.")
    if any(t["carril"] != 0 for t in tramos):
        notas.append("Dos tubos distintos por el mismo lugar se dibujan lado a lado.")
    if recorridos or lineas:
        notas.append("Metros: lo trazado en planta más lo que suben o bajan.")
    automaticos = sum(1 for r in recorridos if r["automatico"])
    if automaticos:
        notas.append(f"{_cuantos(automaticos, 'recorrido lo trazó', 'recorridos los trazó')} el sistema: revisa por dónde va antes de construir.")
    sin_trazo = [p for p in piezas if not suyos_de[p["id"]] and p["salidas"].get(servicio)]
    if sin_trazo and servicio != "electrica":
        nombres = ", ".join(sorted({p["nombre"] for p in sin_trazo}, key=str.casefold))
        notas.append(f"Sin {'tubería' if servicio == 'hidraulica' else 'desagüe'} trazado: {nombres}.")
    if sin_medir:
        notas.append(f"Sin medir: {_cuantos(sin_medir, 'recorrido', 'recorridos')}.")
    if servicio == "hidraulica":
        notas.append("Haz la prueba de presión antes de tapar.")
    elif servicio == "sanitaria":
        drenaje = [r["trazo"] for r in recorridos] + [t for linea in lineas for t in linea["trazos"]]
        sin_pendiente = sum(1 for t in drenaje if t not in pendiente)
        faltan = []
        if drenaje and sin_pendiente == len(drenaje):
            faltan.append("pendiente de cada tramo")
        elif sin_pendiente:
            faltan.append("pendiente de " + _cuantos(sin_pendiente, "tramo", "tramos"))
        if any(str(p["simbolo"]).upper() == "RES" for p in piezas):
            faltan.append("profundidad de los registros")
        if faltan:
            notas.append(f"Sin capturar: {' y '.join(faltan)}.")

    return {
        "motivo": None,
        "piezas": [{k: p[k] for k in ("trazo_id", "x", "y", "giro", "simbolo", "tipo", "nombre", "aparato")} for p in piezas],
        "tramos": tramos,
        "tubos": tubos,
        "muebles": sorted(filas.values(), key=lambda f: (f["nombre"].casefold(), f["fria"] or "", f["caliente"] or "", f["desague"] or "")),
        "origenes": [{"letra": letra, "x": o["geojson"]["coordinates"][0], "y": o["geojson"]["coordinates"][1]} for o in origenes],
        "notas": notas,
    }
