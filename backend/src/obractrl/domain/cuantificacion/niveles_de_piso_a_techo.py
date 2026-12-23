"""Niveles por altura de piso a techo (D-662): qué es un nivel, cómo se numera, dónde arranca, dónde queda su piso y a qué nivel pertenece un muro o un castillo.

Dos palabras que no se confunden:

* **Planta** = el nivel de obra (`nivel_de_obra`, 0157): conserva sus hojas, su capítulo del presupuesto y el número con que se eligen los conceptos.
* **Nivel** = una zona de losa (`losa_zona`, 0137, 0159): una losa con su altura de piso a techo. La losa del nivel es la que lo cierra por arriba (entrepiso o azotea); la
  del nivel 0 es la de cimentación.

Nada de esto va fijo en código: sale de los datos de cada obra. El número del nivel no se guarda ni se captura:

* la cimentación es el 0 (todos sus niveles); los demás, de 1 en adelante, por orden de planta y, dentro de ella, por el número del nivel donde arrancan (el menor si son varios; los que no
  dicen dónde arrancan, al final), luego por altura (sin altura al final) y por nombre; al agregar uno, los demás se recorren;
* una **planta sin niveles** (las obras de hoy) cuenta como un nivel, con su número, y se comporta exactamente como hasta hoy (su piso y su altura son los de la planta).

Funciones puras, sin base de datos.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "AceroDelNivel",
    "ConfirmacionDeNivelRequerida",
    "ErrorDeNivelDePisoATecho",
    "NivelDePisoATecho",
    "PlantaDeObra",
    "ZonaComoNivel",
    "acero_del_nivel",
    "etiqueta_del_nivel",
    "exigir_altura_del_nivel",
    "nivel_de_cada_muro",
    "nivel_del_elemento",
    "resolver_niveles",
    "sugerir_partida",
]

_CENTIMETRO = Decimal("0.01")
_MILIMETRO = Decimal("0.001")
_ORDEN_DE_TIPO = {"cimentacion": 0, "planta": 1, "azotea": 2}


class ErrorDeNivelDePisoATecho(ErrorDeCuantificacion):
    """Un dato de un nivel que no vale."""


class ConfirmacionDeNivelRequerida(ErrorDeNivelDePisoATecho):
    """Quitar el nivel pierde algo (muros o niveles que arrancan sobre él): hay que confirmar. Responde 409, para que la pantalla ofrezca «Quitar igual» solo en este caso."""


@dataclass(frozen=True)
class PlantaDeObra:
    """Una planta (nivel de obra) con las cotas que da a sus niveles cuando ellos no ajustan las suyas."""

    id: str
    clave: str
    tipo: str
    orden: int
    nombre: str = ""
    cota_piso_m: Decimal | None = None
    altura_entrepiso_m: Decimal | None = None
    espesor_losa_m: Decimal | None = None
    plano_id: str | None = None
    """La hoja de la planta (si tiene una sola); el nivel que no trae hoja propia abre esta."""

    @property
    def altura_libre_m(self) -> Decimal | None:
        if self.altura_entrepiso_m is None or self.espesor_losa_m is None:
            return None
        libre = (self.altura_entrepiso_m - self.espesor_losa_m).quantize(_MILIMETRO, ROUND_HALF_UP)
        return libre if libre > 0 else None


@dataclass(frozen=True)
class ZonaComoNivel:
    """Una zona de losa vista como nivel: lo que guarda (ajustes y vínculos), sin lo que se calcula."""

    id: str
    planta_id: str
    nombre: str
    plano_id: str | None = None
    arranca_en_id: str | None = None
    nodo_id: str | None = None
    cota_piso_m: Decimal | None = None
    altura_libre_m: Decimal | None = None
    espesor_m: Decimal | None = None
    uso_de_losa: str = "entrepiso"
    sin_losa: bool = False


@dataclass(frozen=True)
class NivelDePisoATecho:
    """Un nivel resuelto: con su número, su etiqueta, su altura, su piso y dónde arranca. ``id`` es ``None`` en el nivel que es una planta sin niveles dados de alta."""

    id: str | None
    planta_id: str
    planta_clave: str
    planta_tipo: str
    nombre: str
    numero: int
    etiqueta: str
    altura_m: Decimal | None
    espesor_m: Decimal | None
    piso_m: Decimal
    techo_m: Decimal | None
    """Piso + altura de piso a techo (el lecho bajo de la losa), o ``None`` sin altura."""
    cara_superior_m: Decimal | None
    """El techo más el espesor: de ahí arranca el nivel que se apoya en esta losa."""
    arranca_en: tuple[str, ...]
    arranque_elegido: bool
    arranque_pendiente: bool
    nodo_id: str | None
    plano_id: str | None
    uso_de_losa: str
    de_alta: bool
    ajusta_piso: bool
    ajusta_altura: bool
    faltas: tuple[str, ...] = field(default_factory=tuple)
    """Lo que falta y NO tiene un campo propio en la pantalla (el piso sin espesor, la planta de abajo sin dar de alta…)."""
    falta_partida: bool = False
    falta_altura: bool = False
    """Lo que falta para que el nivel quede completo, dicho en palabras de obra."""

    @property
    def es_cimentacion(self) -> bool:
        return self.planta_tipo == "cimentacion"


_ABREVIATURAS = {"CIMENTACION": "CIM", "PLANTA BAJA": "PB", "PLANTA ALTA": "PA", "AZOTEA": "AZ", "SOTANO": "SOT"}
_CLAVE_DE_CODIGO = re.compile(r"^NIV-?\d+$", re.IGNORECASE)


def clave_corta_de_planta(clave: str, descripcion: str = "") -> str:
    """Cómo se dice la planta en corto (en las pestañas). Una clave corta (CIM, PB) se usa tal cual; un código del catálogo cargado de un presupuesto (NIV-00002) se abrevia por su descripción:
    CIMENTACIÓN → CIM, PLANTA BAJA → PB, PLANTA ALTA → PA, AZOTEA → AZ, SÓTANO → SOT; otra, sus iniciales (hasta tres) y su número si lo trae."""
    if not _CLAVE_DE_CODIGO.match(clave.strip()) or not descripcion.strip():
        return clave
    texto = " ".join(_plano_de_texto(descripcion).split())
    if texto in _ABREVIATURAS:
        return _ABREVIATURAS[texto]
    palabras = [w for w in re.findall(r"[A-Z]+", texto) if w not in {"DE", "DEL", "LA", "EL", "Y"}]
    numero = "".join(re.findall(r"\d+", texto))
    corta = "".join(w[0] for w in palabras)[:3] + numero
    return corta or clave


def tipo_de_planta_por_su_nombre(clave: str, descripcion: str, numero_de_nivel: int | None = None) -> str:
    """El tipo de una planta del catálogo cuando se da de alta sin decirlo: CIMENT… o el número 0 → cimentación; AZOTEA → azotea; lo demás, planta."""
    texto = _plano_de_texto(f"{clave} {descripcion}")
    if numero_de_nivel == 0 or "CIMENT" in texto:
        return "cimentacion"
    if "AZOTEA" in texto:
        return "azotea"
    return "planta"


def parece_planta(clave: str, descripcion: str, numero_de_nivel: int | None = None) -> bool:
    """Si el capítulo del catálogo parece una planta de la casa (CIMENT, SÓTANO, PLANTA, PISO, NIVEL, MEZZANINE, AZOTEA) y no otro capítulo del presupuesto (ACABADOS, CANCELERÍA…)."""
    if numero_de_nivel == 0:
        return True
    texto = _plano_de_texto(f"{clave} {descripcion}")
    return any(p in texto for p in ("CIMENT", "SOTANO", "PLANTA", "PISO", "NIVEL", "MEZZANINE", "AZOTEA"))


def etiqueta_del_nivel(numero: int, planta_clave: str, planta_tipo: str, altura_m: Decimal | None) -> str:
    """«0 CIM +0.00», «1 PB +3.00», «5 AZ» (la clave de la planta del catálogo). La cimentación siempre dice +0.00; sin altura la etiqueta no la trae."""
    if planta_tipo == "cimentacion":
        return f"{numero} {planta_clave} +0.00"
    if altura_m is None:
        return f"{numero} {planta_clave}"
    return f"{numero} {planta_clave} +{altura_m.quantize(_CENTIMETRO, ROUND_HALF_UP)}"


def _clave_de_planta(p: PlantaDeObra) -> tuple[int, int, str]:
    return (_ORDEN_DE_TIPO.get(p.tipo, 1), p.orden, p.clave.lower())


def exigir_altura_del_nivel(*, planta_tipo: str, altura_libre_m: Any, altura_de_la_planta_m: Decimal | None = None) -> Decimal | None:
    """La altura es obligatoria al dar de alta un nivel, salvo la cimentación y la azotea (la azotea no tiene techo). Devuelve la altura limpia o ``None`` si no aplica."""
    if planta_tipo in ("cimentacion", "azotea"):
        if altura_libre_m in (None, ""):
            return None
    elif altura_libre_m in (None, ""):
        if altura_de_la_planta_m is not None:
            return None  # la hereda de la planta: se dice así y no se captura de más
        raise ErrorDeNivelDePisoATecho("Falta la altura de piso a techo del nivel: es la altura que toman sus muros.")
    try:
        d = Decimal(str(altura_libre_m))
    except Exception as e:  # noqa: BLE001 - cualquier valor no numérico es el mismo error para quien captura
        raise ErrorDeNivelDePisoATecho("La altura de piso a techo tiene que ser un número.") from e
    if not d.is_finite() or not 0 < d <= Decimal(30):
        raise ErrorDeNivelDePisoATecho("La altura de piso a techo va de más de 0 a 30 m.")
    return d.quantize(_MILIMETRO, ROUND_HALF_UP)


def resolver_niveles(plantas: Sequence[PlantaDeObra], zonas: Iterable[ZonaComoNivel]) -> list[NivelDePisoATecho]:
    """Los niveles de la obra, en orden y numerados, con su altura, su piso y dónde arrancan.

    * Un vacío (zona sin losa) no es un nivel.
    * La **altura** de un nivel es su ajuste o, si no, la de su planta (entrepiso menos espesor de losa).
    * El **piso**: el ajuste propio (``cota_piso_m``) > el piso + la altura + el espesor del nivel donde arranca > la cota de la planta > 0. Sin espesor se toma 0 y se avisa cuál
      falta. La cimentación no suma altura ni espesor: su cara superior es el piso de lo que arranca sobre ella (PB = 0 por convención de cotas).
    * **Arranca en**: lo que se eligió; sin elegir, el único nivel de la planta de abajo con niveles, todos los de esa planta si el nivel es la azotea y, con varios en una planta,
      queda **pendiente** (no se adivina).
    * Una planta sin niveles dados de alta cuenta como un nivel (``id`` nulo), con el piso y la altura de la planta."""
    por_planta = {p.id: p for p in plantas}
    zs = [z for z in zonas if not z.sin_losa and z.planta_id in por_planta]
    reales: dict[str, list[ZonaComoNivel]] = {}
    for z in zs:
        reales.setdefault(z.planta_id, []).append(z)

    def altura_de(z: ZonaComoNivel) -> Decimal | None:
        return z.altura_libre_m if z.altura_libre_m is not None else por_planta[z.planta_id].altura_libre_m

    def espesor_de(z: ZonaComoNivel) -> Decimal | None:
        return z.espesor_m if z.espesor_m is not None else por_planta[z.planta_id].espesor_losa_m

    ordenadas = sorted(plantas, key=_clave_de_planta)

    # Dónde arranca cada nivel real (no depende de los números: sale de la estructura).
    plantas_con_niveles = [p for p in ordenadas if reales.get(p.id)]
    por_id = {z.id: z for z in zs}

    def arranques(z: ZonaComoNivel) -> tuple[tuple[str, ...], bool, bool]:
        """(ids, elegido, pendiente)"""
        if z.arranca_en_id and z.arranca_en_id in por_id:
            return (z.arranca_en_id,), True, False
        p = por_planta[z.planta_id]
        debajo = [q for q in plantas_con_niveles if _clave_de_planta(q) < _clave_de_planta(p)]
        if not debajo:
            return (), False, False
        niveles_de_abajo = reales[debajo[-1].id]
        if len(niveles_de_abajo) == 1:
            return (niveles_de_abajo[0].id,), False, False
        if p.tipo == "azotea":
            return tuple(n.id for n in niveles_de_abajo), False, False
        return (), False, True

    datos_de_arranque = {z.id: arranques(z) for z in zs}

    # Los niveles en orden (reales y plantas sin niveles) y su número: la cimentación es 0 (todos sus niveles); en cada planta, primero el número del nivel donde arranca (el menor;
    # sin arranque, al final), luego la altura (sin altura al final) y el nombre.
    secuencia: list[tuple[PlantaDeObra, ZonaComoNivel | None]] = []
    numeros: dict[str, int] = {}
    siguiente = 1
    for p in ordenadas:
        es_cimentacion = p.tipo == "cimentacion"
        lista = reales.get(p.id)
        if not lista:
            secuencia.append((p, None))
            numeros[f"planta:{p.id}"] = 0 if es_cimentacion else siguiente
            siguiente += 0 if es_cimentacion else 1
            continue

        def menor_arranque(z: ZonaComoNivel) -> int | None:
            numeros_de_abajo = [numeros[a] for a in datos_de_arranque[z.id][0] if a in numeros]
            return min(numeros_de_abajo) if numeros_de_abajo else None

        lista.sort(
            key=lambda z: (
                menor_arranque(z) is None, menor_arranque(z) or 0, altura_de(z) is None, altura_de(z) or Decimal(0), z.nombre.lower(), z.id,
            )
        )
        for z in lista:
            secuencia.append((p, z))
            numeros[z.id] = 0 if es_cimentacion else siguiente
            siguiente += 0 if es_cimentacion else 1
    pisos: dict[str, tuple[Decimal, bool]] = {}
    avisos_de_piso: dict[str, list[str]] = {}

    def piso(z: ZonaComoNivel, visitados: frozenset[str] = frozenset()) -> Decimal:
        if z.id in pisos:
            return pisos[z.id][0]
        propios = avisos_de_piso.setdefault(z.id, [])
        planta = por_planta[z.planta_id]
        if z.cota_piso_m is not None:
            valor, ajusta = z.cota_piso_m, True
        else:
            ajusta = False
            candidatos: list[Decimal] = []
            for a_id in datos_de_arranque[z.id][0]:
                if a_id in visitados or a_id == z.id:
                    continue
                a = por_id[a_id]
                base = piso(a, visitados | {z.id})
                if por_planta[a.planta_id].tipo == "cimentacion":
                    candidatos.append(base)
                    continue
                alto = altura_de(a)
                if alto is None:
                    propios.append(f"Falta la altura de piso a techo del nivel {numeros[a.id]}: no se sabe dónde queda el piso de este nivel.")
                    continue
                esp = espesor_de(a)
                if esp is None:
                    propios.append(f"Falta el espesor de la losa del nivel {numeros[a.id]}: se tomó 0 para el piso de este nivel.")
                    esp = Decimal(0)
                candidatos.append(base + alto + esp)
            if candidatos:
                valor = max(candidatos)
            elif planta.cota_piso_m is not None:
                valor = planta.cota_piso_m
            else:
                valor = Decimal(0)
        pisos[z.id] = (valor.quantize(_MILIMETRO, ROUND_HALF_UP), ajusta)
        return pisos[z.id][0]

    salida: list[NivelDePisoATecho] = []
    for p, z in secuencia:
        if z is None:
            numero = numeros[f"planta:{p.id}"]
            alto = p.altura_libre_m
            piso_m = (p.cota_piso_m if p.cota_piso_m is not None else Decimal(0)).quantize(_MILIMETRO, ROUND_HALF_UP)
            techo = piso_m + alto if alto is not None else None
            salida.append(
                NivelDePisoATecho(
                    id=None, planta_id=p.id, planta_clave=clave_corta_de_planta(p.clave, p.nombre), planta_tipo=p.tipo, nombre=p.nombre or p.clave, numero=numero,
                    etiqueta=etiqueta_del_nivel(numero, clave_corta_de_planta(p.clave, p.nombre), p.tipo, alto), altura_m=alto, espesor_m=p.espesor_losa_m, piso_m=piso_m, techo_m=techo,
                    cara_superior_m=(techo + p.espesor_losa_m) if techo is not None and p.espesor_losa_m is not None else techo,
                    arranca_en=(), arranque_elegido=False, arranque_pendiente=False, nodo_id=None, plano_id=p.plano_id,
                    uso_de_losa="cimentacion" if p.tipo == "cimentacion" else "azotea" if p.tipo == "azotea" else "entrepiso", de_alta=False,
                    ajusta_piso=False, ajusta_altura=False,
                    # Sin él, el acero de los castillos que arrancan sobre su losa no tiene dónde ir (una azotea sin altura no tiene techo: no falta nada).
                    faltas=() if p.tipo == "azotea" else (f"El nivel {numero} no está dado de alta: sin él, el acero de los castillos no tiene losa.",),
                )
            )
            continue
        numero = numeros[z.id]
        alto, esp = altura_de(z), espesor_de(z)
        piso_m = piso(z)
        techo = piso_m + alto if alto is not None else None
        ids, elegido, pendiente = datos_de_arranque[z.id]
        faltas = list(avisos_de_piso.get(z.id, []))
        # Lo que tiene su propio campo (el arranque, la altura, la partida) va como dato y no como frase.
        falta_altura = alto is None and p.tipo == "planta"
        falta_partida = z.nodo_id is None and not (alto is None and p.tipo == "azotea")  # una azotea sin altura no tiene techo ni losa que pagar
        salida.append(
            NivelDePisoATecho(
                id=z.id, planta_id=p.id, planta_clave=clave_corta_de_planta(p.clave, p.nombre), planta_tipo=p.tipo, nombre=z.nombre, numero=numero,
                etiqueta=etiqueta_del_nivel(numero, clave_corta_de_planta(p.clave, p.nombre), p.tipo, alto), altura_m=alto, espesor_m=esp, piso_m=piso_m, techo_m=techo,
                cara_superior_m=(techo + esp) if techo is not None and esp is not None else techo, arranca_en=ids, arranque_elegido=elegido,
                arranque_pendiente=pendiente, nodo_id=z.nodo_id, plano_id=z.plano_id or p.plano_id, uso_de_losa=z.uso_de_losa, de_alta=True,
                ajusta_piso=z.cota_piso_m is not None, ajusta_altura=z.altura_libre_m is not None, faltas=tuple(faltas),
                falta_partida=falta_partida, falta_altura=falta_altura,
            )
        )
    # Dónde arranca cada uno sale por número de nivel (3 y 4, no 4 y 3), sin depender del orden en que la base devolvió las zonas.
    numero_de = {n.id: n.numero for n in salida if n.id is not None}
    return [replace(n, arranca_en=tuple(sorted(n.arranca_en, key=lambda a: (numero_de.get(a, 0), a)))) if len(n.arranca_en) > 1 else n for n in salida]


# ── A qué nivel pertenece un muro o un castillo (una sola regla) ──────────────────────────────────────────


def nivel_del_elemento(
    *,
    cubiertos: Sequence[NivelDePisoATecho] = (),
    elegido: NivelDePisoATecho | None = None,
    de_su_planta: Sequence[NivelDePisoATecho] = (),
) -> tuple[NivelDePisoATecho | None, str | None]:
    """El nivel de un muro o de un castillo y de dónde sale: ``losa`` (la dibujada que lo cubre; si está entre dos, el de piso más alto y, a igualdad, el de techo más alto),
    ``elegido`` (el que se eligió al trazar), ``unico`` (el único nivel de su planta) o ninguno. Los niveles que no están dados de alta (una planta sin niveles) no cuentan."""
    reales_cubiertos = [n for n in cubiertos if n.id is not None]
    if reales_cubiertos:
        return max(reales_cubiertos, key=lambda n: (n.piso_m, n.techo_m if n.techo_m is not None else Decimal(-1000), n.numero)), "losa"
    if elegido is not None and elegido.id is not None:
        return elegido, "elegido"
    propios = [n for n in de_su_planta if n.id is not None]
    if len(propios) == 1:
        return propios[0], "unico"
    return None, None


def nivel_de_cada_muro(niveles: Sequence[NivelDePisoATecho], muros: Iterable[Mapping[str, Any]]) -> dict[str, tuple[NivelDePisoATecho | None, str | None]]:
    """El nivel de cada muro (``trazo_id`` → nivel y origen) con la regla única de ``nivel_del_elemento``. De cada muro llega la planta de su hoja (``planta_id``), el nivel que se
    eligió al trazar (``nivel_piso_techo_id``) y las losas dibujadas que lo cubren (``cubiertos``: ``zona_id`` y la fracción de su largo que cubre cada una). Lo cubren las losas que
    cubren la mitad o más de su largo (un muro en el límite entre dos las cubre las dos); si ninguna llega a la mitad, la que cubre la mayor parte."""
    por_id = {n.id: n for n in niveles if n.id is not None}
    de_planta: dict[str, list[NivelDePisoATecho]] = {}
    for n in niveles:
        de_planta.setdefault(n.planta_id, []).append(n)
    salida: dict[str, tuple[NivelDePisoATecho | None, str | None]] = {}
    for m in muros:
        cubiertas = [(str(c["zona_id"]), float(c["fraccion"])) for c in (m.get("cubiertos") or []) if str(c["zona_id"]) in por_id]
        con_mitad = [z for z, f in cubiertas if f >= 0.5 - 1e-6]
        if not con_mitad and cubiertas:
            con_mitad = [max(cubiertas, key=lambda c: c[1])[0]]
        elegido = por_id.get(str(m["nivel_piso_techo_id"])) if m.get("nivel_piso_techo_id") else None
        salida[str(m["trazo_id"])] = nivel_del_elemento(
            cubiertos=[por_id[z] for z in con_mitad], elegido=elegido, de_su_planta=de_planta.get(str(m["planta_id"]), []) if m.get("planta_id") else []
        )
    return salida


# ── El acero del castillo va a la losa donde arranca ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class AceroDelNivel:
    """Dónde se busca el acero (parte ``acero``) de un castillo: las ramas de las losas donde arranca su nivel, o por qué no se sabe."""

    nivel_numero: int
    nodos: tuple[str, ...]
    losas: tuple[str, ...]
    """Cómo se llaman las losas donde se busca (para decirlo en el aviso)."""
    motivo: str | None = None
    """Si no se sabe dónde buscar: lo que falta, en palabras de obra."""


def acero_del_nivel(nivel: NivelDePisoATecho | None, por_id: Mapping[str, NivelDePisoATecho], nombre_de_nodo: Mapping[str, str] | None = None) -> AceroDelNivel | None:
    """Las losas donde arranca el nivel del castillo. ``None`` si el muro no tiene nivel dado de alta (entonces el acero se busca como siempre)."""
    if nivel is None or nivel.id is None:
        return None
    if nivel.arranque_pendiente:
        return AceroDelNivel(nivel.numero, (), (), f"Di sobre qué losa arranca el nivel {nivel.numero}.")
    if not nivel.arranca_en:
        if nivel.es_cimentacion:
            return None
        return AceroDelNivel(nivel.numero, (), (), f"El nivel {nivel.numero} no tiene un nivel abajo donde arranque: da de alta el de abajo.")
    nodos: list[str] = []
    losas: list[str] = []
    sin_partida: list[int] = []
    for a_id in nivel.arranca_en:
        a = por_id.get(a_id)
        if a is None:
            continue
        if a.nodo_id is None:
            sin_partida.append(a.numero)
            continue
        if a.nodo_id not in nodos:
            nodos.append(a.nodo_id)
            losas.append((nombre_de_nodo or {}).get(a.nodo_id) or f"la losa del nivel {a.numero}")
    if not nodos:
        quien = ", ".join(str(n) for n in sorted(sin_partida)) or str(nivel.numero)
        return AceroDelNivel(nivel.numero, (), (), f"El nivel {quien} no tiene partida.")
    return AceroDelNivel(nivel.numero, tuple(nodos), tuple(losas))


# ── La partida que se sugiere para la losa de un nivel ────────────────────────────────────────────────────


def _plano_de_texto(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").upper()


def sugerir_partida(nivel_uso: str, altura_m: Decimal | None, candidatas: Sequence[Mapping[str, Any]]) -> str | None:
    """De las ramas del árbol (`id`, `nombre`), la que parece ser la losa del nivel por su nombre y su altura: «LOSA CIMENTACIÓN», «LOSA ENTREPISO - 3.00», «LOSA AZOTEA». Solo
    sugiere (no se guarda sola): sin una coincidencia clara devuelve ``None``."""
    mejor: tuple[int, str] | None = None
    for c in candidatas:
        nombre = _plano_de_texto(str(c.get("nombre") or ""))
        if "LOSA" not in nombre:
            continue
        puntos = 0
        if nivel_uso == "cimentacion":
            puntos = 3 if "CIMENT" in nombre else 0
        elif nivel_uso == "azotea":
            puntos = 3 if "AZOTEA" in nombre else 0
        else:
            if "ENTREPISO" in nombre:
                puntos = 2
                if altura_m is not None:
                    numeros = {Decimal(m.replace(",", ".")).quantize(_CENTIMETRO) for m in re.findall(r"\d+(?:[.,]\d+)?", nombre)}
                    if altura_m.quantize(_CENTIMETRO, ROUND_HALF_UP) in numeros:
                        puntos = 4
                    elif numeros:
                        puntos = 0  # una losa de entrepiso con otra altura no es la de este nivel
        if puntos and (mejor is None or puntos > mejor[0]):
            mejor = (puntos, str(c["id"]))
    return mejor[1] if mejor else None


# ── El uso de la losa de un nivel ─────────────────────────────────────────────────────────────────────────


def uso_de_la_losa_por_su_nombre(nombre: str) -> str | None:
    """«LOSA ENTREPISO - 3.00» → entrepiso, «LOSA AZOTEA» → azotea; cualquier otro nombre no dice el uso."""
    t = _plano_de_texto(nombre)
    if "LOSA" not in t:
        return None
    if "AZOTEA" in t:
        return "azotea"
    if "ENTREPISO" in t:
        return "entrepiso"
    return None


def uso_de_losa_calculado(*, planta_tipo: str, es_la_ultima_planta: bool, losas_del_capitulo: Sequence[str] = ()) -> str:
    """El uso de la losa de un nivel que nadie eligió a mano, en este orden:

    1. la cimentación y la azotea tienen el suyo;
    2. si el capítulo de la planta en el presupuesto de la obra trae losas de un solo uso (PB de Zafiro: «LOSA ENTREPISO - 3.00» y «- 4.20» → entrepiso; PA: «LOSA AZOTEA» → azotea), ese;
    3. si no, por posición: la última planta → azotea; las demás → entrepiso.
    Así no depende del orden en que se dan de alta las plantas."""
    if planta_tipo in ("cimentacion", "azotea"):
        return planta_tipo
    usos = {u for u in (uso_de_la_losa_por_su_nombre(n) for n in losas_del_capitulo) if u is not None}
    if len(usos) == 1:
        return next(iter(usos))
    return "azotea" if es_la_ultima_planta else "entrepiso"
