"""Escribe en el Excel de un cliente sin tocar lo demás (0235).

openpyxl no sirve para devolvérselo: al guardar pierde las figuras y el resultado de todas las fórmulas, y el cliente vería los totales
vacíos en el teléfono y en la vista protegida de Excel. Aquí se cambian solo las celdas que llevan algo nuestro y los resultados que
dependen de ellas; lo demás —logotipos, formatos, macros, otras hojas— queda idéntico.
"""

from __future__ import annotations

import copy
import posixpath
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from io import BytesIO
from itertools import pairwise
from typing import Any
from urllib.parse import unquote
from xml.parsers import expat
from xml.sax.saxutils import escape
from zipfile import BadZipFile, ZipFile

from openpyxl.formula.translate import (  # type: ignore[import-untyped, unused-ignore]
    Translator,
)
from openpyxl.styles.numbers import (  # type: ignore[import-untyped, unused-ignore]
    BUILTIN_FORMATS,
)
from openpyxl.utils import (  # type: ignore[import-untyped, unused-ignore]
    column_index_from_string,
)

from obractrl.adapters.excel.catalogo_del_cliente import leer_libro_del_cliente
from obractrl.adapters.excel.formulas import NO_SE_SABE, Falla, Lugar, Valor, recalcular
from obractrl.adapters.excel.lector import ErrorDeArchivo
from obractrl.domain.presupuesto.excel_del_cliente import Celda, Rango, letra_de

__all__ = ["ExcelParaLlenar"]

_BYTES_DE_LAS_HOJAS = 60 * 1024 * 1024
"""Ya descomprimidas. Cinco mil conceptos con diez columnas son unos 5 MB."""
_DE_LA_HOJA = "http://schemas.openxmlformats.org/spreadsheetml/2006/main "
_ETIQUETA = re.compile(rb"""<([^\s/>]+)(?:\s+[^\s=]+\s*=\s*(?:"[^"]*"|'[^']*'))*\s*(/?)>""")
_DOS_DECIMALES, _PESOS = 4, 7
"""Los formatos `#,##0.00` y `$#,##0.00` que Excel trae de fábrica."""
_ANCHO_DE_UN_IMPORTE, _ANCHO_DE_UN_TEXTO = b"16", b"48"
_CELDA = re.compile(r"([A-Z]+)(\d+)")

Corte = tuple[int, int, bytes]
"""Desde qué byte, hasta cuál y qué va en su lugar."""


@contextmanager
def _dicho() -> Iterator[None]:
    """Un archivo dañado, o al que le falta una parte, se dice con palabras."""
    try:
        yield
    except ErrorDeArchivo:
        raise
    except (BadZipFile, NotImplementedError, LookupError, ValueError, StopIteration, expat.ExpatError) as exc:
        raise ErrorDeArchivo(f"No se pudo abrir el archivo para llenarlo ({type(exc).__name__}): ábrelo en Excel, guárdalo como .xlsx y súbelo.") from exc


