"""A qué concepto del catálogo corresponde cada renglón de un cliente (0231).

Se liga solo lo que no deja duda: lo que ya se ligó antes con ese mismo texto, la misma clave con el mismo texto y la descripción
idéntica. Lo que nada más se parece se sugiere y lo decide una persona: una losa de 10 cm y una de 12 se parecen mucho y no valen lo mismo.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from heapq import nsmallest
from math import log
from uuid import UUID

from obractrl.domain.cuantificacion.unidades import (
    tipo_de_unidad,
    unidad_comparable,
    unidad_normalizada,
)
from obractrl.domain.shared.normalizacion import normalizar, similar

__all__ = ["ConceptoPropio", "Correspondencia", "LigadoAntes", "Pedido", "Razon", "Unidades", "corresponder"]

_SUGERENCIAS = 3
_PARECIDO_MINIMO = 0.25

_PALABRA = re.compile(r"\d+(?:[./]\d+)*|[a-z]+")
_LO_QUE_INCLUYE = re.compile(r"\binclu(ye|ido|ida|yendo)")
_TERMINACION = re.compile(r"(?<=[a-z]{3})[aeo]?s?$")
_VACIAS = frozenset({
    "cada", "con", "de", "del", "desde", "el", "en", "entre", "hasta", "la", "las", "los", "para", "por", "que", "segun", "sin", "sobre", "su", "un",
    "una", "unas", "uno", "unos",
})
_COMO_LO_ESCRIBIMOS = {"bloqu": "block", "blok": "block", "var": "varill", "cms": "cm", "lts": "litr", "tuberi": "tub"}


class Razon(StrEnum):
    """Por qué se ligó."""

    LIGADO_ANTES = "ligado_antes"
    MISMA_CLAVE = "misma_clave"
    MISMO_TEXTO = "mismo_texto"


@dataclass(frozen=True, slots=True)
class ConceptoPropio:
    id: UUID
    clave: str
    descripcion: str
    unidad: str | None


@dataclass(frozen=True, slots=True)
class Pedido:
    """Un concepto como lo escribió el cliente."""

    clave: str | None
    descripcion: str
    unidad: str | None


@dataclass(frozen=True, slots=True)
class LigadoAntes:
    """Lo que alguien ya ligó en otro presupuesto."""

    descripcion: str
    unidad: str | None
    concepto_id: UUID


@dataclass(frozen=True, slots=True)
class Correspondencia:
    concepto_id: UUID | None = None
    razon: Razon | None = None
    sugerencias: tuple[UUID, ...] = ()
    """Los que se parecen, del más al menos y en la misma unidad."""


class Unidades:
    """Las unidades del catálogo, como las escriba el cliente: «PIEZA», «PZAS.» y «pza» son la misma."""

    def __init__(self, propias: Mapping[str, Iterable[str]]) -> None:
        """Clave → sus otros nombres."""
        self._claves: dict[str, str] = {}
        self._medidas: dict[str, str] = {}
        for nombre, clave in [*((c, c) for c in propias), *((otro, c) for c, otros in propias.items() for otro in otros)]:
            self._claves.setdefault(unidad_normalizada(nombre), clave)
            # Un metro se escribe de muchas maneras y siempre es un metro; una pieza, un juego y un lote se cuentan y no son lo mismo.
            if (tipo := tipo_de_unidad(nombre)) in ("area", "lineal", "volumen"):
                self._medidas.setdefault(tipo, clave)

    def propia(self, escrita: str | None) -> str | None:
        """La clave con que está en el catálogo. Nula: no está."""
        nombre, tipo = unidad_normalizada(escrita), tipo_de_unidad(escrita)
        if nombre in self._claves:
            return self._claves[nombre]
        if tipo is not None and tipo in self._medidas:
            return self._medidas[tipo]
        singular = self._claves.get(nombre.removesuffix("s"))
        return singular if singular and tipo_de_unidad(singular) == tipo else None

    def llave(self, escrita: str | None) -> str:
        """Igual para dos unidades que son la misma."""
        return unidad_comparable(self.propia(escrita) or escrita)


def _palabras(texto: str) -> list[str]:
    """Sin acentos ni puntuación; «10.00» y «10» son el mismo número."""
    palabras = _PALABRA.findall(normalizar(texto).replace("⁄", "/"))
    return [p.rstrip("0").rstrip(".") if p[0].isdigit() and p.count(".") == 1 and "/" not in p else p for p in palabras]


def _texto(descripcion: str) -> str:
    """Para comparar si dos descripciones son la misma, escritas como se quiera."""
    return " ".join(_palabras(descripcion))


def _dicen_lo_mismo(una: str, otra: str) -> bool:
    """Se parecen y no cambia ningún número: «de 10 cm» no es «de 12 cm»."""
    numeros = [{p for p in _palabras(x) if p[0].isdigit()} for x in (una, otra)]
    return numeros[0] == numeros[1] and similar(una, otra)


def _raices(descripcion: str) -> list[str]:
    """Las palabras que distinguen un concepto, sin plural ni género. Lo que va después de «incluye» lo llevan todos."""
    completa = normalizar(descripcion)
    corte = _LO_QUE_INCLUYE.search(completa, 4)
    raices = []
    for palabra in _palabras(completa[: corte.start()] if corte else completa):
        if not palabra[0].isdigit():
            if len(palabra) < 2 or palabra in _VACIAS:
                continue
            palabra = _TERMINACION.sub("", palabra)
        raices.append(_COMO_LO_ESCRIBIMOS.get(palabra, palabra))
    return raices


class _Parecidos:
    """Busca en el catálogo por las palabras que comparten. Una palabra vale más mientras menos se usa, y la primera vale el doble: es lo que
    la cosa es («castillo», «muro»)."""

    def __init__(self, catalogo: Sequence[ConceptoPropio], pedidos: Iterable[str], unidades: Unidades) -> None:
        propias = [_raices(c.descripcion) for c in catalogo]
        # También cuentan las del cliente: «suministro» es rara en nuestro catálogo y está en todos sus renglones.
        veces = Counter(r for raices in (*propias, *(_raices(p) for p in set(pedidos))) for r in set(raices))
        self._peso = {r: log(1 + veces.total() / n) for r, n in veces.items()}
        self._catalogo = catalogo
        self._total: list[float] = []
        self._donde: dict[tuple[str, str], list[tuple[int, float]]] = defaultdict(list)
        for i, raices in enumerate(propias):
            pesos = self._pesos(raices)
            self._total.append(sum(pesos.values()))
            for raiz, peso in pesos.items():
                self._donde[unidades.llave(catalogo[i].unidad), raiz].append((i, peso))

    def _pesos(self, raices: list[str]) -> dict[str, float]:
        return {r: self._peso[r] * (2 if r == raices[0] else 1) for r in raices}

    def a(self, descripcion: str, unidad: str) -> list[ConceptoPropio]:
        """Del más parecido al menos."""
        suyos = self._pesos(_raices(descripcion))
        total = sum(suyos.values())
        en_comun: dict[int, float] = defaultdict(float)
        for raiz in suyos:
            for i, peso in self._donde.get((unidad, raiz), ()):
                en_comun[i] += peso
        # Pesa más que esté todo lo nuestro que todo lo suyo: el cliente escribe el doble para decir lo mismo.
        parecidos = [(peso / (0.7 * self._total[i] + 0.3 * total), i) for i, peso in en_comun.items()]
        mejores = nsmallest(_SUGERENCIAS, (x for x in parecidos if x[0] >= _PARECIDO_MINIMO), key=lambda x: (-x[0], self._catalogo[x[1]].clave))
        return [self._catalogo[i] for _, i in mejores]


def corresponder(
    pedidos: Sequence[Pedido], catalogo: Sequence[ConceptoPropio], unidades: Unidades, ligados: Iterable[LigadoAntes] = ()
) -> list[Correspondencia]:
    """Una por pedido, en su orden. `ligados`: del más reciente al más viejo. Nada se propone en otra unidad: la cantidad ya está medida."""
    por_id = {c.id: c for c in catalogo}
    por_clave = {normalizar(c.clave): c for c in catalogo}
    por_texto: dict[tuple[str, str], list[ConceptoPropio]] = defaultdict(list)
    for c in catalogo:
        por_texto[_texto(c.descripcion), unidades.llave(c.unidad)].append(c)
    antes: dict[tuple[str, str], ConceptoPropio] = {}
    for x in ligados:
        concepto = por_id.get(x.concepto_id)
        if concepto is not None and unidades.llave(concepto.unidad) == unidades.llave(x.unidad):
            antes.setdefault((_texto(x.descripcion), unidades.llave(x.unidad)), concepto)
    parecidos = _Parecidos(catalogo, (p.descripcion for p in pedidos), unidades)

    def _uno(p: Pedido) -> Correspondencia:
        unidad = unidades.llave(p.unidad)
        llave = (_texto(p.descripcion), unidad)
        if llave in antes:
            return Correspondencia(antes[llave].id, Razon.LIGADO_ANTES)
        suya = por_clave.get(normalizar(p.clave))
        if suya is not None and unidades.llave(suya.unidad) != unidad:
            suya = None
        if suya is not None and _dicen_lo_mismo(p.descripcion, suya.descripcion):
            return Correspondencia(suya.id, Razon.MISMA_CLAVE)
        iguales = por_texto.get(llave, [])
        if len(iguales) == 1:
            return Correspondencia(iguales[0].id, Razon.MISMO_TEXTO)
        candidatos = [*iguales, *([suya] if suya else []), *parecidos.a(p.descripcion, unidad)]
        return Correspondencia(sugerencias=tuple(dict.fromkeys(c.id for c in candidatos))[:_SUGERENCIAS])

    # El mismo concepto se repite en cada nivel o edificio: se busca una vez.
    unicos = {p: _uno(p) for p in dict.fromkeys(pedidos)}
    return [unicos[p] for p in pedidos]
