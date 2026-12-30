"""El catálogo de conceptos que manda un cliente, leído de su Excel (0232).

Cada cliente lo escribe a su manera: títulos arriba, partidas sin cantidad, subtotales en medio, firmas al final. Se busca el renglón
de encabezados y, de ahí hacia abajo, se separa lo que es partida, lo que es concepto y lo que no entra. Lo que no entra se dice con su
número de fila: nada se pierde en silencio.

Funciones puras: reciben las celdas ya leídas, sin saber de qué archivo salieron.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from obractrl.domain.presupuesto.hoja import (
    PROFUNDIDAD_MAXIMA,
    ErrorDeHoja,
    TipoRenglon,
)
from obractrl.domain.shared.normalizacion import (
    ValorNoConvertible,
    a_decimal,
    normalizar,
    texto_limpio,
)

__all__ = [
    "ES_UNA_SUMA", "RENGLONES_MAXIMOS", "CatalogoDelCliente", "CatalogoIlegible", "FilaFuera", "RenglonDelCliente", "columnas_de", "leer_catalogo",
]

RENGLONES_MAXIMOS = 5_000
ES_UNA_SUMA = "Es una suma"
_UNIDAD_MAXIMA = 40
_SEIS_DEC = Decimal("0.000001")
_TOPE_DE_CANTIDAD = Decimal(10) ** 12

_ENCABEZADOS: tuple[tuple[str, frozenset[str]], ...] = (
    # Gana el primero que coincide: «Precio por unidad» es un precio y «Clave del concepto», una clave.
    ("descripcion", frozenset({"descripcion", "descripciones"})),
    ("precio", frozenset({"precio", "precios", "pu", "costo", "importe", "monto"})),
    ("cantidad", frozenset({"cantidad", "cantidades", "cant", "volumen", "volumenes", "vol"})),
    ("clave", frozenset({"clave", "codigo", "cve", "cod", "no", "n", "num", "numero", "item", "id"})),
    ("unidad", frozenset({"unidad", "unidades", "unid", "und", "uni", "ud", "um", "u"})),
    ("partida", frozenset({"partida", "partidas", "capitulo"})),
    ("concepto", frozenset({"concepto", "conceptos", "actividad", "actividades", "trabajos"})),
)
_SUMA = re.compile(r"(sub\W?total|(gran )?total(es)?|sumas?|importe|monto|i\W?v\W?a|son)\b")
_NOTA = re.compile(r"(notas?|observaciones)\b")
_ENLACE = "al|con|de|del|el|en|la|las|lo|los|para|por|que|sin|su|sus|un|una|y"
_QUEDA_A_MEDIAS = re.compile(rf"([,;(]|\b({_ENLACE}))$")
_SIGUE = re.compile(rf"({_ENLACE})\s|incl(uye)?\b")
_EN_MINUSCULA = re.compile(r"(?!([a-z]\d*|[ivx]+)[).-])[a-záéíóúüñ]")
"""«mortero 1:4» o «f'c = 250», pero no el inciso de «a) Preliminares»."""


class CatalogoIlegible(ErrorDeHoja):
    """El archivo no se puede leer como un catálogo de conceptos."""


@dataclass(frozen=True, slots=True)
class RenglonDelCliente:
    fila: int
    """Su número en el Excel."""
    tipo: TipoRenglon
    padre: int | None
    """La posición de su partida en la misma lista."""
    nivel: int
    clave: str | None
    descripcion: str
    unidad: str | None = None
    cantidad: Decimal | None = None
    """Nula en un concepto: el cliente no la puso."""
    fila_del_precio: int = 0
    """La de su unidad y su cantidad. Es otra si su descripción empieza más arriba."""


@dataclass(frozen=True, slots=True)
class FilaFuera:
    fila: int
    texto: str
    motivo: str
    es_error: bool
    """Era un concepto y no se pudo leer. Falso: una suma, una nota o una partida vacía."""


@dataclass(frozen=True, slots=True)
class CatalogoDelCliente:
    encabezados: int
    """La fila donde están."""
    renglones: tuple[RenglonDelCliente, ...]
    fuera: tuple[FilaFuera, ...]
    trae_precios: bool
    """Hay importes o precios en el archivo; no se leen."""