class ExcelParaLlenar:
    """El archivo, abierto en la hoja de su catálogo. Sin `hoja`, la primera que tiene los encabezados de uno."""

    def __init__(self, contenido: bytes, hoja: str | None = None) -> None:
        leido = leer_libro_del_cliente(contenido, hoja)
        self.hojas, self.hoja, self.filas = leido.hojas, leido.hoja, leido.filas
        with _dicho():
            self._zip = ZipFile(BytesIO(contenido))
            self._cambiadas: dict[str, bytes | None] = {}
            """Las partes que ya no son las de su archivo. Nula: se quita."""
            self._libro = self._destino("", "officeDocument")
            self._partes = self._abrir_hojas()
            self._propia = self._partes[self.hoja]

    @property
    def combinadas(self) -> list[Rango]:
        return self._propia.combinadas

    @property
    def formulas(self) -> set[tuple[int, int]]:
        """En qué filas y columnas de la hoja hay una."""
        return set(self._propia.formulas)

    # --- Lo que trae ---

    def _parte(self, nombre: str) -> bytes:
        cambiada = self._cambiadas.get(nombre)
        return _en_utf8(self._zip.read(nombre)) if cambiada is None else cambiada

    def _relaciones(self, parte: str) -> list[_Nodo]:
        carpeta, nombre = posixpath.split(parte)
        suyas = posixpath.join(carpeta, "_rels", f"{nombre}.rels")
        return [n for n in _nodos(self._parte(suyas)) if n.nombre == "Relationship"] if suyas in self._zip.NameToInfo else []

    def _ruta(self, parte: str, relacion: _Nodo) -> str:
        destino = unquote(relacion.atributos["Target"])
        return destino[1:] if destino.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(parte), destino))

    def _destino(self, parte: str, tipo: str) -> str:
        return next(self._ruta(parte, r) for r in self._relaciones(parte) if r.atributos["Type"].endswith(f"/{tipo}"))

    def _abrir_hojas(self) -> dict[str, _Hoja]:
        rutas = {r.atributos["Id"]: self._ruta(self._libro, r) for r in self._relaciones(self._libro) if r.atributos["Type"].endswith("/worksheet")}
        suyas = {n.atributos["name"]: rutas[n.atributos["id"]] for n in _nodos(self._parte(self._libro)) if n.nombre == "sheet" and n.atributos["id"] in rutas}
        if sum(self._zip.getinfo(ruta).file_size for ruta in suyas.values()) > _BYTES_DE_LAS_HOJAS:
            raise ErrorDeArchivo("El Excel es demasiado grande para llenarlo aquí: deja solo la hoja del catálogo y vuelve a subirlo.")
        return {nombre: _Hoja(nombre, ruta, self._parte(ruta)) for nombre, ruta in suyas.items()}

    def _textos(self) -> list[str]:
        """Los que comparten las celdas de todas las hojas."""
        ruta = next((self._ruta(self._libro, r) for r in self._relaciones(self._libro) if r.atributos["Type"].endswith("/sharedStrings")), None)
        if ruta is None:
            return []
        textos: list[str] = []
        for n in _nodos(self._parte(ruta)):
            if n.nombre == "si":
                textos.append("")
            elif n.nombre == "t" and "rPh" not in n.dentro_de:
                textos[-1] += n.texto
        return textos

    # --- Lo que se escribe ---

    def llenar(self, celdas: Sequence[Celda]) -> bytes:
        """El archivo con esas celdas. Se llama una vez: el objeto ya no sirve para otra."""
        with _dicho():
            self._escribir(celdas)
            return self._guardar()

    def _escribir(self, celdas: Sequence[Celda]) -> None:
        estilos = _Estilos(self._parte(ruta) if (ruta := self._ruta_de_estilos()) else None)
        por_fila: dict[int, dict[int, Celda]] = defaultdict(dict)
        for c in celdas:
            por_fila[c.fila][c.columna] = c
        nuevos = self._recalcular(celdas)
        cortes = [
            (*self._propia.filas[f], self._propia.renglon(f, por_fila.get(f, {}), nuevos.get((self._propia.nombre, f), {}), estilos))
            for f in {*por_fila, *(f for h, f in nuevos if h == self._propia.nombre)}
        ]
        self._cambiadas[self._propia.parte] = _cortar(self._propia.datos, [*cortes, *self._propia.con_columnas(celdas)])
        for h in self._partes.values():
            if h is not self._propia and (suyos := {f: v for (nombre, f), v in nuevos.items() if nombre == h.nombre}):
                self._cambiadas[h.parte] = _cortar(h.datos, [(*h.filas[f], h.renglon(f, {}, v, estilos)) for f, v in suyos.items()])
        if ruta:
            self._cambiadas[ruta] = estilos.datos()
        if any(h.formulas for h in self._partes.values()):
            self._pedir_que_recalcule()
        if any((c.fila, c.columna) in self._propia.formulas for c in celdas):
            self._quitar_orden_de_calculo()

    def _ruta_de_estilos(self) -> str | None:
        return next((self._ruta(self._libro, r) for r in self._relaciones(self._libro) if r.atributos["Type"].endswith("/styles")), None)

    def _recalcular(self, celdas: Sequence[Celda]) -> dict[tuple[str, int], dict[int, _Resultado]]:
        """Por hoja y fila, el resultado nuevo de cada fórmula que depende de lo que se escribe."""
        por_fila: dict[tuple[str, int], dict[int, _Resultado]] = defaultdict(dict)
        propia = self._propia
        escritas = {(c.fila, c.columna): c.valor for c in celdas if c.valor is not None}
        # Si se escribe sobre la fórmula que otras copian, las otras se quedan con la suya escrita.
        huerfanas = {lugar for lugar, de_quien in propia.compartidas.items() if de_quien in escritas and lugar not in escritas}
        formulas = {(h.nombre, *lugar): f for h in self._partes.values() for lugar, f in h.formulas.items() if h is not propia or lugar not in escritas}
        if formulas:
            textos = self._textos()
            valores = {h.nombre: {lugar: _valor(tipo, v, textos) for lugar, (tipo, v) in h.valores.items()} for h in self._partes.values()}
            valores[propia.nombre].update({lugar: float(v) if isinstance(v, Decimal) else v for lugar, v in escritas.items()})
            cambiadas: list[Lugar] = [(propia.nombre, *lugar) for lugar in escritas]
            nombres = {n.atributos["name"]: n.texto for n in _nodos(self._parte(self._libro)) if n.nombre == "definedName"}
            ocultas = [(h.nombre, f) for h in self._partes.values() for f in h.ocultas]
            for (hoja, fila, columna), valor in recalcular(valores, formulas, cambiadas, nombres=nombres, ocultas=ocultas).items():
                por_fila[hoja, fila][columna] = _Resultado(valor)
        for lugar in huerfanas:
            fila, columna = lugar
            resultado = por_fila[propia.nombre, fila].setdefault(columna, _Resultado(_valor(*propia.valores.get(lugar, ("n", "")), ())))
            resultado.formula = propia.formulas[lugar]
        return por_fila

    def _pedir_que_recalcule(self) -> None:
        """Al abrirlo, Excel calcula todo otra vez: también lo que aquí no se supo."""
        datos = self._parte(self._libro)
        nodos = {n.nombre: n for n in _nodos(datos) if len(n.dentro_de) == 1}
        if (n := nodos.get("calcPr")) is not None:
            corte = (n.inicio, n.abre, _con_atributo(datos[n.inicio : n.abre], b"fullCalcOnLoad", b"1"))
        else:
            antes = next(nodos[x] for x in ("definedNames", "externalReferences", "functionGroups", "sheets") if x in nodos)
            corte = (antes.fin, antes.fin, b"<" + _prefijo(datos, antes.inicio) + b'calcPr fullCalcOnLoad="1"/>')
        self._cambiadas[self._libro] = _cortar(datos, [corte])

    def _quitar_orden_de_calculo(self) -> None:
        """Excel guarda en qué orden calcula sus fórmulas y da el archivo por dañado si falta una. Sin la lista, la vuelve a hacer."""
        carpeta, nombre = posixpath.split(self._libro)
        for parte, atributo in ((posixpath.join(carpeta, "_rels", f"{nombre}.rels"), "Type"), ("[Content_Types].xml", "ContentType")):
            datos = self._parte(parte)
            quitar = [n for n in _nodos(datos) if "calcchain" in n.atributos.get(atributo, "").lower()]
            if atributo == "Type":
                self._cambiadas.update({self._ruta(self._libro, n): None for n in quitar})
            self._cambiadas[parte] = _cortar(datos, [(n.inicio, n.fin, b"") for n in quitar])

    def _guardar(self) -> bytes:
        salida = BytesIO()
        with ZipFile(salida, "w") as nuevo:
            for info in self._zip.infolist():
                if info.filename in self._cambiadas and self._cambiadas[info.filename] is None:
                    continue
                ficha = copy.copy(info)
                ficha.extra = b""
                nuevo.writestr(ficha, self._cambiadas.get(info.filename) or self._zip.read(info))
        return salida.getvalue()


