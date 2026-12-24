"""Armar el presupuesto para un cliente y pedir los precios que falten (0225).

La hoja copia las cantidades de lo cuantificado y toma los precios del catálogo global. Nadie captura un precio aquí: si falta, se
pide; Costos lo prepara y Control de obra lo autoriza en el catálogo.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.calcular_cpu import componentes_por_clave
from obractrl.application.casos_uso.cotizacion_al_cliente import CLAVE_FACTOR
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.application.puertos.repositorios import (
    RepositorioConceptos,
    RepositorioConfiguracion,
    RepositorioPresupuestos,
    UnidadDeTrabajo,
)
from obractrl.application.puertos.versiones_de_concepto import RepositorioCatalogoGlobal
from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.partes.cotizacion import FACTOR_POR_DEFECTO
from obractrl.domain.presupuesto.cotizacion_de_hoja import EstadoDeCotizacion, vencida
from obractrl.domain.presupuesto.explosion import RenglonAExplotar, explotar_hoja
from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    PartidaCuantificada,
    Renglon,
    TipoRenglon,
    agrupar_cuantificacion,
    calcular_hoja,
    validar_destino,
    validar_unidad,
)
from obractrl.domain.presupuesto.sobrecosto import (
    CONCEPTOS,
    ConceptoDeSobrecosto,
    ModoDeSobrecosto,
    Sobrecosto,
    desglosar,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion, TipoHijoExplosion

__all__ = ["ConsultarHojas", "EditarHoja", "ExplotarHoja", "HojaNoEncontrada", "PrecioYaDisponible", "SolicitarPrecio", "hoy", "renglon_de_dominio", "sobrecosto_de"]


class HojaNoEncontrada(LookupError):
    """La hoja, el renglón, el concepto o la solicitud no existe o está fuera del alcance."""


class PrecioYaDisponible(ErrorDeHoja):
    """No hay nada que pedir o que resolver."""


def hoy() -> date:
    """El día en México central (sin horario de verano): la vigencia termina con el día del cliente, no con el del servidor."""
    return datetime.now(timezone(timedelta(hours=-6))).date()


def renglon_de_dominio(f: dict[str, Any]) -> Renglon:
    return Renglon(
        id=f["id"], parent_id=f["parent_id"], tipo=TipoRenglon(f["tipo"]), orden=f["orden"], cantidad=f["cantidad"],
        precio=f["precio_unitario"], precio_de_catalogo=f["catalogo_precio"],
    )


def sobrecosto_de(h: dict[str, Any]) -> Sobrecosto:
    return Sobrecosto(
        modo=ModoDeSobrecosto(h["sobrecosto_modo"]), factor=h["factor"], ajusta=ConceptoDeSobrecosto(h["ajusta"]),
        capturados={c: h[f"pct_{c}"] for c in CONCEPTOS if h[f"pct_{c}"] is not None},
    )


def _columnas(s: Sobrecosto) -> dict[str, Any]:
    return {"sobrecosto_modo": str(s.modo), "factor": s.factor, "ajusta": str(s.ajusta), **{f"pct_{c}": s.capturados.get(c) for c in CONCEPTOS}}


class ConsultarHojas:
    def __init__(self, *, hojas: RepositorioHojas) -> None:
        self._hojas = hojas

    async def origenes(self) -> list[dict[str, Any]]:
        return await self._hojas.origenes()

    async def listar(self) -> list[dict[str, Any]]:
        por_hoja: dict[UUID, list[Renglon]] = defaultdict(list)
        for f in await self._hojas.renglones(None):
            por_hoja[f["hoja_id"]].append(renglon_de_dominio(f))
        dia = hoy()
        return [
            {
                **h,
                **asdict(calcular_hoja(por_hoja[h["id"]], sobrecosto_de(h).precio)[1]),
                "ultima_cotizacion": h["cotizacion_folio"]
                and {
                    "folio": h["cotizacion_folio"],
                    "estado": h["cotizacion_estado"],
                    "vencida": vencida(EstadoDeCotizacion(h["cotizacion_estado"]), h["cotizacion_vence_en"], hoy=dia),
                },
            }
            for h in await self._hojas.listar()
        ]

    async def detalle(self, hoja_id: UUID) -> dict[str, Any]:
        hoja = await self._hojas.obtener(hoja_id)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        filas = {f["id"]: f for f in await self._hojas.renglones(hoja_id)}
        sobrecosto = sobrecosto_de(hoja)
        calculados, resumen = calcular_hoja([renglon_de_dominio(f) for f in filas.values()], sobrecosto.precio)
        venta = {
            "modo": sobrecosto.modo, "factor": hoja["factor"], "ajusta": sobrecosto.ajusta,
            **asdict(desglosar(sobrecosto, costo=resumen.total, venta=resumen.total_venta)),
        }
        return {**hoja, **asdict(resumen), "venta": venta, "renglones": [{**filas[c.id], **asdict(c)} for c in calculados]}


class ExplotarHoja:
    """Los insumos que lleva la hoja, con la matriz de la versión con que se presupuestó cada renglón."""

    def __init__(self, *, hojas: RepositorioHojas, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos) -> None:
        self._hojas = hojas
        self._versiones = versiones
        self._conceptos = conceptos

    async def ejecutar(self, hoja_id: UUID) -> dict[str, Any]:
        if await self._hojas.obtener(hoja_id) is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        filas = [f for f in await self._hojas.renglones(hoja_id) if f["tipo"] == TipoRenglon.CONCEPTO]
        guardadas = await self._versiones.matrices_de(sorted({f["version_id"] for f in filas if f["version_id"] is not None}))
        directos = [r for m in guardadas.values() for r in m or []]
        hijos = sorted({str(r["concepto_hijo_id"]) for r in directos if r["concepto_hijo_id"]})
        claves = await self._versiones.claves_de(sorted({str(r["insumo_id"]) for r in directos if r["insumo_id"]}), hijos)
        composiciones, costos = componentes_por_clave(
            await self._conceptos.composicion_recursiva_de([UUID(x) for x in hijos]) if hijos else []
        )
        matrices = {v: tuple(self._componente(r, claves) for r in m or []) for v, m in guardadas.items()}
        explosion = explotar_hoja(
            [
                RenglonAExplotar(
                    clave=f["clave"] or "", descripcion=f["descripcion"], cantidad=f["cantidad"] or Decimal(0), precio=f["precio_unitario"],
                    matriz=matrices.get(f["version_id"]),
                )
                for f in filas
            ],
            composiciones, costos,
        )
        catalogo = await self._versiones.hijos([i.clave for i in explosion.insumos], [])
        return {
            **asdict(explosion),
            "insumos": [
                {**asdict(i), **{k: catalogo.get(("insumo", i.clave), {}).get(k) for k in ("descripcion", "unidad")}} for i in explosion.insumos
            ],
        }

    @staticmethod
    def _componente(r: dict[str, Any], claves: dict[str, str]) -> Componente:
        es_insumo = r["tipo_hijo"] == TipoHijoExplosion.INSUMO
        clave = claves.get(str(r["insumo_id"] or r["concepto_hijo_id"]), "(ya no está en el catálogo)")
        costo = Decimal(str(r.get("costo") or 0))
        return Componente(
            categoria=CategoriaExplosion(r["categoria"]), cantidad=Decimal(str(r["cantidad"] or 0)) or Decimal(str(r["rendimiento"] or 0)),
            clave_insumo=clave if es_insumo else None, clave_concepto=None if es_insumo else clave,
            costo_unitario=costo if es_insumo and costo else None, orden=int(r.get("orden") or 0),
        )


class _SobreUnaHoja:
    def __init__(self, *, hojas: RepositorioHojas, uow: UnidadDeTrabajo) -> None:
        self._hojas = hojas
        self._uow = uow

    async def _abierta(self, hoja_id: UUID) -> dict[str, Any]:
        hoja = await self._hojas.obtener(hoja_id, bloquear=True)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        if hoja["archivada_en"] is not None:
            raise ErrorDeHoja("La hoja está archivada: sácala del archivo para cambiarla.")
        return hoja

    async def _concepto(self, concepto_id: UUID) -> dict[str, Any]:
        concepto = await self._hojas.concepto(concepto_id)
        if concepto is None:
            raise HojaNoEncontrada(f"El concepto {concepto_id} no está activo en el catálogo.")
        return concepto

    async def _renglones(self, hoja_id: UUID, renglon_id: UUID | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        filas = await self._hojas.renglones(hoja_id)
        fila = next((f for f in filas if f["id"] == renglon_id), None)
        if renglon_id is not None and fila is None:
            raise HojaNoEncontrada(f"El renglón {renglon_id} no es de esta hoja.")
        return filas, fila or {}


class EditarHoja(_SobreUnaHoja):
    def __init__(self, *, hojas: RepositorioHojas, presupuestos: RepositorioPresupuestos, config: RepositorioConfiguracion, uow: UnidadDeTrabajo) -> None:
        super().__init__(hojas=hojas, uow=uow)
        self._presupuestos = presupuestos
        self._config = config

    async def crear(
        self, *, nombre: str, cliente: str | None, usuario_id: UUID, presupuesto_id: UUID | None = None, copiar_de: UUID | None = None
    ) -> UUID:
        """Vacía, con las cantidades de un presupuesto cuantificado o como copia de otra hoja (que conserva sus precios)."""
        if presupuesto_id is not None and copiar_de is not None:
            raise ErrorDeHoja("Elige una sola cosa: las cantidades de un presupuesto o la copia de otra hoja.")
        origen: str | None = None
        filas: list[dict[str, Any]] = []
        # Empieza con el factor con que la organización cotiza; una copia conserva el suyo.
        sobrecosto: dict[str, Any] = {"factor": await self._config.decimal(CLAVE_FACTOR, FACTOR_POR_DEFECTO)}
        if presupuesto_id is not None:
            origen, filas = await self._de_lo_cuantificado(presupuesto_id)
        elif copiar_de is not None:
            origen, filas, sobrecosto = await self._de_otra_hoja(copiar_de)
        async with self._uow:
            hoja_id = await self._hojas.crear(
                {"nombre": nombre, "cliente": cliente, "presupuesto_id": presupuesto_id, "origen": origen, "usuario_id": usuario_id}
            )
            await self._hojas.cambiar(hoja_id, sobrecosto)
            await self._hojas.agregar_renglones(hoja_id, filas)
            if presupuesto_id is not None:
                await self._hojas.tomar_precios(hoja_id, None)
            await self._uow.commit()
        return hoja_id

    async def _de_lo_cuantificado(self, presupuesto_id: UUID) -> tuple[str, list[dict[str, Any]]]:
        cabecera = await self._hojas.origen(presupuesto_id)
        if cabecera is None:
            raise HojaNoEncontrada(f"No existe el presupuesto {presupuesto_id} o todavía es un borrador.")
        nuevos = agrupar_cuantificacion(
            [
                PartidaCuantificada(
                    nivel=p["nivel"], etapa=p["etapa"], concepto_id=p["concepto_id"], clave=p["concepto_clave"],
                    descripcion=p["concepto_descripcion"] or "Concepto que ya no está en el catálogo", unidad=p["unidad_clave"], cantidad=p["cantidad"],
                )
                for p in await self._presupuestos.partidas(presupuesto_id)
            ]
        )
        ids = [uuid4() for _ in nuevos]
        filas = [
            {**asdict(n), "id": ids[i], "parent_id": None if n.padre is None else ids[n.padre], "orden": i} for i, n in enumerate(nuevos)
        ]
        return f"{cabecera['clave']} · versión {cabecera['version']}", filas

    async def _de_otra_hoja(self, hoja_id: UUID) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        hoja = await self._hojas.obtener(hoja_id)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        filas = {f["id"]: f for f in await self._hojas.renglones(hoja_id)}
        nuevos = {viejo: uuid4() for viejo in filas}
        # En el orden en que se leen: cada partida entra antes que lo que lleva dentro.
        en_orden = [filas[c.id] for c in calcular_hoja([renglon_de_dominio(f) for f in filas.values()])[0]]
        copias = [{**f, "id": nuevos[f["id"]], "parent_id": nuevos.get(f["parent_id"])} for f in en_orden]
        return f"Copia de {hoja['folio']}", copias, _columnas(sobrecosto_de(hoja))

    async def fijar_sobrecosto(self, hoja_id: UUID, sobrecosto: Sobrecosto) -> None:
        async with self._uow:
            await self._abierta(hoja_id)
            await self._hojas.cambiar(hoja_id, _columnas(sobrecosto))
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()

    async def cambiar(self, hoja_id: UUID, cambios: dict[str, Any], *, archivar: bool | None = None) -> None:
        async with self._uow:
            if archivar is None:
                await self._abierta(hoja_id)
            elif await self._hojas.obtener(hoja_id, bloquear=True) is None:
                raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
            if archivar is not None:
                cambios = {**cambios, "archivada_en": datetime.now(UTC) if archivar else None}
            await self._hojas.cambiar(hoja_id, cambios)
            await self._uow.commit()

    async def agregar(
        self, hoja_id: UUID, *, tipo: TipoRenglon, parent_id: UUID | None, concepto_id: UUID | None,
        descripcion: str | None, unidad: str | None, cantidad: Decimal | None,
    ) -> UUID:
        async with self._uow:
            await self._abierta(hoja_id)
            filas, _ = await self._renglones(hoja_id)
            validar_destino([renglon_de_dominio(f) for f in filas], parent_id, es_partida=tipo is TipoRenglon.PARTIDA)
            fila: dict[str, Any] = {
                "id": uuid4(), "tipo": tipo, "parent_id": parent_id, "descripcion": descripcion, "unidad": unidad,
                "orden": max((f["orden"] for f in filas if f["parent_id"] == parent_id), default=-1) + 1,
            }
            if tipo is TipoRenglon.CONCEPTO:
                fila["cantidad"] = cantidad if cantidad is not None else Decimal(0)
                if concepto_id is not None:
                    concepto = await self._concepto(concepto_id)
                    fila |= {"concepto_id": concepto_id, **{k: concepto[k] for k in ("clave", "descripcion", "unidad")}}
                elif not (unidad or "").strip():
                    raise ErrorDeHoja("Un concepto que no está en el catálogo lleva su descripción y su unidad.")
            if not (fila["descripcion"] or "").strip():
                raise ErrorDeHoja("Falta la descripción.")
            await self._hojas.agregar_renglones(hoja_id, [fila])
            if concepto_id is not None:
                await self._hojas.tomar_precios(hoja_id, [fila["id"]])
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()
        return UUID(str(fila["id"]))

    async def cambiar_renglon(self, hoja_id: UUID, renglon_id: UUID, cambios: dict[str, Any]) -> None:
        async with self._uow:
            await self._abierta(hoja_id)
            filas, fila = await self._renglones(hoja_id, renglon_id)
            nuevos: dict[str, Any] = {}
            es_partida = fila["tipo"] == TipoRenglon.PARTIDA
            if "parent_id" in cambios and cambios["parent_id"] != fila["parent_id"]:
                destino = cambios["parent_id"]
                validar_destino([renglon_de_dominio(f) for f in filas], destino, mueve=renglon_id, es_partida=es_partida)
                nuevos |= {"parent_id": destino, "orden": max((f["orden"] for f in filas if f["parent_id"] == destino), default=-1) + 1}
            if cambios.get("cantidad") is not None:
                if es_partida:
                    raise ErrorDeHoja("La cantidad es de los conceptos; una partida suma los suyos.")
                nuevos["cantidad"] = cambios["cantidad"]
            for campo in ("descripcion", "unidad"):
                if cambios.get(campo) is None:
                    continue
                if fila["concepto_id"] is not None:
                    raise ErrorDeHoja("La descripción y la unidad de este renglón son las del catálogo.")
                nuevos[campo] = cambios[campo]
            version = cambios.get("version_id")
            if version is not None:
                if fila["concepto_id"] is None or not await self._hojas.version_activa(version, fila["concepto_id"]):
                    raise ErrorDeHoja("Esa versión no está activa o no tiene precio.")
                nuevos |= {"version_id": version, "version_fija": True}
            await self._hojas.cambiar_renglon(renglon_id, nuevos)
            if version is not None:
                await self._hojas.tomar_precios(hoja_id, [renglon_id])
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()

    async def mover(self, hoja_id: UUID, renglon_id: UUID, *, sube: bool) -> None:
        """Un lugar entre los de su misma partida. En la orilla no hace nada."""
        async with self._uow:
            await self._abierta(hoja_id)
            filas, fila = await self._renglones(hoja_id, renglon_id)
            hermanos = [f["id"] for f in sorted((f for f in filas if f["parent_id"] == fila["parent_id"]), key=lambda f: (f["orden"], str(f["id"])))]
            i = hermanos.index(renglon_id)
            j = i - 1 if sube else i + 1
            if 0 <= j < len(hermanos):
                hermanos[i], hermanos[j] = hermanos[j], hermanos[i]
                for orden, hermano in enumerate(hermanos):
                    await self._hojas.cambiar_renglon(hermano, {"orden": orden})
                await self._hojas.tocar(hoja_id)
            await self._uow.commit()

    async def quitar(self, hoja_id: UUID, renglon_id: UUID) -> None:
        async with self._uow:
            await self._abierta(hoja_id)
            await self._renglones(hoja_id, renglon_id)
            await self._hojas.borrar_renglon(renglon_id)
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()

    async def tomar_precios(self, hoja_id: UUID, renglones: list[UUID] | None) -> int:
        async with self._uow:
            await self._abierta(hoja_id)
            cambiados = await self._hojas.tomar_precios(hoja_id, renglones)
            if cambiados:
                await self._hojas.tocar(hoja_id)
            await self._uow.commit()
        return cambiados


class SolicitarPrecio(_SobreUnaHoja):
    async def listar(self, estado: str | None) -> list[dict[str, Any]]:
        return await self._hojas.solicitudes(estado)

    async def desde_renglon(self, hoja_id: UUID, renglon_id: UUID, *, usuario_id: UUID, nota: str | None) -> UUID:
        async with self._uow:
            await self._abierta(hoja_id)
            _, fila = await self._renglones(hoja_id, renglon_id)
            if fila["tipo"] == TipoRenglon.PARTIDA:
                raise ErrorDeHoja("El precio se pide de un concepto, no de una partida.")
            solicitud = await self._pedir(
                concepto_id=fila["concepto_id"], renglon_id=renglon_id, hoja_id=hoja_id, descripcion=fila["descripcion"],
                unidad=fila["unidad"], usuario_id=usuario_id, nota=nota,
            )
            await self._uow.commit()
        return solicitud

    async def de_un_concepto(self, concepto_id: UUID, *, usuario_id: UUID, nota: str | None) -> UUID:
        async with self._uow:
            concepto = await self._concepto(concepto_id)
            solicitud = await self._pedir(
                concepto_id=concepto_id, renglon_id=None, hoja_id=None, descripcion=concepto["descripcion"], unidad=concepto["unidad"],
                usuario_id=usuario_id, nota=nota,
            )
            await self._uow.commit()
        return solicitud

    async def _pedir(self, **datos: Any) -> UUID:
        """Si ya está pedido, es la misma solicitud: Costos no recibe dos veces lo mismo."""
        if datos["concepto_id"] is not None and ((await self._concepto(datos["concepto_id"]))["precio"] or 0) > 0:
            raise PrecioYaDisponible("Ese concepto ya tiene precio en el catálogo: actualiza los precios de la hoja.")
        previa = await self._hojas.solicitud_pendiente(concepto_id=datos["concepto_id"], renglon_id=datos["renglon_id"])
        return previa or await self._hojas.crear_solicitud(datos)

    async def _pendiente(self, solicitud_id: UUID) -> dict[str, Any]:
        solicitud = await self._hojas.solicitud(solicitud_id, bloquear=True)
        if solicitud is None:
            raise HojaNoEncontrada(f"No existe la solicitud {solicitud_id} o está fuera de tu alcance.")
        if solicitud["estado"] != "pendiente":
            raise PrecioYaDisponible("Esa solicitud ya se resolvió.")
        return solicitud

    async def ligar(self, solicitud_id: UUID, concepto_id: UUID, *, usuario_id: UUID) -> None:
        """Lo que se pidió fuera del catálogo ya es este concepto. Si tiene precio, queda atendida; si no, sigue pendiente hasta que lo tenga."""
        async with self._uow:
            solicitud = await self._pendiente(solicitud_id)
            if solicitud["concepto_id"] is not None:
                raise ErrorDeHoja("La solicitud ya es de un concepto del catálogo.")
            concepto = await self._concepto(concepto_id)
            validar_unidad(solicitud["unidad"], concepto["unidad"])
            if solicitud["renglon_id"] is not None:
                await self._hojas.cambiar_renglon(
                    solicitud["renglon_id"], {"concepto_id": concepto_id, **{k: concepto[k] for k in ("clave", "descripcion", "unidad")}}
                )
            cambios: dict[str, Any] = {"concepto_id": concepto_id}
            if (concepto["precio"] or 0) > 0:
                cambios |= {"estado": "atendida", "resuelta_por": usuario_id, "resuelta_en": datetime.now(UTC)}
            await self._hojas.cambiar_solicitud(solicitud_id, cambios)
            await self._uow.commit()

    async def rechazar(self, solicitud_id: UUID, *, usuario_id: UUID, respuesta: str) -> None:
        async with self._uow:
            await self._pendiente(solicitud_id)
            await self._hojas.cambiar_solicitud(
                solicitud_id, {"estado": "rechazada", "respuesta": respuesta, "resuelta_por": usuario_id, "resuelta_en": datetime.now(UTC)}
            )
            await self._uow.commit()
