"""La clasificación declarativa de las familias del Cuantificador: elemento, artefacto o caso especial (fase 0.3 del reordenamiento; modelo D-659 §2).

Es un **registro de solo lectura**: no cambia ningún cálculo ni ningún contrato. Dice, para cada familia que existe hoy en el código:

- **elemento**: un subensamble que toma 1 o 2 conceptos y ES su concepto (castillo, cadena, trabe, relleno, escalera…);
- **artefacto**: un ensamble de varios elementos (la plantilla de muro y las salidas de instalaciones, que desde la fase 3.3 listan sus partes, cada una un elemento de un concepto);
- **especial**: un solo concepto que trae varias cosas adentro (la losa EJ-800 y la zapata corrida EJ-860).

Las salidas de instalaciones (3 o 4 conceptos: salida, ranura, cableado o mueble, mecanismo) son **artefactos** desde la fase 3.3: cada parte es un elemento de un concepto
(`domain/cuantificacion/artefactos_de_instalacion.py`) y la familia declara sus `partes`. Ya no hay excepciones al tope de 2 conceptos por elemento.

La **prueba guardia** (`tests/domain/test_clasificacion.py`) falla si aparece una familia nueva en la biblioteca de elementos o en los
demás registros sin entrar aquí, si un elemento declara o produce más de 2 conceptos, o si un artefacto de instalación produce más conceptos que partes declara.
Función pura, sin base de datos.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "ARTEFACTO",
    "CLASES",
    "ELEMENTO",
    "ESPECIAL",
    "FAMILIAS",
    "MAXIMO_DE_CONCEPTOS_DE_UN_ELEMENTO",
    "Familia",
    "clasificar",
    "familia_de_biblioteca",
    "familia_por_clave",
]

ELEMENTO = "elemento"
ARTEFACTO = "artefacto"
ESPECIAL = "especial"
CLASES = (ELEMENTO, ARTEFACTO, ESPECIAL)

MAXIMO_DE_CONCEPTOS_DE_UN_ELEMENTO = 2
"""Un elemento toma 1 o 2 conceptos (modelo D-659 §2). Más de 2 es un artefacto."""


@dataclass(frozen=True)
class Familia:
    """Una familia del Cuantificador y cómo se clasifica.

    `biblioteca` son los pares (categoría, tipo) de la biblioteca de elementos que cubre; `categorias` las categorías de
    `clasificacion_de_elementos.CATEGORIAS`; `tipos_parametricos` los tipos de `elemento_parametrico` (base); `tipos_de_muro` los de
    `muro_tipo`. `modulos` son los módulos del dominio que la definen. `vive_en`: «base» (tabla propia), «codigo» (solo cálculo) o «ambos».
    """

    clave: str
    nombre: str
    clase: str
    max_conceptos: int
    vive_en: str
    nota: str
    tablas: tuple[str, ...] = ()
    modulos: tuple[str, ...] = ()
    biblioteca: tuple[tuple[str, str], ...] = ()
    categorias: tuple[str, ...] = ()
    tipos_parametricos: tuple[str, ...] = ()
    tipos_de_muro: tuple[str, ...] = ()
    partes: tuple[str, ...] = ()
    """Solo de los artefactos de instalación: las partes de la salida, cada una un elemento de un concepto (`artefactos_de_instalacion`)."""


_EST = "estructura_de_catalogo"
_LIN = "lineal_estructural"

FAMILIAS: tuple[Familia, ...] = (
    Familia(
        "castillos", "Castillos K y aparentes", ELEMENTO, 2, "ambos",
        "Acero por pieza (con escalones por altura) y colado por metro: dos ranuras, acero y colado.",
        tablas=("elemento_parametrico", "elemento_concepto"), modulos=("estructura_de_catalogo",),
        biblioteca=(("castillos", _EST),), categorias=("castillos",), tipos_parametricos=("castillo",),
    ),
    Familia(
        "columnas", "Columnas forjadas y de concreto (C-1)", ELEMENTO, 2, "ambos",
        "Forjada: acero con un escalón y colado por pieza. C-1: un concepto.",
        tablas=("elemento_parametrico", "elemento_concepto"), modulos=("estructura_de_catalogo", "elementos_lineales"),
        biblioteca=(("columnas", _EST), ("columnas", "columna_de_concreto")), categorias=("columnas",),
    ),
    Familia(
        "cadenas", "Cadenas y dalas", ELEMENTO, 1, "ambos",
        "Un concepto «completo» por metro. El concepto de las cadenas del muro sale hoy de la ranura de la plantilla, no de la cadena (mapa B §1.2 #2).",
        tablas=("elemento_parametrico", "elemento_concepto"), modulos=("estructura_de_catalogo",),
        biblioteca=(("cadenas", _EST),), categorias=("cadenas", "dalas"), tipos_parametricos=("lineal",),
    ),
    Familia(
        "trabes", "Trabes, contratrabes y nervaduras", ELEMENTO, 2, "ambos",
        "Acero por metro (catálogo) y colado/cimbra por metro (propuesto, solo si la trabe se paga sola; si no, lo paga la losa).",
        tablas=("elemento_parametrico", "elemento_concepto", "losa_elemento"), modulos=("elementos_lineales", "elementos_lineales_catalogo"),
        biblioteca=(("trabes", _LIN), ("contratrabes", _LIN), ("nervaduras", _LIN)), categorias=("trabes", "contratrabes", "nervaduras"),
    ),
    Familia(
        "zapata_aislada", "Zapata aislada Z-1 y dados", ELEMENTO, 1, "ambos",
        "Un concepto por pieza.", tablas=("elemento_parametrico", "elemento_concepto"), modulos=("elementos_lineales",),
        biblioteca=(("zapatas", "zapata_aislada"),), categorias=("zapatas", "dados"), tipos_parametricos=("zapata",),
    ),
    Familia(
        "losa", "Losa maciza, nervada y de cimentación (EJ-800/801/802)", ESPECIAL, 1, "ambos",
        "Caso especial: un concepto por m² que dice «concreto, cimbra y parrilla de acero». La zona (losa más trabes con pago en la losa o propio) ya se comporta como artefacto.",
        tablas=("losa_zona", "losa_elemento"), modulos=("matriz_de_losa", "zonas_de_losa"),
        biblioteca=(("losas", "losa_de_concreto"),), categorias=("losas",), tipos_parametricos=("losa",),
    ),
    Familia(
        "relleno", "Relleno de azotea y compactado", ELEMENTO, 1, "ambos",
        "Un concepto por tipo (REL-AZOTEA, REL-COMPACTADO, dinámico de azotea). Su cálculo depende de la losa del nivel.",
        tablas=("relleno_zona", "relleno_bajada"), modulos=("relleno",),
        biblioteca=(("rellenos", "relleno"),),
    ),
    Familia(
        "escalera", "Escalera forjada con descansos y abanico", ELEMENTO, 2, "ambos",
        "Dos conceptos: escalón por pieza (EST-01510) y descanso por m² (EJ-820). Lógica vertical (arranque a llegada).",
        tablas=("escalera_zona", "escalera_descanso", "escalera_abanico"), modulos=("escalera",),
        biblioteca=(("escaleras", "escalera"),),
    ),
    Familia(
        "cimiento", "Muro de cimentación de piedra (CIM-01010)", ELEMENTO, 1, "ambos",
        "Paga el mismo concepto que el muro de piedra de contención (MCT-01011): ojo con el doble conteo.",
        tablas=("cimiento_zona",), modulos=("muro_cimentacion", "cimiento"),
        biblioteca=(("muros_cimentacion", "muro_de_cimentacion_de_piedra"),),
    ),
    Familia(
        "muro_de_concreto", "Muro de concreto armado (MUR-CONCRETO)", ELEMENTO, 2, "ambos",
        "Dos conceptos propuestos: concreto por m³ (EJ-850) y acero con cimbra por m² (EJ-851).",
        tablas=("muro_concreto_zona",), modulos=("muro_de_concreto",),
        biblioteca=(("muros_concreto", "concreto_armado_muro"),),
    ),
    Familia(
        "zapata_corrida", "Zapata corrida (ZAP-CORRIDA, EJ-860)", ESPECIAL, 1, "ambos",
        "Caso especial: un concepto por metro «todo incluido» (excavación, cimbra, acero, concreto y relleno de zanja).",
        tablas=("zapata_corrida_zona",), modulos=("zapata_corrida",),
        biblioteca=(("zapatas", "zapata_corrida"),),
    ),
    Familia(
        "muro_de_sillar", "Muro de sillar y de cantera rosa", ELEMENTO, 1, "codigo",
        "Un concepto (BAP-01010 sillar, EJ-840 cantera). Solo escribe a través de la plantilla de muro.",
        modulos=("muro_sillar", "mamposteria_del_muro"), biblioteca=(("muros", "sillar"),),
    ),
    Familia(
        "muro_de_piedra", "Muro de piedra de contención (MCT-01010)", ELEMENTO, 1, "codigo",
        "Solo calculadora, sin instancia ni toma (mapa B §0.7). Concepto MCT-01011.",
        modulos=("muro_contencion",), biblioteca=(("contencion", "muro_de_contencion_de_piedra"),),
    ),
    Familia(
        "tabique", "Muro de tabique y petatillo", ELEMENTO, 1, "codigo",
        "Un concepto por tipo de tabique (EST-02010/011, 02020…). Escribe a través de la plantilla de muro.",
        modulos=("muro_tabique", "mamposteria_del_muro"), biblioteca=(("muros", "tabique"), ("pisos", "tabique")),
    ),
    Familia(
        "baston", "Bastón BA-1", ELEMENTO, 1, "codigo",
        "Solo calculadora, sin instancia ni toma: un escalón de catálogo por tramo recto.",
        modulos=("baston",), biblioteca=(("aceros", "baston"),),
    ),
    Familia(
        "plantilla_de_muro", "Plantilla de muro (confinado, con cadena, tabique)", ARTEFACTO, 99, "ambos",
        "El único artefacto construido: castillos más cadenas más mampostería, con concepto por material y nivel. No está en la biblioteca de elementos.",
        tablas=("muro_plantilla",), modulos=("muro_plantilla", "colocacion_de_plantilla", "semilla_de_confinado", "muro_tipo"),
        tipos_de_muro=("confinado", "con_cadena", "tabique"),
    ),
    Familia(
        "salida_hidraulica", "Salida hidráulica (SAL-HID)", ARTEFACTO, 3, "ambos",
        "Salida, ranura y mueble. Artefacto de 3 elementos de un concepto cada uno (fase 3.3).",
        tablas=("instalacion_hidrosanitaria_zona", "instalacion_hidrosanitaria_conexion"), modulos=("instalacion_hidrosanitaria", "artefactos_de_instalacion"),
        biblioteca=(("instalacion_hidraulica", "salida_hidraulica"),), partes=("salida", "ranura", "mueble"),
    ),
    Familia(
        "salida_sanitaria", "Salida sanitaria (SAL-SAN)", ARTEFACTO, 3, "ambos",
        "Salida, ranura y mueble. Artefacto de 3 elementos de un concepto cada uno (fase 3.3).",
        tablas=("instalacion_hidrosanitaria_zona", "instalacion_hidrosanitaria_conexion"), modulos=("instalacion_hidrosanitaria", "artefactos_de_instalacion"),
        biblioteca=(("instalacion_sanitaria", "salida_sanitaria"),), partes=("salida", "ranura", "mueble"),
    ),
    Familia(
        "salida_gas", "Salida de gas (SAL-GAS)", ARTEFACTO, 3, "ambos",
        "Salida, ranura y equipo. Artefacto de 3 elementos de un concepto cada uno (fase 3.3).",
        tablas=("instalacion_gas_zona", "instalacion_gas_conexion"), modulos=("instalacion_gas", "artefactos_de_instalacion"),
        biblioteca=(("instalacion_gas", "salida_gas"),), partes=("salida", "ranura", "mueble"),
    ),
    Familia(
        "salida_electrica", "Salida eléctrica (SAL-ELE)", ARTEFACTO, 4, "ambos",
        "Salida con ducto, ranura, cableado y mecanismo. Artefacto de 4 elementos de un concepto cada uno (fase 3.3).",
        tablas=("instalacion_electrica_zona", "instalacion_electrica_conexion"), modulos=("instalacion_electrica", "artefactos_de_instalacion"),
        biblioteca=(("instalacion_electrica", "salida_electrica"),), partes=("salida", "ranura", "cableado", "mecanismo"),
    ),
    Familia(
        "recorrido_hidraulico", "Recorrido hidráulico (REC-HID)", ELEMENTO, 1, "ambos",
        "Un concepto por diámetro y material. Su cantidad es el exceso sobre lo que traen las salidas conectadas.",
        tablas=("instalacion_hidrosanitaria_zona", "instalacion_hidrosanitaria_conexion"), modulos=("instalacion_hidrosanitaria",),
        biblioteca=(("instalacion_hidraulica", "recorrido_hidraulico"),),
    ),
    Familia(
        "recorrido_sanitario", "Recorrido sanitario (REC-SAN)", ELEMENTO, 1, "ambos",
        "Un concepto por diámetro. Su cantidad es el exceso sobre lo que traen las salidas conectadas.",
        tablas=("instalacion_hidrosanitaria_zona", "instalacion_hidrosanitaria_conexion"), modulos=("instalacion_hidrosanitaria",),
        biblioteca=(("instalacion_sanitaria", "recorrido_sanitario"),),
    ),
    Familia(
        "recorrido_gas", "Recorrido de gas (REC-GAS)", ELEMENTO, 1, "ambos",
        "Un concepto (EJ-880). Su cantidad es el exceso sobre lo que traen las salidas conectadas.",
        tablas=("instalacion_gas_zona", "instalacion_gas_conexion"), modulos=("instalacion_gas",),
        biblioteca=(("instalacion_gas", "recorrido_gas"),),
    ),
    Familia(
        "recorrido_de_ducto", "Recorrido de poliducto o poliflex (REC-DUC)", ELEMENTO, 1, "ambos",
        "Un concepto por material y diámetro (EJ-890…894). Cuenta solo el exceso sobre el ducto de las salidas.",
        tablas=("instalacion_electrica_zona", "instalacion_electrica_conexion"), modulos=("instalacion_electrica",),
        biblioteca=(("instalacion_electrica", "recorrido_de_ducto"),),
    ),
    Familia(
        "recorrido_de_cableado", "Recorrido de cableado (REC-CAB)", ELEMENTO, 1, "ambos",
        "Un concepto por calibre (EJ-895…898). Cuenta solo el exceso sobre el cable de las salidas.",
        tablas=("instalacion_electrica_zona", "instalacion_electrica_conexion"), modulos=("instalacion_electrica",),
        biblioteca=(("instalacion_electrica", "recorrido_de_cableado"),),
    ),
)

_POR_CLAVE = {f.clave: f for f in FAMILIAS}
_POR_BIBLIOTECA = {par: f for f in FAMILIAS for par in f.biblioteca}


def familia_por_clave(clave: str) -> Familia | None:
    """La familia con esa clave, o None."""
    return _POR_CLAVE.get(clave)


def familia_de_biblioteca(categoria: str, tipo: str) -> Familia | None:
    """La familia a la que pertenece un elemento de la biblioteca, por su categoría y su tipo; None si nadie la declaró."""
    return _POR_BIBLIOTECA.get((categoria, tipo))


def clasificar(categoria: str, tipo: str) -> str | None:
    """La clase (elemento, artefacto o especial) de un elemento de la biblioteca; None si su familia no está declarada."""
    familia = familia_de_biblioteca(categoria, tipo)
    return familia.clase if familia else None