# --- Una hoja -------------------------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Resultado:
    valor: Valor
    formula: str | None = None
    """La que hay que dejar escrita, porque la que copiaba ya no está."""


@dataclass(slots=True)
class _CeldaSuya:
    inicio: int
    estilo: str
    fin: int = 0
    formula: tuple[int, int] | None = None


class _Hoja:
    """Lo que hace falta de una hoja: qué vale y qué calcula cada celda, y en qué bytes está cada fila."""

    def __init__(self, nombre: str, parte: str, datos: bytes) -> None:
        self.nombre, self.parte, self.datos = nombre, parte, datos
        self.filas: dict[int, tuple[int, int]] = {}
        self.valores: dict[tuple[int, int], tuple[str, str]] = {}
        """El tipo y el texto de cada una, como vienen en el archivo."""
        self.formulas: dict[tuple[int, int], str] = {}
        self.compartidas: dict[tuple[int, int], tuple[int, int]] = {}
        """De qué celda copia su fórmula."""
        self.combinadas: list[Rango] = []
        self.ocultas: set[int] = set()
        self._medidas: tuple[int, int, str] | None = None
        self._columnas: list[tuple[int, int, int, dict[str, str]]] = []
        """De cada `<col>`: dónde empieza y dónde acaba en el archivo, y sus atributos."""
        self._tabla = 0
        """Dónde empieza `<sheetData>`."""
        self._leer()

    def _leer(self) -> None:
        fila = columna = desde = 0
        tipo = si = ""
        maestras: dict[str, tuple[tuple[int, int], str]] = {}
        es_compartida = False
        datos = self.datos

        def abrir(nombre: str, atributos: dict[str, str], i: int) -> None:
            nonlocal fila, columna, desde, tipo, si, es_compartida
            if nombre == "c":
                columna = _indice(atributos["r"]) if "r" in atributos else columna + 1
                tipo = atributos.get("t", "n")
            elif nombre == "f":
                es_compartida, si = atributos.get("t") == "shared", atributos.get("si", "")
            elif nombre == "row":
                fila, columna, desde = int(atributos.get("r", fila + 1)), -1, i
                if atributos.get("hidden") in ("1", "true"):
                    self.ocultas.add(fila)
            elif nombre == "mergeCell":
                self.combinadas.append(_rango(atributos["ref"]))
            elif nombre == "dimension":
                self._medidas = (i, _fin_de_etiqueta(datos, i), atributos.get("ref", ""))
            elif nombre == "col":
                self._columnas.append((i, _fin_de_etiqueta(datos, i), int(atributos["min"]), atributos))
            elif nombre == "sheetData":
                self._tabla = i

        def cerrar(nombre: str, texto: str, i: int) -> None:
            lugar = (fila, columna)
            if nombre == "f":
                if es_compartida and not texto:
                    origen, original = maestras.get(si, (lugar, ""))
                    self.compartidas[lugar] = origen
                    texto = _trasladar(original, origen, lugar)
                elif es_compartida:
                    maestras[si] = lugar, texto
                self.formulas[lugar] = texto
            elif nombre in ("v", "is") and (texto or tipo != "n"):  # Un número vacío es una fórmula que nadie ha calculado.
                self.valores[lugar] = tipo, texto
            elif nombre == "row":
                self.filas[fila] = desde, i

        _recorrer(datos, abrir, cerrar)

    def renglon(self, numero: int, celdas: dict[int, Celda], resultados: dict[int, _Resultado], estilos: _Estilos) -> bytes:
        """La fila completa, con lo nuevo en su lugar."""
        inicio, fin = self.filas[numero]
        fila = self.datos[inicio:fin]
        abre = _ETIQUETA.match(fila)
        assert abre is not None
        suyas, atributos = _celdas_de(fila)
        prefijo = _prefijo(fila, 0)
        cortes: list[Corte] = []
        cierre = fila.rfind(b"</") if not abre[2] else len(fila)
        etiqueta = abre[0]
        for columna in sorted({*celdas, *resultados}):
            suya = suyas.get(columna)
            if columna in celdas:
                c = celdas[columna]
                modelo = suyas.get(columna if c.modelo is None else c.modelo)
                estilo = int(modelo.estilo or 0) if modelo else 0 if c.modelo is not None else self._de_la_fila_o_la_columna(atributos, columna)
                if c.es_dinero:
                    estilo = estilos.de_dinero(estilo, siempre=c.modelo is not None)
                nueva = _celda(prefijo, f"{letra_de(columna)}{numero}", estilo, c.valor)
            else:
                assert suya is not None
                nueva = _con_resultado(prefijo, fila, suya, resultados[columna])
            if suya is not None:
                cortes.append((suya.inicio, suya.fin, nueva))
            else:
                antes_de = min((x.inicio for k, x in suyas.items() if k > columna), default=cierre)
                cortes.append((antes_de, antes_de, nueva))
                # Dice de qué columna a qué columna hay celdas, y ya no es cierto.
                etiqueta = _con_atributo(etiqueta, b"spans", None)
        if abre[2]:
            return etiqueta[: etiqueta.rindex(b"/")] + b">" + b"".join(c[2] for c in cortes) + b"</" + abre[1] + b">"
        return _cortar(fila, [(0, abre.end(), etiqueta), *cortes])

    def _de_la_fila_o_la_columna(self, fila: dict[str, str], columna: int) -> int:
        """El formato de una celda que no está en el archivo."""
        if fila.get("customFormat") in ("1", "true"):
            return int(fila.get("s", 0))
        return next((int(a.get("style", 0)) for _, _, desde, a in self._columnas if desde <= columna + 1 <= int(a["max"])), 0)

    def con_columnas(self, celdas: Sequence[Celda]) -> list[Corte]:
        """Lo que cambia en la hoja al agregarle columnas: su ancho y hasta dónde llega."""
        nuevas = {c.columna for c in celdas if c.modelo is not None}
        if not nuevas:
            return []
        anchos = dict.fromkeys(nuevas, _ANCHO_DE_UN_TEXTO) | {c.columna: _ANCHO_DE_UN_IMPORTE for c in celdas if c.es_dinero}
        p = _prefijo(self.datos, self._tabla)
        propias = [(n + 1, b'<%bcol min="%d" max="%d" width="%b" customWidth="1"/>' % (p, n + 1, n + 1, anchos[n])) for n in sorted(nuevas)]
        cortes: list[Corte] = []
        if self._columnas:
            for inicio, fin, desde, atributos in self._columnas:
                hasta = int(atributos["max"])
                # Un formato que llega hasta la última columna, u oculta las que sobran, se parte en lo que queda a cada lado.
                bordes = [desde - 1, *(n + 1 for n in sorted(nuevas) if desde <= n + 1 <= hasta), hasta + 1]
                pedazos = [(a + 1, b - 1) for a, b in pairwise(bordes) if b - a > 1]
                if pedazos != [(desde, hasta)]:
                    etiqueta = self.datos[inicio:fin]
                    partidas = [(a, _con_atributo(_con_atributo(etiqueta, b"min", b"%d" % a), b"max", b"%d" % b)) for a, b in pedazos]
                    aqui = [x for x in propias if desde <= x[0] <= hasta]
                    propias = [x for x in propias if x not in aqui]
                    cortes.append((inicio, fin, b"".join(x for _, x in sorted([*partidas, *aqui]))))
            for n, col in propias:
                antes = next((i for i, _, desde, _ in self._columnas if desde > n), self._columnas[-1][1])
                cortes.append((antes, antes, col))
        else:
            cortes.append((self._tabla, self._tabla, b"<%bcols>%b</%bcols>" % (p, b"".join(x for _, x in propias), p)))
        if self._medidas is not None and self._medidas[2]:
            inicio, fin, ref = self._medidas
            f1, c1, f2, c2 = _rango(ref)
            nueva = f"{letra_de(c1)}{f1}:{letra_de(max(c2, *nuevas))}{f2}".encode()
            cortes.append((inicio, fin, _con_atributo(self.datos[inicio:fin], b"ref", nueva)))
        return cortes


