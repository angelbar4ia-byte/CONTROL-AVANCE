"""Ingeniería de la diferencia para compras (S4 de la solicitud de cambio, D-660).

Al autorizar una solicitud se calcula la ingeniería de **lo adicional** —el delta
autorizado, no la cantidad total— y salen dos cosas:

1. **La lista de insumos** de lo adicional: cada insumo de la composición vigente
   del concepto (materiales, mano de obra, equipo) × la cantidad adicional de la
   línea. Una línea sin composición (fuera de catálogo) no trae insumos: solo su
   concepto y su importe. No se inventa ninguno.
2. **La requisición por proveedor**: los materiales de esa lista, consolidados
   por insumo (compras necesita el total, D-340) y agrupados por el proveedor
   sugerido del catálogo de insumos. Sin proveedor = el grupo con proveedor vacío.
   Es un borrador con folio por obra; no escribe en ningún ERP (S6).

## El delta

- **Más cantidad** (`extra_catalogo`): la línea trae el **total** que se necesita
  y el delta es ese total menos el techo que la actividad tenía al autorizar
  (`cant_autorizada`, o `cant_base` si nunca se autorizó más). Nunca negativo.
- **Partida del catálogo, fuera de catálogo, sustitución**: es trabajo nuevo y
  el delta es la cantidad de la línea. En una sustitución **no** se descuentan los
  insumos de lo que se reemplaza: el efecto en obra de lo reemplazado ya ejecutado
  lo decide Control (`descuenta_ejecutado`) y no se infiere aquí.

Módulo puro (§12.11): sin BD, sin reloj.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from obractrl.domain.catalogos.apu import ExplosionCalculada
from obractrl.domain.obras.control_cambio import TipoControlCambio
from obractrl.domain.shared.diccionario import CategoriaExplosion, TipoHijoExplosion

__all__ = [
    "TIPOS_DE_INSUMO",
    "FolioDeRequisicion",
    "InsumoCalculado",
    "InsumoDelCatalogo",
    "LineaAutorizada",
    "LineaSinInsumos",
    "RenglonDeRequisicion",
    "RequisicionCalculada",
    "agrupar_requisiciones",
    "calcular_insumos_de_linea",
    "cantidad_adicional",
    "folio_legible",
    "motivo_sin_insumos",
    "normalizar_proveedor",
]

_CERO = Decimal(0)
_SEIS = Decimal("0.000001")
_CENTAVOS = Decimal("0.01")

TIPOS_DE_INSUMO: frozenset[str] = frozenset(
    {"material", "mano_obra", "equipo", "herramienta", "subcontrato", "acarreo"}
)

_TIPO_POR_CATEGORIA = {
    CategoriaExplosion.MATERIAL: "material",
    CategoriaExplosion.EQUIPO: "equipo",
}
"""Si un insumo no está en el catálogo, la categoría de su renglón de APU dice su
tipo; todo lo demás (mano de obra, destajo, subcontrato) es trabajo de cuadrilla."""


def folio_legible(folio: int) -> str:
    """`7` → `REQ-0007`: el folio es un entero por obra; el texto es presentación."""
    return f"REQ-{int(folio):04d}"


FolioDeRequisicion = int


def normalizar_proveedor(proveedor: str | None) -> str:
    """El proveedor como grupo: sin espacios de más y vacío si no hay. Dos
    escrituras del mismo nombre con distinta caja son el mismo proveedor, pero
    se conserva la primera escritura para mostrarla."""
    return " ".join(str(proveedor or "").split())


@dataclass(frozen=True, slots=True)
class InsumoDelCatalogo:
    """Lo que el catálogo de insumos aporta a la requisición."""

    insumo_id: str | None
    clave: str
    descripcion: str
    unidad: str | None
    tipo: str
    costo: Decimal = _CERO
    proveedor_sugerido: str | None = None


@dataclass(frozen=True, slots=True)
class LineaAutorizada:
    """Una línea autorizada, con lo que hace falta para su ingeniería."""

    linea_id: str
    tipo: TipoControlCambio
    cantidad_adicional: Decimal | None
    """`None` = la línea se autorizó antes de la 0208 y su delta no se guardó: no se
    reconstruye (el techo ya subió) ni se inventa."""
    concepto_clave: str | None
    descripcion: str | None
    precio_autorizado: Decimal | None = None


@dataclass(frozen=True, slots=True)
class InsumoCalculado:
    """Un insumo de lo adicional de **una línea**."""

    linea_id: str
    insumo_clave: str
    descripcion: str
    unidad: str | None
    tipo: str
    proveedor: str
    cantidad_adicional: Decimal
    cantidad_por_unidad: Decimal
    cantidad: Decimal
    costo_unitario: Decimal
    importe: Decimal
    insumo_id: str | None = None


@dataclass(frozen=True, slots=True)
class LineaSinInsumos:
    """Una línea autorizada que no produce insumos, y por qué.

    - `fuera_de_catalogo`: no hay concepto y por tanto composición; se informa el
      concepto (descripción) y su importe (cantidad × precio de Control).
    - `sin_composicion`: tiene concepto pero el catálogo aún no le carga APU.
    - `sin_cantidad`: el delta es cero (lo pedido cabía en el techo).
    - `sin_delta`: se autorizó antes de que se guardara el delta (0208).
    """

    linea_id: str
    motivo: str
    descripcion: str | None
    cantidad_adicional: Decimal
    importe: Decimal


@dataclass(frozen=True, slots=True)
class RenglonDeRequisicion:
    insumo_clave: str
    descripcion: str
    unidad: str | None
    cantidad: Decimal
    costo_unitario: Decimal
    importe: Decimal
    insumo_id: str | None = None


@dataclass(frozen=True, slots=True)
class RequisicionCalculada:
    """Un grupo de la requisición: un proveedor y sus materiales."""

    proveedor: str
    renglones: tuple[RenglonDeRequisicion, ...]

    @property
    def importe(self) -> Decimal:
        return sum((r.importe for r in self.renglones), _CERO)


def cantidad_adicional(
    *,
    tipo: TipoControlCambio,
    cantidad: Decimal,
    techo_vigente: Decimal | None,
) -> Decimal:
    """El delta que se autoriza de una línea (ver el encabezado del módulo)."""
    cantidad = Decimal(cantidad)
    if tipo is TipoControlCambio.EXTRA_CATALOGO:
        techo = Decimal(techo_vigente) if techo_vigente is not None else _CERO
        return max(_CERO, (cantidad - techo)).quantize(_SEIS, rounding=ROUND_HALF_UP)
    return cantidad.quantize(_SEIS, rounding=ROUND_HALF_UP)


def calcular_insumos_de_linea(
    linea: LineaAutorizada,
    explosion: ExplosionCalculada | None,
    catalogo: Mapping[str, InsumoDelCatalogo],
) -> tuple[list[InsumoCalculado], LineaSinInsumos | None]:
    """Los insumos de una línea: composición × delta, consolidados por insumo.

    Devuelve `(insumos, motivo_sin_insumos)`; exactamente uno de los dos viene
    con contenido. La explosión de un auxiliar anidado ya trae la cantidad
    acumulada por unidad del concepto raíz (`LineaExplosion.cantidad`), así que
    multiplicar por el delta es todo el cálculo.
    """
    delta = linea.cantidad_adicional
    if delta is None:
        return [], LineaSinInsumos(
            linea.linea_id, "sin_delta", linea.descripcion, _CERO, _CERO
        )
    if delta <= _CERO:
        return [], LineaSinInsumos(
            linea.linea_id, "sin_cantidad", linea.descripcion, _CERO, _CERO
        )
    if linea.concepto_clave is None:
        precio = linea.precio_autorizado or _CERO
        return [], LineaSinInsumos(
            linea.linea_id,
            "fuera_de_catalogo",
            linea.descripcion,
            delta,
            (delta * precio).quantize(_CENTAVOS, rounding=ROUND_HALF_UP),
        )

    por_insumo: dict[str, dict] = {}
    for renglon in explosion.lineas if explosion is not None else ():
        if renglon.tipo_hijo is not TipoHijoExplosion.INSUMO:
            continue
        acumulado = por_insumo.setdefault(
            renglon.referencia,
            {"cantidad": _CERO, "importe": _CERO, "categoria": renglon.categoria},
        )
        acumulado["cantidad"] += renglon.cantidad
        acumulado["importe"] += renglon.importe

    if not por_insumo:
        return [], LineaSinInsumos(
            linea.linea_id, "sin_composicion", linea.descripcion, delta, _CERO
        )

    insumos: list[InsumoCalculado] = []
    for clave in sorted(por_insumo):
        acumulado = por_insumo[clave]
        por_unidad: Decimal = acumulado["cantidad"]
        en_catalogo = catalogo.get(clave)
        cantidad = (por_unidad * delta).quantize(_SEIS, rounding=ROUND_HALF_UP)
        # El costo del renglón de APU (su PU propio o el del catálogo, según
        # `explotar`), no el del catálogo a secas: es el que formó el precio.
        importe = (acumulado["importe"] * delta).quantize(
            _CENTAVOS, rounding=ROUND_HALF_UP
        )
        costo = (
            (acumulado["importe"] / por_unidad).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
            if por_unidad
            else (en_catalogo.costo if en_catalogo else _CERO)
        )
        insumos.append(
            InsumoCalculado(
                linea_id=linea.linea_id,
                insumo_clave=clave,
                descripcion=en_catalogo.descripcion if en_catalogo else clave,
                unidad=en_catalogo.unidad if en_catalogo else None,
                tipo=(
                    en_catalogo.tipo
                    if en_catalogo
                    else _TIPO_POR_CATEGORIA.get(acumulado["categoria"], "mano_obra")
                ),
                proveedor=normalizar_proveedor(
                    en_catalogo.proveedor_sugerido if en_catalogo else None
                ),
                cantidad_adicional=delta,
                cantidad_por_unidad=por_unidad.quantize(_SEIS, rounding=ROUND_HALF_UP),
                cantidad=cantidad,
                costo_unitario=costo,
                importe=importe,
                insumo_id=en_catalogo.insumo_id if en_catalogo else None,
            )
        )
    return insumos, None


def motivo_sin_insumos(
    *, concepto_clave: str | None, cantidad_adicional: Decimal | None, tiene_insumos: bool
) -> str | None:
    """Por qué una línea autorizada no aparece en la lista de insumos; `None` si sí.

    Es la misma decisión de `calcular_insumos_de_linea`, para quien solo lee lo ya
    guardado y no tiene la explosión a la mano.
    """
    if tiene_insumos:
        return None
    if cantidad_adicional is None:
        return "sin_delta"
    if cantidad_adicional <= _CERO:
        return "sin_cantidad"
    if concepto_clave is None:
        return "fuera_de_catalogo"
    return "sin_composicion"


def agrupar_requisiciones(
    insumos: Iterable[InsumoCalculado],
) -> list[RequisicionCalculada]:
    """Los materiales por proveedor, consolidados por insumo.

    Solo `tipo == 'material'`: mano de obra y equipo no se piden a un proveedor
    por requisición. El mismo insumo en dos líneas suma su cantidad (se pide
    una vez). El orden es estable: con proveedor por nombre, **sin proveedor al
    final**.
    """
    grupos: dict[str, dict[str, RenglonDeRequisicion]] = {}
    nombres: dict[str, str] = {}
    for insumo in insumos:
        if insumo.tipo != "material":
            continue
        llave = insumo.proveedor.casefold()
        nombres.setdefault(llave, insumo.proveedor)
        renglones = grupos.setdefault(llave, {})
        previo = renglones.get(insumo.insumo_clave)
        if previo is None:
            renglones[insumo.insumo_clave] = RenglonDeRequisicion(
                insumo_clave=insumo.insumo_clave,
                descripcion=insumo.descripcion,
                unidad=insumo.unidad,
                cantidad=insumo.cantidad,
                costo_unitario=insumo.costo_unitario,
                importe=insumo.importe,
                insumo_id=insumo.insumo_id,
            )
        else:
            cantidad = previo.cantidad + insumo.cantidad
            importe = previo.importe + insumo.importe
            renglones[insumo.insumo_clave] = RenglonDeRequisicion(
                insumo_clave=previo.insumo_clave,
                descripcion=previo.descripcion,
                unidad=previo.unidad,
                cantidad=cantidad,
                costo_unitario=(
                    (importe / cantidad).quantize(
                        Decimal("0.0001"), rounding=ROUND_HALF_UP
                    )
                    if cantidad
                    else previo.costo_unitario
                ),
                importe=importe,
                insumo_id=previo.insumo_id,
            )

    ordenados: Sequence[str] = sorted(grupos, key=lambda p: (p == "", p))
    return [
        RequisicionCalculada(
            proveedor=nombres[llave],
            renglones=tuple(
                grupos[llave][clave] for clave in sorted(grupos[llave])
            ),
        )
        for llave in ordenados
    ]
