"""Armar el presupuesto para un cliente y pedir los precios que falten (0225).

La hoja copia las cantidades de lo cuantificado y toma los precios del catálogo global. Nadie captura un precio aquí: si falta, se
pide; Costos lo prepara y Control de obra lo autoriza en el catálogo.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.calcular_cpu import componentes_por_clave
from obractrl.application.casos_uso.cotizacion_al_cliente import CLAVE_FACTOR
from obractrl.application.eventos import PreciosPedidos, PublicadorEventos
from obractrl.application.puertos.excel_del_cliente import ArchivoDelCliente
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.application.puertos.repositorios import (
    RepositorioConceptos,
    RepositorioConfiguracion,
    RepositorioPresupuestos,
    RepositorioUnidades,
    UnidadDeTrabajo,
)
from obractrl.application.puertos.versiones_de_concepto import RepositorioCatalogoGlobal
from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.partes.cotizacion import FACTOR_POR_DEFECTO
from obractrl.domain.presupuesto.correspondencia import Unidades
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
from obractrl.domain.presupuesto.simulacion import simular
from obractrl.domain.presupuesto.sobrecosto import (
    CONCEPTOS,
    ConceptoDeSobrecosto,
    ModoDeSobrecosto,
    Sobrecosto,
    bajo_el_minimo,
    desglosar,
    factor_inicial,
    minimo_que_rige,
    validar_minimo,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion, Rol, TipoHijoExplosion

__all__ = [
    "CLAVE_MINIMO", "ConMatrices", "ConsultarHojas", "EditarHoja", "ExplotarHoja", "HojaNoEncontrada", "PrecioYaDisponible", "SimularHoja",
    "SobreUnaHoja", "SobrecostoMinimo", "SolicitarPrecio", "como_lo_lee_el_cliente", "datos_de_la_hoja", "hoy", "minimo_de_la_organizacion",
    "renglon_de_dominio", "sobrecosto_de", "unidades_del_catalogo",
]

CLAVE_MINIMO = "sobrecosto_minimo_pct"
"""Configurable: el sobrecosto más bajo con que se cotiza, en porcentaje sobre el costo directo."""


class HojaNoEncontrada(LookupError):
    """La hoja, el renglón, el concepto o la solicitud no existe o está fuera del alcance."""


class PrecioYaDisponible(ErrorDeHoja):
    """No hay nada que pedir o que resolver."""


def hoy() -> date:
    """El día en México central (sin horario de verano): la vigencia termina con el día del cliente, no con el del servidor."""
    return datetime.now(timezone(timedelta(hours=-6))).date()


def datos_de_la_hoja(h: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    """El encabezado de lo que se imprime de ella para uso interno."""
    cliente = (("Cliente", h["cliente"]),) if h["cliente"] else ()
    return (*cliente, ("Proyecto", h["nombre"]), ("Presupuesto", h["folio"]), ("Fecha", f"{hoy():%d/%m/%Y}"))


def renglon_de_dominio(f: dict[str, Any]) -> Renglon:
    return Renglon(
        id=f["id"], parent_id=f["parent_id"], tipo=TipoRenglon(f["tipo"]), orden=f["orden"], cantidad=f["cantidad"],
        precio=f["precio_unitario"], precio_de_catalogo=f["catalogo_precio"],
    )


def como_lo_lee_el_cliente(r: dict[str, Any]) -> dict[str, Any]:
    """Lo que llegó en su catálogo va con su clave, su texto y su unidad. La obra que nazca de aquí usa los nuestros."""
    return r if r.get("descripcion_cliente") is None else {**r, **{c: r[f"{c}_cliente"] for c in ("clave", "descripcion", "unidad")}}


def sobrecosto_de(h: dict[str, Any]) -> Sobrecosto:
    return Sobrecosto(
        modo=ModoDeSobrecosto(h["sobrecosto_modo"]), factor=h["factor"], ajusta=ConceptoDeSobrecosto(h["ajusta"]),
        capturados={c: h[f"pct_{c}"] for c in CONCEPTOS if h[f"pct_{c}"] is not None},
    )


def _por_pedir(filas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Los renglones cuyo precio falta y nadie ha pedido, uno por concepto. Lo rechazado no se vuelve a pedir en bloque."""
    pedir: dict[Any, dict[str, Any]] = {}
    for f in filas:
        falta = f["tipo"] == TipoRenglon.CONCEPTO and f["precio_unitario"] is None and f["catalogo_precio"] is None
        if falta and f["solicitud_id"] is None and f["rechazo"] is None:
            pedir.setdefault(f["concepto_id"] or f["id"], f)
    return list(pedir.values())


