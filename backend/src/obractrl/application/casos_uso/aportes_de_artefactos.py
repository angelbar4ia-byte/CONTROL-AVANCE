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
    ConceptoDelElemento,
    ElementoDeArtefacto,
    Medida,
    cantidades_del_colocado,
)
from obractrl.domain.cuantificacion.carpinteria import es_unidad_de_m2
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Destino,
    Lugar,
    SinPartida,
    variante_preferida,
)
from obractrl.domain.cuantificacion.vanos_en_tramo import unidad_de_pieza

__all__ = ["aportes_de_artefactos", "conceptos_del_vano", "destino_del_elemento", "elementos_del_artefacto"]

_CUANTO = Decimal("0.000001")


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
                )
                for c in f["conceptos"]
            ),
            cada_m=None if f.get("cada_m") is None else Decimal(str(f["cada_m"])), con_extremos=bool(f.get("con_extremos")),
            lados=f.get("lados"), lugar=str(f.get("lugar") or "su_nivel"), va=bool(f.get("va", True)),
            tipos=None if f.get("tipos") is None else tuple(f["tipos"]), servicio=f.get("servicio"),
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


async def aportes_de_artefactos(
    artefactos: Any, parametrico: Any, obra_id: UUID, *, trazos: Any | None = None, solo: UUID | None = None, ids: Sequence[Any] | None = None,
    ya_contados: dict[str, dict[str, str]] | None = None,
) -> list[Aporte]:
    """Un aporte por elemento y destino de lo colocado en la obra (con ``solo``, de una sola cosa: su trazo o su puerta).

    En una puerta o ventana no suma el elemento cuyo concepto ella ya cuenta; en ``ya_contados`` queda, por colocado y elemento, cómo decirlo."""
    colocados = await artefactos.medidos(obra_id, solo, ids)
    if not colocados:
        return []
    usados = sorted({str(c["artefacto_id"]) for c in colocados})
    fichas = {str(a["id"]): a for a in await artefactos.por_ids(usados)}
    guardados = await artefactos.elementos_de(usados)
    elementos = {i: elementos_del_artefacto(guardados.get(i, [])) for i in usados}
    lugares = await LugaresDeLaObra.de(parametrico, obra_id, cosa=solo)
    puertas: dict[str, tuple[str, set[UUID]]] = {}
    if trazos is not None and any(c["vano_id"] is not None for c in colocados):
        for f in await trazos.vanos_de_la_obra(obra_id):
            suyos = {x for x in conceptos_del_vano(f) if x is not None}
            puertas[str(f["vano_id"])] = ("la ventana" if f["tipo"] == "ventana" else "la puerta", suyos)
    memoria: dict[tuple[UUID, Lugar, bool], tuple[Destino, SinPartida | None]] = {}

    grupos: dict[tuple[str, Lugar, str, UUID | None], dict[str, Any]] = {}
    for c in colocados:
        artefacto_id = str(c["artefacto_id"])
        ficha = fichas[artefacto_id]
        vano = c["vano_id"] is not None
        armar = lugares.de_muro if vano else lugares.de_trazo
        lugar = replace(armar(c["en_trazo"], espacio_id=c["espacio_id"]), rama=ficha["rama"])
        medida = Medida(
            largo_m=_medida(c["largo_m"]), area_m2=_medida(c["area_m2"]), perimetro_m=_medida(c["perimetro_m"]), ancho_m=_medida(c["ancho_m"]),
            alto_m=_medida(c["alto_m"]), piezas=int(c["piezas"] or 1),
        )
        renglones, _ = cantidades_del_colocado(str(ficha["forma"]), elementos[artefacto_id], medida, c["tipo"], c["opciones"])
        cosa_id = UUID(str(c["vano_id"] if vano else c["trazo_id"]))
        cual, ya = puertas.get(str(c["vano_id"]), ("", set())) if vano else ("", set())
        for r in renglones:
            if ya:
                concepto = destino_del_elemento(lugares, lugar, r.conceptos, arranca=r.lugar == DONDE_ARRANCA, elegido=r.elegido, memoria=memoria)[0]
                if concepto.concepto_id in ya:
                    if ya_contados is not None:
                        ya_contados.setdefault(str(c["id"]), {})[r.uid] = f"ya lo cuenta {cual}"
                    continue
            g = grupos.setdefault(
                (artefacto_id, lugar, r.uid, r.elegido), {"renglon": r, "cantidad": Decimal(0), "cosas": [], "trazo": _uuid(c["en_trazo"])}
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
    return salida
