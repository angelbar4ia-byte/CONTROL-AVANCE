"""Colocar en el plano lo que trae la plantilla de un muro (plan de elementos de muro, Ola 4C; M-4, Q5).

Una plantilla de muro (0133) lleva instancias de elementos: castillos —**estimados** (un muro confinado) o **ubicados** (un
muro con cadena)— y cadenas. Al trazar un muro con plantilla el plano coloca esas instancias:

- Un **castillo ubicado** se cuenta con las reglas del mockup: distribución «extremos» = 2 piezas; con una separación,
  ⌈largo ÷ separación⌉ + 1. Se coloca como un vano `castillo` por pieza (instancia del elemento, `vano.elemento_uid`, 0135):
  sube lo alto del muro **menos su arranque** (z) y resta de los m² del muro lo que ya restaba un castillo (ancho × alto × caras).
- Un **castillo estimado** se cuenta igual pero **no se resta** de la mampostería ni se coloca: es solo una cantidad.
- Una **cadena** son los metros del largo del muro.

Un castillo **estimado** (muro confinado, sin plano estructural) cuenta según su **regla**: «cada separación y extremos» (⌈largo ÷ sep⌉ + 1),
«solo extremos» (2), «por ml» (piezas por metro lineal de muro) o «total» (los metros de castillo de un prototipo repartidos por m² de muro:
`total_m × m² del muro ÷ base_m2`, como la fórmula `L = I / $D$3` del Excel). Una plantilla lleva VARIOS castillos, cada uno con su regla. Un
castillo **ubicado** solo usa «separación» o «extremos» (las piezas se colocan una por una, enteras).

Las posiciones van **a lo largo del muro** (centro de cada castillo, en metros desde el inicio), repartidas del primero, pegado al
inicio, al último, pegado al final. Todo es aritmética con `Decimal`; no hay precios ni destajos. Funciones puras.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.cadenas_del_muro import (
    ALTURA_DE_LA_CADENA_INTERMEDIA_M,
    POSICION_INTERMEDIA,
    POSICION_SOBRE_VANO,
    ApoyoDeMuro,
    VanoDeMuro,
    tramos_sobre_vano,
)
from obractrl.domain.cuantificacion.conceptos_de_elemento import (
    UBICACIONES as UBICACIONES_DE_CONCEPTO,
)
from obractrl.domain.cuantificacion.conceptos_de_elemento import (
    ConceptoDeElemento,
    resolver,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import AceroDelNivel
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Contexto as ContextoDeMedida,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Partida,
    partida_en_capa,
    partida_en_rama,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "ALTO_MINIMO_M",
    "REGLAS_DE_CASTILLO",
    "Colocacion",
    "ConceptoColocado",
    "ErrorDeColocacion",
    "Instancia",
    "alto_de_castillo",
    "colocar_plantilla",
    "conceptos_de_instancia",
    "m2_de_castillos_estimados",
    "piezas_de_castillo",
    "piezas_en_texto",
    "piezas_exactas_de_castillo",
    "posiciones_de_castillos",
    "regla_de_castillo",
    "sembrados_por_tipo",
]

ALTO_MINIMO_M = Decimal("0.10")
_MILI = Decimal("0.001")
REGLAS_DE_CASTILLO: tuple[str, ...] = ("separacion", "extremos", "por_ml", "total")
"""Cómo cuenta la plantilla las piezas de un castillo: cada separación y extremos, solo extremos, por ml de muro o total del prototipo."""


class ErrorDeColocacion(ErrorDeCuantificacion):
    """La plantilla no cabe en el muro (más castillos que largo) o el elemento no se puede colocar."""


def _d(valor: Any) -> Decimal:
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def piezas_en_texto(piezas: Decimal) -> str:
    """Las piezas sin ceros de sobra (4.000 → «4», 2.500 → «2.5»), para los avisos."""
    return format(piezas.normalize(), "f")


def piezas_de_castillo(largo_m: Decimal, sep_m: Decimal | None) -> int:
    """Cuántos castillos lleva un muro: «extremos» (sin separación) son 2; con separación, ⌈largo ÷ separación⌉ + 1."""
    if largo_m <= 0:
        raise ErrorDeColocacion("El largo del muro debe ser mayor que cero.")
    if sep_m is None:
        return 2
    if sep_m <= 0:
        raise ErrorDeColocacion("La separación de los castillos debe ser mayor que cero.")
    return max(2, math.ceil(largo_m / sep_m) + 1)


def alto_de_castillo(altura_m: Decimal, z_m: Decimal = Decimal(0)) -> Decimal:
    """Lo alto de un castillo: la altura del muro menos su altura de arranque (los castillos arrancan por defecto en 0)."""
    alto = altura_m - z_m
    if alto < ALTO_MINIMO_M:
        raise ErrorDeColocacion(f"Un castillo que arranca a {z_m:g} m no cabe en un muro de {altura_m:g} m de alto.")
    return alto


def posiciones_de_castillos(largo_m: Decimal, piezas: int, ancho_m: Decimal) -> list[Decimal]:
    """El centro de cada castillo a lo largo del muro (m desde el inicio): el primero pegado al inicio, el último pegado al final y
    los demás repartidos parejo. Con una sola pieza va a la mitad."""
    if piezas < 1:
        raise ErrorDeColocacion("Un muro lleva al menos un castillo.")
    if ancho_m <= 0:
        raise ErrorDeColocacion("El ancho del castillo debe ser mayor que cero.")
    if piezas == 1:
        return [(largo_m / 2).quantize(_MILI, ROUND_HALF_UP)]
    if piezas * ancho_m > largo_m:
        raise ErrorDeColocacion(
            f"{piezas} castillos de {ancho_m:g} m no caben en un muro de {largo_m:g} m: separa más los castillos o alarga el muro."
        )
    primero, ultimo = ancho_m / 2, largo_m - ancho_m / 2
    paso = (ultimo - primero) / (piezas - 1)
    return [(primero + paso * i).quantize(_MILI, ROUND_HALF_UP) for i in range(piezas)]


def regla_de_castillo(e: Mapping[str, Any], *, ubicado: bool) -> str:
    """La regla con que cuenta un castillo de la plantilla. Las plantillas anteriores a la regla no la traen: con separación propia cuentan «cada
    separación y extremos»; sin ella, un castillo ubicado va «solo en los extremos» y uno estimado toma la separación del driver."""
    regla = str(e.get("regla") or "")
    if regla:
        return regla
    if e.get("sep_m") not in (None, ""):
        return "separacion"
    return "extremos" if ubicado else "separacion"


def piezas_exactas_de_castillo(
    e: Mapping[str, Any],
    *,
    ubicado: bool,
    largo_m: Decimal,
    area_m2: Decimal,
    alto_m: Decimal,
    separacion_m: Decimal | None,
) -> Decimal:
    """Cuántas piezas cuenta el castillo en este muro. Enteras con separación o extremos; con «por ml» y «total» pueden ser fraccionarias: es
    una estimación que reparte lo del prototipo, y redondear cada muro hacia arriba inflaría la suma de toda la obra."""
    regla = regla_de_castillo(e, ubicado=ubicado)
    if regla == "extremos":
        return Decimal(2)
    if regla == "separacion":
        propia = _d(e["sep_m"]) if e.get("sep_m") not in (None, "") else None
        return Decimal(piezas_de_castillo(largo_m, propia if propia is not None else (None if ubicado else separacion_m)))
    if ubicado:
        raise ErrorDeColocacion("Un castillo que se coloca en el plano cuenta por separación o por extremos (sus piezas son enteras).")
    if regla == "por_ml":
        por_ml = _d(e["piezas_por_ml"]) if e.get("piezas_por_ml") not in (None, "") else Decimal(0)
        if por_ml <= 0:
            raise ErrorDeColocacion("La regla «por ml» necesita las piezas por metro lineal de muro.")
        return (largo_m * por_ml).quantize(_MILI, ROUND_HALF_UP)
    if regla == "total":
        total = _d(e["total_m"]) if e.get("total_m") not in (None, "") else Decimal(0)
        base = _d(e["base_m2"]) if e.get("base_m2") not in (None, "") else Decimal(0)
        if total <= 0 or base <= 0:
            raise ErrorDeColocacion("La regla «total» necesita los metros de castillo del prototipo y los m² de muro de su base.")
        return (total * area_m2 / base / alto_m).quantize(_MILI, ROUND_HALF_UP)
    raise ErrorDeColocacion(f"La regla de un castillo es una de {', '.join(REGLAS_DE_CASTILLO)} (no «{regla}»).")


def sembrados_por_tipo(vanos: Iterable[Mapping[str, Any]], elementos: Iterable[Mapping[str, Any]]) -> dict[str, Decimal]:
    """Las piezas de castillo ya sembradas en un muro, por tipo K (clave del elemento en mayúsculas). Un castillo sembrado es un vano
    `castillo` con `elemento_uid`: el uso en la plantilla del muro (de ahí sale su `ref`) o la clave del K elegido a mano."""
    refs = {str(e.get("uid") or e.get("ref") or ""): str(e.get("ref") or "") for e in elementos}
    salida: dict[str, Decimal] = {}
    for v in vanos:
        uid = v.get("elemento_uid")
        if v.get("tipo") != "castillo" or not uid:
            continue
        ref = (refs.get(str(uid)) or str(uid)).upper()
        salida[ref] = salida.get(ref, Decimal(0)) + Decimal(int(v.get("piezas") or 1))
    return salida


@dataclass(frozen=True, slots=True)
class Instancia:
    """Un uso de un elemento de la plantilla ya resuelto en este muro."""

    uid: str
    ref: str
    clase: str  # castillo | cadena
    modo: str | None  # castillo: estimado | ubicado
    piezas: int
    """Castillos: cuántos. Cadena: 1 (su cantidad son los metros)."""
    alto_m: Decimal | None
    """Castillo: lo alto de cada uno (altura del muro − arranque)."""
    ancho_m: Decimal | None
    """Castillo: lo que ocupa a lo largo del muro."""
    metros: Decimal
    """Castillo: piezas exactas × alto (lo que cuenta un concepto por metro). Cadena: el largo del muro."""
    posiciones_m: tuple[Decimal, ...] = ()
    z_m: Decimal = Decimal(0)
    se_coloca: bool = False
    """Es un castillo ubicado: se coloca en el plano como vanos y resta de la mampostería."""
    descuento_m2_por_cara: Decimal = Decimal(0)
    regla: str | None = None
    """Castillo: cómo cuenta sus piezas (separacion, extremos, por_ml o total)."""
    piezas_exactas: Decimal = Decimal(0)
    """Castillo: las piezas que cuenta, con fracción en «por ml» y «total» (`piezas` es esa cuenta redondeada hacia arriba, para dibujar).
    En un castillo estimado ya es la cuenta **neta de los sembrados**: estimados − sembrados del mismo tipo K, con mínimo 0."""
    piezas_estimadas: Decimal = Decimal(0)
    """Castillo estimado: lo que la regla de la plantilla estima antes de descontar los castillos ya sembrados en el muro."""
    piezas_sembradas: Decimal = Decimal(0)
    """Castillo estimado: las piezas de este tipo K ya sembradas en el muro que se descontaron de las estimadas (nunca más que ellas)."""
    posicion: str | None = None
    """Cadena: dónde va en el muro (desplante, cerramiento, remate, intermedia o sobre_vano)."""
    tramos_m: tuple[tuple[Decimal, Decimal], ...] = ()
    """Cadena sobre vano: los tramos (desde, hasta, en metros desde el inicio del muro) que cubre, de castillo a castillo."""


@dataclass(frozen=True, slots=True)
class Colocacion:
    largo_m: Decimal
    altura_m: Decimal
    instancias: list[Instancia] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def colocar_plantilla(
    elementos: Iterable[Mapping[str, Any]],
    *,
    largo_m: Decimal,
    altura_m: Decimal,
    anchos_m: Mapping[str, Decimal],
    separacion_m: Decimal | None = None,
    area_m2: Decimal | None = None,
    sembrados: Mapping[str, Decimal] | None = None,
    vanos: Sequence[VanoDeMuro] | None = None,
    apoyos: Sequence[ApoyoDeMuro] | None = None,
) -> Colocacion:
    """Lo que la plantilla coloca en un muro de este largo y esta altura.

    `elementos` son las instancias guardadas en la plantilla (`uid`, `ref`, `clase`, `modo`, `sep_m`, `z_m`); `anchos_m` da, por clave del
    elemento, cuánto ocupa un castillo a lo largo del muro. Los elementos de otra clase (el muro de tabique) no se colocan aquí.

    `separacion_m` es el driver `separacion_castillos` de la obra: la separación de un castillo **estimado** que la plantilla no fija
    (su `sep_m` vacío). La separación propia del castillo en la plantilla manda sobre el driver. Un castillo **ubicado** sin
    separación sigue siendo «extremos» (2 piezas), como antes, y sin driver (`None`) también el estimado.

    `area_m2` son los m² de muro con que reparte la regla «total» (sin dato, largo × alto: el muro bruto, sin descontar vanos).

    `sembrados` son las piezas de castillo ya sembradas a mano en el muro, por tipo K (`ref`). Un castillo **estimado** las descuenta de lo
    que estima (mínimo 0) para que no se cuenten dos veces; si dos líneas estiman el mismo K, el descuento se reparte en orden. Nada se borra.

    `vanos` son las aberturas del muro y `apoyos` los castillos (centro y ancho) que ya están colocados en él (`cadenas_del_muro.vanos_de_muro`): con ellos la
    cadena **intermedia** cuenta solo lo que no cubre la cadena **sobre vano** (CE2), que llega hasta los castillos que apoyan cada vano de más de 2.00 m
    (D-659 §15). Sin `vanos` (`None`) las cadenas cuentan el largo del muro, como siempre. Los castillos de la plantilla, estimados o ubicados, también son apoyos.
    """
    por_descontar = {k.upper(): max(_d(v), Decimal(0)) for k, v in (sembrados or {}).items()}
    if largo_m <= 0:
        raise ErrorDeColocacion("El largo del muro debe ser mayor que cero.")
    if altura_m <= 0:
        raise ErrorDeColocacion("La altura del muro debe ser mayor que cero.")
    salida = Colocacion(largo_m=largo_m, altura_m=altura_m)
    apoyos_todos: list[ApoyoDeMuro] = list(apoyos or [])
    for e in elementos:
        clase = str(e.get("clase") or "")
        uid, ref = str(e.get("uid") or e.get("ref") or ""), str(e.get("ref") or "")
        z = _d(e.get("z_m") or 0)
        if clase == "castillo":
            ubicado = e.get("modo") == "ubicado"
            ancho = anchos_m.get(ref)
            if ubicado and (ancho is None or ancho <= 0):
                raise ErrorDeColocacion(f"El castillo {ref} no trae el ancho con que se coloca en el muro.")
            alto = alto_de_castillo(altura_m, z)
            regla = regla_de_castillo(e, ubicado=ubicado)
            exactas = piezas_exactas_de_castillo(
                e, ubicado=ubicado, largo_m=largo_m, area_m2=area_m2 if area_m2 is not None else largo_m * altura_m,
                alto_m=alto, separacion_m=separacion_m,
            )
            estimadas, sembradas = exactas, Decimal(0)
            if not ubicado and por_descontar.get(ref.upper(), Decimal(0)) > 0:
                sembradas = min(estimadas, por_descontar[ref.upper()])
                por_descontar[ref.upper()] -= sembradas
                exactas = estimadas - sembradas
            n = math.ceil(exactas)
            posiciones = tuple(posiciones_de_castillos(largo_m, n, ancho)) if ubicado and ancho is not None else ()
            apoyos_todos.extend(_apoyos_de_castillo(largo_m, n if ubicado else math.ceil(estimadas), ancho, posiciones))
            salida.instancias.append(
                Instancia(
                    uid=uid, ref=ref, clase="castillo", modo=str(e.get("modo") or "") or None, piezas=n, alto_m=alto, ancho_m=ancho,
                    metros=alto * exactas, posiciones_m=posiciones, z_m=z, se_coloca=ubicado,
                    descuento_m2_por_cara=(ancho or Decimal(0)) * alto * n if ubicado else Decimal(0),
                    regla=regla, piezas_exactas=exactas, piezas_estimadas=estimadas, piezas_sembradas=sembradas,
                )
            )
            if not ubicado:
                salida.avisos.append(
                    f"Los castillos {ref} son estimados ({exactas:g} piezas): se cuentan sin colocarse en el plano."
                    if sembradas == 0
                    else f"Castillos {ref}: estimados {piezas_en_texto(estimadas)}, sembrados {piezas_en_texto(sembradas)}, contados {piezas_en_texto(exactas)}: "
                    "los sembrados no se cuentan dos veces."
                )
        elif clase == "cadena":
            posicion = str(e.get("posicion") or "")
            if posicion in (POSICION_INTERMEDIA, POSICION_SOBRE_VANO) and z <= 0:
                z = ALTURA_DE_LA_CADENA_INTERMEDIA_M
            salida.instancias.append(
                Instancia(uid=uid, ref=ref, clase="cadena", modo=None, piezas=1, alto_m=None, ancho_m=None, metros=largo_m, z_m=z, posicion=posicion or None)
            )
    if vanos is not None:
        _repartir_cadenas(salida, vanos, apoyos_todos)
    return salida


def _apoyos_de_castillo(largo_m: Decimal, piezas: int, ancho: Decimal | None, colocadas: tuple[Decimal, ...]) -> list[ApoyoDeMuro]:
    """Los centros de un castillo de la plantilla como apoyo de la CE2: donde se coloca; si solo se estima, donde lo pondría la plantilla. Sin ancho o si no
    caben, no se sabe dónde están y no se usan (la CE2 busca el siguiente castillo)."""
    if ancho is None or ancho <= 0:
        return []
    if colocadas:
        return [ApoyoDeMuro(c, ancho) for c in colocadas]
    if piezas < 1:
        return []
    try:
        return [ApoyoDeMuro(c, ancho) for c in posiciones_de_castillos(largo_m, piezas, ancho)]
    except ErrorDeColocacion:
        return []


def _repartir_cadenas(salida: Colocacion, vanos: Sequence[VanoDeMuro], apoyos: Sequence[ApoyoDeMuro]) -> None:
    """Reparte el largo del muro entre la cadena intermedia (CE1) y la que va sobre los vanos de más de 2.00 m (CE2): entre las dos suman el largo."""
    intermedias = [i for i in salida.instancias if i.clase == "cadena" and i.posicion == POSICION_INTERMEDIA]
    sobre_vano = [i for i in salida.instancias if i.clase == "cadena" and i.posicion == POSICION_SOBRE_VANO]
    if not intermedias and not sobre_vano:
        return
    cubierto = tramos_sobre_vano(largo_m=salida.largo_m, vanos=vanos, apoyos=apoyos)
    hay_vano_ancho = bool(cubierto.tramos) or cubierto.metros_sin_posicion > 0
    if hay_vano_ancho and not sobre_vano:
        salida.avisos.append(
            "El muro tiene vanos de más de 2.00 m y su plantilla no trae la cadena sobre vano (CE2): la cadena intermedia los cruza sin cambiar de sección."
        )
        return
    salida.avisos.extend(cubierto.avisos)
    reemplazos: dict[str, Instancia] = {}
    for i in intermedias:
        reemplazos[i.uid] = replace(i, metros=salida.largo_m - cubierto.metros if sobre_vano else salida.largo_m)
    for i in sobre_vano:
        z = intermedias[0].z_m if intermedias else i.z_m
        reemplazos[i.uid] = replace(i, metros=cubierto.metros, z_m=z, tramos_m=tuple((t.desde_m, t.hasta_m) for t in cubierto.tramos))
    salida.instancias[:] = [reemplazos.get(i.uid, i) for i in salida.instancias]
    for i in intermedias:
        if salida.altura_m < i.z_m:
            salida.avisos.append(f"La cadena intermedia {i.ref} va a {i.z_m:g} m y el muro mide {salida.altura_m:g} m: queda por encima del muro.")
    return salida



# --- A qué conceptos alimenta lo colocado ----------------------------------------------------------------------------------

UNIDADES_DE_CASTILLO = ("pza", "ml")
"""Un castillo se cuenta en piezas o en metros (D-630)."""


@dataclass(frozen=True, slots=True)
class ConceptoColocado:
    """Un concepto que paga una parte de lo colocado en este contexto y lo que le toca, o por qué no cuenta."""

    ranura: str | None
    """acero, colado o completo: qué parte del elemento paga (la «parte» del concepto del elemento, no un enlace de la obra)."""
    concepto_id: UUID | None
    clave: str
    unidad: str
    cantidad: Decimal
    cuenta: bool
    """Solo con el concepto autorizado, su unidad admitida y su partida en el árbol: lo demás avisa y no cuenta."""
    origen: str
    """Siempre `contexto`: lo eligieron el nivel, la ubicación y el alto entre los conceptos del elemento (2A). Ya no hay otro origen (fase 1.3)."""
    estado: str
    """cuenta, falta_partida, propuesto, unidad_no_admitida."""
    aviso: str | None = None
    partida_id: UUID | None = None
    espacio_id: UUID | None = None
    """El espacio donde se midió (0143): un muro compartido cuenta una parte en cada espacio, sin contarse dos veces."""


def _cantidad(unidad: str, piezas: Decimal | int, alto_m: Decimal | None, metros: Decimal | None) -> Decimal | None:
    """Lo que cuenta un concepto en su unidad. Un castillo: piezas, o metros (alto × piezas). Una cadena (`metros` dados): solo ml."""
    if metros is not None:
        return metros if unidad == "ml" else None
    if unidad == "pza":
        return Decimal(piezas)
    if unidad == "ml" and alto_m is not None:
        return alto_m * Decimal(piezas)
    return None


def conceptos_de_instancia(
    conceptos: Sequence[ConceptoDeElemento],
    *,
    nivel: int | None,
    ubicacion: str | None,
    alto_m: Decimal | None,
    piezas: Decimal | int,
    partidas: Sequence[Partida],
    nivel_id: UUID | None,
    etapa_id: UUID | None,
    metros: Decimal | None = None,
    espacio_id: UUID | None = None,
    acero: AceroDelNivel | None = None,
) -> tuple[list[ConceptoColocado], list[str]]:
    """Los conceptos que paga un castillo colocado (`piezas` de `alto_m`) o una cadena (`metros`, sin alto) en este nivel y esta ubicación.

    **El concepto lo trae el elemento** (D-659 §2, fase 1.3): el nivel, la ubicación y el alto lo eligen entre los conceptos del elemento (2A): `resolver` da
    uno por parte (acero, concreto, cimbra), con el escalón de altura que alcanza. Ya no hay un enlace por obra que lo cambie. El concepto solo **cuenta** si
    está en el árbol de la obra en ese nivel y etapa; si falta la partida, **avisa y no cuenta**. Un concepto propuesto (sin autorizar) tampoco cuenta.

    Una **cadena** (`metros` = lo que mide en el muro, sin alto) se cuenta solo en ml: un concepto suyo en pza o m² avisa y no cuenta.

    **El acero de un castillo** (la parte `acero`) se paga en la losa donde arranca el nivel del muro (0214): con `acero` (las ramas de esas losas), se busca primero dentro de esas ramas;
    si ahí no está, se busca en el nivel y la etapa del muro como siempre; y si tampoco, avisa y no cuenta, diciendo qué falta. Con dos losas de arranque que dan partidas distintas no se adivina.
    """
    ubic_concepto = ubicacion if ubicacion in UBICACIONES_DE_CONCEPTO else None
    ctx = ContextoDeMedida(nivel_id, etapa_id, espacio_id)
    r = resolver(conceptos, nivel=nivel, ubicacion=ubic_concepto, alto_m=alto_m)
    avisos = list(r.avisos)
    salida: list[ConceptoColocado] = []
    for c in r.elegidos:
        ranura = c.ranura
        if c.concepto_id is None:
            salida.append(
                ConceptoColocado(
                    ranura, None, c.clave, c.unidad, Decimal(0), False, "contexto", "propuesto",
                    f"El concepto {c.clave} aún está pendiente de autorizar: no cuenta.", None, espacio_id,
                )
            )
            continue
        concepto_id, clave, unidad = UUID(str(c.concepto_id)), c.clave, c.unidad
        cantidad = _cantidad(unidad, piezas, alto_m, metros)
        if cantidad is None:
            salida.append(
                ConceptoColocado(
                    ranura, concepto_id, clave, unidad, Decimal(0), False, "contexto", "unidad_no_admitida",
                    f"El concepto {clave} se mide en {unidad}: {'una cadena se cuenta en ml' if metros is not None else 'un castillo se cuenta en pza o ml'}, así que no cuenta.",
                    None, espacio_id,
                )
            )
            continue
        partida, aviso_del_acero = _partida_del_concepto(partidas, concepto_id, clave, ctx, acero if ranura == "acero" and metros is None else None)
        if partida is None:
            salida.append(
                ConceptoColocado(
                    ranura, concepto_id, clave, unidad, cantidad, False, "contexto", "falta_partida",
                    aviso_del_acero or f"El concepto {clave} no está en el árbol de la obra en este nivel: agrégalo; mientras tanto no cuenta.",
                    None, espacio_id,
                )
            )
            continue
        salida.append(
            ConceptoColocado(ranura, concepto_id, clave, unidad, cantidad, True, "contexto", "cuenta", None, partida.id, espacio_id)
        )
    return salida, list(dict.fromkeys(avisos + [x.aviso for x in salida if x.aviso]))


def _partida_del_concepto(
    partidas: Sequence[Partida], concepto_id: UUID, clave: str, ctx: ContextoDeMedida, acero: AceroDelNivel | None
) -> tuple[Partida | None, str | None]:
    """La partida donde se mide el concepto y, si no hay, el aviso. Sin `acero` es la de siempre (nivel y etapa del muro); con él se busca primero en las ramas de las losas donde arranca el
    nivel del castillo (0214)."""
    if acero is None:
        return partida_en_capa(partidas, concepto_id, ctx), None
    encontradas: dict[UUID, Partida] = {}
    for rama in acero.nodos:
        p = partida_en_rama(partidas, concepto_id, UUID(str(rama)), ctx.espacio_id)
        if p is not None:
            encontradas[p.id] = p
    if len(encontradas) == 1:
        return next(iter(encontradas.values())), None
    if len(encontradas) > 1:
        donde = " y ".join(acero.losas)
        return None, (
            f"El acero {clave} del nivel {acero.nivel_numero} está en {donde} y no es la misma partida: no se sabe en cuál va. "
            f"Di sobre qué losa arranca el nivel {acero.nivel_numero}."
        )
    # Ni en la rama de la losa: se busca donde siempre (nivel y etapa del muro).
    como_siempre = partida_en_capa(partidas, concepto_id, ctx)
    if como_siempre is not None:
        return como_siempre, None
    if acero.motivo:
        return None, f"El acero {clave} del castillo no cuenta: {acero.motivo[0].lower()}{acero.motivo[1:]}"
    donde = " y ".join(acero.losas)
    return None, f"El acero {clave} del castillo del nivel {acero.nivel_numero} se paga en {donde}: agrégalo ahí; mientras tanto no cuenta."


def m2_de_castillos_estimados(
    elementos: Sequence[Mapping[str, Any]],
    *,
    tipo_de_muro: str | None,
    anchos_m: Mapping[str, Decimal],
    largo_m: Decimal,
    altura_m: Decimal,
    separacion_m: Decimal | None,
    area_m2: Decimal,
    sembrados: Mapping[str, Decimal] | None = None,
) -> Decimal:
    """Los m² por cara que los castillos **estimados** de un muro confinado le restan a su mampostería (ancho × alto × piezas).

    Es la única cuenta: la usan el muro trazado (se guarda en `trazo.muro_castillos_m2`, 0154) y la composición del artefacto. Un muro que no es confinado, o
    sin castillos estimados, no resta nada. `anchos_m` es lo que ocupa cada castillo a lo largo del muro, por clave del elemento; el que no esté no resta.
    Levanta `ErrorDeCuantificacion` si la plantilla no se puede colocar en el muro."""
    estimados = [e for e in elementos if e.get("clase") == "castillo" and e.get("modo") == "estimado"]
    if tipo_de_muro != "confinado" or not estimados:
        return Decimal(0)
    colocacion = colocar_plantilla(
        estimados, largo_m=largo_m, altura_m=altura_m, anchos_m={}, separacion_m=separacion_m, area_m2=area_m2, sembrados=sembrados or {},
    )
    total = sum(
        (
            anchos_m[i.ref] * i.alto_m * i.piezas_exactas
            for i in colocacion.instancias
            if i.ref in anchos_m and i.clase == "castillo" and i.alto_m is not None and i.piezas_exactas > 0
        ),
        Decimal(0),
    )
    return total.quantize(Decimal("0.000001"))