_TAMBIEN_SE_COPIA = ("semanas", "arranque", "anticipo_pct", "estimaciones_cada", "dias_de_cobro", "tasa_anual_pct", "archivo_cliente_id")
"""Lo que una copia conserva además del sobrecosto: cuánto dura, cómo paga el cliente y el Excel que mandó."""


def _columnas(s: Sobrecosto) -> dict[str, Any]:
    return {"sobrecosto_modo": str(s.modo), "factor": s.factor, "ajusta": str(s.ajusta), **{f"pct_{c}": s.capturados.get(c) for c in CONCEPTOS}}


async def minimo_de_la_organizacion(config: RepositorioConfiguracion) -> Decimal | None:
    valor = await config.obtener(CLAVE_MINIMO)
    return None if valor is None else Decimal(str(valor))


async def unidades_del_catalogo(unidades: RepositorioUnidades) -> dict[str, list[str]]:
    """Cada una con sus otros nombres. También las inactivas: todavía hay conceptos en ellas."""
    return {u["clave"]: [u["nombre"], *(u["sinonimos"] or [])] for u in await unidades.listar(solo_activos=False)}


class SobrecostoMinimo:
    """Lo ve quien arma presupuestos; lo fija Control de obra."""

    def __init__(self, *, config: RepositorioConfiguracion, uow: UnidadDeTrabajo) -> None:
        self._config = config
        self._uow = uow

    async def ver(self) -> Decimal | None:
        return await minimo_de_la_organizacion(self._config)

    async def fijar(self, pct: Decimal | None) -> None:
        async with self._uow:
            await self._config.fijar(CLAVE_MINIMO, None if pct is None else float(pct))
            await self._uow.commit()


