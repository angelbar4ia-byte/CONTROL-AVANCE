"""La semilla del muro confinado: los castillos K-1 a K-8, los aparentes (BAP) y las cadenas, como elementos de la base con sus conceptos
(primer artefacto muro, F1).

Hasta aquí los castillos «de código» (`estructura_de_catalogo`: la calculadora y la conciliación contra el catálogo) y los elementos de la base
(`elemento_parametrico`, los que usan las plantillas de muro) eran dos catálogos paralelos y ningún cargador ponía el segundo. Esta semilla es ese
cargador, **idempotente**: dice, por elemento, su sección y armado (aproximados: la receta oficial sigue siendo la calculadora de
«Estructura») y los conceptos que lo pagan **por contexto y escalón de altura**, tomados de `estructura_de_catalogo` (K-1: acero por pieza con
escalones EST-10013 / 10012 / 10010 / 10011 y colado EST-02110 por metro, etc.). No toca el catálogo ni pone precios ni destajos.

Qué concepto paga cada cadena (decisión del usuario: lo dicen los drivers del Paramétrico)
-----------------------------------------------------------------------------------------
Los drivers de la aplicación (`drivers.CATALOGO_DE_DRIVERS`, migraciones 0134/0141) son números (alturas, separaciones, traslapes,
desperdicios): **ninguno nombra un concepto**, y las ranuras que sí enlazan conceptos (`elemento:{clave}:{parte}`) nacen vacías en cada obra.
El único lugar donde el Paramétrico dice qué concepto paga una cadena es el del cerebro (`mapa_aprendido.json`, driver → partida):

- **EST-02310** (cadena CE-1 de 15×20) está bajo el driver **MURO** (obra negra), en planta baja y en planta alta;
- **EST-02320** (cadena CE-2 de 15×25) está bajo el driver **MURO** (obra negra), en planta alta;
- **BAP-01100** (cadena de desplante CD-1 de 15×20) está bajo el driver **PRETIL** (azotea), no bajo MURO.

De ahí: la cadena de **cerramiento** del muro es CE-1 → EST-02310. Para la de **desplante** del muro ningún driver de MURO trae concepto: se crea la
ranura `elemento:CD-1:completo` con el valor **propuesto** BAP-01100 (es literalmente «Cadena de desplante CD-1» del catálogo) y queda **por confirmar**
(`RANURAS_DE_CADENA`, con su fuente). Control de obra puede cambiar cualquiera con un enlace de ranura de la obra (que manda sobre el
concepto del elemento). Lo que la semilla guarda en `elemento_concepto` es ese mismo valor propuesto, de la misma tabla: una prueba lo mantiene.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from obractrl.domain.cuantificacion.estructura_de_catalogo import (
    ALTO_ESTANDAR_M,
    ELEMENTOS_DE_ESTRUCTURA,
    ElementoDeEstructura,
)

__all__ = [
    "RANURAS_DE_CADENA",
    "ConceptoDeSemilla",
    "ElementoDeSemilla",
    "RanuraDeCadena",
    "clave_de_semilla",
    "ranura_de_cadena",
    "semilla_de_confinado",
]

_TOMA_ACERO = {"acero": True, "estribos": True, "alambre": True}
_TOMA_COLADO = {"concreto": True, "cimbra": True}
_TOMA_COMPLETA = {"acero": True, "estribos": True, "alambre": True, "concreto": True, "cimbra": True}


@dataclass(frozen=True, slots=True)
class RanuraDeCadena:
    """Una ranura de cadena con el concepto que se **propone** para ella y de dónde sale; siempre por confirmar."""

    ranura: str
    elemento: str
    posicion: str
    concepto: str
    fuente: str
    pregunta: str


RANURAS_DE_CADENA: tuple[RanuraDeCadena, ...] = (
    RanuraDeCadena(
        "elemento:CE-1:completo", "CE-1", "cerramiento", "EST-02310",
        "Paramétrico del cerebro (mapa aprendido): EST-02310 está bajo el driver MURO, obra negra, en planta baja y alta.",
        "¿EST-02310 (CE-1, 15×20, «cadena intermedia» en el catálogo) o EST-02320 (CE-2, 15×25) paga la cadena de cerramiento del muro confinado?",
    ),
    RanuraDeCadena(
        "elemento:CE-2:completo", "CE-2", "cerramiento", "EST-02320",
        "Paramétrico del cerebro (mapa aprendido): EST-02320 está bajo el driver MURO, obra negra, en planta alta.",
        "¿La cadena CE-2 (15×25 con 4 var. no.4) se usa en el cerramiento de planta alta?",
    ),
    RanuraDeCadena(
        "elemento:CD-1:completo", "CD-1", "desplante", "BAP-01100",
        "Ningún driver MURO trae una cadena de desplante: BAP-01100 («Cadena de desplante CD-1») está bajo el driver PRETIL (azotea). "
        "Se propone por su nombre, por confirmar.",
        "¿Qué concepto paga la cadena de desplante de un muro confinado de tabique (BAP-01100, o ninguno porque el desplante va en la cimentación)?",
    ),
)
"""Las ranuras de cadena, con el concepto propuesto y la pregunta abierta. El concepto de cada cadena del elemento sale de aquí."""


def ranura_de_cadena(elemento: str) -> RanuraDeCadena | None:
    for r in RANURAS_DE_CADENA:
        if r.elemento == elemento:
            return r
    return None


@dataclass(frozen=True, slots=True)
class ConceptoDeSemilla:
    clave: str
    descripcion: str
    unidad: str
    toma: dict[str, bool]
    alto_hasta_m: Decimal | None = None
    nivel_min: int | None = None
    nivel_max: int | None = None
    ubicacion: str | None = None
    por_confirmar: bool = False
    """El concepto es un valor propuesto que el usuario aún no confirma (las cadenas)."""


@dataclass(frozen=True, slots=True)
class ElementoDeSemilla:
    clave: str
    nombre: str
    tipo: str
    categoria: str
    subcategoria: str
    parametros: dict[str, float]
    conceptos: tuple[ConceptoDeSemilla, ...]
    fuente: str


def clave_de_semilla(e: ElementoDeEstructura) -> str:
    """La clave del elemento en la base: la del K (K-1…K-8) y, en los aparentes, la propia de la semilla."""
    return _CLAVES_DE_APARENTES.get(e.clave) or e.alias or e.clave


_CLAVES_DE_APARENTES = {"BAP-03020": "KA-1", "BAP-03010": "CDA-1", "BAP-03030": "CEA-1"}


def _alto(e: ElementoDeEstructura) -> float:
    return e.alto_fijo_m or ALTO_ESTANDAR_M


def _parametros_de_castillo(e: ElementoDeEstructura) -> dict[str, float]:
    """Sección y armado del castillo con los parámetros de la receta de la base. El armex (cuatro alambres) se aproxima a 4 var. no.2: la
    receta oficial es la calculadora de «Estructura»; aquí solo hace falta que el elemento exista, mida lo que mide en el muro y se pague."""
    a = e.armado
    if a.varillas:
        n_var, no_var = a.varillas[0][0], a.varillas[0][1]
    else:
        n_var, no_var = 4, 2
    p: dict[str, float] = {
        "largo": (e.largo_cm or 15.0) / 100, "ancho": e.ancho_cm / 100, "alto": _alto(e), "n_var": n_var, "no_var": no_var,
        "sep": (a.anillo_sep_cm or 20.0) / 100, "no_est": 2,
    }
    return p


def _conceptos_de_castillo(e: ElementoDeEstructura) -> tuple[ConceptoDeSemilla, ...]:
    salida: list[ConceptoDeSemilla] = []
    base = f"{e.alias or e.clave}"
    for c in e.conceptos:
        if c.nuevo:
            continue  # el concepto nuevo del K-8 (EJ-780) toma la misma parte que EST-02180: se propone aparte, no se duplica aquí
        if c.escalones:
            for esc in c.escalones:
                salida.append(
                    ConceptoDeSemilla(
                        esc.clave, f"Acero de {base} (colocación por pieza) hasta {esc.hasta_m:g} m de altura", "pza", dict(_TOMA_ACERO),
                        alto_hasta_m=Decimal(str(esc.hasta_m)),
                    )
                )
        elif c.clave is not None:
            unidad = "pza" if c.unidad == "pza" else "ml"
            toma = _TOMA_COMPLETA if c.ranura == "completo" else _TOMA_COLADO
            salida.append(ConceptoDeSemilla(c.clave, f"Colado de {base} ({e.nombre})", unidad, dict(toma)))
    return tuple(salida)


def _castillo(e: ElementoDeEstructura) -> ElementoDeSemilla:
    return ElementoDeSemilla(
        clave=clave_de_semilla(e), nombre=e.nombre[:80], tipo="castillo", categoria=e.categoria, subcategoria=e.subcategoria,
        parametros=_parametros_de_castillo(e), conceptos=_conceptos_de_castillo(e), fuente=e.fuente,
    )


def _aparente_lineal(e: ElementoDeEstructura) -> ElementoDeSemilla:
    return ElementoDeSemilla(
        clave=clave_de_semilla(e), nombre=e.nombre[:80], tipo="lineal", categoria=e.categoria, subcategoria=e.subcategoria,
        parametros={"ancho": e.ancho_cm / 100, "alto": float(e.peralte_cm or 20.0) / 100, "n_sup": 2, "no_sup": 2, "n_inf": 2, "no_inf": 2, "sep": 0.2, "no_est": 2},
        conceptos=_conceptos_de_castillo(e), fuente=e.fuente,
    )


def _cadena(clave: str, nombre: str, subcategoria: str, ancho_cm: float, alto_cm: float, no_varilla: int, fuente: str) -> ElementoDeSemilla:
    ranura = ranura_de_cadena(clave)
    assert ranura is not None
    return ElementoDeSemilla(
        clave=clave, nombre=nombre, tipo="lineal", categoria="cadenas", subcategoria=subcategoria,
        parametros={
            "ancho": ancho_cm / 100, "alto": alto_cm / 100, "n_sup": 2, "no_sup": no_varilla, "n_inf": 2, "no_inf": no_varilla, "sep": 0.2, "no_est": 2,
        },
        conceptos=(
            ConceptoDeSemilla(
                ranura.concepto, f"Cadena {clave} de {ancho_cm:g}x{alto_cm:g} cm, completa por metro ({subcategoria}); concepto propuesto por confirmar",
                "ml", dict(_TOMA_COMPLETA), por_confirmar=True,
            ),
        ),
        fuente=fuente,
    )


def semilla_de_confinado() -> tuple[ElementoDeSemilla, ...]:
    """K-1 a K-8, los aparentes (KA-1, CDA-1, CEA-1) y las cadenas del muro confinado (CE-1, CE-2, CD-1), en ese orden."""
    ks = [e for e in ELEMENTOS_DE_ESTRUCTURA.values() if e.categoria == "castillos" and e.subcategoria == "muro"]
    ks.sort(key=lambda e: int(clave_de_semilla(e).split("-")[1]))
    aparentes = [e for e in ELEMENTOS_DE_ESTRUCTURA.values() if e.clave in _CLAVES_DE_APARENTES]
    return (
        *(_castillo(e) for e in ks),
        *(_castillo(e) if e.tipo == "castillo" else _aparente_lineal(e) for e in sorted(aparentes, key=clave_de_semilla)),
        _cadena("CE-1", "Cadena de cerramiento CE-1 de 15 × 20 con armex 10×15", "cerramiento", 15, 20, 2, "EST-02310"),
        _cadena("CE-2", "Cadena de cerramiento CE-2 de 15 × 25, 4 var. no.4 y estribos no.2 @20", "cerramiento", 15, 25, 4, "EST-02320"),
        _cadena("CD-1", "Cadena de desplante CD-1 de 15 × 20 con armex 10×15", "desplante", 15, 20, 2, "BAP-01100"),
    )