def _celdas_de(fila: bytes) -> tuple[dict[int, _CeldaSuya], dict[str, str]]:
    """En qué bytes está cada celda de una fila, y los atributos de la fila."""
    celdas: dict[int, _CeldaSuya] = {}
    de_la_fila: dict[str, str] = {}
    columna, desde = -1, 0

    def abrir(nombre: str, atributos: dict[str, str], i: int) -> None:
        nonlocal columna, desde
        if nombre == "row":
            de_la_fila.update(atributos)
        elif nombre == "c":
            columna = _indice(atributos["r"]) if "r" in atributos else columna + 1
            celdas[columna] = _CeldaSuya(i, atributos.get("s", ""))
        elif nombre == "f":
            desde = i

    def cerrar(nombre: str, _: str, i: int) -> None:
        if nombre == "c":
            celdas[columna].fin = i
        elif nombre == "f":
            celdas[columna].formula = desde, i

    _recorrer(fila, abrir, cerrar, suelta=True)
    return celdas, de_la_fila


def _celda(prefijo: bytes, lugar: str, estilo: int, valor: Decimal | str | None) -> bytes:
    p = prefijo.decode()
    abre = f'<{p}c r="{lugar}"' + (f' s="{estilo}"' if estilo else "")
    if valor is None:
        return f"{abre}/>".encode()
    if isinstance(valor, str):
        return f'{abre} t="inlineStr"><{p}is><{p}t xml:space="preserve">{escape(valor)}</{p}t></{p}is></{p}c>'.encode()
    return f"{abre}><{p}v>{valor.normalize():f}</{p}v></{p}c>".encode()


