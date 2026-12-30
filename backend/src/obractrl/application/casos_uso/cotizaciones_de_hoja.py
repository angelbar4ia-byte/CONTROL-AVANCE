"""Cotizarle a un cliente una hoja de presupuesto y, si acepta, empezar su obra (0227)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.hojas_de_presupuesto import (
    HojaNoEncontrada,
    como_lo_lee_el_cliente,
    hoy,
    minimo_de_la_organizacion,
    renglon_de_dominio,
    sobrecosto_de,
)
from obractrl.application.puertos.cotizaciones_de_hoja import (
    RepositorioCotizacionesDeHoja,
)
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.application.puertos.repositorios import (
    RepositorioClusters,
    RepositorioConfiguracion,
    RepositorioObras,
    RepositorioPrototipos,
    UnidadDeTrabajo,
)
from obractrl.domain.obras.reglas import Obra
from obractrl.domain.presupuesto.comparacion import Cambio, Linea, comparar
from obractrl.domain.presupuesto.cotizacion_de_hoja import (
    CotizacionYaResuelta,
    EstadoDeCotizacion,
    Lugar,
    emitir,
    lugares_de_la_obra,
    validar_nueva,
    validar_respuesta,
    vencida,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, TipoRenglon
from obractrl.domain.presupuesto.sobrecosto import minimo_que_rige, validar_minimo
from obractrl.domain.proyectos.reglas import Prototipo
from obractrl.domain.shared.diccionario import Rol
from obractrl.domain.shared.normalizacion import normalizar

__all__ = ["ComandoCotizarHoja", "ComandoObraDeCotizacion", "CotizacionesDeHoja", "ObraDeCotizacion", "lineas_de"]


@dataclass(frozen=True, slots=True)
class ComandoCotizarHoja:
    hoja_id: UUID
    usuario_id: UUID
    rol: Rol
    cliente: str | None = None
    """Sin él, el de la hoja."""
    vigencia_dias: int | None = None
    iva_pct: Decimal | None = None
    condiciones: str | None = None


class CotizacionesDeHoja:
    def __init__(
        self, *, cotizaciones: RepositorioCotizacionesDeHoja, hojas: RepositorioHojas, config: RepositorioConfiguracion, uow: UnidadDeTrabajo
    ) -> None:
        self._cotizaciones = cotizaciones
        self._hojas = hojas
        self._config = config
        self._uow = uow

    async def listar(self, hoja_id: UUID) -> list[dict[str, Any]]:
        if await self._hojas.obtener(hoja_id) is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        dia = hoy()
        return [
            {**c, "vencida": vencida(EstadoDeCotizacion(c["estado"]), c["vence_en"], hoy=dia)}
            for c in await self._cotizaciones.listar(hoja_id)
        ]

    async def ver(self, cotizacion_id: UUID) -> dict[str, Any]:
        return await self._una(cotizacion_id)

    async def comparables(self, cotizacion_id: UUID) -> list[dict[str, Any]]:
        """Las otras de la misma hoja y las que se le hicieron al mismo cliente, la más reciente primero."""
        esta = await self._una(cotizacion_id)
        cliente = normalizar(esta["cliente"])
        return [
            {**c, "misma_hoja": c["hoja_id"] == esta["hoja_id"]}
            for c in await self._cotizaciones.todas()
            if c["id"] != esta["id"] and (c["hoja_id"] == esta["hoja_id"] or normalizar(c["cliente"]) == cliente)
        ]

    async def comparar(self, una: UUID, otra: UUID) -> dict[str, Any]:
        """Qué cambió de la más antigua a la más reciente, se pidan en el orden que se pidan."""
        antes, ahora = sorted([await self._una(una), await self._una(otra)], key=lambda c: (c["creada_en"], c["folio"]))
        r = comparar(lineas_de(antes["renglones"]), lineas_de(ahora["renglones"]))
        return {
            "antes": _lado(antes), "ahora": _lado(ahora), "iguales": r.iguales, "diferencia": r.diferencia,
            **{c: getattr(r, c) for c in ("agregado", "quitado", "por_cantidad", "por_costo", "por_sobrecosto")},
            "cambios": [_fila(c) for c in r.cambios],
        }

    async def _una(self, cotizacion_id: UUID, *, bloquear: bool = False) -> dict[str, Any]:
        cotizacion = await self._cotizaciones.obtener(cotizacion_id, bloquear=bloquear)
        if cotizacion is None:
            raise HojaNoEncontrada(f"No existe la cotización {cotizacion_id} o está fuera de tu alcance.")
        return {**cotizacion, "renglones": [como_lo_lee_el_cliente(r) for r in cotizacion["renglones"]]}

    async def emitir(self, cmd: ComandoCotizarHoja) -> UUID:
        """Una foto de la hoja como está. La que seguía sin respuesta queda reemplazada."""
        async with self._uow:
            hoja = await self._hojas.obtener(cmd.hoja_id, bloquear=True)
            if hoja is None:
                raise HojaNoEncontrada(f"No existe la hoja {cmd.hoja_id} o está fuera de tu alcance.")
            if hoja["archivada_en"] is not None:
                raise ErrorDeHoja("La hoja está archivada: sácala del archivo para cotizarla.")
            cliente = (cmd.cliente or hoja["cliente"] or "").strip()
            if not cliente:
                raise ErrorDeHoja("Falta el cliente: ¿a quién se le cotiza?")
            validar_nueva([EstadoDeCotizacion(c["estado"]) for c in await self._cotizaciones.listar(cmd.hoja_id)])
            sobrecosto = sobrecosto_de(hoja)
            minimo = minimo_que_rige(await minimo_de_la_organizacion(self._config), hoja["minimo_autorizado_pct"])
            validar_minimo(sobrecosto.pct, minimo, autoriza=cmd.rol is Rol.CONTROL_OBRA)
            filas = {f["id"]: f for f in await self._hojas.renglones(cmd.hoja_id)}
            emision = emitir([renglon_de_dominio(f) for f in filas.values()], sobrecosto.precio, iva_pct=cmd.iva_pct)
            await self._cotizaciones.reemplazar_enviadas(cmd.hoja_id)
            cotizacion_id = await self._cotizaciones.crear(
                {
                    "hoja_id": cmd.hoja_id, "nombre": hoja["nombre"], "cliente": cliente, "condiciones": cmd.condiciones or None,
                    "vence_en": None if cmd.vigencia_dias is None else hoy() + timedelta(days=cmd.vigencia_dias),
                    "renglones": [
                        {
                            "id": c.id, "parent_id": filas[c.id]["parent_id"], "tipo": str(filas[c.id]["tipo"]), "numero": c.numero, "nivel": c.nivel,
                            **{
                                k: filas[c.id][k]
                                for k in (
                                    "concepto_id", "clave", "descripcion", "unidad", "cantidad",
                                    "clave_cliente", "descripcion_cliente", "unidad_cliente", "fila_cliente",
                                )
                            },
                            "costo_unitario": filas[c.id]["precio_unitario"], "costo": c.importe,
                            "precio_unitario": c.precio_venta, "importe": c.importe_venta,
                        }
                        for c in emision.renglones
                    ],
                    "costo_directo": emision.costo_directo, "subtotal": emision.subtotal, "iva_pct": cmd.iva_pct, "iva": emision.iva,
                    "total": emision.total, "usuario_id": cmd.usuario_id,
                }
            )
            await self._uow.commit()
        return cotizacion_id

    async def responder(self, cotizacion_id: UUID, respuesta: EstadoDeCotizacion, *, usuario_id: UUID, nota: str | None) -> None:
        async with self._uow:
            c = await self._una(cotizacion_id, bloquear=True)
            validar_respuesta(EstadoDeCotizacion(c["estado"]), respuesta, vence_en=c["vence_en"], hoy=hoy())
            await self._cotizaciones.cambiar(
                cotizacion_id, {"estado": str(respuesta), "respuesta": nota or None, "respondida_por": usuario_id, "respondida_en": datetime.now(UTC)}
            )
            await self._uow.commit()


def lineas_de(renglones: list[dict[str, Any]]) -> list[Linea]:
    """`renglones` va en el orden en que se lee la cotización: cada partida antes que lo suyo."""
    ruta: dict[UUID | None, tuple[str, ...]] = {None: ()}
    lineas: list[Linea] = []
    for r in renglones:
        if r["tipo"] == TipoRenglon.PARTIDA:
            ruta[r["id"]] = (*ruta[r["parent_id"]], r["descripcion"])
        else:
            lineas.append(
                Linea(
                    id=r["id"], partida=ruta[r["parent_id"]], costo=r["costo_unitario"], precio=r["precio_unitario"],
                    **{c: r[c] for c in ("concepto_id", "clave", "descripcion", "unidad", "cantidad", "importe")},
                )
            )
    return lineas


def _lado(c: dict[str, Any]) -> dict[str, Any]:
    costo: Decimal = c["costo_directo"]
    return {
        **{k: c[k] for k in ("id", "folio", "nombre", "cliente", "creada_en", "costo_directo", "subtotal", "iva_pct", "iva", "total")},
        "sobrecosto_pct": ((c["subtotal"] / costo - 1) * 100).quantize(Decimal("0.01"), ROUND_HALF_UP) if costo else None,
    }


def _fila(c: Cambio) -> dict[str, Any]:
    linea = c.ahora or c.antes
    assert linea is not None
    return {
        "tipo": c.tipo, "partida": " › ".join(linea.partida) or None, "clave": linea.clave, "descripcion": linea.descripcion, "unidad": linea.unidad,
        "descripcion_anterior": c.antes.descripcion if c.antes and c.ahora and c.antes.descripcion != c.ahora.descripcion else None,
        "antes": c.antes, "ahora": c.ahora, "diferencia": c.diferencia,
        "por_cantidad": c.por_cantidad, "por_costo": c.por_costo, "por_sobrecosto": c.por_sobrecosto,
    }


@dataclass(frozen=True, slots=True)
class ComandoObraDeCotizacion:
    cotizacion_id: UUID
    cluster_id: UUID
    clave: str
    plantas: int | None = None
    residente_id: UUID | None = None


class ObraDeCotizacion:
    """La obra nace con árbol propio: las partidas y conceptos que aceptó el cliente, y su presupuesto a costo directo."""

    def __init__(
        self, *, cotizaciones: RepositorioCotizacionesDeHoja, obras: RepositorioObras, clusters: RepositorioClusters,
        prototipos: RepositorioPrototipos, uow: UnidadDeTrabajo,
    ) -> None:
        self._cotizaciones = cotizaciones
        self._obras = obras
        self._clusters = clusters
        self._prototipos = prototipos
        self._uow = uow

    async def ejecutar(self, cmd: ComandoObraDeCotizacion) -> dict[str, Any]:
        cluster = await self._clusters.obtener(cmd.cluster_id)
        if cluster is None:
            raise HojaNoEncontrada(f"No existe el cluster {cmd.cluster_id} o está fuera de tu alcance.")
        prototipo = Prototipo.crear(proyecto_id=str(cluster["proyecto_id"]), clave=cmd.clave, nombre=cmd.clave)
        async with self._uow:
            c = await self._cotizaciones.obtener(cmd.cotizacion_id, bloquear=True)
            if c is None:
                raise HojaNoEncontrada(f"No existe la cotización {cmd.cotizacion_id} o está fuera de tu alcance.")
            if c["estado"] != EstadoDeCotizacion.ACEPTADA:
                raise CotizacionYaResuelta("La obra nace de una cotización que el cliente aceptó.")
            if c["obra_id"] is not None:
                raise CotizacionYaResuelta(f"De esta cotización ya nació la obra {c['obra_clave']}.")
            if await self._cotizaciones.existe_obra(str(prototipo.clave)):
                raise ErrorDeHoja(f"Ya existe la obra {prototipo.clave}: usa otra clave.")
            nodos = await self._nodos(c["renglones"])
            prototipo_id = await self._prototipos.crear(
                {
                    "proyecto_id": prototipo.proyecto_id, "clave": await self._cotizaciones.clave_de_prototipo_libre(str(prototipo.clave)), "nombre": prototipo.nombre, "plantas": cmd.plantas,
                    "de_una_obra": True,
                }
            )
            await self._cotizaciones.crear_arbol_y_presupuesto(prototipo_id, nodos, nota=f"De la cotización {c['folio']}")
            obra = Obra.crear(
                cluster_id=str(cmd.cluster_id), clave=cmd.clave, prototipo_id=str(prototipo_id),
                residente_id=str(cmd.residente_id) if cmd.residente_id else None,
            )
            obra_id = await self._obras.crear(
                {
                    "cluster_id": obra.cluster_id, "clave": str(obra.clave), "prototipo_id": obra.prototipo_id, "residente_id": obra.residente_id,
                    "fecha_inicio": obra.fecha_inicio, "fecha_fin": obra.fecha_fin, "m2": obra.m2, "es_urba": obra.es_urba,
                }
            )
            await self._cotizaciones.cambiar(cmd.cotizacion_id, {"obra_id": obra_id})
            await self._uow.commit()
        return {"obra_id": obra_id, "partidas_sin_lugar": [n["nombre"] for n in nodos if n["tipo"] == "agrupador"]}

    async def _nodos(self, renglones: list[dict[str, Any]]) -> list[dict[str, Any]]:
        conceptos = [r for r in renglones if r["tipo"] == TipoRenglon.CONCEPTO]
        faltan = await self._cotizaciones.conceptos_que_ya_no_estan(sorted({r["concepto_id"] for r in conceptos if r["concepto_id"]}))
        claves = [str(r["clave"] or r["descripcion"]) for r in conceptos if r["concepto_id"] is None or r["concepto_id"] in faltan]
        if claves:
            raise ErrorDeHoja(f"Ya no están activos en el catálogo: {', '.join(sorted(set(claves)))}. Actívalos para crear la obra.")
        niveles, etapas = await self._cotizaciones.niveles_y_etapas()
        lugares = lugares_de_la_obra(renglones, [Lugar(**n) for n in niveles], [Lugar(**e) for e in etapas])
        # Ids nuevos: la misma hoja puede haber dado otra obra a través de una copia.
        nuevos = {r["id"]: uuid4() for r in renglones}
        return [
            {
                "id": nuevos[r["id"]], "parent_id": nuevos[r["parent_id"]] if r["parent_id"] else None, "tipo": n.tipo, "nombre": r["descripcion"],
                "clave": r["clave"], "concepto_id": r["concepto_id"], "nivel_id": n.nivel_id, "etapa_id": n.etapa_id, "orden": i,
                "cantidad": r["cantidad"] or Decimal(0), "ocurrencia": n.ocurrencia, "costo_unitario": r["costo_unitario"], "importe": r["costo"],
            }
            for i, (r, n) in enumerate(zip(renglones, lugares, strict=True))
        ]