@dataclass(slots=True)
class _Leido:
    fila: int
    tipo: TipoRenglon
    clave: str
    texto: str
    unidad: str | None = None
    cantidad: Decimal | None = None
    grupo: str = ""
    fila_del_precio: int = 0


def _campo(celda: object) -> str | None:
    if not isinstance(celda, str) or len(celda) > 60:
        return None
    texto = normalizar(celda)
    palabras = set(re.findall(r"[a-z]+", texto.replace(".", "")))
    if {"p", "u"} <= palabras:
        return "precio"
    return "clave" if texto == "#" else next((campo for campo, suyas in _ENCABEZADOS if palabras & suyas), None)


def columnas_de(celdas: Sequence[object]) -> dict[str, int] | None:
    """En qué columna está cada dato, si estas celdas son los encabezados: al menos descripción, unidad y cantidad."""
    columnas: dict[str, int] = {}
    for i, celda in enumerate(celdas):
        if campo := _campo(celda):
            columnas.setdefault(campo, i)
    if "descripcion" not in columnas:
        otra = next((c for c in ("concepto", "partida") if c in columnas), None)
        if otra is not None:
            columnas["descripcion"] = columnas.pop(otra)
    elif "concepto" in columnas and "clave" not in columnas:
        columnas["clave"] = columnas.pop("concepto")
    return columnas if {"descripcion", "unidad", "cantidad"} <= columnas.keys() else None


def leer_catalogo(filas: Sequence[tuple[int, Sequence[object]]]) -> CatalogoDelCliente:
    """`filas`: las que no están vacías, con su número en el Excel."""
    inicio, columnas = next(((i, c) for i, (_, celdas) in enumerate(filas) if (c := columnas_de(celdas))), (0, None))
    if columnas is None:
        raise CatalogoIlegible("No se encontraron los encabezados: hace falta un renglón que diga Descripción (o Concepto), Unidad y Cantidad.")
    leidos, fuera = _separar(filas[inicio + 1 :], columnas)
    leidos = _unir(leidos)
    if not any(x.tipo is TipoRenglon.PARTIDA for x in leidos):
        leidos = _por_columna(leidos)
    # Las firmas y los avisos del final parecen partidas, pero ya no llevan nada debajo.
    fin = max((i for i, x in enumerate(leidos) if x.tipo is TipoRenglon.CONCEPTO), default=-1) + 1
    fuera += [FilaFuera(x.fila, x.texto, "Está después del último concepto", es_error=False) for x in leidos[fin:]]
    renglones, vacias = _acomodar(leidos[:fin])
    if len(renglones) > RENGLONES_MAXIMOS:
        raise CatalogoIlegible(f"El catálogo trae {len(renglones):,} renglones y el máximo es {RENGLONES_MAXIMOS:,}: súbelo por partes.")
    precio = columnas.get("precio")
    return CatalogoDelCliente(
        encabezados=filas[inicio][0],
        renglones=tuple(renglones),
        fuera=tuple(sorted([*fuera, *vacias], key=lambda f: f.fila)),
        trae_precios=precio is not None and any(isinstance(v, int | float | Decimal) and v for _, c in filas[inicio + 1 :] for v in c[precio : precio + 1]),
    )


def _texto(celda: object) -> str:
    texto = f"{celda:f}" if isinstance(celda, Decimal) else texto_limpio(celda)
    # Un guion es la forma contable de no poner nada.
    return "" if texto.strip("-–— ") == "" else texto


def _cantidad(celda: object) -> Decimal | None:
    if not _texto(celda):
        return None
    valor = a_decimal(celda, campo="Cantidad")
    if not valor.is_finite():
        raise ValorNoConvertible(f"Cantidad: {celda!r} no es un número.")
    if valor < 0:
        raise ValorNoConvertible("La cantidad es negativa.")
    if valor >= _TOPE_DE_CANTIDAD:
        raise ValorNoConvertible("La cantidad es demasiado grande.")
    return valor.quantize(_SEIS_DEC, ROUND_HALF_UP)