def _con_resultado(prefijo: bytes, fila: bytes, celda: _CeldaSuya, resultado: _Resultado) -> bytes:
    """La misma celda con su fórmula y otro resultado."""
    abre = _ETIQUETA.match(fila, celda.inicio)
    assert abre is not None and celda.formula is not None
    formula = fila[slice(*celda.formula)]
    if resultado.formula is not None:
        formula = b"<%bf>%b</%bf>" % (prefijo, escape(resultado.formula).encode(), prefijo)
    v = resultado.valor
    tipo, texto = None, ""
    if isinstance(v, bool):
        tipo, texto = b"b", str(int(v))
    elif isinstance(v, float):
        texto = str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    elif isinstance(v, str):
        tipo, texto = b"str", v
    elif isinstance(v, Falla) and v is not NO_SE_SABE:
        tipo, texto = b"e", v.codigo
    valor = b"" if v is None or v is NO_SE_SABE else b"<%bv>%b</%bv>" % (prefijo, escape(texto).encode(), prefijo)
    return _con_atributo(abre[0], b"t", tipo) + formula + valor + b"</" + abre[1] + b">"


def _valor(tipo: str, texto: str, textos: Sequence[str]) -> Valor:
    if tipo == "s":
        return textos[int(texto)] if texto.strip().isdigit() and int(texto) < len(textos) else NO_SE_SABE
    if tipo == "b":
        return texto.strip() == "1"
    if tipo == "e":
        return Falla(texto)
    if tipo in ("str", "inlineStr", "d"):
        return texto
    try:
        return float(texto)
    except ValueError:
        return None if not texto.strip() else NO_SE_SABE


