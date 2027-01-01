"""La lámina de acabados (ACA) de una hoja: con lo que miden `MedidorDeAcabados` (el piso, el techo, el muro y el azulejo del tipo de espacio) y
`MedidorDeCapas` (las capas de cada cara). Aquí no se vuelve a medir: se suma por cuarto y se dice por dónde va cada pila en la planta."""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import altura_del_muro
from obractrl.domain.cuantificacion.acabados_de_espacio import Vano, cantidades_de_cara
from obractrl.domain.cuantificacion.laminas_acabados import (
    FACHADA,
    SIN_CUARTO,
    Capa,
    Cara,
    aristas_de_cara,
    como_se_dice_la_pila,
    lado_del_trazo,
    numerar,
    pila_de_cara,
    sin_lo_tapado,
    tabla_de_cantidades,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["acabados_de_la_hoja"]

_MOTIVO = "No hay cuartos ni muros con acabados en esta hoja"
_CON_CANTIDAD = {"cuenta", "falta_partida", "elige_su_partida", "sin_cantidad"}
"""Los estados de una línea de acabado en los que su cantidad es la medida (sumen o no dinero)."""
_LADO = {"izq": "a", "der": "b"}
_HOLGURA_M = 0.03
_PEDAZO_VISIBLE_M = 0.3
_CANTO_M = 0.05
_A_LA_VISTA_DESDE_M = 1.0
"""Lo que una cara da por encima de esta altura (la franja que asoma sobre una losa) no se ve en la planta."""
_NOMBRE_DE = {"piso": "piso", "plafon": "techo", "muro": "muro", "azulejo": "azulejo"}


async def acabados_de_la_hoja(
    *, obra_id: UUID, plano_id: UUID, m: float, trazos_de_la_hoja: Sequence[dict[str, Any]], recintos: dict[str, Any], vanos: Sequence[dict[str, Any]],
    medidor: Any, capas: Any, espacios: Any, trazos: Any, laminas: Any,
) -> dict[str, Any]:
    cuartos = sorted(
        (e for e in await espacios.espacios(obra_id) if str(e["plano_id"]) == str(plano_id) and e["pano"]), key=lambda e: (str(e["nombre"]).casefold(), str(e["id"]))
    )
    por_id = {str(e["id"]): e for e in cuartos}
    subzonas = [s for s in await laminas.subzonas_de_la_hoja(plano_id) if str(s["espacio_id"]) in por_id]
    lineas = [ln for ln in await medidor.lineas(obra_id) if str(ln["espacio_id"]) in por_id] if cuartos else []
    muros_de_la_hoja = {str(t["trazo_id"]): t for t in trazos_de_la_hoja if t["es_muro"]}
    medidos = {str(x.trazo_id): x for x in await capas.muros(obra_id, de_trazos=set(muros_de_la_hoja), por_cuarto=True)} if muros_de_la_hoja else {}

    ids_de_conceptos = {str(e["tipo_efectivo"][a]["id"]) for e in cuartos for a in ("piso", "plafon", "muro", "azulejo") if e["tipo_efectivo"][a]}
    ids_de_conceptos |= {str(s["concepto_id"]) for s in subzonas if s["concepto_id"]}
    nombres = await laminas.descripciones_de_conceptos(ids_de_conceptos) if ids_de_conceptos else {}

    def de_tipo(e: dict[str, Any], acabado: str) -> str | None:
        c = e["tipo_efectivo"][acabado]
        return None if c is None else nombres.get(str(c["id"])) or str(c["clave"])

    # ── Las caras de muro: las de cada cuarto, y las de fachada o sin cuarto ─────────────────────────
    vanos_de: dict[str, list[dict[str, Any]]] = {}
    for v in vanos:
        if v["tipo"] != "castillo":
            vanos_de.setdefault(str(v["trazo_id"]), []).append(v)
    alturas: dict[str, Decimal] = {}

    async def altura(trazo: str) -> Decimal:
        if trazo not in alturas:
            try:
                alturas[trazo] = await altura_del_muro(trazos, UUID(trazo))
            except ErrorDeCuantificacion:
                alturas[trazo] = Decimal(1)  # solo pesa las caras de un cuarto entre sí
        return alturas[trazo]

    def bordes_de(espacio_id: str) -> list[tuple[str, str, Sequence[Sequence[float]], float]]:
        salida = []
        for r in recintos["recintos"]:
            if str(r.get("espacio_id")) != espacio_id:
                continue
            for b in r["bordes"]:
                t = muros_de_la_hoja.get(str(b["trazo_id"]))
                if t is not None:
                    salida.append((str(b["trazo_id"]), _LADO[b["lado"]], t["puntos"], float(t["grosor_m"] or 0) / m))
        return list(dict.fromkeys((t, lado, tuple(map(tuple, p)), g) for t, lado, p, g in salida))

    def capas_de_la_cara(trazo: str, lado: str, *, al_cuarto: bool) -> list[dict[str, Any]]:
        medido = medidos.get(trazo)
        if medido is None:
            return []
        por_cara = medido.aplican.get(lado) or {}
        orden = ("interior", "fachada") if al_cuarto else ("fachada", "interior")
        return next((por_cara[c] for c in orden if por_cara.get(c)), [])

    caras: list[dict[str, Any]] = []  # {cara, pila, cuarto, fachada}
    con_cuarto: set[tuple[str, str]] = set()
    pesos: dict[str, dict[tuple[Capa, ...], Decimal]] = {}
    for e in cuartos:
        espacio_id = str(e["id"])
        tipo = e["tipo_efectivo"]
        alto_azulejo = tipo.get("azulejo_altura_m")
        aristas = aristas_de_cara([e["pano"], *e["huecos_pano"]], bordes_de(espacio_id), _HOLGURA_M / m)
        for trazo, lado, cara in aristas:
            con_cuarto.add((trazo, lado))
            suyas = capas_de_la_cara(trazo, lado, al_cuarto=True)
            pila = pila_de_cara(
                suyas, azulejo=de_tipo(e, "azulejo"), azulejo_m=None if alto_azulejo is None else float(alto_azulejo), muro=de_tipo(e, "muro"),
            )
            if not pila:
                continue
            largo = Decimal(str(round(math.hypot(cara.x2 - cara.x1, cara.y2 - cara.y1) * m, 3)))
            huecos = tuple(
                Vano(Decimal(str(v["ancho_m"])), Decimal(str(v["alto_m"])), Decimal(str(v["antepecho_m"] or 0)), int(v["piezas"]))
                for v in vanos_de.get(trazo, [])
                if _frente_a(cara, float(v["x"]), float(v["y"]))
            )
            peso = cantidades_de_cara(largo, await altura(trazo), huecos)[0]
            pesos.setdefault(espacio_id, {})[pila] = pesos.get(espacio_id, {}).get(pila, Decimal(0)) + peso
            caras.append({"cara": cara, "pila": pila, "cuarto": espacio_id, "fachada": False, "trazo": trazo, "lado": lado})

    caras_de_cuartos = list(caras)
    for trazo, medido in sorted(medidos.items()):
        t = muros_de_la_hoja[trazo]
        for lado, por_cara in sorted(medido.aplican.items()):
            da_a = medido.lados[lado].da_a if lado in medido.lados else []
            de_cuartos_en_el_lado = [c["cara"] for c in caras_de_cuartos if (c["trazo"], c["lado"]) == (trazo, lado)]
            for que, suyas in sorted(por_cara.items()):
                if not suyas or (que != "fachada" and (trazo, lado) in con_cuarto):
                    continue
                if da_a and not any(x["cara"] == que and float(x["desde_m"]) < _A_LA_VISTA_DESDE_M for x in da_a):
                    continue
                pila = pila_de_cara(suyas)
                if pila:
                    for entera in lado_del_trazo(t["puntos"], lado, float(t["grosor_m"] or 0) / m, str(t["alineacion"] or "centro")):
                        for cara in sin_lo_tapado(entera, de_cuartos_en_el_lado, _HOLGURA_M / m, _PEDAZO_VISIBLE_M / m):
                            caras.append({"cara": cara, "pila": pila, "cuarto": None, "fachada": que == "fachada"})

    # La línea del azulejo no cruza las puertas ni los vanos que llegan al piso.
    def sin_puertas(c: dict[str, Any]) -> list[Cara]:
        cara: Cara = c["cara"]
        dx, dy = cara.x2 - cara.x1, cara.y2 - cara.y1
        largo = math.hypot(dx, dy)
        puertas = []
        for v in vanos_de.get(c["trazo"], []):
            if float(v["antepecho_m"] or 0) <= 0 and largo > 0:
                centro = ((float(v["x"]) - cara.x1) * dx + (float(v["y"]) - cara.y1) * dy) / largo
                medio = float(v["ancho_m"]) / m / 2
                (x1, y1), (x2, y2) = ((cara.x1 + dx / largo * s, cara.y1 + dy / largo * s) for s in (centro - medio, centro + medio))
                puertas.append(Cara(x1, y1, x2, y2, cara.nx, cara.ny))
        return sin_lo_tapado(cara, puertas, _HOLGURA_M / m, _CANTO_M / m)

    caras = [
        {**c, "cara": pedazo}
        for c in caras
        for pedazo in (sin_puertas(c) if "trazo" in c and any(x.azulejo for x in c["pila"]) else [c["cara"]])
    ]

    # ── Los números ──────────────────────────────────────────────────────────────────────────────────
    principal = {e: max(sorted(pilas), key=lambda p: pilas[p]) for e, pilas in pesos.items()}
    usos_de_muro: dict[tuple[Capa, ...], set[str]] = {}
    for c in caras:
        usos_de_muro.setdefault(c["pila"], set()).update([c["cuarto"]] if c["cuarto"] else [])
    numero_de_muro = numerar({p: (len(u), " ".join(como_se_dice_la_pila(p))) for p, u in usos_de_muro.items()})

    pisos: dict[str, list[str]] = {}  # concepto → dónde va
    techos: dict[str, list[str]] = {}
    cuartos_de: dict[str, set[str]] = {}
    nombre_de_concepto: dict[str, str] = {}
    for e in cuartos:
        for acabado, grupo in (("piso", pisos), ("plafon", techos)):
            c = e["tipo_efectivo"][acabado]
            if c is None:
                continue
            llave = str(c["id"])
            nombre_de_concepto[llave] = str(de_tipo(e, acabado))
            grupo.setdefault(llave, []).append(str(e["nombre"]))
            cuartos_de.setdefault(f"{acabado}:{llave}", set()).add(str(e["id"]))
    for s in subzonas:
        if s["concepto_id"]:
            llave = str(s["concepto_id"])
            nombre_de_concepto[llave] = nombres.get(llave) or llave
            pisos.setdefault(llave, []).append(f"{s['nombre']} ({por_id[str(s['espacio_id'])]['nombre']})")
            cuartos_de.setdefault(f"piso:{llave}", set()).add(str(s["espacio_id"]))
    numero_de_piso = numerar({c: (len(cuartos_de[f"piso:{c}"]), nombre_de_concepto[c]) for c in pisos})
    numero_de_techo = numerar({c: (len(cuartos_de[f"plafon:{c}"]), nombre_de_concepto[c]) for c in techos})

    def figuras(grupo: dict[str, list[str]], numeros: dict[Any, int]) -> list[dict[str, Any]]:
        return [{"numero": numeros[c], "capas": [nombre_de_concepto[c]], "donde": grupo[c]} for c in sorted(grupo, key=lambda c: numeros[c])]

    muros = []
    for pila in sorted(numero_de_muro, key=lambda p: numero_de_muro[p]):
        donde = sorted({str(por_id[c["cuarto"]]["nombre"]) for c in caras if c["pila"] == pila and c["cuarto"]}, key=str.casefold)
        if any(c["pila"] == pila and c["fachada"] for c in caras):
            donde.append(FACHADA)
        if any(c["pila"] == pila and not c["fachada"] and not c["cuarto"] for c in caras):
            donde.append(SIN_CUARTO)
        muros.append({"numero": numero_de_muro[pila], "capas": como_se_dice_la_pila(pila), "donde": donde})

    # ── Los m² ───────────────────────────────────────────────────────────────────────────────────────
    cantidades: list[tuple[str, str, str, Decimal]] = []
    nombres_de_capa: dict[str, int] = {}  # columna → el primer lugar que ocupa en una pila

    def columna(nombre: str, lugar: int) -> str:
        nombres_de_capa[nombre] = min(lugar, nombres_de_capa.get(nombre, lugar))
        return nombre

    for medido in medidos.values():
        capa_de = {(lado, c["uid"], que): (str(c["nombre"]), i) for lado, por_cara in medido.aplican.items() for que, lista in por_cara.items() for i, c in enumerate(lista)}
        for (lado, uid, que, espacio), m2 in medido.cubierto.items():
            nombre, lugar = capa_de[(lado, uid, que)]
            renglon = FACHADA if que == "fachada" else str(espacio) if str(espacio) in por_id else SIN_CUARTO
            cantidades.append((renglon, "capa", columna(nombre, lugar), m2))
    de_capas = set(nombres_de_capa)
    for ln in lineas:
        if ln["estado"] not in _CON_CANTIDAD:
            continue
        espacio_id = str(ln["espacio_id"])
        if ln["acabado"] in ("piso", "plafon"):
            cantidades.append((espacio_id, "piso" if ln["acabado"] == "piso" else "techo", "", ln["cantidad"]))
        elif ln["cantidad"] > 0:
            nombre = "Muro" if ln["acabado"] == "muro" else "Azulejo"
            if nombre in de_capas:
                nombre = f"{nombre} del cuarto"
            cantidades.append((espacio_id, "capa", columna(nombre, 99), ln["cantidad"]))
    columnas = sorted(nombres_de_capa, key=lambda n: (nombres_de_capa[n], n.casefold()))
    filas, total = tabla_de_cantidades([str(e["id"]) for e in cuartos], cantidades, columnas)
    for f in filas:
        f["espacio"] = str(por_id[f["espacio"]]["nombre"]) if f["espacio"] in por_id else f["espacio"]
    total["espacio"] = "Total"

    # ── La planta ────────────────────────────────────────────────────────────────────────────────────
    de_cuartos = []
    for e in cuartos:
        espacio_id = str(e["id"])
        piso, techo = e["tipo_efectivo"]["piso"], e["tipo_efectivo"]["plafon"]
        punto = next((r["punto_interior"] for r in recintos["recintos"] if str(r.get("espacio_id")) == espacio_id), None) or _centro(e["pano"])
        de_cuartos.append(
            {
                "nombre": e["nombre"], "x": punto[0], "y": punto[1], "contorno": [e["pano"], *e["huecos_pano"]],
                "piso": None if piso is None else numero_de_piso[str(piso["id"])],
                "muro": None if espacio_id not in principal else numero_de_muro[principal[espacio_id]],
                "techo": None if techo is None else numero_de_techo[str(techo["id"])],
            }
        )

    notas = []
    if de_cuartos or caras:
        notas.append("Cada figura dice el acabado: cuadro para el piso, triángulo para el muro y círculo para el techo.")
    if pisos:
        notas.append("El relleno de cada cuarto es la seña de su piso, no su despiece.")
    if any(c.azulejo for x in caras for c in x["pila"]):
        notas.append("La línea gruesa junto al muro marca dónde va azulejo.")
    if muros:
        notas.append("Las capas se aplican en el orden de la tabla, de la base al acabado.")
    if any(c["cuarto"] is None or c["pila"] != principal.get(c["cuarto"]) for c in caras):
        notas.append("Un triángulo junto a un muro dice el acabado de esa cara, cuando no es el de la etiqueta del cuarto.")
    sin_nada = [str(e["nombre"]) for e in de_cuartos if e["piso"] is None and e["muro"] is None and e["techo"] is None]
    if sin_nada:
        notas.append(f"Sin acabados: {', '.join(sin_nada)}.")
    sin_m2 = [f"{_NOMBRE_DE[ln['acabado']]} de {ln['espacio_nombre']}" for ln in lineas if ln["estado"] in ("sin_medida", "unidad_invalida")]
    if sin_m2:
        notas.append(f"Sin m²: {', '.join(dict.fromkeys(sin_m2))}.")
    sin_concepto = [f"{s['nombre']} ({por_id[str(s['espacio_id'])]['nombre']})" for s in subzonas if not s["concepto_id"]]
    if sin_concepto:
        notas.append(f"Sin acabado de piso: {', '.join(sin_concepto)}.")
    sin_medir = sum(1 for x in medidos.values() if x.avisos and not x.aplican)
    if sin_medir:
        notas.append(f"Sin medir: los acabados de {sin_medir} {'muro' if sin_medir == 1 else 'muros'}.")
    if any(t.get("revestimiento") for t in trazos_de_la_hoja):
        notas.append("Las franjas de revestimiento trazadas sobre los muros no van en esta lámina.")
    notas.append("Sin capturar: zoclo.")

    hay = bool(caras or pisos or techos or columnas)
    return {
        "motivo": None if hay else _MOTIVO,
        "pisos": figuras(pisos, numero_de_piso),
        "muros": muros,
        "techos": figuras(techos, numero_de_techo),
        "cuartos": de_cuartos,
        "subzonas": [
            {
                "nombre": s["nombre"], "contorno": s["contorno"], "x": s["x"], "y": s["y"],
                "piso": numero_de_piso[str(s["concepto_id"])] if s["concepto_id"] else None,
            }
            for s in subzonas
        ],
        "caras": [
            {
                "x1": c["cara"].x1, "y1": c["cara"].y1, "x2": c["cara"].x2, "y2": c["cara"].y2, "nx": c["cara"].nx, "ny": c["cara"].ny,
                "muro": numero_de_muro[c["pila"]], "fachada": c["fachada"], "azulejo": any(x.azulejo for x in c["pila"]),
                "propia": c["cuarto"] is None or c["pila"] != principal.get(c["cuarto"]),
            }
            for c in caras
        ],
        "columnas": columnas,
        "filas": filas,
        "total": total,
        "notas": notas,
    }


def _frente_a(cara: Cara, x: float, y: float) -> bool:
    """Si el punto (el centro de un vano, sobre el eje de su muro) cae a lo largo de la cara."""
    dx, dy = cara.x2 - cara.x1, cara.y2 - cara.y1
    largo2 = dx * dx + dy * dy
    return largo2 > 0 and 0.0 <= ((x - cara.x1) * dx + (y - cara.y1) * dy) / largo2 <= 1.0


def _centro(anillo: Sequence[Sequence[float]]) -> tuple[float, float]:
    return (sum(p[0] for p in anillo) / len(anillo), sum(p[1] for p in anillo) / len(anillo))
