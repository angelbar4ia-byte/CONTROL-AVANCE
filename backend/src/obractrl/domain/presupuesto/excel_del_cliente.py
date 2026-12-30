"""Dónde van nuestros precios en el Excel que mandó el cliente (0235).

El archivo es suyo: se le escriben el precio unitario, el importe y, si lo pide, el precio con letra. Su cantidad se queda como la puso;
solo va la nuestra donde la dejó en blanco. Lo que no coincide con la cotización se dice antes de mandárselo.

Funciones puras: reciben las celdas ya leídas y dicen qué va en cada una, sin saber de qué archivo salieron.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import TypeVar

from obractrl.domain.presupuesto.catalogo_del_cliente import (
    ES_UNA_SUMA,
    CatalogoDelCliente,
    RenglonDelCliente,
    columnas_de,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, TipoRenglon, importe
from obractrl.domain.shared.importe_con_letra import importe_con_letra
from obractrl.domain.shared.normalizacion import normalizar, texto_limpio

__all__ = [
    "NINGUNA", "NUEVA", "CantidadDistinta", "Celda", "Columna", "Cotizado", "Dato", "Llenado", "Rango", "SinPrecio", "Suma", "Tabla",
    "abrir_tabla", "elegir_columnas", "letra_de", "llenar", "que_pide",
]

T = TypeVar("T")
Filas = Sequence[tuple[int, Sequence[object]]]
Rango = tuple[int, int, int, int]
"""Celdas combinadas: primera fila, primera columna, última fila y última columna. Las columnas se cuentan desde 0."""

NUEVA, NINGUNA = "nueva", "ninguna"
_CENTAVO = Decimal("0.01")
_CERO = Decimal(0)

_SOLO_EL_TOTAL = frozenset({
    "total", "totales", "gran", "general", "sub", "subtotal", "suma", "sumas", "importe", "monto", "presupuesto", "obra", "concurso", "catalogo",
    "propuesta", "iva", "sin", "con", "antes", "mas", "incluido", "incluye", "de", "del", "la", "el", "los", "mn", "pesos",
})
"""Una suma que solo dice esto es la de todo; si dice algo más («Subtotal cimentación»), es la de eso."""
_CON_IVA, _SIN_IVA = frozenset({"con", "mas", "incluido", "incluye"}), frozenset({"sin", "antes"})
_CARGOS = frozenset({
    "indirecto", "indirectos", "utilidad", "financiamiento", "cargo", "cargos", "adicional", "adicionales", "descuento", "descuentos", "anticipo",
    "amortizacion", "retencion", "retenciones", "imprevistos", "honorarios",
})
"""Al pie, cambian el total de una manera que la cotización no dice."""


class Dato(StrEnum):
    """Lo nuestro que va en su archivo."""

    PRECIO = "precio"
    IMPORTE = "importe"
    LETRA = "letra"
    """El precio unitario, con letra."""


_ROTULO = {Dato.PRECIO: "Precio unitario", Dato.LETRA: "Precio con letra", Dato.IMPORTE: "Importe"}


@dataclass(frozen=True, slots=True)
class Columna:
    indice: int
    es_nueva: bool = False
    """No venía en su archivo: se agrega a la derecha de su tabla."""


@dataclass(frozen=True, slots=True)
class Tabla:
    """La tabla de conceptos de su Excel."""

    catalogo: CatalogoDelCliente
    descripcion: int
    cantidad: int
    """En qué columna están."""
    encabezados: Mapping[int, str]
    """Lo que dice arriba cada columna donde puede ir un precio. Vacío: no dice nada."""
    filas: Mapping[int, Sequence[object]]
    filas_de_encabezado: tuple[int, ...]
    primera_libre: int
    formulas: frozenset[tuple[int, int]]
    """Las celdas que ya se calculan solas."""
    primera_de: Callable[[int, int], tuple[int, int]]
    """La celda que guarda lo que se ve en esa fila y esa columna: entre combinadas, la primera."""

    @property
    def conceptos(self) -> list[RenglonDelCliente]:
        return [r for r in self.catalogo.renglones if r.tipo is TipoRenglon.CONCEPTO]

    def valor(self, fila: int, columna: int) -> object:
        fila, columna = self.primera_de(fila, columna)
        celdas = self.filas.get(fila, ())
        return celdas[columna] if columna < len(celdas) else None


@dataclass(frozen=True, slots=True)
class Cotizado:
    """Un concepto de la cotización, como lo lee el cliente."""

    ruta: tuple[str, ...]
    """Las partidas en que está."""
    clave: str | None
    descripcion: str
    unidad: str | None
    cantidad: Decimal
    precio: Decimal
    importe: Decimal
    fila: int | None = None
    """La de su Excel, si salió de él."""


@dataclass(frozen=True, slots=True)
class Celda:
    fila: int
    columna: int
    valor: Decimal | str | None
    """Nulo: solo su formato, para que la tabla se vea completa."""
    modelo: int | None = None
    """En una columna nueva, aquella de la que toma el formato."""
    es_dinero: bool = False


@dataclass(frozen=True, slots=True)
class CantidadDistinta:
    fila: int
    clave: str | None
    descripcion: str
    unidad: str | None
    suya: Decimal
    cotizada: Decimal


@dataclass(frozen=True, slots=True)
class SinPrecio:
    fila: int
    clave: str | None
    descripcion: str
    motivo: str


@dataclass(frozen=True, slots=True)
class Suma:
    fila: int
    texto: str
    importe: Decimal | None
    """Nulo: no se sabe qué suma."""


@dataclass(frozen=True, slots=True)
class Llenado:
    celdas: tuple[Celda, ...]
    con_precio: int
    total: Decimal
    """Lo que suman los importes que quedan en su archivo."""
    ya_traian: int
    """Cuántos traían otra cosa donde va el precio: se cambia por el nuestro."""
    sin_cantidad: int
    """En cuántos la dejó en blanco y va la nuestra."""
    distintas: tuple[CantidadDistinta, ...]
    sin_precio: tuple[SinPrecio, ...]
    no_estan: tuple[Cotizado, ...]
    """Lo cotizado que no viene en su archivo."""
    por_completar: tuple[Suma, ...]
    """Los renglones de suma que nadie calcula: ni su fórmula ni nosotros."""


def letra_de(indice: int) -> str:
    """0 → A, 26 → AA."""
    letra = ""
    n = indice + 1
    while n:
        n, resto = divmod(n - 1, 26)
        letra = chr(65 + resto) + letra
    return letra


def _indice_de(letra: str) -> int:
    n = 0
    for c in letra:
        n = n * 26 + ord(c) - 64
    return n - 1


def _palabras(texto: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", re.sub(r"\bi\W?v\W?a\b|\bimpuesto al valor agregado\b", "iva", normalizar(texto).replace(".", ""))))


# --- Las columnas ---------------------------------------------------------------------------------------------------


def que_pide(encabezado: str) -> Dato | None:
    """Qué va debajo de ese encabezado. Nulo: no es de precios."""
    p = _palabras(encabezado)
    if "%" in encabezado or p & {"porcentaje", "incidencia"} or ("iva" in p and not p & _SIN_IVA):
        return None
    if p & {"letra", "letras"}:
        return None if p & {"importe", "total"} else Dato.LETRA
    if _es_unitario(p):
        return Dato.PRECIO
    if p & {"importe", "importes", "monto", "montos", "total", "totales", "subtotal"}:
        return Dato.IMPORTE
    return Dato.PRECIO if p & {"precio", "precios", "costo", "costos", "valor"} else None


def _es_unitario(palabras: set[str]) -> bool:
    return bool(palabras & {"pu", "unitario", "unitarios", "unit", "punit"}) or {"p", "u"} <= palabras


def _primera_de(combinadas: Sequence[Rango]) -> Callable[[int, int], tuple[int, int]]:
    por_columna: dict[int, list[Rango]] = {}

    def buscar(fila: int, columna: int) -> tuple[int, int]:
        if columna not in por_columna:
            por_columna[columna] = sorted(r for r in combinadas if r[1] <= columna <= r[3])
        suyas = por_columna[columna]
        i = bisect_right(suyas, fila, key=lambda r: r[0]) - 1
        return suyas[i][:2] if i >= 0 and fila <= suyas[i][2] else (fila, columna)

    return buscar


def abrir_tabla(filas: Filas, catalogo: CatalogoDelCliente, *, combinadas: Sequence[Rango] = (), formulas: Iterable[tuple[int, int]] = ()) -> Tabla:
    """`filas`, las mismas de las que se leyó el catálogo."""
    por_fila = dict(filas)
    columnas = columnas_de(por_fila[catalogo.encabezados]) or {}
    suyas = {i for campo, i in columnas.items() if campo != "precio"}
    primera = min((r.fila for r in catalogo.renglones), default=catalogo.encabezados + 1)
    ultima = max((r.fila_del_precio for r in catalogo.renglones), default=catalogo.encabezados)
    dice: dict[int, list[str]] = defaultdict(list)
    de_encabezado: list[int] = []
    # Muchos lo escriben en dos renglones: «Precio unitario» y, debajo, «Con número» y «Con letra».
    for f in (catalogo.encabezados - 1, catalogo.encabezados, min(catalogo.encabezados + 1, primera - 1)):
        celdas = por_fila.get(f, ())
        if f in de_encabezado:
            continue
        if f != catalogo.encabezados and (
            any(texto_limpio(celdas[i]) for i in suyas if i < len(celdas)) or not any(isinstance(c, str) and que_pide(c) for c in celdas)
        ):
            continue  # Un título de la hoja, no otro renglón de encabezados.
        de_encabezado.append(f)
        for i, celda in enumerate(celdas):
            texto = texto_limpio(celda)
            if texto and i not in suyas:
                abarca = next((range(c1, c2 + 1) for f1, c1, f2, c2 in combinadas if f1 <= f <= f2 and c1 <= i <= c2), range(i, i + 1))
                for c in (i,) if suyas & set(abarca) else abarca:
                    dice[c].append(texto)
    con_formula = frozenset(formulas)
    ancho = max(
        [len(celdas) for f, celdas in filas if catalogo.encabezados <= f <= ultima]
        + [c + 1 for c in dice]
        + [c + 1 for f, c in con_formula if catalogo.encabezados <= f <= ultima]
    )
    return Tabla(
        catalogo=catalogo, descripcion=columnas["descripcion"], cantidad=columnas["cantidad"], filas=por_fila, filas_de_encabezado=tuple(de_encabezado),
        encabezados={i: " ".join(dice.get(i, [])) for i in range(ancho) if i not in suyas and (i in dice or i > columnas["cantidad"])},
        primera_libre=ancho, formulas=con_formula, primera_de=_primera_de(combinadas),
    )


def _trae_algo(valor: object) -> bool:
    """Un cero, un guion o un signo de pesos solos son la forma de dejarlo en blanco."""
    return bool(valor) if isinstance(valor, int | float | Decimal) else texto_limpio(valor).strip("$-–— ") != ""


def _la_que_dice(t: Tabla, dato: Dato) -> int | None:
    """Si hay varias, la que dice que es unitario («Costo directo» también es un precio) y, de esas, la que está vacía: la otra es la suya."""
    def orden(i: int) -> tuple[bool, bool, int]:
        return not _es_unitario(_palabras(t.encabezados[i])), any(_trae_algo(t.valor(r.fila_del_precio, i)) for r in t.conceptos), i

    return min((i for i, texto in t.encabezados.items() if que_pide(texto) is dato), key=orden, default=None)


def elegir_columnas(t: Tabla, pedidas: Mapping[Dato, str]) -> dict[Dato, Columna]:
    """En qué columna va cada dato: su letra, `nueva` o `ninguna`. De lo que no se pide, la que lo dice arriba."""
    elegidas: dict[Dato, int | str] = {}
    for dato in Dato:
        pedida = pedidas.get(dato)
        if pedida is not None:
            elegidas[dato] = pedida if pedida in (NUEVA, NINGUNA) else _indice_de(pedida)
        elif (hallada := _la_que_dice(t, dato)) is not None and hallada not in elegidas.values():
            elegidas[dato] = hallada
        else:
            # El precio siempre va; el importe se agrega si su tabla tampoco traía dónde poner el precio.
            elegidas[dato] = NUEVA if dato is Dato.PRECIO or (dato is Dato.IMPORTE and elegidas[Dato.PRECIO] == NUEVA) else NINGUNA
    if elegidas[Dato.PRECIO] == NINGUNA:
        raise ErrorDeHoja("Falta decir en qué columna va el precio unitario.")
    salida: dict[Dato, Columna] = {}
    libre = t.primera_libre
    # Las que se agregan van en el orden en que se leen: el precio, con letra y su importe.
    for dato in (Dato.PRECIO, Dato.LETRA, Dato.IMPORTE):
        elegida = elegidas[dato]
        if isinstance(elegida, int):
            if elegida not in t.encabezados:
                raise ErrorDeHoja(f"En la columna {letra_de(elegida)} no puede ir un precio: elige otra o agrega una.")
            salida[dato] = Columna(elegida)
        elif elegida == NUEVA:
            salida[dato] = Columna(libre, es_nueva=True)
            libre += 1
    if len({c.indice for c in salida.values()}) < len(salida):
        raise ErrorDeHoja("Cada dato va en su propia columna.")
    return salida


# --- Lo que se escribe ----------------------------------------------------------------------------------------------


def llenar(
    t: Tabla, columnas: Mapping[Dato, Columna], cotizados: Sequence[Cotizado], *, iva_pct: Decimal | None, con_nuestras_cantidades: bool = False
) -> Llenado:
    """Qué va en cada celda. El importe es por la cantidad que queda en su archivo, no por la cotizada: si no, no cuadraría."""
    parejas = _emparejar(cotizados, t.catalogo.renglones)
    celdas = {(c.fila, c.columna): c for c in _marco_de_las_nuevas(t, columnas)}
    importes: dict[int, Decimal] = {}
    distintas: list[CantidadDistinta] = []
    sin_precio = [SinPrecio(f.fila, None, f.texto, f.motivo) for f in t.catalogo.fuera if f.es_error]
    ya_traian = sin_cantidad = 0

    def poner(fila: int, dato: Dato, valor: Decimal | str) -> None:
        if (columna := columnas.get(dato)) is None:
            return
        lugar = t.primera_de(fila, columna.indice)
        if dato is Dato.PRECIO or lugar not in t.formulas:
            modelo = None if not columna.es_nueva else t.descripcion if dato is Dato.LETRA else t.cantidad
            celdas[lugar] = Celda(*lugar, valor, modelo, es_dinero=dato is not Dato.LETRA)

    for r in t.conceptos:
        fila = r.fila_del_precio
        if fila not in parejas:
            sin_precio.append(SinPrecio(fila, r.clave, r.descripcion, "No está en la cotización"))
            continue
        c = parejas[fila]
        if r.cantidad is None:
            sin_cantidad += 1
        elif r.cantidad != c.cantidad:
            distintas.append(CantidadDistinta(fila, r.clave, r.descripcion, r.unidad, r.cantidad, c.cantidad))
        va = c.cantidad if r.cantidad is None or con_nuestras_cantidades else r.cantidad
        if va != r.cantidad:
            lugar = t.primera_de(fila, t.cantidad)
            celdas[lugar] = Celda(*lugar, va)
        traia = t.valor(fila, columnas[Dato.PRECIO].indice)
        ya_traian += _trae_algo(traia) and not (isinstance(traia, int | float | Decimal) and Decimal(str(traia)) == c.precio)
        importes[fila] = importe(va, c.precio) or _CERO
        poner(fila, Dato.PRECIO, c.precio)
        poner(fila, Dato.LETRA, importe_con_letra(c.precio))
        poner(fila, Dato.IMPORTE, importes[fila])
    por_completar: list[Suma] = []
    if (columna := columnas.get(Dato.IMPORTE)) is not None:
        calculadas = {f for f, _ in t.formulas}
        for s in _sumas(t, importes, iva_pct):
            if s.importe is not None and not isinstance(t.valor(s.fila, columna.indice), str):
                poner(s.fila, Dato.IMPORTE, s.importe)
            elif s.fila not in calculadas:
                por_completar.append(s)
    con_lugar = {id(c) for c in parejas.values()}
    return Llenado(
        celdas=tuple(celdas.values()), con_precio=len(importes), total=sum(importes.values(), _CERO), ya_traian=ya_traian, sin_cantidad=sin_cantidad,
        distintas=tuple(distintas), sin_precio=tuple(sorted(sin_precio, key=lambda s: s.fila)),
        no_estan=tuple(c for c in cotizados if id(c) not in con_lugar), por_completar=tuple(por_completar),
    )


def _marco_de_las_nuevas(t: Tabla, columnas: Mapping[Dato, Columna]) -> list[Celda]:
    """El encabezado de cada columna que se agrega y, en los demás renglones de la tabla, su formato."""
    ultima = max((r.fila_del_precio for r in t.conceptos), default=0)
    celdas: list[Celda] = []
    for dato, columna in columnas.items():
        if not columna.es_nueva:
            continue
        for f, suyas in t.filas.items():
            if f == t.catalogo.encabezados or (f > t.catalogo.encabezados and columnas_de(suyas)):
                celdas.append(Celda(f, columna.indice, _ROTULO[dato], t.primera_libre - 1))
            elif f in t.filas_de_encabezado:
                celdas.append(Celda(f, columna.indice, None, t.primera_libre - 1))
            elif t.catalogo.encabezados < f <= ultima:
                celdas.append(Celda(f, columna.indice, None, t.cantidad))
    return celdas


def _sumas(t: Tabla, importes: Mapping[int, Decimal], iva_pct: Decimal | None) -> list[Suma]:
    """Lo que va en sus renglones de suma: la de una partida, si la cierra completa, y al pie el total, el IVA y el total con IVA."""
    partida_de = {r.fila_del_precio: r.padre for r in t.conceptos}
    cuantos = Counter(partida_de.values())
    ultimo, total = max(partida_de, default=0), sum(importes.values(), _CERO)

    def a_la_tasa(pct: Decimal | None) -> Decimal | None:
        return None if pct is None else (total * pct / 100).quantize(_CENTAVO, ROUND_HALF_UP)

    sumas: list[Suma] = []
    vistas: set[str] = set()
    desde, iva, hay_iva, hay_cargos = 0, a_la_tasa(iva_pct), False, False
    for f in t.catalogo.fuera:
        texto, p, al_pie = normalizar(f.texto), _palabras(f.texto), f.fila > ultimo
        hay_cargos = hay_cargos or (al_pie and bool(p & _CARGOS))
        if f.motivo != ES_UNA_SUMA and not (al_pie and "iva" in p):
            continue
        entre = [x for x in partida_de if desde < x < f.fila]
        desde = f.fila
        de_quien = {partida_de[x] for x in entre}
        partida = de_quien.pop() if len(de_quien) == 1 else None
        cierra = partida is not None and cuantos[partida] == len(entre)
        valor: Decimal | None = None
        if p & {"letra", "letras", "son"}:
            pass
        elif al_pie and "iva" in p and not p & (_CON_IVA | _SIN_IVA):
            tasas = {Decimal(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", texto)} | ({iva_pct} if iva_pct is not None else set())
            hay_iva, iva = True, a_la_tasa(tasas.pop() if len(tasas) == 1 else None)
            valor = iva
        elif al_pie and p <= _SOLO_EL_TOTAL and not (cierra and texto in vistas):
            con_iva = "iva" in p or hay_iva
            valor = total if p & _SIN_IVA or not con_iva else None if iva is None else total + iva
        elif cierra:
            valor = sum((importes.get(x, _CERO) for x in entre), _CERO)
        vistas.add(texto)
        sumas.append(Suma(f.fila, f.texto, None if al_pie and hay_cargos else valor))
    return sumas


# --- Qué renglón es cada uno ----------------------------------------------------------------------------------------

_Textos = tuple[tuple[str, ...], str, str, str]
"""Sus partidas, su clave, su descripción y su unidad."""
_IGUALES: tuple[Callable[[_Textos], Hashable], ...] = (lambda t: t, lambda t: t[1:3], lambda t: t[2:])


def _emparejar(cotizados: Sequence[Cotizado], suyos: Sequence[RenglonDelCliente]) -> dict[int, Cotizado]:
    """Lo cotizado que va en cada fila: el renglón del que salió o, si el archivo es otro, el que dice lo mismo. Entre varios iguales no se
    adivina: tienen que ser los mismos de los dos lados, y entonces van en orden."""
    rutas: list[tuple[str, ...]] = []
    for r in suyos:
        rutas.append(() if r.padre is None else (*rutas[r.padre], suyos[r.padre].descripcion))
    pendientes = {r.fila_del_precio: _textos(ruta, r) for r, ruta in zip(suyos, rutas, strict=True) if r.tipo is TipoRenglon.CONCEPTO}
    parejas: dict[int, Cotizado] = {}
    libres: list[Cotizado] = []
    for c in cotizados:
        if c.fila in pendientes:
            parejas[c.fila] = c
            del pendientes[c.fila]
        else:
            libres.append(c)
    for lo_igual in _IGUALES:
        filas = _agrupar((lo_igual(textos), fila) for fila, textos in pendientes.items())
        grupos = _agrupar((lo_igual(_textos(c.ruta, c)), c) for c in libres)
        libres = []
        for llave, iguales in grupos.items():
            if len(filas.get(llave, ())) != len(iguales):
                libres += iguales
                continue
            for fila, c in zip(filas[llave], iguales, strict=True):
                parejas[fila] = c
                del pendientes[fila]
    return parejas


def _textos(ruta: tuple[str, ...], r: RenglonDelCliente | Cotizado) -> _Textos:
    return tuple(normalizar(x) for x in ruta), normalizar(r.clave), normalizar(r.descripcion), normalizar(r.unidad)


def _agrupar(pares: Iterable[tuple[Hashable, T]]) -> dict[Hashable, list[T]]:
    grupos: dict[Hashable, list[T]] = defaultdict(list)
    for llave, x in pares:
        grupos[llave].append(x)
    return grupos
