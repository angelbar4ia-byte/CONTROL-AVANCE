"""Recalcula, en un Excel, las fórmulas que dependen de las celdas que cambiaron (0235).

Un `.xlsx` guarda junto a cada fórmula su último resultado, y eso es lo único que se ve en el teléfono, en la vista previa de un correo y
en la vista protegida de Excel. Al escribir un precio hay que actualizar los importes y totales que salen de él; los demás resultados se
quedan como vienen. Hay programas que no guardan ninguno: ahí se calculan todos.

Sabe lo que se usa en un catálogo de conceptos. Lo que no sabe lo dice (`NO_SE_SABE`): Excel lo calcula al abrirlo.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import (
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_UP,
    ROUND_UP,
    Decimal,
    InvalidOperation,
)
from typing import Any

from openpyxl.formula.tokenizer import (  # type: ignore[import-untyped, unused-ignore]
    Token,
    Tokenizer,
    TokenizerError,
)
from openpyxl.utils import (  # type: ignore[import-untyped, unused-ignore]
    column_index_from_string,
)

__all__ = ["NO_SE_SABE", "Falla", "Lugar", "Valor", "recalcular"]

Lugar = tuple[str, int, int]
"""Hoja, fila y columna. Las columnas se cuentan desde 0."""


@dataclass(frozen=True, slots=True)
class Falla:
    """`#¡VALOR!`, `#¡DIV/0!`… Cualquier operación con ella da lo mismo."""

    codigo: str


NO_SE_SABE = Falla("")
_VALOR, _DIV0 = Falla("#VALUE!"), Falla("#DIV/0!")
Valor = float | str | bool | Falla | None

_VISITAS_MAXIMAS = 8_000_000
"""Celdas que se leen al sumar rangos. Son segundos de trabajo; un catálogo normal lee unas miles."""
_PRECEDENCIA = {"^": 4, "*": 3, "/": 3, "+": 2, "-": 2, "&": 1, "=": 0, "<>": 0, "<": 0, ">": 0, "<=": 0, ">=": 0}
_DE_UN_SIGNO = 5
_SIN_SABER_DE_QUE_DEPENDE = {"INDIRECT", "OFFSET"}
_RANGO = re.compile(r"\$?([A-Z]{1,3})?\$?(\d{1,7})?(?::\$?([A-Z]{1,3})?\$?(\d{1,7})?)?", re.IGNORECASE)
_ULTIMA_FILA, _ULTIMA_COLUMNA = 1_048_576, 16_383


@dataclass(frozen=True, slots=True)
class _Rango:
    hoja: str
    f1: int
    c1: int
    f2: int
    c2: int


@dataclass(slots=True)
class _Formula:
    pasos: list[tuple[str, Any]] | None
    """En notación polaca inversa. Nulo: tiene algo que no se sabe leer."""
    de_que_depende: list[_Rango]
    se_sabe_de_que: bool
    es_subtotal: bool


class _Fallo(Exception):  # noqa: N818 — no es un error nuestro: es el resultado de la fórmula
    def __init__(self, falla: Falla) -> None:
        self.falla = falla


def recalcular(
    valores: Mapping[str, Mapping[tuple[int, int], Valor]], formulas: Mapping[Lugar, str], cambiadas: Iterable[Lugar], *,
    nombres: Mapping[str, str] | None = None, ocultas: Iterable[tuple[str, int]] = (),
) -> dict[Lugar, Valor]:
    """El resultado de cada fórmula que depende de lo que cambió o que venía sin él. `valores` ya trae lo nuevo; `formulas` va sin el
    signo igual."""
    return _Libro(valores, formulas, set(cambiadas), nombres or {}, set(ocultas)).recalcular()


class _Libro:
    def __init__(
        self, valores: Mapping[str, Mapping[tuple[int, int], Valor]], formulas: Mapping[Lugar, str], cambiadas: set[Lugar], nombres: Mapping[str, str],
        ocultas: set[tuple[str, int]],
    ) -> None:
        self._valores = valores
        self._hojas = {h.casefold(): h for h in valores}
        self._cambiadas = cambiadas
        self._ocultas = ocultas
        self._nuevos: dict[Lugar, Valor] = {}
        self._visitas = 0
        self._nombres: dict[str, _Formula] = {}
        for n, texto in nombres.items():
            self._nombres[n.casefold()] = self._leer(texto, "")
        self._formulas = {lugar: self._leer(texto, lugar[0]) for lugar, texto in formulas.items()}
        self._ocupadas = _por_columna({(h, f, c) for h, celdas in valores.items() for f, c in celdas} | formulas.keys())
        self._interesan = _por_columna({*cambiadas, *formulas})

    # --- Leer una fórmula ---

    def _leer(self, texto: str, hoja: str) -> _Formula:
        try:
            fichas = [f for f in Tokenizer("=" + texto).items if f.type != Token.WSPACE]
        except (TokenizerError, IndexError):
            return _Formula(None, [], False, False)
        operandos = {id(f): self._operando(f, hoja) for f in fichas if f.type == Token.OPERAND}
        funciones = {f.value[:-1].upper() for f in fichas if f.type == Token.FUNC and f.subtype == Token.OPEN}
        depende = [v for tipo, v in operandos.values() if tipo == "rango"]
        se_sabe = not funciones & _SIN_SABER_DE_QUE_DEPENDE and all(tipo != "tabla" for tipo, _ in operandos.values())
        for tipo, v in operandos.values():
            if tipo == "nombre" and (suyo := self._nombres.get(v)) is not None:
                depende += suyo.de_que_depende
                se_sabe = se_sabe and suyo.se_sabe_de_que
        return _Formula(_compilar(fichas, operandos), depende, se_sabe, "SUBTOTAL" in funciones)

    def _operando(self, ficha: Token, hoja: str) -> tuple[str, Any]:
        texto = ficha.value
        if ficha.subtype == Token.NUMBER:
            return "valor", float(texto)
        if ficha.subtype == Token.TEXT:
            return "valor", texto[1:-1].replace('""', '"')
        if ficha.subtype == Token.LOGICAL:
            return "valor", texto.upper() == "TRUE"
        if ficha.subtype == Token.ERROR:
            return "valor", Falla(texto)
        if "[" in texto:
            # `[1]Hoja!A1` es de otro libro, que no cambió; `Tabla1[Importe]` es de este y no se sabe cuáles son sus celdas.
            return ("valor", NO_SE_SABE) if re.match(r"'?\[|'.*\\", texto) else ("tabla", texto)
        donde, _, celdas = texto.rpartition("!")
        partes = _RANGO.fullmatch(celdas)
        if partes is None or not (partes[1] or partes[2]):
            return "nombre", texto.casefold()
        if not (partes[1] and partes[2]) and ":" not in celdas:
            return "nombre", texto.casefold()
        cual = self._hojas.get(donde.strip("'").replace("''", "'").casefold()) if donde else hoja
        if cual is None:
            return "valor", NO_SE_SABE
        c1, f1, c2, f2 = partes[1], partes[2], partes[3], partes[4]
        if ":" not in celdas:
            c2, f2 = c1, f1
        columnas = sorted((column_index_from_string(c1.upper()) - 1 if c1 else 0, column_index_from_string(c2.upper()) - 1 if c2 else _ULTIMA_COLUMNA))
        filas = sorted((int(f1) if f1 else 1, int(f2) if f2 else _ULTIMA_FILA))
        return "rango", _Rango(cual, filas[0], columnas[0], filas[1], columnas[1])

    # --- En qué orden ---

    def recalcular(self) -> dict[Lugar, Valor]:
        en_curso, listas = set[Lugar](), set[Lugar]()
        for raiz in self._formulas:
            if raiz in listas:
                continue
            pila = [(raiz, self._antes_que(raiz))]
            sucias: set[Lugar] = set()
            en_curso.add(raiz)
            while pila:
                lugar, faltan = pila[-1]
                antes = next(faltan, None)
                if self._visitas > _VISITAS_MAXIMAS:
                    return self._nuevos | dict.fromkeys(self._formulas.keys() - listas, NO_SE_SABE)
                if antes is None:
                    pila.pop()
                    en_curso.discard(lugar)
                    listas.add(lugar)
                    if lugar in sucias or not self._formulas[lugar].se_sabe_de_que or lugar[1:] not in self._valores[lugar[0]]:
                        self._nuevos[lugar] = self._calcular(lugar)
                        if pila:
                            sucias.add(pila[-1][0])
                elif antes in self._cambiadas or antes in self._nuevos:
                    sucias.add(lugar)
                elif antes in en_curso:
                    # Se llama a sí misma: ni Excel la resuelve.
                    self._formulas[lugar] = _Formula(None, [], False, False)
                elif antes not in listas:
                    en_curso.add(antes)
                    pila.append((antes, self._antes_que(antes)))
        return self._nuevos

    def _antes_que(self, lugar: Lugar) -> Iterator[Lugar]:
        for rango in self._formulas[lugar].de_que_depende:
            for fila, columna in self._recorrer(self._interesan, rango):
                yield rango.hoja, fila, columna

    def _recorrer(self, indice: Mapping[tuple[str, int], Sequence[int]], r: _Rango) -> Iterator[tuple[int, int]]:
        ancho = r.c2 - r.c1
        for columna in range(r.c1, r.c2 + 1) if ancho < 256 else sorted(c for hoja, c in indice if hoja == r.hoja and r.c1 <= c <= r.c2):
            filas = indice.get((r.hoja, columna), ())
            for i in range(bisect_left(filas, r.f1), bisect_right(filas, r.f2)):
                self._visitas += 1
                yield filas[i], columna

    # --- Calcular ---

    def _calcular(self, lugar: Lugar) -> Valor:
        pasos = self._formulas[lugar].pasos
        resultado = NO_SE_SABE if pasos is None else self._correr(pasos)
        return 0.0 if resultado is None else resultado

    def _correr(self, pasos: list[tuple[str, Any]]) -> Valor:
        pila: list[Any] = []
        for tipo, v in pasos:
            if tipo == "nombre":
                suyo = self._nombres.get(v)
                pila.append(NO_SE_SABE if suyo is None or suyo.pasos is None else self._correr_nombre(suyo.pasos))
                continue
            if tipo in ("valor", "rango"):
                pila.append(v)
                continue
            cuantos = v[1] if tipo == "funcion" else 1 if tipo == "signo" else 2
            argumentos = pila[len(pila) - cuantos :]
            del pila[len(pila) - cuantos :]
            try:
                pila.append(self._funcion(v[0], argumentos) if tipo == "funcion" else self._operar(v, argumentos))
            except _Fallo as exc:
                pila.append(exc.falla)
            except ZeroDivisionError:
                pila.append(_DIV0)
            except (OverflowError, InvalidOperation, ValueError, IndexError):
                pila.append(NO_SE_SABE)
        try:
            return self._uno(pila[0])
        except _Fallo as exc:
            return exc.falla

    def _correr_nombre(self, pasos: list[tuple[str, Any]]) -> Any:
        return pasos[0][1] if len(pasos) == 1 and pasos[0][0] in ("valor", "rango") else NO_SE_SABE

    def _de_la_celda(self, hoja: str, fila: int, columna: int) -> Valor:
        lugar = (hoja, fila, columna)
        return self._nuevos[lugar] if lugar in self._nuevos else self._valores[hoja].get((fila, columna))

    def _uno(self, x: Any) -> float | str | bool | None:
        """El valor de un argumento que debe ser uno solo."""
        if isinstance(x, _Rango):
            if (x.f1, x.c1) != (x.f2, x.c2):
                raise _Fallo(NO_SE_SABE)
            x = self._de_la_celda(x.hoja, x.f1, x.c1)
        if isinstance(x, Falla):
            raise _Fallo(x)
        valor: float | str | bool | None = x
        return valor

    def _numero(self, x: Any) -> float:
        valor = self._uno(x)
        if isinstance(valor, str):
            if re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", valor):
                return float(valor)
            raise _Fallo(NO_SE_SABE if re.search(r"\d", valor) else _VALOR)
        return float(valor or 0)

    def _numeros(self, argumentos: Sequence[Any], *, es_subtotal: bool = False) -> list[float]:
        """De un rango, solo los números. Un subtotal no cuenta a los otros subtotales, ni se sabe qué hace con un renglón oculto."""
        numeros: list[float] = []
        for x in argumentos:
            if not isinstance(x, _Rango):
                numeros.append(self._numero(x))
                continue
            for fila, columna in self._recorrer(self._ocupadas, x):
                if es_subtotal:
                    if (x.hoja, fila) in self._ocultas:
                        raise _Fallo(NO_SE_SABE)
                    if (suya := self._formulas.get((x.hoja, fila, columna))) is not None and suya.es_subtotal:
                        continue
                valor = self._de_la_celda(x.hoja, fila, columna)
                if isinstance(valor, Falla):
                    raise _Fallo(valor)
                if isinstance(valor, float):
                    numeros.append(valor)
        return numeros

    def _operar(self, cual: str, argumentos: list[Any]) -> Valor:
        if cual == "u-":
            return -self._numero(argumentos[0])
        if cual == "%":
            return self._numero(argumentos[0]) / 100
        a, b = argumentos
        if cual in ("=", "<>", "<", ">", "<=", ">="):
            orden = _comparar(self._uno(a), self._uno(b))
            return {"=": orden == 0, "<>": orden != 0, "<": orden < 0, ">": orden > 0, "<=": orden <= 0, ">=": orden >= 0}[cual]
        if cual == "&":
            return _texto(self._uno(a)) + _texto(self._uno(b))
        x, y = self._numero(a), self._numero(b)
        if cual == "^":
            return Falla("#NUM!") if x < 0 and y != int(y) else float(x**y)
        return x / y if cual == "/" else {"+": x + y, "-": x - y, "*": x * y}[cual]

    def _funcion(self, nombre: str, a: list[Any]) -> Valor:
        if nombre == "IF":
            cual = a[1] if _cierto(self._uno(a[0])) else a[2] if len(a) > 2 else False
            return self._uno(cual)
        if nombre in ("IFERROR", "ISERROR"):
            try:
                valor = self._uno(a[0])
            except _Fallo as exc:
                if exc.falla is NO_SE_SABE:
                    raise
                return self._uno(a[1]) if nombre == "IFERROR" else True
            return valor if nombre == "IFERROR" else False
        if nombre in ("AND", "OR"):
            ciertos = [_cierto(self._uno(x)) for x in a]
            return all(ciertos) if nombre == "AND" else any(ciertos)
        if nombre == "SUBTOTAL":
            if self._numero(a[0]) not in (9, 109):
                raise _Fallo(NO_SE_SABE)
            return math.fsum(self._numeros(a[1:], es_subtotal=True))
        if nombre == "ABS":
            return abs(self._numero(a[0]))
        if nombre == "SUMPRODUCT":
            return self._sumaproducto(a)
        funcion = _DE_NUMEROS.get(nombre)
        if funcion is not None:
            return funcion(self._numeros(a))
        redondeo = _REDONDEOS.get(nombre)
        if redondeo is None or not 1 <= len(a) <= 2:
            raise _Fallo(NO_SE_SABE)
        return _redondear(self._numero(a[0]), self._numero(a[1]) if len(a) > 1 else 0, redondeo)

    def _sumaproducto(self, rangos: list[Any]) -> float:
        if not all(isinstance(r, _Rango) for r in rangos) or len({(r.f2 - r.f1, r.c2 - r.c1) for r in rangos}) != 1:
            raise _Fallo(NO_SE_SABE)
        primero, *otros = rangos
        productos = []
        for fila, columna in self._recorrer(self._ocupadas, primero):
            producto = 1.0
            for r in (primero, *otros):
                valor = self._de_la_celda(r.hoja, r.f1 + fila - primero.f1, r.c1 + columna - primero.c1)
                if isinstance(valor, Falla):
                    raise _Fallo(valor)
                producto *= valor if isinstance(valor, float) else 0.0
            productos.append(producto)
        return math.fsum(productos)


def _por_columna(lugares: Iterable[Lugar]) -> dict[tuple[str, int], list[int]]:
    indice: dict[tuple[str, int], list[int]] = defaultdict(list)
    for hoja, fila, columna in lugares:
        indice[hoja, columna].append(fila)
    for filas in indice.values():
        filas.sort()
    return dict(indice)


def _compilar(fichas: Sequence[Token], operandos: Mapping[int, tuple[str, Any]]) -> list[tuple[str, Any]] | None:
    """A notación polaca inversa. Nulo si trae algo que no se sabe leer: matrices, uniones de rangos."""
    salida: list[tuple[str, Any]] = []
    pila: list[tuple[str, int]] = []
    """Operadores y paréntesis abiertos; de una función, su nombre y cuántos argumentos lleva."""
    falta_operando = True
    anterior = None
    for ficha in fichas:
        tipo, valor = ficha.type, ficha.value
        if tipo == Token.OPERAND:
            if not falta_operando:
                return None
            salida.append(operandos[id(ficha)])
            falta_operando = False
        elif tipo == Token.OP_PRE:
            if valor == "-":
                pila.append(("u-", _DE_UN_SIGNO))
        elif tipo == Token.OP_POST:
            salida.append(("signo", valor))
        elif tipo == Token.OP_IN:
            if falta_operando or valor not in _PRECEDENCIA:
                return None
            while pila and pila[-1][0][-1] != "(" and pila[-1][1] >= _PRECEDENCIA[valor]:
                salida.append(_operador(pila.pop()[0]))
            pila.append((valor, _PRECEDENCIA[valor]))
            falta_operando = True
        elif tipo in (Token.FUNC, Token.PAREN) and ficha.subtype == Token.OPEN:
            pila.append((valor.upper(), 1))
            falta_operando = True
        elif tipo == Token.SEP or (tipo in (Token.FUNC, Token.PAREN) and ficha.subtype == Token.CLOSE):
            while pila and pila[-1][0][-1] != "(":
                salida.append(_operador(pila.pop()[0]))
            if not pila or (tipo == Token.SEP and valor != ","):
                return None
            abierta, cuantos = pila.pop()
            sin_argumentos = tipo == Token.FUNC and anterior is not None and anterior.type == Token.FUNC and anterior.subtype == Token.OPEN
            if falta_operando and not sin_argumentos:
                if tipo == Token.PAREN:
                    return None
                salida.append(("valor", None))
            if tipo == Token.SEP:
                pila.append((abierta, cuantos + 1))
            elif tipo == Token.FUNC:
                salida.append(("funcion", (abierta[:-1], 0 if sin_argumentos else cuantos)))
            falta_operando = tipo == Token.SEP
        else:
            return None
        anterior = ficha
    while pila:
        salida.append(_operador(pila.pop()[0]))
    return None if falta_operando else salida


def _operador(cual: str) -> tuple[str, Any]:
    return ("signo", cual) if cual == "u-" else ("operador", cual)


def _quince(x: float) -> Decimal:
    """Excel redondea y compara con quince cifras: por eso 1.005 a centavos da 1.01."""
    return Decimal(f"{x:.15g}")


def _redondear(x: float, decimales: float, modo: str) -> float:
    return float(_quince(x).quantize(Decimal(1).scaleb(-int(decimales)), modo))


def _cierto(x: float | str | bool | None) -> bool:
    if isinstance(x, str):
        raise _Fallo(_VALOR)
    return bool(x)


def _texto(x: float | str | bool | None) -> str:
    if isinstance(x, bool):
        raise _Fallo(NO_SE_SABE)
    return x or "" if x is None or isinstance(x, str) else f"{x:.15g}"


def _comparar(a: float | str | bool | None, b: float | str | bool | None) -> int:
    """Un número es menor que un texto y un texto, menor que un valor lógico. Una celda vacía vale lo que lo vacío del otro tipo."""
    vacio: dict[type, float | str | bool] = {str: "", bool: False, float: 0.0}
    a = vacio.get(type(b), 0.0) if a is None else a
    b = vacio.get(type(a), 0.0) if b is None else b

    def clave(x: float | str | bool) -> tuple[int, Any]:
        return (2, x) if isinstance(x, bool) else (1, x.casefold()) if isinstance(x, str) else (0, _quince(x))

    x, y = clave(a), clave(b)
    return (x > y) - (x < y)


_DE_NUMEROS: dict[str, Callable[[list[float]], float]] = {
    "SUM": math.fsum,
    "PRODUCT": lambda n: math.prod(n) if n else 0.0,
    "MIN": lambda n: min(n, default=0.0),
    "MAX": lambda n: max(n, default=0.0),
}
_REDONDEOS = {"ROUND": ROUND_HALF_UP, "ROUNDUP": ROUND_UP, "ROUNDDOWN": ROUND_DOWN, "TRUNC": ROUND_DOWN, "INT": ROUND_FLOOR}