class ConsultarHojas:
    def __init__(self, *, hojas: RepositorioHojas, config: RepositorioConfiguracion) -> None:
        self._hojas = hojas
        self._config = config

    async def origenes(self) -> list[dict[str, Any]]:
        return await self._hojas.origenes()

    async def listar(self) -> list[dict[str, Any]]:
        por_hoja: dict[UUID, list[Renglon]] = defaultdict(list)
        for f in await self._hojas.renglones(None):
            por_hoja[f["hoja_id"]].append(renglon_de_dominio(f))
        dia, minimo = hoy(), await minimo_de_la_organizacion(self._config)
        return [
            {
                **h,
                "bajo_el_minimo": bajo_el_minimo(sobrecosto_de(h).pct, minimo_que_rige(minimo, h["minimo_autorizado_pct"])),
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
        minimo = await minimo_de_la_organizacion(self._config)
        rige = minimo_que_rige(minimo, hoja["minimo_autorizado_pct"])
        bajo = bajo_el_minimo(sobrecosto.pct, rige)
        venta = {
            "modo": sobrecosto.modo, "factor": hoja["factor"], "ajusta": sobrecosto.ajusta, "minimo_pct": rige, "minimo_de_la_organizacion_pct": minimo,
            **{c: hoja[c] for c in ("minimo_autorizado_por", "minimo_autorizado_en")},
            **asdict(desglosar(sobrecosto, costo=resumen.total, venta=resumen.total_venta)),
        }
        return {
            **hoja, **asdict(resumen), "bajo_el_minimo": bajo, "venta": venta, "por_pedir": len(_por_pedir(list(filas.values()))),
            "renglones": [{**filas[c.id], **asdict(c)} for c in calculados],
        }


class ConMatrices:
    """Cada renglón con la matriz de la versión con que se presupuestó."""

    def __init__(self, *, hojas: RepositorioHojas, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos) -> None:
        self._hojas = hojas
        self._versiones = versiones
        self._conceptos = conceptos

    async def _hoja(self, hoja_id: UUID) -> dict[str, Any]:
        hoja = await self._hojas.obtener(hoja_id)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        return hoja

    async def _leer(
        self, de_la_hoja: list[dict[str, Any]]
    ) -> tuple[list[tuple[UUID, RenglonAExplotar]], dict[str, list[Componente]], dict[str, Decimal]]:
        """Sus conceptos, las matrices que van dentro de otras y el costo de catálogo de los insumos que no traen el suyo."""
        filas = [f for f in de_la_hoja if f["tipo"] == TipoRenglon.CONCEPTO]
        guardadas = await self._versiones.matrices_de(sorted({f["version_id"] for f in filas if f["version_id"] is not None}))
        directos = [r for m in guardadas.values() for r in m or []]
        hijos = sorted({str(r["concepto_hijo_id"]) for r in directos if r["concepto_hijo_id"]})
        claves = await self._versiones.claves_de(sorted({str(r["insumo_id"]) for r in directos if r["insumo_id"]}), hijos)
        composiciones, costos = componentes_por_clave(
            await self._conceptos.composicion_recursiva_de([UUID(x) for x in hijos]) if hijos else []
        )
        matrices = {v: tuple(self._componente(r, claves) for r in m or []) for v, m in guardadas.items()}
        renglones = [
            (
                f["id"],
                RenglonAExplotar(
                    clave=f["clave"] or "", descripcion=f["descripcion"], cantidad=f["cantidad"] or Decimal(0), precio=f["precio_unitario"],
                    matriz=matrices.get(f["version_id"]),
                ),
            )
            for f in filas
        ]
        return renglones, composiciones, costos

    @staticmethod
    def _del_catalogo(insumo: dict[str, Any] | None) -> dict[str, Any]:
        i = insumo or {}
        return {"insumo_id": i.get("id"), "descripcion": i.get("descripcion"), "unidad": i.get("unidad")}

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


class ExplotarHoja(ConMatrices):
    """Los insumos que lleva la hoja."""

    async def ejecutar(self, hoja_id: UUID) -> dict[str, Any]:
        await self._hoja(hoja_id)
        renglones, composiciones, costos = await self._leer(await self._hojas.renglones(hoja_id))
        explosion = explotar_hoja([r for _, r in renglones], composiciones, costos)
        catalogo = await self._versiones.hijos([i.clave for i in explosion.insumos], [])
        return {
            **asdict(explosion),
            "insumos": [{**asdict(i), **self._del_catalogo(catalogo.get(("insumo", i.clave)))} for i in explosion.insumos],
        }


class SimularHoja(ConMatrices):
    """Cuánto se movería la hoja con otros costos de insumo. No guarda nada."""

    def __init__(
        self, *, hojas: RepositorioHojas, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos, config: RepositorioConfiguracion
    ) -> None:
        super().__init__(hojas=hojas, versiones=versiones, conceptos=conceptos)
        self._config = config

    async def ejecutar(self, hoja_id: UUID, cambios_pct: dict[str, Decimal], *, costos_de_hoy: bool) -> dict[str, Any]:
        """`cambios_pct`: clave del insumo → cuánto sube o baja. Con `costos_de_hoy` se parte del catálogo y no de la matriz guardada."""
        hoja = await self._hoja(hoja_id)
        renglones, composiciones, costos = await self._leer(await self._hojas.renglones(hoja_id))
        claves = {c.clave_insumo for m in (*(r.matriz or () for _, r in renglones), *composiciones.values()) for c in m if c.clave_insumo}
        catalogo = await self._versiones.hijos(sorted(claves), [])
        de_hoy = {c: Decimal(str(f["costo"])) for (_, c), f in catalogo.items() if f["costo"] is not None} if costos_de_hoy else {}

        def _cambiar(clave: str, costo: Decimal) -> Decimal:
            nuevo = de_hoy.get(clave, costo)
            pct = cambios_pct.get(clave)
            return nuevo if not pct else (nuevo * (1 + pct / 100)).quantize(Decimal("0.0001"), ROUND_HALF_UP)

        sobrecosto = sobrecosto_de(hoja)
        s = simular(renglones, composiciones, costos, cambiar=_cambiar, vender=sobrecosto.precio)
        minimo = minimo_que_rige(await minimo_de_la_organizacion(self._config), hoja["minimo_autorizado_pct"])
        return {
            **asdict(s), "sobrecosto_pct": sobrecosto.pct, "minimo_pct": minimo,
            "bajo_el_minimo": s.sobrecosto_sin_subir_pct is not None and bajo_el_minimo(s.sobrecosto_sin_subir_pct, minimo),
            "sin_costo_hoy": sorted(claves - de_hoy.keys()) if costos_de_hoy else [],
            "insumos": [{**asdict(i), **self._del_catalogo(catalogo.get(("insumo", i.clave)))} for i in s.insumos],
        }


class SobreUnaHoja:
    def __init__(self, *, hojas: RepositorioHojas, unidades: RepositorioUnidades, uow: UnidadDeTrabajo) -> None:
        self._hojas = hojas
        self._unidades = unidades
        self._uow = uow

    async def _abierta(self, hoja_id: UUID) -> dict[str, Any]:
        hoja = await self._hojas.obtener(hoja_id, bloquear=True)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        if hoja["archivada_en"] is not None:
            raise ErrorDeHoja("La hoja está archivada: sácala del archivo para cambiarla.")
        return hoja

    async def _concepto(self, concepto_id: UUID) -> dict[str, Any]:
        concepto = (await self._hojas.conceptos([concepto_id])).get(concepto_id)
        if concepto is None:
            raise HojaNoEncontrada(f"El concepto {concepto_id} no está activo en el catálogo.")
        return concepto

    async def _concepto_para(self, unidad: str | None, concepto_id: UUID) -> dict[str, Any]:
        """El concepto, si se mide igual que el renglón que lo va a llevar."""
        concepto = await self._concepto(concepto_id)
        validar_unidad(unidad, concepto["unidad"], Unidades(await unidades_del_catalogo(self._unidades)))
        return concepto

    async def _renglones(self, hoja_id: UUID, renglon_id: UUID | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        filas = await self._hojas.renglones(hoja_id)
        fila = next((f for f in filas if f["id"] == renglon_id), None)
        if renglon_id is not None and fila is None:
            raise HojaNoEncontrada(f"El renglón {renglon_id} no es de esta hoja.")
        return filas, fila or {}


class EditarHoja(SobreUnaHoja):
    def __init__(
        self, *, hojas: RepositorioHojas, unidades: RepositorioUnidades, presupuestos: RepositorioPresupuestos, config: RepositorioConfiguracion,
        uow: UnidadDeTrabajo,
    ) -> None:
        super().__init__(hojas=hojas, unidades=unidades, uow=uow)
        self._presupuestos = presupuestos
        self._config = config

    async def crear(
        self, *, nombre: str, cliente: str | None, usuario_id: UUID, presupuesto_id: UUID | None = None, copiar_de: UUID | None = None,
        del_cliente: tuple[ArchivoDelCliente, list[dict[str, Any]]] | None = None,
    ) -> UUID:
        """Vacía, con las cantidades de un presupuesto cuantificado, como copia de otra hoja (que conserva sus precios) o con los renglones
        de un catálogo del cliente, que se queda guardado para devolvérselo con precios."""
        if presupuesto_id is not None and copiar_de is not None:
            raise ErrorDeHoja("Elige una sola cosa: las cantidades de un presupuesto o la copia de otra hoja.")
        suyo, filas = del_cliente or (None, [])
        origen = None if suyo is None else f"{suyo.nombre} (catálogo del cliente)"
        # Empieza con el factor con que la organización cotiza; una copia conserva el suyo, pero no lo que se autorizó para la otra.
        minimo = await minimo_de_la_organizacion(self._config)
        inicial: dict[str, Any] = {"factor": factor_inicial(await self._config.decimal(CLAVE_FACTOR, FACTOR_POR_DEFECTO), minimo)}
        if presupuesto_id is not None:
            origen, filas = await self._de_lo_cuantificado(presupuesto_id)
        elif copiar_de is not None:
            origen, filas, inicial = await self._de_otra_hoja(copiar_de)
        async with self._uow:
            hoja_id = await self._hojas.crear(
                {"nombre": nombre, "cliente": cliente, "presupuesto_id": presupuesto_id, "origen": origen, "usuario_id": usuario_id}
            )
            if suyo is not None:
                inicial["archivo_cliente_id"] = await self._hojas.guardar_archivo_del_cliente(suyo)
            await self._hojas.cambiar(hoja_id, inicial)
            await self._hojas.agregar_renglones(hoja_id, filas)
            if copiar_de is None:
                await self._hojas.tomar_precios(hoja_id, None)
            else:
                await self._hojas.copiar_gastos(de=copiar_de, a=hoja_id)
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
        return f"Copia de {hoja['folio']}", copias, _columnas(sobrecosto_de(hoja)) | {c: hoja[c] for c in _TAMBIEN_SE_COPIA}

    async def fijar_sobrecosto(self, hoja_id: UUID, sobrecosto: Sobrecosto, *, rol: Rol, usuario_id: UUID) -> None:
        """Por debajo del mínimo solo lo guarda Control de obra: con eso autoriza ese piso para esta hoja."""
        autoriza = rol is Rol.CONTROL_OBRA
        async with self._uow:
            hoja = await self._abierta(hoja_id)
            minimo = await minimo_de_la_organizacion(self._config)
            validar_minimo(sobrecosto.pct, minimo_que_rige(minimo, hoja["minimo_autorizado_pct"]), autoriza=autoriza)
            cambios = _columnas(sobrecosto)
            if autoriza:
                baja = bajo_el_minimo(sobrecosto.pct, minimo)
                cambios |= {
                    "minimo_autorizado_pct": sobrecosto.pct.quantize(Decimal("0.01"), ROUND_HALF_UP) if baja else None,
                    "minimo_autorizado_por": usuario_id if baja else None, "minimo_autorizado_en": datetime.now(UTC) if baja else None,
                }
            await self._hojas.cambiar(hoja_id, cambios)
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
            if "concepto_id" in cambios and cambios["concepto_id"] != fila["concepto_id"]:
                otro = await self._otro_concepto(fila, cambios["concepto_id"])
                nuevos |= otro
                fila = {**fila, **otro}
            nuevos |= self._otro_texto(fila, cambios)
            version = cambios.get("version_id")
            if version is not None:
                if fila["concepto_id"] is None or not await self._hojas.version_activa(version, fila["concepto_id"]):
                    raise ErrorDeHoja("Esa versión no está activa o no tiene precio.")
                nuevos |= {"version_id": version, "version_fija": True}
            await self._hojas.cambiar_renglon(renglon_id, nuevos)
            if version is not None or nuevos.get("concepto_id") is not None:
                await self._hojas.tomar_precios(hoja_id, [renglon_id])
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()

    async def _otro_concepto(self, fila: dict[str, Any], concepto_id: UUID | None) -> dict[str, Any]:
        """El renglón pasa a ser ese concepto o, sin él, queda fuera del catálogo. El precio que traía era del anterior."""
        if fila["tipo"] == TipoRenglon.PARTIDA:
            raise ErrorDeHoja("Una partida agrupa conceptos: no es uno del catálogo.")
        otro: dict[str, Any] = {"concepto_id": concepto_id, **dict.fromkeys(("version_id", "precio_unitario", "precio_destajo")), "version_fija": False}
        if concepto_id is None:
            if fila["descripcion_cliente"] is None:
                raise ErrorDeHoja("Este renglón salió del catálogo: quítalo y agrega uno fuera de catálogo.")
            return {**otro, "clave": None, "descripcion": fila["descripcion_cliente"]}
        concepto = await self._concepto_para(fila["unidad"], concepto_id)
        return {**otro, **{k: concepto[k] for k in ("clave", "descripcion", "unidad")}}

    @staticmethod
    def _otro_texto(fila: dict[str, Any], cambios: dict[str, Any]) -> dict[str, Any]:
        """Lo que llegó en la lista de un cliente se corrige en lo que él lee; la descripción del catálogo no se toca."""
        del_catalogo, del_cliente = fila["concepto_id"] is not None, fila["descripcion_cliente"] is not None
        nuevos: dict[str, Any] = {}
        for campo in ("descripcion", "unidad"):
            if cambios.get(campo) is None:
                continue
            if del_catalogo and not (del_cliente and campo == "descripcion"):
                raise ErrorDeHoja("La descripción y la unidad de este renglón son las del catálogo.")
            if not del_catalogo:
                nuevos[campo] = cambios[campo]
            if del_cliente:
                nuevos[f"{campo}_cliente"] = cambios[campo]
        return nuevos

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


class SolicitarPrecio(SobreUnaHoja):
    def __init__(self, *, hojas: RepositorioHojas, unidades: RepositorioUnidades, uow: UnidadDeTrabajo, eventos: PublicadorEventos) -> None:
        super().__init__(hojas=hojas, unidades=unidades, uow=uow)
        self._eventos = eventos

    async def listar(self, estado: str | None) -> list[dict[str, Any]]:
        return await self._hojas.solicitudes(estado)

    async def resumen(self, usuario_id: UUID) -> dict[str, int]:
        """Lo que falta por atender, para el menú."""
        return await self._hojas.resumen_de_precios(usuario_id)

    async def desde_renglon(self, hoja_id: UUID, renglon_id: UUID, *, usuario_id: UUID, nota: str | None) -> UUID:
        async with self._uow:
            await self._abierta(hoja_id)
            _, fila = await self._renglones(hoja_id, renglon_id)
            if fila["tipo"] == TipoRenglon.PARTIDA:
                raise ErrorDeHoja("El precio se pide de un concepto, no de una partida.")
            solicitud, nueva = await self._pedir(self._de_la_fila(fila, hoja_id, usuario_id, nota))
            await self._uow.commit()
        await self._anunciar([solicitud] if nueva else [], usuario_id)
        return solicitud

    async def de_un_concepto(self, concepto_id: UUID, *, usuario_id: UUID, nota: str | None) -> UUID:
        async with self._uow:
            concepto = await self._concepto(concepto_id)
            solicitud, nueva = await self._pedir(
                {
                    "concepto_id": concepto_id, "renglon_id": None, "hoja_id": None, "descripcion": concepto["descripcion"],
                    "unidad": concepto["unidad"], "usuario_id": usuario_id, "nota": nota,
                }
            )
            await self._uow.commit()
        await self._anunciar([solicitud] if nueva else [], usuario_id)
        return solicitud

    async def lo_que_falta(self, hoja_id: UUID, *, usuario_id: UUID, nota: str | None) -> int:
        """De una vez, los precios que la hoja no tiene y nadie ha pedido. Es un solo aviso."""
        async with self._uow:
            await self._abierta(hoja_id)
            filas, _ = await self._renglones(hoja_id)
            nuevas = [await self._hojas.crear_solicitud(self._de_la_fila(f, hoja_id, usuario_id, nota)) for f in _por_pedir(filas)]
            await self._uow.commit()
        await self._anunciar(nuevas, usuario_id)
        return len(nuevas)

    @staticmethod
    def _de_la_fila(fila: dict[str, Any], hoja_id: UUID, usuario_id: UUID, nota: str | None) -> dict[str, Any]:
        return {
            "concepto_id": fila["concepto_id"], "renglon_id": fila["id"], "hoja_id": hoja_id, "descripcion": fila["descripcion"],
            "unidad": fila["unidad"], "usuario_id": usuario_id, "nota": nota,
        }

    async def _pedir(self, datos: dict[str, Any]) -> tuple[UUID, bool]:
        """Si ya está pedido, es la misma solicitud: Costos no recibe dos veces lo mismo."""
        if datos["concepto_id"] is not None and ((await self._concepto(datos["concepto_id"]))["precio"] or 0) > 0:
            raise PrecioYaDisponible("Ese concepto ya tiene precio en el catálogo: actualiza los precios de la hoja.")
        previa = await self._hojas.solicitud_pendiente(concepto_id=datos["concepto_id"], renglon_id=datos["renglon_id"])
        return (previa, False) if previa else (await self._hojas.crear_solicitud(datos), True)

    async def _anunciar(self, nuevas: list[UUID], usuario_id: UUID) -> None:
        if nuevas:
            await self._eventos.publicar(PreciosPedidos(tuple(nuevas), usuario_id))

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
            concepto = await self._concepto_para(solicitud["unidad"], concepto_id)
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