def _separar(filas: Sequence[tuple[int, Sequence[object]]], columnas: dict[str, int]) -> tuple[list[_Leido], list[FilaFuera]]:
    leidos: list[_Leido] = []
    fuera: list[FilaFuera] = []
    ultima_de_texto = max(columnas[c] for c in ("clave", "partida", "concepto", "descripcion") if c in columnas)
    for fila, celdas in filas:
        if columnas_de(celdas) is not None:
            continue  # El encabezado que se repite en cada página.
        dato = {campo: celdas[i] for campo, i in columnas.items() if i < len(celdas)}
        clave, grupo = _texto(dato.get("clave")), _texto(dato.get("partida"))
        descripcion = _texto(dato.get("descripcion")) or _texto(dato.get("concepto"))
        unidad = _texto(dato.get("unidad"))
        # El título de una partida suele ir en celdas combinadas: queda en la primera columna, no en la de descripción.
        titulo = descripcion or next((t for c in celdas[: ultima_de_texto + 1] if re.search(r"[^\W\d_]{3}", t := _texto(c))), "")
        a_la_vista = titulo or next((t for c in celdas if (t := _texto(c))), "")
        motivo = None
        cantidad = None
        try:
            cantidad = _cantidad(dato.get("cantidad"))
        except ValorNoConvertible as exc:
            motivo = str(exc)
        if not unidad and any(isinstance(c, str) and _SUMA.match(normalizar(c)) for c in celdas):
            fuera.append(FilaFuera(fila, a_la_vista, ES_UNA_SUMA, es_error=False))
        elif unidad or cantidad is not None or motivo:
            if not descripcion:
                motivo = "Falta la descripción"
            elif not unidad:
                motivo = "Falta la unidad"
            elif len(unidad) > _UNIDAD_MAXIMA:
                motivo = f"La unidad no parece una unidad: «{unidad[:_UNIDAD_MAXIMA]}…»"
            if motivo:
                fuera.append(FilaFuera(fila, a_la_vista, motivo, es_error=True))
            else:
                leidos.append(_Leido(fila, TipoRenglon.CONCEPTO, clave, descripcion, unidad, cantidad, grupo))
        elif not titulo:
            fuera.append(FilaFuera(fila, a_la_vista, "No trae descripción", es_error=False))
        elif _NOTA.match(normalizar(titulo)):
            fuera.append(FilaFuera(fila, titulo, "Es una nota", es_error=False))
        else:
            leidos.append(_Leido(fila, TipoRenglon.PARTIDA, next((c for c in (clave, grupo) if c and c != titulo), ""), titulo))
    return leidos, fuera


def _sigue_la_frase(antes: str, despues: str) -> bool:
    """La de arriba quedó a medias o la de abajo no empieza una. El nombre de una partida no se escribe así."""
    return bool(
        _QUEDA_A_MEDIAS.search(normalizar(antes))
        or _SIGUE.match(normalizar(despues))
        or (_EN_MINUSCULA.match(despues) and not antes[0].islower())
    )


def _unir(leidos: Sequence[_Leido]) -> list[_Leido]:
    """Al pasar un PDF a Excel, una descripción queda partida en varias filas y solo una trae la unidad: es un solo renglón."""
    salida: list[_Leido] = []
    ultima = 0
    for x, siguiente in zip(leidos, [*leidos[1:], None], strict=True):
        previo = salida[-1] if salida else None
        une = False
        if previo is not None and x.fila == ultima + 1 and not x.clave and not x.grupo:
            if x.tipo is TipoRenglon.PARTIDA:
                une = _sigue_la_frase(previo.texto, x.texto)
            elif previo.tipo is TipoRenglon.PARTIDA and _QUEDA_A_MEDIAS.search(normalizar(previo.texto)):
                # Con otro concepto sin clave debajo, lo de arriba es el principio que comparten: «Tubería de PVC de», «100 mm», «150 mm».
                une = siguiente is None or siguiente.tipo is TipoRenglon.PARTIDA or siguiente.clave != "" or siguiente.fila != x.fila + 1
        if previo is not None and une:
            previo.texto = f"{previo.texto} {x.texto}"
            if x.tipo is TipoRenglon.CONCEPTO:
                previo.tipo, previo.unidad, previo.cantidad, previo.fila_del_precio = x.tipo, x.unidad, x.cantidad, x.fila
        else:
            salida.append(x)
        ultima = x.fila
    return salida