def _trasladar(formula: str, de: tuple[int, int], a: tuple[int, int]) -> str:
    traducida: str = Translator(f"={formula}", origin=f"{letra_de(de[1])}{de[0]}").translate_formula(f"{letra_de(a[1])}{a[0]}")
    return traducida[1:]


# --- Los formatos ---------------------------------------------------------------------------------------------------


class _Estilos:
    """`styles.xml`: se le agregan formatos al final y los suyos se quedan como están."""

    def __init__(self, datos: bytes | None) -> None:
        self._datos = datos or b""
        nodos = _nodos(self._datos) if datos else []
        self._codigos = dict(BUILTIN_FORMATS) | {int(n.atributos["numFmtId"]): n.atributos.get("formatCode", "") for n in nodos if n.nombre == "numFmt"}
        self._lista = next((n for n in nodos if n.nombre == "cellXfs"), None)
        self._suyos = [n for n in nodos if n.nombre == "xf" and n.dentro_de[-1:] == ("cellXfs",)]
        self._nuevos: list[bytes] = []
        self._hechos: dict[tuple[int, bool], int] = {}

    def de_dinero(self, estilo: int, *, siempre: bool) -> int:
        """El mismo, con centavos si no los enseña. `siempre`: aunque enseñe decimales, que pueden ser los de una cantidad."""
        if estilo >= len(self._suyos):
            return estilo
        if (estilo, siempre) not in self._hechos:
            suyo = self._suyos[estilo]
            codigo = self._codigos.get(int(suyo.atributos.get("numFmtId", 0)), "")
            if "." in codigo and not siempre:
                self._hechos[estilo, siempre] = estilo
            else:
                etiqueta = _con_atributo(self._datos[suyo.inicio : suyo.abre], b"numFmtId", b"%d" % (_PESOS if "$" in codigo else _DOS_DECIMALES))
                self._hechos[estilo, siempre] = len(self._suyos) + len(self._nuevos)
                self._nuevos.append(_con_atributo(etiqueta, b"applyNumberFormat", b"1") + self._datos[suyo.abre : suyo.fin])
        return self._hechos[estilo, siempre]

    def datos(self) -> bytes:
        if self._lista is None or not self._nuevos:
            return self._datos
        lista = self._lista
        cuantos = b"%d" % (len(self._suyos) + len(self._nuevos))
        cierre = self._datos.rindex(b"</", 0, lista.fin)
        etiqueta = _con_atributo(self._datos[lista.inicio : lista.abre], b"count", cuantos)
        return _cortar(self._datos, [(lista.inicio, lista.abre, etiqueta), (cierre, cierre, b"".join(self._nuevos))])


