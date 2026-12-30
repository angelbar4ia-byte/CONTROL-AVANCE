"""El artefacto general (A2): un ensamble de elementos que se traza con punto, línea, área o sobre una puerta o ventana. Cada elemento es su concepto
(D-659) y su cantidad va en la unidad de ese concepto. Aquí solo hay reglas: qué se puede escribir, cuánto da cada elemento y qué falta para validar."""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.muro_plantilla import (
    ROLES_QUE_EDITAN,
    ROLES_QUE_VALIDAN,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.cuantificacion.unidades import son_la_misma_unidad

FORMAS = ("punto", "linea", "area", "vano")
REGLAS = ("por_pieza", "por_metro", "por_m2", "por_metro_de_perimetro", "por_metro_de_ancho", "uno_cada", "por_largo")
POR_LARGO = "por_largo"
"""Una por línea: la que cubra el largo de todos sus tramos (I2). No es de cada colocado: se cuenta en `lineas_principales`."""
REGLAS_DE_LA_FORMA: dict[str, tuple[str, ...]] = {
    "punto": ("por_pieza",),
    "linea": ("por_pieza", "por_metro", "uno_cada", "por_largo"),
    "area": ("por_pieza", "por_m2", "por_metro_de_perimetro", "uno_cada"),
    "vano": ("por_pieza", "por_metro_de_perimetro", "por_metro_de_ancho", "por_m2"),
}
SERVICIOS = ("hidraulica", "sanitaria", "gas", "electrica")
SU_NIVEL = "su_nivel"
DONDE_ARRANCA = "donde_arranca"
LUGARES = (SU_NIVEL, DONDE_ARRANCA)
CARAS = ("interior", "fachada")
"""A qué cara de una puerta o ventana va un elemento (A3); sin cara, va siempre."""

NOMBRE_DE_LA_FORMA = {"punto": "punto", "linea": "línea", "area": "área", "vano": "puerta o ventana"}
NOMBRE_DE_LA_REGLA = {
    "por_pieza": "por pieza", "por_metro": "por metro", "por_m2": "por m²", "por_metro_de_perimetro": "por metro de perímetro",
    "por_metro_de_ancho": "por metro de ancho", "uno_cada": "uno cada tantos metros", "por_largo": "una, la que cubra el largo",
}

_MILIMETRO = Decimal("0.001")
_CUANTO = Decimal("0.000001")
"""Las cantidades se redondean a seis decimales, como lo demás que entra al presupuesto."""


class ErrorDeArtefactoGeneral(ErrorDeCuantificacion):
    """Lo que no se puede escribir en la ficha de un artefacto o en uno colocado."""


TIPOS_DE_VANO_SIN_ARTEFACTO = ("castillo", "domo", "cancel_bano")
"""Los tipos de vano que no llevan artefacto: no son una puerta o ventana con su boquilla y su marco."""


def artefacto_al_copiar(tipo_de_vano: str, raiz_id: Any) -> Any:
    """El artefacto con el que nace la copia de un tipo de vano."""
    return None if tipo_de_vano in TIPOS_DE_VANO_SIN_ARTEFACTO else raiz_id


def exigir_que_el_tipo_lleve_artefacto(tipo_de_vano: str) -> None:
    if tipo_de_vano in TIPOS_DE_VANO_SIN_ARTEFACTO:
        raise ErrorDeArtefactoGeneral("Los castillos, domos y canceles de baño no llevan artefacto.")


@dataclass(frozen=True)
class ConceptoDelElemento:
    """Uno de los equivalentes de un elemento, en el orden en que se capturaron."""

    concepto_id: UUID
    clave: str = ""
    descripcion: str = ""
    unidad: str = ""
    etiqueta: str | None = None
    activo: bool = True
    cubre_m: Decimal | None = None
    """Hasta cuántos metros cubre este equivalente; solo en `por_largo`."""


@dataclass(frozen=True)
class ElementoDeArtefacto:
    uid: str
    nombre: str
    regla: str
    cantidad: Decimal
    conceptos: tuple[ConceptoDelElemento, ...] = ()
    cada_m: Decimal | None = None
    con_extremos: bool = False
    lados: int | None = None
    lugar: str = SU_NIVEL
    va: bool = True
    tipos: tuple[str, ...] | None = None
    servicio: str | None = None
    recibe_recorridos: bool = False
    """Los recorridos automáticos de su servicio terminan en esta línea y no en el origen de la hoja (I2)."""
    cara: str | None = None
    """``interior`` o ``fachada``: solo cuenta si el vano da a esa cara."""


@dataclass(frozen=True)
class Medida:
    """Lo que mide la cosa sobre la que está el artefacto. ``None``: no se sabe (la hoja no tiene escala)."""

    largo_m: Decimal | None = None
    area_m2: Decimal | None = None
    perimetro_m: Decimal | None = None
    ancho_m: Decimal | None = None
    alto_m: Decimal | None = None
    piezas: int = 1
    llega_al_piso: bool = False
    """La puerta, el cancel o el paso: su perímetro es de 3 lados. Lo dice la base (`vano.llega_al_piso`)."""


@dataclass(frozen=True)
class RenglonDeArtefacto:
    """Lo que da un elemento en uno colocado. ``elegido``: el equivalente que la persona fijó; sin él se escoge al leer (el que tenga partida)."""

    uid: str
    nombre: str
    conceptos: tuple[ConceptoDelElemento, ...]
    cantidad: Decimal
    lugar: str
    elegido: UUID | None = None
    cara: str | None = None


# -- La ficha --------------------------------------------------------------------------------------------------------------------------------------


def exigir_forma(forma: str) -> str:
    if forma not in FORMAS:
        raise ErrorDeArtefactoGeneral(f"La forma de un artefacto es una de: {', '.join(NOMBRE_DE_LA_FORMA.values())}.")
    return forma


def limpiar_tipos(tipos: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Las variantes de la ficha («apagador», «contacto doble»): cada una con su clave y su nombre, sin repetir."""
    salida: list[dict[str, str]] = []
    for t in tipos:
        clave, nombre = str(t.get("clave") or "").strip(), " ".join(str(t.get("nombre") or "").split())
        if not clave or not nombre:
            raise ErrorDeArtefactoGeneral("Cada tipo lleva su nombre.")
        if len(clave) > 40 or len(nombre) > 60:
            raise ErrorDeArtefactoGeneral("El nombre de un tipo es de 60 letras como máximo.")
        if any(o["clave"] == clave or o["nombre"].casefold() == nombre.casefold() for o in salida):
            raise ErrorDeArtefactoGeneral(f"El tipo «{nombre}» está dos veces.")
        salida.append({"clave": clave, "nombre": nombre})
    return salida


def exigir_elementos(forma: str, elementos: Sequence[ElementoDeArtefacto], tipos: Sequence[Mapping[str, str]] = ()) -> None:
    """Lo que no se puede guardar. Lo que falta para validar (sin elementos, un concepto de baja) lo dice `revisar`."""
    claves = {t["clave"] for t in tipos}
    vistos: set[str] = set()
    for e in elementos:
        nombre = e.nombre.strip()
        if not e.uid or len(e.uid) > 40 or e.uid in vistos:
            raise ErrorDeArtefactoGeneral("Dos elementos no pueden ser el mismo.")
        vistos.add(e.uid)
        if not 1 <= len(nombre) <= 80:
            raise ErrorDeArtefactoGeneral("Cada elemento lleva un nombre de 80 letras como máximo.")
        if e.regla not in REGLAS_DE_LA_FORMA[forma]:
            admite = ", ".join(NOMBRE_DE_LA_REGLA[r] for r in REGLAS_DE_LA_FORMA[forma])
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: trazado con {NOMBRE_DE_LA_FORMA[forma]} solo se cuenta {admite}.")
        if e.cantidad <= 0:
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: la cantidad es mayor que cero.")
        if (e.regla == "uno_cada") != (e.cada_m is not None) or (e.cada_m is not None and e.cada_m <= 0):
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: «uno cada tantos metros» necesita cada cuántos, y solo esa regla.")
        if e.con_extremos and (forma != "linea" or e.regla != "uno_cada"):
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: los extremos solo se cuentan en «uno cada tantos metros» sobre una línea.")
        if e.regla == "uno_cada" and e.cantidad != e.cantidad.to_integral_value():
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: «uno cada tantos metros» da piezas: la cantidad es entera.")
        if e.regla == POR_LARGO and e.cantidad != e.cantidad.to_integral_value():
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: «una, la que cubra el largo» da piezas: la cantidad es entera.")
        if any((e.regla == POR_LARGO) != (c.cubre_m is not None) or (c.cubre_m is not None and c.cubre_m <= 0) for c in e.conceptos):
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: «una, la que cubra el largo» necesita cuántos metros cubre cada concepto, y solo esa regla.")
        if e.recibe_recorridos and e.regla != POR_LARGO:
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: solo una línea que se cuenta por su largo recibe los recorridos de las salidas.")
        if e.lados not in (None, 3, 4):
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: el perímetro es de 3 o de 4 lados.")
        if e.cara is not None and (e.cara not in CARAS or forma != "vano"):
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: la cara (interior o fachada) solo se dice en puertas y ventanas.")
        if e.lugar not in LUGARES:
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: cuenta en su nivel o en la losa donde se para.")
        if e.servicio is not None and e.servicio not in SERVICIOS:
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: el servicio es hidráulica, sanitaria, gas o eléctrica.")
        if not e.conceptos:
            raise ErrorDeArtefactoGeneral(f"«{nombre}» no tiene concepto: cada elemento es su concepto.")
        if len({c.concepto_id for c in e.conceptos}) != len(e.conceptos):
            raise ErrorDeArtefactoGeneral(f"«{nombre}» tiene dos veces el mismo concepto.")
        if e.tipos is not None and (not e.tipos or not set(e.tipos) <= claves):
            raise ErrorDeArtefactoGeneral(f"«{nombre}»: los tipos en que va deben ser de este artefacto.")


@dataclass(frozen=True)
class HechosDelConcepto:
    """Lo que se sabe de un concepto para avisar antes de validar."""

    con_precio: bool = True
    en_solicitud: bool = False
    en_algun_presupuesto: bool = True


def _avisos_del_elemento(e: ElementoDeArtefacto, hechos: Mapping[UUID, HechosDelConcepto]) -> list[str]:
    """Precio y presupuesto se piden al elemento, no a cada equivalente: basta con que uno de ellos sirva."""
    de_hechos = [(c, h) for c in e.conceptos if (h := hechos.get(c.concepto_id)) is not None]
    if not de_hechos:
        return []
    claves = ", ".join(c.clave for c, _ in de_hechos)
    varios = len(de_hechos) > 1
    avisos = []
    if not any(h.con_precio for _, h in de_hechos):
        avisos.append(f"«{e.nombre}»: ninguno de {claves} tiene precio." if varios else f"{claves} no tiene precio.")
    if not any(h.en_algun_presupuesto for _, h in de_hechos):
        fin = "en el presupuesto de ninguna obra."
        avisos.append(f"«{e.nombre}»: ninguno de {claves} está {fin}" if varios else f"{claves} no está {fin}")
    return avisos


def revisar(
    forma: str, elementos: Sequence[ElementoDeArtefacto], hechos: Mapping[UUID, HechosDelConcepto] | None = None
) -> tuple[list[str], list[str]]:
    """``(lo que impide validar, avisos)``."""
    bloqueos: list[str] = []
    avisos: list[str] = []
    if not elementos:
        bloqueos.append("No lleva ningún elemento.")
    for e in elementos:
        if e.regla not in REGLAS_DE_LA_FORMA[forma]:
            bloqueos.append(f"«{e.nombre}»: {NOMBRE_DE_LA_REGLA.get(e.regla, e.regla)} no se puede con {NOMBRE_DE_LA_FORMA[forma]}.")
        if not e.conceptos:
            bloqueos.append(f"«{e.nombre}» no tiene concepto.")
        for c in e.conceptos:
            if not c.activo:
                bloqueos.append(f"{c.clave} está dado de baja en el catálogo.")
            if e.regla == "uno_cada" and not son_la_misma_unidad(c.unidad, "pza"):
                bloqueos.append(f"{c.clave} se cuenta en {c.unidad or 'una unidad desconocida'}: «uno cada tantos metros» solo admite conceptos por pieza o salida.")
            if e.regla == POR_LARGO and not son_la_misma_unidad(c.unidad, "pza"):
                bloqueos.append(f"{c.clave} se cuenta en {c.unidad or 'una unidad desconocida'}: «una, la que cubra el largo» solo admite conceptos por pieza o salida.")
            h = (hechos or {}).get(c.concepto_id)
            if h is None:
                continue
            if h.en_solicitud:
                avisos.append(f"{c.clave} está en solicitud.")
        avisos.extend(_avisos_del_elemento(e, hechos or {}))
    return list(dict.fromkeys(bloqueos)), list(dict.fromkeys(avisos))


# -- Uno colocado ----------------------------------------------------------------------------------------------------------------------------------


def tipo_del_colocado(tipos: Sequence[Mapping[str, str]], tipo: str | None) -> str | None:
    """El tipo con que queda uno colocado: el que se pidió o, sin pedirlo, el primero de la ficha."""
    if not tipos:
        if tipo:
            raise ErrorDeArtefactoGeneral("Este artefacto no tiene tipos.")
        return None
    if not tipo:
        return tipos[0]["clave"]
    if all(t["clave"] != tipo for t in tipos):
        raise ErrorDeArtefactoGeneral("Ese tipo no es de este artefacto.")
    return tipo


def tipo_si_lo_tiene(tipos: Sequence[Mapping[str, str]], tipo: str | None) -> str | None:
    """Al poner varios de una vez: el tipo pedido en los artefactos que lo tienen y, en los demás, el primero."""
    return tipo_del_colocado(tipos, tipo if any(t["clave"] == tipo for t in tipos) else None)


def limpiar_opciones(opciones: Mapping[str, Any] | None, elementos: Sequence[ElementoDeArtefacto]) -> dict[str, dict[str, Any]]:
    """Lo que la persona cambió en uno colocado (quitar o poner un elemento, escoger otro equivalente). Lo que repite a la ficha no se guarda."""
    por_uid = {e.uid: e for e in elementos}
    salida: dict[str, dict[str, Any]] = {}
    for uid, cambios in (opciones or {}).items():
        elemento = por_uid.get(uid)
        if elemento is None or not isinstance(cambios, Mapping) or not set(cambios) <= {"va", "concepto_id"}:
            raise ErrorDeArtefactoGeneral("Ese elemento no es de este artefacto.")
        limpio: dict[str, Any] = {}
        va = cambios.get("va")
        if va is not None and bool(va) != elemento.va:
            limpio["va"] = bool(va)
        concepto = cambios.get("concepto_id")
        if concepto is not None:
            if str(concepto) not in {str(c.concepto_id) for c in elemento.conceptos}:
                raise ErrorDeArtefactoGeneral(f"Ese concepto no es de los equivalentes de «{elemento.nombre}».")
            limpio["concepto_id"] = str(concepto)
        if limpio:
            salida[uid] = limpio
    return salida


def va_en_el_colocado(elemento: ElementoDeArtefacto, tipo: str | None, opciones: Mapping[str, Any] | None) -> bool:
    if elemento.tipos is not None and tipo not in elemento.tipos:
        return False
    return bool((opciones or {}).get(elemento.uid, {}).get("va", elemento.va))


def _al_milimetro(valor: Decimal) -> Decimal:
    return valor.quantize(_MILIMETRO, ROUND_HALF_UP)


def _veces(e: ElementoDeArtefacto, forma: str, medida: Medida) -> Decimal | None:
    """Por cuánto se multiplica la cantidad del elemento. ``None``: falta la medida."""
    piezas = Decimal(medida.piezas if forma == "vano" else 1)
    if e.regla == "por_pieza":
        return piezas
    if e.regla == "por_metro":
        return medida.largo_m
    if e.regla == "uno_cada":
        largo = medida.perimetro_m if forma == "area" else medida.largo_m
        if largo is None or e.cada_m is None:
            return None
        return (_al_milimetro(largo) / e.cada_m).to_integral_value(ROUND_FLOOR) + (1 if e.con_extremos else 0)
    if e.regla == "por_m2":
        if forma == "area":
            return medida.area_m2
        if medida.ancho_m is None or medida.alto_m is None:
            return None
        return medida.ancho_m * medida.alto_m * piezas
    if e.regla == "por_metro_de_ancho":
        return None if medida.ancho_m is None else medida.ancho_m * piezas
    if forma == "area":
        return medida.perimetro_m
    if medida.ancho_m is None or medida.alto_m is None:
        return None
    anchos = 1 if (e.lados or (3 if medida.llega_al_piso else 4)) == 3 else 2
    return (anchos * medida.ancho_m + 2 * medida.alto_m) * piezas


def aplica_a_las_caras(elemento: ElementoDeArtefacto, caras: Set[str] | None) -> bool:
    """Si el elemento va en un vano que da a ``caras``. ``None``: no se pregunta por la cara."""
    return elemento.cara is None or caras is None or elemento.cara in caras


def cantidades_del_colocado(
    forma: str, elementos: Sequence[ElementoDeArtefacto], medida: Medida, tipo: str | None = None, opciones: Mapping[str, Any] | None = None,
    caras: Set[str] | None = None,
) -> tuple[list[RenglonDeArtefacto], list[ElementoDeArtefacto]]:
    """``(lo que cuenta, lo que no se puede medir)`` de uno colocado. Un «uno cada» que da cero no aparece en ninguno de los dos; tampoco lo que va en una cara
    a la que el vano no da (``caras``)."""
    renglones: list[RenglonDeArtefacto] = []
    sin_medida: list[ElementoDeArtefacto] = []
    for e in elementos:
        if not va_en_el_colocado(e, tipo, opciones) or e.regla == POR_LARGO or not aplica_a_las_caras(e, caras):
            continue
        veces = _veces(e, forma, medida)
        if veces is None:
            sin_medida.append(e)
            continue
        cantidad = (veces * e.cantidad).quantize(_CUANTO, ROUND_HALF_UP)
        if cantidad <= 0:
            continue
        elegido = (opciones or {}).get(e.uid, {}).get("concepto_id")
        renglones.append(RenglonDeArtefacto(e.uid, e.nombre, e.conceptos, cantidad, e.lugar, UUID(str(elegido)) if elegido else None, e.cara))
    return renglones, sin_medida


# -- Quién ------------------------------------------------------------------------------------------------------------------------------------------


def exigir_que_edita(rol: str) -> None:
    """Como en el muro: Costos y Control de obra editan."""
    if rol not in ROLES_QUE_EDITAN:
        raise ErrorDeArtefactoGeneral("Solo Costos y Control de obra editan los artefactos.")


def exigir_que_valida(rol: str) -> None:
    if rol not in ROLES_QUE_VALIDAN:
        raise ErrorDeArtefactoGeneral("Solo Control de obra valida un artefacto.")


def nombre_del_elemento(partida: str | None, descripcion: str | None, *, tope: int = 80) -> str:
    """Cómo se llama un elemento que sale del presupuesto: el nombre corto de su partida o, si falta, la descripción del concepto. Lo que no cabe en ``tope``
    letras se corta en una palabra completa y termina con «…»."""
    nombre = " ".join(str(partida or "").split()) or " ".join(str(descripcion or "").split())
    if len(nombre) <= tope:
        return nombre
    cabe = nombre[:tope]  # si la letra que sigue a ``tope - 1`` es un espacio, la última palabra está entera
    corte = cabe.rfind(" ")
    return f"{(cabe[:corte] if corte > 0 else cabe[:-1]).rstrip(' ,;:.')}…"
