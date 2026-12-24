"""El catálogo global: cada concepto con sus versiones, su matriz y su precio (0223).

- `ConsultarCatalogoGlobal`: la lista y el detalle de un concepto.
- `PrepararPrecio`: Costos (o Control de obra) cambia la matriz o captura el precio; queda en borrador o se manda a autorizar.
- `DecidirVersion`: Control de obra autoriza, devuelve, retira o elige la principal.

Las cuentas son las del APU (`domain.catalogos.apu`): el costo de una matriz o auxiliar es el que resulta de explotarlo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.calcular_cpu import (
    ConceptoNoEncontrado,
    componentes_por_clave,
)
from obractrl.application.eventos import (
    PrecioDevuelto,
    PrecioPorAutorizar,
    PublicadorEventos,
)
from obractrl.application.puertos.repositorios import (
    RepositorioConceptos,
    UnidadDeTrabajo,
)
from obractrl.application.puertos.versiones_de_concepto import RepositorioCatalogoGlobal
from obractrl.domain.catalogos.apu import Componente, LineaExplosion, explotar
from obractrl.domain.catalogos.version_global import (
    ABIERTAS,
    ErrorDeVersion,
    EstadoDeVersion,
    RenglonDeMatriz,
    comparar_matrices,
    estado_al_guardar,
    precio_capturado,
    validar_que_autoriza,
    validar_transicion,
    verificar_que_se_puede_enviar,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion, Rol, TipoHijoExplosion
from obractrl.domain.shared.valores import PrecioUnitario

__all__ = [
    "ComandoPrepararPrecio",
    "ConVersiones",
    "ConsultarCatalogoGlobal",
    "DecidirVersion",
    "MatrizCambio",
    "PrepararPrecio",
    "RenglonPropuesto",
    "VersionNoEncontrada",
]


class VersionNoEncontrada(LookupError):
    """La versión no existe o está fuera del alcance."""


class MatrizCambio(ErrorDeVersion):
    """La matriz en vigor ya no es la que había cuando se preparó el precio."""


@dataclass(frozen=True, slots=True)
class RenglonPropuesto:
    tipo_hijo: TipoHijoExplosion
    clave: str
    categoria: CategoriaExplosion
    cantidad: Decimal
    costo_unitario: Decimal | None = None
    """Solo para insumos. Nulo: el costo de catálogo de hoy."""


@dataclass(frozen=True, slots=True)
class ComandoPrepararPrecio:
    concepto_id: UUID
    usuario_id: UUID
    rol: Rol
    enviar: bool
    motivo: str
    version_id: UUID | None = None
    """De qué versión es el precio; sin ella, de la principal."""
    renglones: tuple[RenglonPropuesto, ...] | None = field(default=None)
    """La matriz completa. Nulo: la que ya tiene."""
    precio_unitario: Decimal | None = None
    precio_destajo: Decimal | None = None
    """Precio capturado. Nulos los dos: se calcula de la matriz."""


def _dec(valor: Any) -> Decimal:
    return Decimal(str(valor or 0))


def _cantidad(renglon: dict[str, Any]) -> Decimal:
    """`cantidad`, o `rendimiento` si aquella es cero: la misma lectura que hace el APU."""
    return _dec(renglon["cantidad"]) or _dec(renglon["rendimiento"])


class ConVersiones:
    """Lo común a quien lee las matrices de una versión."""

    def __init__(self, *, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos) -> None:
        self._versiones = versiones
        self._conceptos = conceptos

    async def _concepto(self, concepto_id: UUID) -> dict[str, Any]:
        concepto = await self._versiones.concepto(concepto_id)
        if concepto is None:
            raise ConceptoNoEncontrado(f"No existe el concepto {concepto_id} o está fuera de tu alcance.")
        return concepto

    async def _claves(self, matriz: list[dict[str, Any]]) -> dict[str, str]:
        return await self._versiones.claves_de(
            [str(r["insumo_id"]) for r in matriz if r["insumo_id"]], [str(r["concepto_hijo_id"]) for r in matriz if r["concepto_hijo_id"]]
        )

    @staticmethod
    def _renglones(matriz: list[dict[str, Any]], claves: dict[str, str]) -> list[RenglonDeMatriz]:
        return [
            RenglonDeMatriz(
                tipo_hijo=TipoHijoExplosion(r["tipo_hijo"]),
                # El insumo de una matriz guardada pudo borrarse del catálogo después.
                clave=claves.get(str(r["insumo_id"] or r["concepto_hijo_id"]), "(ya no está en el catálogo)"),
                categoria=str(r["categoria"]),
                cantidad=_cantidad(r),
                costo=_dec(r.get("costo")) or None,
            )
            for r in matriz
        ]

    async def _calcular(
        self, clave: str, renglones: list[RenglonPropuesto], hijos: dict[tuple[str, str], dict[str, Any]]
    ) -> tuple[PrecioUnitario, list[LineaExplosion]]:
        """El precio de esa matriz y sus renglones directos ya costeados, en el mismo orden."""
        matrices = [hijos[(str(TipoHijoExplosion.CONCEPTO), r.clave)]["id"] for r in renglones if r.tipo_hijo is TipoHijoExplosion.CONCEPTO]
        filas = await self._conceptos.composicion_recursiva_de(matrices) if matrices else []
        composiciones, costos = componentes_por_clave(filas)
        for r in renglones:
            if r.tipo_hijo is TipoHijoExplosion.INSUMO and hijos[(str(r.tipo_hijo), r.clave)]["costo"] is not None:
                costos[r.clave] = _dec(hijos[(str(r.tipo_hijo), r.clave)]["costo"])
        composiciones[clave] = [
            Componente(
                categoria=r.categoria,
                cantidad=r.cantidad,
                clave_insumo=r.clave if r.tipo_hijo is TipoHijoExplosion.INSUMO else None,
                clave_concepto=r.clave if r.tipo_hijo is TipoHijoExplosion.CONCEPTO else None,
                costo_unitario=r.costo_unitario if r.tipo_hijo is TipoHijoExplosion.INSUMO else None,
                orden=i,
            )
            for i, r in enumerate(renglones)
        ]
        calculada = explotar(clave, composiciones=composiciones, costos_insumo=costos)
        return calculada.precio, [x for x in calculada.lineas if len(x.ruta) == 1]


class ConsultarCatalogoGlobal(ConVersiones):
    async def listar(self) -> list[dict[str, Any]]:
        return await self._versiones.catalogo()

    async def detalle(self, concepto_id: UUID) -> dict[str, Any]:
        """El concepto y sus versiones. Cada versión dice qué cambia contra la principal y, la principal, cuánto daría hoy su matriz."""
        concepto = await self._concepto(concepto_id)
        filas = await self._versiones.versiones(concepto_id)
        principal = next((f for f in filas if f["es_principal"]), None)
        sin_precio = await self._versiones.composicion_sin_precio(concepto_id) if principal is None else []
        todos = [*sin_precio, *(r for f in filas for r in f["matriz"] or [])]
        claves = await self._claves(todos)
        base = self._renglones(principal["matriz"], claves) if principal else []
        catalogo = await self._versiones.hijos(
            sorted({claves[str(r["insumo_id"])] for r in todos if str(r["insumo_id"]) in claves}),
            sorted({claves[str(r["concepto_hijo_id"])] for r in todos if str(r["concepto_hijo_id"]) in claves}),
        )
        versiones = []
        for f in filas:
            renglones = self._renglones(f["matriz"], claves) if f["matriz"] is not None else None
            versiones.append(
                {
                    **{k: v for k, v in f.items() if k not in {"matriz", "matriz_base", "huella", "cpu_id", "concepto_id"}},
                    "precio_unitario": f["pu"],
                    "renglones": None if renglones is None else self._a_la_vista(renglones, catalogo),
                    "cambios": [] if renglones is None or f["es_principal"] or principal is None else list(comparar_matrices(base, renglones)),
                }
            )
        calculado = None
        if principal is not None and principal["matriz"]:
            # Con los costos de catálogo de hoy en toda la matriz, no con los que se congelaron al autorizarla.
            compuesta, costos = componentes_por_clave(
                [
                    {**x, "costo_unitario": None} if x.get("costo_insumo_vigente") else x
                    for x in await self._conceptos.composicion_recursiva_de([concepto_id])
                ]
            )
            calculado = explotar(str(concepto["clave"]), composiciones=compuesta, costos_insumo=costos).precio.total.monto
        return {
            **concepto,
            "calculado_hoy": calculado,
            "composicion_sin_precio": self._a_la_vista(self._renglones(sin_precio, claves), catalogo),
            "versiones": versiones,
        }

    @staticmethod
    def _a_la_vista(renglones: list[RenglonDeMatriz], catalogo: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "tipo_hijo": r.tipo_hijo,
                "insumo_id": catalogo.get((str(TipoHijoExplosion.INSUMO), r.clave), {}).get("id") if r.tipo_hijo is TipoHijoExplosion.INSUMO else None,
                "clave": r.clave,
                "descripcion": catalogo.get((str(r.tipo_hijo), r.clave), {}).get("descripcion"),
                "unidad": catalogo.get((str(r.tipo_hijo), r.clave), {}).get("unidad"),
                "categoria": r.categoria,
                "cantidad": r.cantidad,
                "costo_unitario": r.costo,
                "costo_de_catalogo": catalogo.get((str(r.tipo_hijo), r.clave), {}).get("costo"),
                "importe": None if r.costo is None else (r.cantidad * r.costo).quantize(Decimal("0.0001")),
            }
            for r in renglones
        ]


class PrepararPrecio(ConVersiones):
    def __init__(
        self, *, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos, uow: UnidadDeTrabajo, eventos: PublicadorEventos
    ) -> None:
        super().__init__(versiones=versiones, conceptos=conceptos)
        self._uow = uow
        self._eventos = eventos

    async def ejecutar(self, cmd: ComandoPrepararPrecio) -> UUID:
        estado = estado_al_guardar(cmd.rol, enviar=cmd.enviar)
        concepto = await self._concepto(cmd.concepto_id)
        async with self._uow:
            await self._versiones.bloquear(cmd.concepto_id)
            filas = await self._versiones.versiones(cmd.concepto_id)
            objetivo = self._objetivo(filas, cmd.version_id)
            anterior = await self._matriz_de_partida(cmd.concepto_id, filas, objetivo)
            precio, matriz, renglones = await self._matriz_y_precio(str(concepto["clave"]), cmd, anterior)
            capturado = cmd.precio_unitario is not None or cmd.precio_destajo is not None
            if cmd.enviar:
                verificar_que_se_puede_enviar(precio, renglones, capturado=capturado)
            version_id = await self._version_abierta(cmd.concepto_id, filas, objetivo)
            await self._versiones.guardar_propuesta(
                version_id,
                {
                    # Entra en vigor con el mismo paso que cualquier otra: primero queda por autorizar.
                    "estado": EstadoDeVersion.POR_AUTORIZAR if estado is EstadoDeVersion.ACTIVA else estado,
                    "pu": precio.total.monto, "destajo": precio.destajo.monto, "matriz": matriz,
                    "matriz_base": await self._versiones.huella_de_la_matriz(cmd.concepto_id),
                    "motivo": cmd.motivo, "usuario_id": cmd.usuario_id,
                },
            )
            if estado is EstadoDeVersion.ACTIVA:
                await self._versiones.poner_en_vigor(
                    {
                        "id": version_id, "concepto_id": cmd.concepto_id, "cpu_id": None, "pu": precio.total.monto,
                        "precio_destajo": precio.destajo.monto, "matriz": matriz,
                    }
                )
            await self._uow.commit()
        if estado is EstadoDeVersion.POR_AUTORIZAR:
            await self._eventos.publicar(PrecioPorAutorizar(cmd.concepto_id, cmd.usuario_id))
        return version_id

    @staticmethod
    def _objetivo(filas: list[dict[str, Any]], version_id: UUID | None) -> dict[str, Any] | None:
        if version_id is None:
            return next((f for f in filas if f["es_principal"]), filas[0] if filas else None)
        fila = next((f for f in filas if f["id"] == version_id), None)
        if fila is None:
            raise VersionNoEncontrada(f"La versión {version_id} no es de este concepto o está fuera de tu alcance.")
        return fila

    async def _matriz_de_partida(
        self, concepto_id: UUID, filas: list[dict[str, Any]], objetivo: dict[str, Any] | None
    ) -> list[dict[str, Any]]:
        """La de la versión; si no guardó la suya, la que rige hoy; si nada rige, la composición que ya tiene."""
        if objetivo is not None and objetivo["matriz"] is not None:
            return list(objetivo["matriz"])
        principal = next((f for f in filas if f["es_principal"]), None)
        return list(principal["matriz"]) if principal is not None else await self._versiones.composicion_sin_precio(concepto_id)

    async def _matriz_y_precio(
        self, clave: str, cmd: ComandoPrepararPrecio, anterior: list[dict[str, Any]]
    ) -> tuple[PrecioUnitario, list[dict[str, Any]], list[RenglonDeMatriz]]:
        claves = await self._claves(anterior)
        if cmd.renglones is None:
            propuestos = [
                RenglonPropuesto(r.tipo_hijo, r.clave, CategoriaExplosion(r.categoria), r.cantidad, r.costo) for r in self._renglones(anterior, claves)
            ]
        else:
            propuestos = list(cmd.renglones)
        hijos = await self._versiones.hijos(
            sorted({r.clave for r in propuestos if r.tipo_hijo is TipoHijoExplosion.INSUMO}),
            sorted({r.clave for r in propuestos if r.tipo_hijo is TipoHijoExplosion.CONCEPTO}),
        )
        faltan = sorted({r.clave for r in propuestos if (str(r.tipo_hijo), r.clave) not in hijos})
        if faltan:
            raise ErrorDeVersion("No están en el catálogo: " + ", ".join(faltan) + ". Dalos de alta antes de usarlos en la matriz.")
        calculado, lineas = await self._calcular(clave, propuestos, hijos)

        # Lo que no se muestra de cada renglón (si es de la composición viva, su rendimiento, su fórmula) viene del que había.
        previos: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for a in anterior:
            previos.setdefault((claves.get(str(a["insumo_id"] or a["concepto_hijo_id"]), ""), str(a["categoria"])), []).append(a)
        ligada = any(not a["viva"] for a in anterior)
        matriz: list[dict[str, Any]] = []
        renglones: list[RenglonDeMatriz] = []
        for orden, (r, linea) in enumerate(zip(propuestos, lineas, strict=True)):
            candidatos = previos.get((r.clave, str(r.categoria)), [])
            previo = candidatos.pop(0) if candidatos else None
            misma = previo is not None and _cantidad(previo) == r.cantidad
            costo = linea.costo_unitario
            es_insumo = r.tipo_hijo is TipoHijoExplosion.INSUMO
            hijo = str(hijos[(str(r.tipo_hijo), r.clave)]["id"])
            matriz.append(
                {
                    "viva": previo["viva"] if previo else not ligada,
                    "tipo_hijo": str(r.tipo_hijo),
                    "insumo_id": hijo if es_insumo else None,
                    "concepto_hijo_id": None if es_insumo else hijo,
                    "categoria": str(r.categoria),
                    "cantidad": str(previo["cantidad"] if misma and previo else r.cantidad),
                    "rendimiento": str(previo["rendimiento"] if misma and previo else 0),
                    "costo_unitario": str(costo),
                    "importe": str((r.cantidad * costo).quantize(Decimal("0.0001"))),
                    "orden": orden,
                    "formula": previo["formula"] if misma and previo else None,
                    "costo": str(costo),
                }
            )
            renglones.append(RenglonDeMatriz(r.tipo_hijo, r.clave, str(r.categoria), r.cantidad, costo or None))
        if cmd.precio_unitario is not None or cmd.precio_destajo is not None:
            return precio_capturado(cmd.precio_unitario, cmd.precio_destajo), matriz, renglones
        return calculado, matriz, renglones

    async def _version_abierta(self, concepto_id: UUID, filas: list[dict[str, Any]], objetivo: dict[str, Any] | None) -> UUID:
        """La que ya se está preparando para esos parámetros, o una nueva. El precio de una autorizada no se reescribe."""
        if objetivo is not None and EstadoDeVersion(objetivo["estado"]) in ABIERTAS:
            return UUID(str(objetivo["id"]))
        huella = objetivo["huella"] if objetivo else None
        for f in filas:
            if f["huella"] == huella and EstadoDeVersion(f["estado"]) in ABIERTAS:
                return UUID(str(f["id"]))
        return await self._versiones.crear(
            {
                "concepto_id": concepto_id, "version": max((int(f["version"]) for f in filas), default=0) + 1, "huella": huella, "pu": 0,
                "elemento_id": objetivo["elemento_id"] if objetivo else None, "parametros": objetivo["parametros"] if objetivo else None,
                "motivo": None, "estado": str(EstadoDeVersion.BORRADOR),
            }
        )


class DecidirVersion(ConVersiones):
    """Lo que solo decide Control de obra."""

    def __init__(
        self, *, versiones: RepositorioCatalogoGlobal, conceptos: RepositorioConceptos, uow: UnidadDeTrabajo, eventos: PublicadorEventos
    ) -> None:
        super().__init__(versiones=versiones, conceptos=conceptos)
        self._uow = uow
        self._eventos = eventos

    async def ejecutar(self, version_id: UUID, paso: str, *, rol: Rol, usuario_id: UUID, nota: str | None = None) -> None:
        validar_que_autoriza(rol)
        async with self._uow:
            concepto_id = await self._versiones.concepto_de(version_id)
            if concepto_id is None:
                raise VersionNoEncontrada(f"La versión {version_id} no existe o está fuera de tu alcance.")
            await self._versiones.bloquear(concepto_id)
            version = next(f for f in await self._versiones.versiones(concepto_id) if f["id"] == version_id)
            validar_transicion(paso, EstadoDeVersion(version["estado"]), es_principal=bool(version["es_principal"]))
            if paso == "autorizar":
                if version["matriz_base"] != await self._versiones.huella_de_la_matriz(concepto_id):
                    raise MatrizCambio(
                        "La matriz del concepto cambió después de que se preparó este precio. Devuélvela para que Costos la recalcule."
                    )
                await self._versiones.poner_en_vigor(version)
            elif paso == "usar_como_principal":
                await self._versiones.poner_en_vigor(version)
            elif paso == "devolver":
                if not (nota or "").strip():
                    raise ErrorDeVersion("Di qué hay que corregir: Costos lo verá en la versión.")
                await self._versiones.cambiar_estado(version_id, str(EstadoDeVersion.BORRADOR), nota=(nota or "").strip())
            else:
                await self._versiones.cambiar_estado(version_id, str(EstadoDeVersion.RETIRADA))
            await self._uow.commit()
        if paso == "devolver":
            await self._eventos.publicar(PrecioDevuelto(concepto_id, version["propuesta_por_id"], (nota or "").strip(), usuario_id))