# --- El XML ---------------------------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Nodo:
    nombre: str
    atributos: dict[str, str]
    inicio: int
    abre: int
    """Dónde acaba su primera etiqueta."""
    dentro_de: tuple[str, ...]
    fin: int = 0
    texto: str = field(default="")


def _en_utf8(datos: bytes) -> bytes:
    if datos.startswith((b"\xff\xfe", b"\xfe\xff")):
        texto = datos.decode("utf-16")
    else:
        declara = re.match(rb"""(?:\xef\xbb\xbf)?<\?xml[^>]*?\sencoding\s*=\s*["']([\w.-]+)["']""", datos)
        if declara is None or declara[1].lower() in (b"utf-8", b"utf8", b"us-ascii", b"ascii"):
            return datos
        texto = datos.decode(declara[1].decode())
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", texto)).encode()


def _recorrer(
    datos: bytes, abrir: Callable[[str, dict[str, str], int], None], cerrar: Callable[[str, str, int], None], *, suelta: bool = False
) -> None:
    """Llama a `abrir` y a `cerrar` con el nombre de cada elemento de una hoja y su lugar en bytes: dónde empieza y dónde acaba. A `cerrar`
    le llega el texto que lleva dentro. `suelta`: es un pedazo, que no dice de qué espacio de nombres es."""
    lector = expat.ParserCreate() if suelta else expat.ParserCreate(namespace_separator=" ")
    lector.buffer_text = True
    textos: list[str] = []
    fuera = 0

    def al_abrir(nombre: str, atributos: dict[str, str]) -> None:
        nonlocal fuera
        propio = _local(nombre)
        if propio == "rPh" or fuera:
            fuera += 1  # Cómo se pronuncia el texto, en japonés: no es parte de él.
            return
        if propio != "t":
            textos.clear()
        if propio is not None:
            abrir(propio, atributos, lector.CurrentByteIndex)

    def al_cerrar(nombre: str) -> None:
        nonlocal fuera
        if fuera:
            fuera -= 1
            return
        propio = _local(nombre)
        if propio is None or propio in ("t", "r"):
            return
        i = lector.CurrentByteIndex
        # Una etiqueta que se cierra sola (`<c/>`) avisa cuando ya pasó; una que no, cuando empieza su cierre.
        es_cierre = datos.startswith(b"</", i) and datos[i + 2 : datos.index(b">", i)].rstrip() == nombre_en_el_archivo(nombre)
        cerrar(propio, "".join(textos), datos.index(b">", i) + 1 if es_cierre else i)

    def nombre_en_el_archivo(nombre: str) -> bytes:
        return nombre.encode() if suelta else prefijo + nombre.rpartition(" ")[2].encode()

    def _local(nombre: str) -> str | None:
        if suelta:
            return nombre.rpartition(":")[2]
        return nombre[len(_DE_LA_HOJA) :] if nombre.startswith(_DE_LA_HOJA) else None

    prefijo = b"" if suelta else _prefijo(datos, _raiz(datos))
    lector.StartElementHandler = al_abrir
    lector.EndElementHandler = al_cerrar
    lector.CharacterDataHandler = textos.append
    lector.StartDoctypeDeclHandler = _sin_doctype
    lector.Parse(datos, True)


