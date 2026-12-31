"""Lo que suman los artefactos generales colocados (A2): los mismos `Aporte`s de todo lo demás, con la partida de A1f. **Solo lee.**

Los colocados iguales (mismo artefacto, mismo lugar, mismo elemento y mismo equivalente fijado) se juntan antes de buscar su partida: las consultas no dependen
de cuántos hay.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.lugares_de_obra import LugaresDeLaObra
from obractrl.domain.cuantificacion.aportes import Aporte, FuenteDeAporte
from obractrl.domain.cuantificacion.artefacto_general import (
    DONDE_ARRANCA,
    POR_LARGO,
    ConceptoDelElemento,
    ElementoDeArtefacto,
    Medida,
    cantidades_del_colocado,
    va_en_el_colocado,
)
from obractrl.domain.cuantificacion.carpinteria import es_unidad_de_m2
from obractrl.domain.cuantificacion.lineas_principales import (
    CandidatoDeLinea,
    elegir_la_que_cubre,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Destino,
    Lugar,
    SinPartida,
    grado_de_la_variante,
    variante_preferida,
)
from obractrl.domain.cuantificacion.vanos_en_tramo import unidad_de_pieza

__all__ = [
    "aportes_de_artefactos", "candidatos_de_la_linea", "conceptos_del_vano", "destino_del_elemento", "elementos_del_artefacto", "fijado_de_la_linea",
    "largo_del_tramo", "por_linea",
]

_CUANTO = Decimal("0.000001")
_MILIMETRO = Decimal("0.001")


def _uuid(v: Any) -> UUID | None:
    return UUID(str(v)) if v else None


def _medida(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v)).quantize(_CUANTO, ROUND_HALF_UP)


def conceptos_del_vano(f: Mapping[str, Any]) -> tuple[UUID | None, UUID | None]:
    """Lo que una puerta o ventana ya cuenta por sí misma: su concepto por pieza y su subcontrato por m² (cada uno, ``None`` si no lo cuenta)."""
    pieza = f["concepto_id"] is not None and unidad_de_pieza(f.get("concepto_unidad"))
    por_m2 = f.get("subcontrato_id") is not None and es_unidad_de_m2(f.get("subcontrato_unidad"))
    return (UUID(str(f["concepto_id"])) if pieza else None, UUID(str(f["subcontrato_id"])) if por_m2 else None)


def elementos_del_artefacto(filas: Sequence[Mapping[str, Any]]) -> list[ElementoDeArtefacto]:
    """Los elementos guardados, como los entiende el dominio."""
    return [
        ElementoDeArtefacto(
            uid=str(f["uid"]), nombre=str(f["nombre"]), regla=str(f["regla"]), cantidad=Decimal(str(f["cantidad"])),
            conceptos=tuple(
                ConceptoDelElemento(
                    concepto_id=UUID(str(c["concepto_id"])), clave=str(c.get("clave") or ""), descripcion=str(c.get("descripcion") or ""),
                    unidad=str(c.get("unidad") or ""), etiqueta=c.get("etiqueta"), activo=bool(c.get("activo", True)),
                    cubre_m=None if c.get("cubre_m") is None else Decimal(str(c["cubre_m"])),
                )
                for c in f["conceptos"]
            ),
            cada_m=None if f.get("cada_m") is None else Decimal(str(f["cada_m"])), con_extremos=bool(f.get("con_extremos")),
            lados=f.get("lados"), cara=f.get("cara"), lugar=str(f.get("lugar") or "su_nivel"), va=bool(f.get("va", True)),
            tipos=None if f.get("tipos") is None else tuple(f["tipos"]), servicio=f.get("servicio"), recibe_recorridos=bool(f.get("recibe_recorridos")),
        )
        for f in filas
    ]


def destino_del_elemento(
    lugares: LugaresDeLaObra, lugar: Lugar, conceptos: Sequence[ConceptoDelElemento], *, arranca: bool, elegido: UUID | None = None,
    memoria: dict[tuple[UUID, Lugar, bool], tuple[Destino, SinPartida | None]] | None = None,
) -> tuple[ConceptoDelElemento, Destino, SinPartida | None]:
    """Cuál de los equivalentes cuenta en ``lugar`` y en qué partida: el que la persona fijó o, sin eso, el que tiene partida en su lugar, después la única en
    otro lado y, si ninguno cuenta, el primero (la misma función de las variantes de las salidas, A1f). No se guarda: se calcula cada vez."""
    memoria = {} if memoria is None else memoria

    def destino(c: ConceptoDelElemento) -> tuple[Destino, SinPartida | None]:
        llave = (c.concepto_id, lugar, arranca)
        if llave not in memoria:
            memoria[llave] = lugares.resolver(c.concepto_id, c.clave, lugar, arranca=arranca)
        return memoria[llave]

    concepto = next((c for c in conceptos if c.concepto_id == elegido), None)
    if concepto is None:
        concepto = conceptos[0]
        if len(conceptos) > 1:
            preferido = variante_preferida({str(c.concepto_id): destino(c)[0] for c in conceptos})
            concepto = next((c for c in conceptos if str(c.concepto_id) == preferido), concepto)
    return concepto, *destino(concepto)


def por_linea(colocados: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], dict[tuple[str, str | None, str], list[dict[str, Any]]]]:
    """``(lo colocado, las líneas)``. Una línea son todos sus tramos: el mismo artefacto y tipo en la misma planta (una hoja sin planta es su propio grupo).
    Con versiones mezcladas, todos se miden con la definición de la más nueva."""
    todos = [dict(c) for c in colocados]
    lineas: dict[tuple[str, str | None, str], list[dict[str, Any]]] = {}
    for c in todos:
        if c["de_linea"]:
            lineas.setdefault((str(c["raiz_id"]), c["tipo"], str(c["planta"])), []).append(c)
    for tramos in lineas.values():
        nueva = max(tramos, key=lambda c: int(c["version"]))["artefacto_id"]
        tramos.sort(key=lambda c: str(c["id"]))
        for c in tramos:
            c["artefacto_id"] = nueva
    return todos, lineas


def largo_del_tramo(c: Mapping[str, Any]) -> Decimal | None:
    """Lo que mide en planta más lo que sube o baja (``None``: su hoja no tiene escala)."""
    largo = _medida(c["largo_m"])
    return None if largo is None else largo + Decimal(str(c["subida_m"] or 0))


def fijado_de_la_linea(tramos: Sequence[Mapping[str, Any]], e: ElementoDeArtefacto) -> UUID | None:
    """El concepto que alguien fijó a mano: es de toda la línea, así que basta con que un tramo lo diga."""
    validos = {str(c.concepto_id) for c in e.conceptos}
    return next((UUID(x) for c in tramos if (x := str((c["opciones"] or {}).get(e.uid, {}).get("concepto_id"))) in validos), None)


def candidatos_de_la_linea(
    lugares: LugaresDeLaObra, donde: Sequence[Lugar], e: ElementoDeArtefacto,
) -> tuple[list[CandidatoDeLinea], dict[UUID, tuple[Destino, SinPartida | None]]]:
    """Cada equivalente con su grado en la línea, y en qué partida contaría."""
    destinos = {
        c.concepto_id: lugares.resolver_en_todos(c.concepto_id, c.clave, donde, arranca=e.lugar == DONDE_ARRANCA) for c in e.conceptos
    }
    candidatos = [CandidatoDeLinea(c.concepto_id, c.cubre_m or Decimal(0), grado_de_la_variante(destinos[c.concepto_id][0])) for c in e.conceptos]
    return candidatos, destinos


def _otra_que_alcanza(e: ElementoDeArtefacto, otra: CandidatoDeLinea, destino: Destino) -> dict[str, Any]:
    clave = next(c.clave for c in e.conceptos if c.concepto_id == otra.concepto_id)
    if destino.cuenta:
        motivo = "su partida está en otra parte de la obra"
    elif destino.opciones or destino.varias:
        motivo = "falta decidir en cuál de sus partidas va"
    else:
        motivo = "no tiene partida en la obra"
    return {"clave": clave, "cubre_m": float(otra.cubre_m), "texto": f"{clave}, que cubre {otra.cubre_m.normalize():f} m, sí alcanza, pero {motivo}."}


async def aportes_de_artefactos(
    artefactos: Any, parametrico: Any, obra_id: UUID, *, trazos: Any | None = None, solo: UUID | None = None, ids: Sequence[Any] | None = None,
    ya_contados: dict[str, dict[str, str]] | None = None, de_las_lineas: dict[str, list[dict[str, Any]]] | None = None,
    medidor: Any | None = None, de_los_vanos: dict[str, dict[str, Any]] | None = None,
) -> list[Aporte]:
    """Un aporte por elemento y destino de lo colocado en la obra (con ``solo``, de una sola cosa: su trazo o su puerta). Lo que se cuenta por el largo de una
    línea da un aporte por línea, con todos sus tramos.

    En una puerta o ventana no suma el elemento cuyo concepto ella ya cuenta; en ``ya_contados`` queda, por colocado y elemento, cómo decirlo. En
    ``de_las_lineas`` queda, por colocado, lo que mide y cuenta su línea.

    Con ``medidor`` (A3), un elemento de cara solo cuenta si el vano da a ella, y cuenta en la partida de esa cara. En ``de_los_vanos`` queda, por
    colocado sobre un vano, a qué caras da, con cuántos lados se mide y lo que mide cada elemento."""
    colocados = await artefactos.medidos(obra_id, solo, ids)
    if not colocados:
        return []
    usados = sorted({str(c["artefacto_id"]) for c in colocados})
    colocados, lineas = por_linea(colocados)
    fichas = {str(a["id"]): a for a in await artefactos.por_ids(usados)}
    guardados = await artefactos.elementos_de(usados)
    elementos = {i: elementos_del_artefacto(guardados.get(i, [])) for i in usados}
    cosa = None if solo is None else tuple(sorted({str(c["en_trazo"]) for c in colocados}))
    lugares = await LugaresDeLaObra.de(parametrico, obra_id, cosa=cosa)
    puertas: dict[str, tuple[str, set[UUID]]] = {}
    if trazos is not None and any(c["vano_id"] is not None for c in colocados):
        for f in await trazos.vanos_de_la_obra(obra_id):
            suyos = {x for x in conceptos_del_vano(f) if x is not None}
            puertas[str(f["vano_id"])] = ("la ventana" if f["tipo"] == "ventana" else "la puerta", suyos)
    memoria: dict[tuple[UUID, Lugar, bool], tuple[Destino, SinPartida | None]] = {}
    # A qué cara da cada puerta o ventana: se calcula solo si algún elemento lo pregunta o quien llama lo va a decir.
    con_cara = {i for i, suyos in elementos.items() if any(e.cara is not None for e in suyos)}
    preguntar = [str(c["vano_id"]) for c in colocados if c["vano_id"] is not None and (de_los_vanos is not None or str(c["artefacto_id"]) in con_cara)]
    # Para dibujar (marco y vuelo) se pide además la cara de cada lado del muro; no entra en ninguna cuenta.
    por_lado: dict[str, dict[str, str | None]] | None = None if de_los_vanos is None else {}
    caras_de = await medidor.caras_de_los_vanos(obra_id, preguntar, por_lado=por_lado) if medidor is not None and preguntar else {}

    grupos: dict[tuple[str, Lugar, str, UUID | None], dict[str, Any]] = {}
    for c in colocados:
        artefacto_id = str(c["artefacto_id"])
        ficha = fichas[artefacto_id]
        vano = c["vano_id"] is not None
        armar = lugares.de_muro if vano else lugares.de_trazo
        lugar = replace(armar(c["en_trazo"], espacio_id=c["espacio_id"]), rama=ficha["rama"])
        medida = Medida(
            largo_m=_medida(c["largo_m"]), area_m2=_medida(c["area_m2"]), perimetro_m=_medida(c["perimetro_m"]), ancho_m=_medida(c["ancho_m"]),
            alto_m=_medida(c["alto_m"]), piezas=int(c["piezas"] or 1), llega_al_piso=bool(c["llega_al_piso"]),
        )
        if str(ficha["forma"]) == "linea":
            medida = replace(medida, largo_m=largo_del_tramo(c))
        caras = caras_de.get(str(c["vano_id"])) if vano else None
        renglones, _ = cantidades_del_colocado(str(ficha["forma"]), elementos[artefacto_id], medida, c["tipo"], c["opciones"], caras)
        dicho = None
        if vano and de_los_vanos is not None:
            lados = (por_lado or {}).get(str(c["vano_id"]), {})
            dicho = de_los_vanos[str(c["id"])] = {
                "caras": sorted(caras, reverse=True) if caras is not None else None, "medidas": [],
                "cara_izquierda": lados.get("a"), "cara_derecha": lados.get("b"),
            }
        cosa_id = UUID(str(c["vano_id"] if vano else c["trazo_id"]))
        cual, ya = puertas.get(str(c["vano_id"]), ("", set())) if vano else ("", set())
        for r in renglones:
            lugar_r = replace(lugar, cara=r.cara) if r.cara is not None else lugar
            if ya or dicho is not None:
                concepto = destino_del_elemento(lugares, lugar_r, r.conceptos, arranca=r.lugar == DONDE_ARRANCA, elegido=r.elegido, memoria=memoria)[0]
                if dicho is not None:
                    dicho["medidas"].append(
                        {"uid": r.uid, "nombre": r.nombre, "concepto_id": concepto.concepto_id, "clave": concepto.clave, "unidad": concepto.unidad, "cantidad": r.cantidad, "cara": r.cara}
                    )
                if concepto.concepto_id in ya:
                    if ya_contados is not None:
                        ya_contados.setdefault(str(c["id"]), {})[r.uid] = f"ya lo cuenta {cual}"
                    continue
            g = grupos.setdefault(
                (artefacto_id, lugar_r, r.uid, r.elegido), {"renglon": r, "cantidad": Decimal(0), "cosas": [], "trazo": _uuid(c["en_trazo"])}
            )
            g["cantidad"] += r.cantidad
            g["cosas"].append(cosa_id)

    salida: list[Aporte] = []
    for (artefacto_id, lugar, uid, elegido), g in grupos.items():
        ficha, renglon = fichas[artefacto_id], g["renglon"]
        concepto, destino, sin = destino_del_elemento(
            lugares, lugar, renglon.conceptos, arranca=renglon.lugar == DONDE_ARRANCA, elegido=elegido, memoria=memoria
        )
        if not concepto.unidad:
            continue  # sin unidad no se sabe qué se estaría sumando; la revisión no deja validar un concepto así
        nombre = str(ficha["nombre"])
        salida.append(
            Aporte(
                fuente=FuenteDeAporte.ARTEFACTO, concepto_id=concepto.concepto_id, cantidad=g["cantidad"], unidad=concepto.unidad,
                partida_id=destino.partida.id if destino.partida is not None else None,
                actividad_id=destino.actividad.id if destino.actividad is not None else None,
                origen_id=UUID(artefacto_id), origen_nombre=f"{nombre}: {renglon.nombre}", concepto_clave=concepto.clave, trazo_id=g["trazo"],
                espacio_id=_uuid(lugar.espacio_id), nivel_id=lugar.nivel_de_planta, elemento_uid=uid, sin_partida=sin, cosa=f"«{nombre}»",
                cosas=tuple(g["cosas"]),
            )
        )

    for tramos in lineas.values():
        artefacto_id = str(tramos[0]["artefacto_id"])
        ficha = fichas[artefacto_id]
        for e in elementos[artefacto_id]:
            if e.regla != POR_LARGO:
                continue
            suyos = [(c, m) for c in tramos if va_en_el_colocado(e, c["tipo"], c["opciones"]) and (m := largo_del_tramo(c)) is not None]
            if not suyos:
                continue
            largo = sum((m for _, m in suyos), Decimal(0)).quantize(_MILIMETRO, ROUND_HALF_UP)
            donde = [replace(lugares.de_trazo(c["en_trazo"], espacio_id=c["espacio_id"]), rama=ficha["rama"]) for c, _ in suyos]
            candidatos, destinos = candidatos_de_la_linea(lugares, donde, e)
            eleccion = elegir_la_que_cubre(candidatos, largo, fijado_de_la_linea(tramos, e))
            concepto = next(c for c in e.conceptos if c.concepto_id == eleccion.concepto_id)
            destino, sin = destinos[concepto.concepto_id]
            if de_las_lineas is not None:
                dato = {
                    "uid": e.uid, "nombre": e.nombre, "tramos": len(suyos), "largo_m": float(largo), "concepto_id": concepto.concepto_id,
                    "clave": concepto.clave, "cubre_m": float(eleccion.cubre_m), "faltan_m": float(eleccion.faltan_m), "quedan_m": float(eleccion.quedan_m),
                    "elegida": eleccion.elegida_a_mano, "cuenta": destino.cuenta, "texto": sin.texto if sin is not None else None,
                    "otra": None if eleccion.alcanza is None else _otra_que_alcanza(e, eleccion.alcanza, destinos[eleccion.alcanza.concepto_id][0]),
                }
                for c in tramos:
                    de_las_lineas.setdefault(str(c["id"]), []).append(dato)
            if not concepto.unidad:
                continue
            nombre = str(ficha["nombre"])
            espacios = {lugar.espacio_id for lugar in donde}
            salida.append(
                Aporte(
                    fuente=FuenteDeAporte.ARTEFACTO, concepto_id=concepto.concepto_id, cantidad=e.cantidad, unidad=concepto.unidad,
                    partida_id=destino.partida.id if destino.partida is not None else None,
                    actividad_id=destino.actividad.id if destino.actividad is not None else None,
                    origen_id=UUID(artefacto_id), origen_nombre=f"{nombre}: {e.nombre}", concepto_clave=concepto.clave,
                    trazo_id=_uuid(max(suyos, key=lambda x: x[1])[0]["en_trazo"]), espacio_id=_uuid(espacios.pop()) if len(espacios) == 1 else None,
                    nivel_id=donde[0].nivel_de_planta, elemento_uid=e.uid, sin_partida=sin, cosa=f"«{nombre}»",
                    cosas=tuple(UUID(str(c["trazo_id"])) for c, _ in suyos),
                )
            )
    return salida