def _por_columna(conceptos: list[_Leido]) -> list[_Leido]:
    """Un catálogo sin renglones de partida puede traerla en una columna, repetida en cada concepto o solo en el primero."""
    grupos = [x.grupo for x in conceptos if x.grupo]
    if len(set(grupos)) == len(conceptos):
        # Una distinta en cada renglón: es el número del concepto.
        for x in conceptos:
            x.clave = x.clave or x.grupo
        return conceptos
    salida: list[_Leido] = []
    actual = ""
    for x in conceptos:
        if x.grupo and x.grupo != actual:
            actual = x.grupo
            salida.append(_Leido(x.fila, TipoRenglon.PARTIDA, "", actual))
        salida.append(x)
    return salida


def _cuelga_de(hija: str, madre: str) -> bool:
    """«1.2» cuelga de «1» o de «1.0» y «A01» de «A», pero «10» no cuelga de «1» ni «II» de «I»."""
    hija, madre = (re.sub(r"(\.0+)+$", "", normalizar(x).rstrip(".-) ")) for x in (hija, madre))
    if not madre or hija == madre or not hija.startswith(madre):
        return False
    resto = hija[len(madre) :]
    if not resto[0].isalnum() or resto[0].isdigit() != madre[-1].isdigit():
        return True
    # De puros dígitos y de dos en dos: 01, 0101, 010101.
    return resto.isdigit() and len(resto) >= 2 and re.search(r"\d\d$", madre) is not None


def _padres(leidos: Sequence[_Leido]) -> list[int | None]:
    """La posición de la partida de cada uno. Si las partidas traen clave, manda su clave; si no, dos seguidas van una dentro de otra."""
    partidas = [x for x in leidos if x.tipo is TipoRenglon.PARTIDA]
    por_clave = 2 * sum(1 for p in partidas if p.clave) >= len(partidas)
    # Cuántas partidas hay seguidas después de cada una, sin conceptos en medio: la última de cada grupo es la más honda.
    faltan = [0] * len(leidos)
    for i in range(len(leidos) - 2, -1, -1):
        if leidos[i].tipo is leidos[i + 1].tipo is TipoRenglon.PARTIDA:
            faltan[i] = faltan[i + 1] + 1
    fondo = max(faltan, default=0)
    abiertas: list[int] = []
    padres: list[int | None] = []
    for i, x in enumerate(leidos):
        if x.tipo is TipoRenglon.PARTIDA:
            if not por_clave:
                del abiertas[fondo - faltan[i] :]
            elif x.clave:
                while abiertas and not _cuelga_de(x.clave, leidos[abiertas[-1]].clave):
                    abiertas.pop()
            else:
                while abiertas and not leidos[abiertas[-1]].clave:
                    abiertas.pop()
            del abiertas[PROFUNDIDAD_MAXIMA - 1 :]
        elif x.clave:
            # El concepto «1.2» después de la partida «1.1» es de «1». Si no cuelga de ninguna, los conceptos llevan su propia numeración.
            for k in range(len(abiertas) - 1, -1, -1):
                clave = leidos[abiertas[k]].clave
                if not clave:
                    break
                if _cuelga_de(x.clave, clave):
                    del abiertas[k + 1 :]
                    break
        padres.append(abiertas[-1] if abiertas else None)
        if x.tipo is TipoRenglon.PARTIDA:
            abiertas.append(i)
    return padres


def _acomodar(leidos: Sequence[_Leido]) -> tuple[list[RenglonDelCliente], list[FilaFuera]]:
    """Los renglones con su partida. Las que no llevan ningún concepto se quedan fuera."""
    padres = _padres(leidos)
    con_algo: set[int] = set()
    for i, x in enumerate(leidos):
        padre = padres[i] if x.tipo is TipoRenglon.CONCEPTO else None
        while padre is not None and padre not in con_algo:
            con_algo.add(padre)
            padre = padres[padre]
    renglones: list[RenglonDelCliente] = []
    vacias: list[FilaFuera] = []
    lugar: dict[int | None, int] = {}
    for i, x in enumerate(leidos):
        if x.tipo is TipoRenglon.PARTIDA and i not in con_algo:
            vacias.append(FilaFuera(x.fila, x.texto, "No trae conceptos", es_error=False))
            continue
        padre = lugar.get(padres[i])
        nivel = 0 if padre is None else renglones[padre].nivel + 1
        lugar[i] = len(renglones)
        renglones.append(RenglonDelCliente(x.fila, x.tipo, padre, nivel, x.clave or None, x.texto, x.unidad, x.cantidad, x.fila_del_precio or x.fila))
    return renglones, vacias