def _nodos(datos: bytes) -> list[_Nodo]:
    """Todos los elementos de una parte pequeña, en orden y sin su prefijo."""
    lector = expat.ParserCreate()
    lector.buffer_text = True
    nodos: list[_Nodo] = []
    abiertos: list[_Nodo] = []

    def abrir(nombre: str, atributos: dict[str, str]) -> None:
        i = lector.CurrentByteIndex
        propios = {k.rpartition(":")[2]: v for k, v in atributos.items() if not k.startswith("xmlns")}
        abiertos.append(_Nodo(nombre.rpartition(":")[2], propios, i, _fin_de_etiqueta(datos, i), tuple(n.nombre for n in abiertos)))
        nodos.append(abiertos[-1])

    def cerrar(_: str) -> None:
        n, i = abiertos.pop(), lector.CurrentByteIndex
        n.fin = n.abre if datos[n.abre - 2 : n.abre] == b"/>" else datos.index(b">", i) + 1

    def texto(t: str) -> None:
        if abiertos:
            abiertos[-1].texto += t

    lector.StartElementHandler, lector.EndElementHandler, lector.CharacterDataHandler = abrir, cerrar, texto
    lector.StartDoctypeDeclHandler = _sin_doctype
    lector.Parse(datos, True)
    return nodos


def _sin_doctype(*_: Any) -> None:
    raise ErrorDeArchivo("El archivo trae algo que un Excel no lleva: ábrelo en Excel, guárdalo como .xlsx y vuelve a subirlo.")


def _raiz(datos: bytes) -> int:
    m = re.compile(rb"<[^?!]").search(datos)
    return m.start() if m else 0


def _prefijo(datos: bytes, i: int) -> bytes:
    """`x:` si la etiqueta que empieza ahí es `<x:row`."""
    m = _ETIQUETA.match(datos, i)
    return m[1].rpartition(b":")[0] + b":" if m and b":" in m[1] else b""


def _fin_de_etiqueta(datos: bytes, i: int) -> int:
    m = _ETIQUETA.match(datos, i)
    assert m is not None
    return m.end()


def _con_atributo(etiqueta: bytes, nombre: bytes, valor: bytes | None) -> bytes:
    """La misma etiqueta con ese atributo, o sin él."""
    sin = re.sub(rb"""\s+%b\s*=\s*("[^"]*"|'[^']*')""" % nombre, b"", etiqueta, count=1)
    if valor is None:
        return sin
    cierre = re.search(rb"\s*/?>$", sin)
    assert cierre is not None
    return sin[: cierre.start()] + b' %b="%b"' % (nombre, valor) + sin[cierre.start() :]


def _cortar(datos: bytes, cortes: Iterable[Corte]) -> bytes:
    salida: list[bytes] = []
    donde = 0
    for inicio, fin, nuevo in sorted(cortes, key=lambda c: c[:2]):
        salida += [datos[donde:inicio], nuevo]
        donde = fin
    return b"".join([*salida, datos[donde:]])


def _indice(lugar: str) -> int:
    indice: int = column_index_from_string(lugar.rstrip("0123456789").upper()) - 1
    return indice


def _rango(ref: str) -> Rango:
    esquinas = _CELDA.findall(ref.upper().replace("$", ""))
    (c1, f1), (c2, f2) = esquinas[0], esquinas[-1]
    return int(f1), _indice(c1), int(f2), _indice(c2)
