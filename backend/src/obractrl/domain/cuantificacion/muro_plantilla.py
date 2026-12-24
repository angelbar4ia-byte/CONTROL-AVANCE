"""La plantilla de muro, el artefacto (plan de elementos de muro, Ola 4A; M-1, M-4, M-14, M-19, Q9).

Una **plantilla** describe un muro completo: su tipo (confinado, con_cadena, tabique), material, ubicación (caras A y B), las
partes de altura y las **instancias de elementos** que lleva (castillos, cadenas y el muro de tabique de la lane 3C), cada una
enlazada a los conceptos del elemento. El Cuantificador solo elige la plantilla de cada trazo.

- **Por validar → validada** (M-19): toda plantilla nace «por validar» y cualquier cambio la deja así. Control de obra la valida
  contra la matriz de los conceptos de sus elementos (`validar_contra_matriz`): cada parte que toma un concepto debe existir en su
  matriz y no puede quedar tomada dos veces. Lo que no cuadra se avisa como *alerta por revisar* y se acepta con casilla; lo que
  impide validar *bloquea*: un elemento que ya no existe, una parte **sin concepto del catálogo** (C3) o un material de mampostería sin
  concepto (block hueco: por capturar, no se inventa uno).
- **Versiones** (Q9): al cambiar una plantilla **ya validada** nace una versión nueva y los trazos ya medidos conservan la anterior
  (apuntan a su fila). Una plantilla aún por validar se edita en el lugar.
- **El castillo depende de la plantilla** y no del tipo «con cadena»: un castillo se coloca en el plano si la plantilla del muro
  es de «muros y cadena» (`admite_castillos_a_mano`): el castillo a mano elige cualquier K del catálogo; si la plantilla lleva castillos
  *ubicados* (`admite_castillos_ubicados`) también se pueden colocar de una vez por separación o extremos.

Nada de esto inventa precios ni destajos. Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.cadenas_del_muro import (
    ALTURA_DE_LA_CADENA_INTERMEDIA_M,
    POSICION_INTERMEDIA,
    POSICION_SOBRE_VANO,
)
from obractrl.domain.cuantificacion.capas_de_acabado import normalizar_capas_del_artefacto
from obractrl.domain.cuantificacion.clasificacion_de_elementos import (
    CATEGORIAS,
    POSICIONES_DE_MURO,
    posiciones_permitidas,
    validar_posicion,
)
from obractrl.domain.cuantificacion.colocacion_de_plantilla import REGLAS_DE_CASTILLO
from obractrl.domain.cuantificacion.elementos_parametricos import (
    ErrorDeElementoParametrico,
)
from obractrl.domain.cuantificacion.mamposteria_de_artefacto import junta_del_artefacto
from obractrl.domain.cuantificacion.muro_sillar import (
    ELEMENTOS_DE_SILLAR,
    ErrorDeMuroDeSillar,
)
from obractrl.domain.cuantificacion.muro_tipo import (
    CASTILLO_MODO_POR_TIPO,
    acabado_normalizado,
    tipo_valido,
)
from obractrl.domain.cuantificacion.muro_ubicacion import (
    MATERIALES_DE_MURO,
    caras_de_ubicacion,
    material_valido,
    ubicacion_resultante,
    ubicacion_valida,
    validar_partes_con_caras,
)
from obractrl.domain.cuantificacion.prototipos_de_muro import (
    validar_prototipo_y_planta,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "CLASES_DE_ELEMENTO",
    "ESTADOS_DE_VALIDACION",
    "FAMILIA_DE_MURO",
    "ROLES_QUE_EDITAN",
    "ROLES_QUE_FIJAN_LA_CLAVE",
    "ROLES_QUE_VALIDAN",
    "UNIDAD_DE_MURO",
    "Alerta",
    "ClaveReservadaAControl",
    "ConceptoDelElemento",
    "ElementoParaValidar",
    "ErrorDeArtefactoSinAutorizar",
    "ErrorDePlantillaDeMuro",
    "InfoDeElemento",
    "admite_castillos_a_mano",
    "admite_castillos_ubicados",
    "alertas_del_material",
    "autorizacion_del_artefacto",
    "cambia_el_catalogo",
    "cambia_la_plantilla",
    "clase_de_elemento",
    "datos_de_catalogo",
    "esta_autorizado",
    "exigir_que_se_pueda_trazar",
    "normalizar_plantilla",
    "puede_validar",
    "requiere_version_nueva",
    "validar_contra_matriz",
    "validar_que_edita",
    "validar_que_fija_la_clave",
    "validar_que_valida",
]

UNIDAD_DE_MURO = "m²"
FAMILIA_DE_MURO = "Muros"
ESTADOS_DE_VALIDACION = ("por_validar", "validada")
CLASES_DE_ELEMENTO = ("castillo", "cadena", "muro")
MODOS_DE_CASTILLO = ("estimado", "ubicado")
ROLES_QUE_EDITAN = ("costos", "control_obra")
ROLES_QUE_VALIDAN = ("control_obra",)
ROLES_QUE_FIJAN_LA_CLAVE = ("control_obra",)
"""Quién fija o cambia la clave de un artefacto del catálogo (P4): solo Control de obra, que asigna las claves definitivas. Costos y los demás roles la PROPONEN."""


class ErrorDePlantillaDeMuro(ErrorDeCuantificacion):
    """La plantilla no vale o no se puede validar."""


class ClaveReservadaAControl(ErrorDePlantillaDeMuro):
    """Quien edita no es Control de obra y quiere fijar o cambiar la clave del artefacto (la API responde 403)."""


def validar_que_edita(rol: str) -> None:
    """Costos y Control de obra editan plantillas (M-15); residente y supervisor las ven en solo lectura."""
    if rol not in ROLES_QUE_EDITAN:
        raise ErrorDePlantillaDeMuro("Solo Costos y Control de obra editan las plantillas de muro.")


def validar_que_fija_la_clave(rol: str) -> None:
    """Solo Control de obra fija o cambia la clave del artefacto; Costos y los demás pueden proponerla (`clave_propuesta`)."""
    if rol not in ROLES_QUE_FIJAN_LA_CLAVE:
        raise ClaveReservadaAControl(
            "Solo Control de obra fija o cambia la clave de un artefacto: Control de obra asigna las claves definitivas. "
            "Escribe la tuya como clave propuesta y él la confirma."
        )


def validar_que_valida(rol: str) -> None:
    """Solo Control de obra valida una plantilla."""
    if rol not in ROLES_QUE_VALIDAN:
        raise ErrorDePlantillaDeMuro("Solo Control de obra valida las plantillas de muro.")


# --- Qué elementos entran en un muro ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InfoDeElemento:
    """Un elemento ya resuelto por clave: del catálogo paramétrico (castillo, cadena) o de la biblioteca (muro de tabique)."""

    ref: str
    nombre: str
    clase: str
    categoria: str | None = None
    subcategoria: str | None = None
    provisional: bool = False


def clase_de_elemento(categoria: str, subcategoria: str) -> str | None:
    """Qué papel juega en un muro un elemento paramétrico de esa categoría: ``castillo`` (castillos), ``cadena`` (cadenas y
    dalas) o `None` si no se coloca en un muro (trabes, zapatas, losas, columnas forjadas…)."""
    for c in CATEGORIAS:
        if c["clave"] != categoria:
            continue
        sub = next((s for s in c["subcategorias"] if s["clave"] == subcategoria), None)
        if sub is None or not sub["en_muro"]:
            return None
        if categoria == "castillos":
            return "castillo"
        if categoria in ("cadenas", "dalas"):
            return "cadena"
    return None


def _decimal(valor: Any, que: str, *, minimo_exclusivo: bool = False) -> Decimal | None:
    if valor is None or valor == "":
        return None
    try:
        d = Decimal(str(valor))
    except Exception as e:  # noqa: BLE001 - cualquier cosa que no sea un número
        raise ErrorDePlantillaDeMuro(f"{que} debe ser un número.") from e
    if (d <= 0) if minimo_exclusivo else (d < 0):
        raise ErrorDePlantillaDeMuro(f"{que} debe ser mayor que cero." if minimo_exclusivo else f"{que} no puede ser negativo.")
    return d


def _regla_del_castillo(uid: str, modo: str, e: Mapping[str, Any]) -> dict[str, Any]:
    """La regla con que un castillo cuenta sus piezas (M-4): «cada separación y extremos» (`separacion`, con su separación o la del driver
    de la obra), «solo extremos» (`extremos`), «por ml» (piezas por metro lineal de muro) o «total» (los metros de castillo de un prototipo
    repartidos por m² de muro, con su base). Un castillo ubicado en el plano solo admite separación o extremos: sus piezas son enteras."""
    sep = _decimal(e.get("sep_m"), f"La separación de {uid}", minimo_exclusivo=True)
    regla = str(e.get("regla") or "")
    if not regla:
        regla = "separacion" if sep is not None else ("extremos" if modo == "ubicado" else "separacion")
    if regla not in REGLAS_DE_CASTILLO:
        raise ErrorDePlantillaDeMuro(f"La regla de {uid} es una de {', '.join(REGLAS_DE_CASTILLO)} (no «{regla}»).")
    if modo == "ubicado" and regla in ("por_ml", "total"):
        raise ErrorDePlantillaDeMuro(
            f"{uid} se coloca en el plano (muro con cadena): cuenta por separación o por extremos; «por ml» y «total» son para los castillos estimados."
        )
    salida: dict[str, Any] = {"regla": regla, "sep_m": None, "piezas_por_ml": None, "total_m": None, "base_m2": None}
    if regla == "separacion":
        salida["sep_m"] = str(sep) if sep is not None else None
    elif regla == "por_ml":
        por_ml = _decimal(e.get("piezas_por_ml"), f"Las piezas por ml de {uid}", minimo_exclusivo=True)
        if por_ml is None:
            raise ErrorDePlantillaDeMuro(f"{uid} cuenta «por ml»: di cuántas piezas lleva cada metro lineal de muro.")
        salida["piezas_por_ml"] = str(por_ml)
    elif regla == "total":
        total = _decimal(e.get("total_m"), f"Los metros de {uid}", minimo_exclusivo=True)
        base = _decimal(e.get("base_m2"), f"Los m² de muro de la base de {uid}", minimo_exclusivo=True)
        if total is None or base is None:
            raise ErrorDePlantillaDeMuro(f"{uid} cuenta por «total»: di los metros de castillo y los m² de muro sobre los que se reparten.")
        salida["total_m"], salida["base_m2"] = str(total), str(base)
    return salida


UBICACIONES_SOBRE_LOSA = ("interior", "fachada_a", "fachada_b")
"""Los muros que desplantan de la losa de cimentación: su plantilla no lleva cadena de desplante (D-659 §15). La barda sí la lleva."""


def _instancias(
    tipo: str, entradas: Sequence[Mapping[str, Any]], info: Mapping[str, InfoDeElemento], *, material: str = "", ubicacion: str = ""
) -> list[dict[str, Any]]:
    salida: list[dict[str, Any]] = []
    usados: set[str] = set()
    modo_del_tipo = CASTILLO_MODO_POR_TIPO[tipo]
    for e in entradas:
        ref = str(e.get("ref") or "").strip()
        if not ref:
            raise ErrorDePlantillaDeMuro("Cada elemento de la plantilla lleva la clave del elemento (ref).")
        el = info.get(ref)
        if el is None:
            raise ErrorDePlantillaDeMuro(f"El elemento {ref} no existe en el catálogo o no se coloca en un muro.")
        if el.clase not in CLASES_DE_ELEMENTO:
            raise ErrorDePlantillaDeMuro(f"El elemento {ref} no se coloca en un muro.")
        if tipo == "tabique" and el.clase in ("castillo", "cadena"):
            raise ErrorDePlantillaDeMuro(f"Un muro de tabique no lleva castillos ni cadenas (quita {ref} o cambia el tipo).")
        uid = str(e.get("uid") or "").strip()
        if not uid:
            uid, n = ref, 2
            while uid in usados:
                uid, n = f"{ref}#{n}", n + 1
        if uid in usados:
            raise ErrorDePlantillaDeMuro(f"El identificador {uid} se repite en la plantilla.")
        usados.add(uid)
        item: dict[str, Any] = {"uid": uid, "ref": ref, "clase": el.clase, "modo": None, "sep_m": None, "posicion": None, "z_m": "0"}
        origen = " ".join(str(e.get("origen") or "").split())
        if origen:
            if len(origen) > 300:
                raise ErrorDePlantillaDeMuro(f"El origen de {uid} no puede pasar de 300 caracteres.")
            item["origen"] = origen
        z = _decimal(e.get("z_m"), f"El arranque de {uid}")
        item["z_m"] = str(z if z is not None else Decimal(0))
        if el.clase == "castillo":
            modo = e.get("modo") or modo_del_tipo
            if modo not in MODOS_DE_CASTILLO:
                raise ErrorDePlantillaDeMuro(f"El modo de un castillo es {' o '.join(MODOS_DE_CASTILLO)} (no «{modo}»).")
            if modo != modo_del_tipo:
                raise ErrorDePlantillaDeMuro(
                    f"En un muro «{tipo}» los castillos son {modo_del_tipo}s, no {modo}s: cambia el tipo del muro (M-4)."
                )
            item["modo"] = modo
            item.update(_regla_del_castillo(uid, modo, e))
        elif el.clase == "cadena":
            assert el.categoria is not None and el.subcategoria is not None
            posicion = e.get("posicion")
            if posicion is None:
                permitidas = posiciones_permitidas(el.categoria, el.subcategoria)
                posicion = permitidas[0] if permitidas else POSICIONES_DE_MURO[1]
            try:
                validar_posicion(el.categoria, el.subcategoria, str(posicion))
            except ErrorDeElementoParametrico as err:
                raise ErrorDePlantillaDeMuro(str(err)) from err
            if posicion == "desplante" and material == "tabique_rojo" and ubicacion in UBICACIONES_SOBRE_LOSA:
                raise ErrorDePlantillaDeMuro(
                    f"El muro de tabique no lleva cadena de desplante ({ref}): desplanta de la losa de cimentación. La cadena de desplante es de la barda."
                )
            item["posicion"] = str(posicion)
            if posicion in (POSICION_INTERMEDIA, POSICION_SOBRE_VANO) and (z is None or z <= 0):
                # La cadena intermedia va a 2.30 m del piso por defecto (editable): el arranque vacío toma esa altura.
                item["z_m"] = str(ALTURA_DE_LA_CADENA_INTERMEDIA_M)
        else:  # el muro de la mampostería
            if any(x["clase"] == "muro" for x in salida):
                raise ErrorDePlantillaDeMuro("Una plantilla lleva un solo elemento de muro (el de la mampostería).")
            # La junta es un parámetro del artefacto para el sillar y la cantera rosa; sin ella no se escribe la clave (lo ya guardado no cambia).
            if e.get("junta_cm") not in (None, ""):
                if ref.upper() not in ELEMENTOS_DE_SILLAR:
                    raise ErrorDePlantillaDeMuro(f"La junta propia es de la mampostería de sillar y de cantera rosa: {ref} lleva la suya en su elemento.")
                try:
                    junta = junta_del_artefacto(e.get("junta_cm"))
                except ErrorDeMuroDeSillar as err:
                    raise ErrorDePlantillaDeMuro(str(err)) from err
                item["junta_cm"] = str(junta)
        salida.append(item)
    return salida


def datos_de_catalogo(entrada: Mapping[str, Any]) -> tuple[str | None, str | None, str | None, str | None]:
    """La clave, la clave propuesta, la unidad y la familia del artefacto en el catálogo (P3, P4). La clave definitiva solo la fija Control de obra (lo
    exige el caso de uso): sin espacios, de 1 a 40 caracteres y única por organización (eso lo garantiza la base). Quien no es Control de obra
    escribe la `clave_propuesta` (mismo formato), que solo vale mientras el artefacto no tiene clave. La unidad y la familia son nombres de los catálogos
    de artefacto (el caso de uso los resuelve y exige que existan): si la entrada ni las menciona son las de un muro (m², Muros); mencionadas
    pero vacías, quedan sin dato."""
    clave = str(entrada.get("clave") or "").strip() or None
    if clave is not None and (len(clave) > 40 or any(c.isspace() for c in clave)):
        raise ErrorDePlantillaDeMuro("La clave del artefacto lleva de 1 a 40 caracteres, sin espacios (MURO-CONF-01).")
    propuesta = str(entrada.get("clave_propuesta") or "").strip() or None
    if propuesta is not None and (len(propuesta) > 40 or any(c.isspace() for c in propuesta)):
        raise ErrorDePlantillaDeMuro("La clave propuesta lleva de 1 a 40 caracteres, sin espacios (MURO-CONF-01).")
    if clave is not None:
        propuesta = None  # ya hay clave definitiva: la propuesta cumplió
    unidad = str(entrada.get("unidad", UNIDAD_DE_MURO) or "").strip() or None
    if unidad is not None and len(unidad) > 12:
        raise ErrorDePlantillaDeMuro("La unidad del artefacto lleva hasta 12 caracteres (m², ml, pza).")
    familia = str(entrada.get("familia", FAMILIA_DE_MURO) or "").strip() or None
    if familia is not None and len(familia) > 40:
        raise ErrorDePlantillaDeMuro("La familia del artefacto lleva hasta 40 caracteres.")
    return clave, propuesta, unidad, familia


def normalizar_plantilla(entrada: Mapping[str, Any], elementos: Mapping[str, InfoDeElemento]) -> dict[str, Any]:
    """Revisa una plantilla y la devuelve completa: nombre, tipo, material, ubicación, altura, partes con sus caras, elementos con
    su clase y modo, y acabado. `elementos` son los elementos de la entrada ya resueltos por clave. La ubicación pasa a
    ``personalizada`` si alguna parte trae una cara distinta de la que fija la ubicación."""
    nombre = str(entrada.get("nombre") or "").strip()
    if not 1 <= len(nombre) <= 80:
        raise ErrorDePlantillaDeMuro("El nombre de la plantilla lleva entre 1 y 80 caracteres.")
    tipo = tipo_valido(entrada.get("tipo"))
    if tipo is None:
        raise ErrorDePlantillaDeMuro("La plantilla lleva su tipo de muro.")
    material = material_valido(str(entrada.get("material") or ""))
    ubicacion = ubicacion_valida(str(entrada.get("ubicacion") or ""))
    altura = _decimal(entrada.get("altura_m"), "La altura", minimo_exclusivo=True)
    partes_crudas = list(entrada.get("partes") or [])
    partes = validar_partes_con_caras(partes_crudas)
    # Las partes que no traen caras las toman de la ubicación; las que traen caras distintas la vuelven personalizada.
    ubicacion = ubicacion_resultante(ubicacion, partes)
    if ubicacion != "personalizada":
        for p in partes:
            if p["cara_a"] is None and p["cara_b"] is None:
                p["cara_a"], p["cara_b"] = caras_de_ubicacion(ubicacion, p["rol"]) or (None, None)
    instancias = _instancias(tipo, list(entrada.get("elementos") or []), elementos, material=material, ubicacion=ubicacion)
    prototipo, planta = validar_prototipo_y_planta(entrada.get("prototipo"), entrada.get("planta"))
    if prototipo is not None and tipo != "confinado":
        raise ErrorDePlantillaDeMuro(
            "La plantilla de un prototipo es de muro confinado: propone los castillos cuando no hay plano estructural."
        )
    notas = str(entrada.get("notas") or "").strip() or None
    if notas is not None and len(notas) > 6000:
        raise ErrorDePlantillaDeMuro("Las notas de la plantilla no pueden pasar de 6000 caracteres.")
    clave, clave_propuesta, unidad, familia = datos_de_catalogo(entrada)
    return {
        "nombre": nombre,
        "clave": clave,
        "clave_propuesta": clave_propuesta,
        "unidad": unidad,
        "familia": familia,
        "unidad_id": entrada.get("unidad_id"),
        "familia_id": entrada.get("familia_id"),
        "tipo": tipo,
        "material": material,
        "ubicacion": ubicacion,
        "altura_m": str(altura) if altura is not None else None,
        "partes": partes,
        "elementos": instancias,
        "acabado": acabado_normalizado(entrada.get("acabado")),
        "capas": normalizar_capas_del_artefacto(entrada.get("capas")),
        "prototipo": prototipo,
        "planta": planta,
        "notas": notas,
        "por_confirmar": bool(entrada.get("por_confirmar") or False),
    }


def admite_castillos_a_mano(tipo: str | None) -> bool:
    """¿Se colocan castillos a mano en un muro con esta plantilla? Sí en la de «muros y cadena» (muro con cadena), con o sin castillos propios:
    cuando hay plano estructural los castillos reales se siembran uno por uno en el plano, cada uno de su tipo K. El muro confinado los estima."""
    return tipo == "con_cadena"


def admite_castillos_ubicados(elementos: Iterable[Mapping[str, Any]]) -> bool:
    """¿La plantilla lleva un castillo que se coloca en el plano? Así el castillo deja de depender de «muro con cadena»."""
    return any(e.get("clase") == "castillo" and e.get("modo") == "ubicado" for e in elementos)


# --- Autorización: solo se traza lo autorizado (D-661) ----------------------------------------------------------------


class ErrorDeArtefactoSinAutorizar(ErrorDePlantillaDeMuro):
    """El artefacto que se quiere poner a un muro no está autorizado (la API responde 422)."""


def esta_autorizado(version: Mapping[str, Any]) -> bool:
    """Autorizado = diseñado y codificado: validado por Control de obra (`validacion = 'validada'`) y con clave DEFINITIVA. Una clave propuesta no basta."""
    return version.get("validacion") == "validada" and bool(str(version.get("clave") or "").strip())


def _lo_que_falta(version: Mapping[str, Any]) -> list[str]:
    falta = []
    if version.get("validacion") != "validada":
        falta.append("validarlo")
    if not str(version.get("clave") or "").strip():
        falta.append("ponerle clave")
    return falta


def _frase_de_lo_que_falta(falta: Sequence[str]) -> str:
    partes = ["lo valide" if f == "validarlo" else "le ponga clave" for f in falta]
    return "Falta que Control de obra " + " y ".join(partes)


def autorizacion_del_artefacto(versiones: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """La autorización de un artefacto a partir de TODAS sus versiones (la más nueva primero). Es la ÚNICA regla de qué se puede trazar.

    - Se traza con la última versión autorizada. Si la vigente lo está, es ella; si no (se editó una validada y la versión nueva espera aprobación, o nunca se autorizó),
      es la última autorizada más vieja, y una versión autorizada anterior a esa ya no se traza.
    - `falta` dice qué le falta a la vigente, en palabras de obra; `aviso`, lo que se le dice a quien lo elige."""
    if not versiones:
        return {"autorizado": False, "se_traza_con_id": None, "se_traza_con_version": None, "en_revision": False, "falta": [], "aviso": None}
    vigente = next((v for v in versiones if v.get("vigente")), versiones[0])
    autorizada = next((v for v in sorted(versiones, key=lambda v: -int(v["version"])) if esta_autorizado(v)), None)
    falta = [] if esta_autorizado(vigente) else _lo_que_falta(vigente)
    en_revision = autorizada is not None and autorizada["id"] != vigente["id"]
    aviso: str | None = None
    if en_revision:
        assert autorizada is not None
        aviso = f"Se traza con la v{autorizada['version']}; la v{vigente['version']} está en revisión."
    elif autorizada is None:
        aviso = _frase_de_lo_que_falta(falta) + "."
    return {
        "autorizado": autorizada is not None,
        "se_traza_con_id": autorizada["id"] if autorizada is not None else None,
        "se_traza_con_version": int(autorizada["version"]) if autorizada is not None else None,
        "en_revision": en_revision,
        "falta": falta,
        "aviso": aviso,
    }


def exigir_que_se_pueda_trazar(plantilla_id: Any, versiones: Sequence[Mapping[str, Any]]) -> None:
    """Rechaza, ANTES de escribir nada, poner a un muro un artefacto que no se puede trazar: solo la última versión autorizada se traza. Lo que el muro ya tiene
    no pasa por aquí (partir, mover, girar, medir, recalcular, clasificar y quitarlo conservan o sueltan el artefacto)."""
    elegida = next((v for v in versiones if str(v["id"]) == str(plantilla_id)), None)
    if elegida is None:
        return
    a = autorizacion_del_artefacto(versiones)
    if a["se_traza_con_id"] is not None and str(a["se_traza_con_id"]) == str(plantilla_id):
        return
    nombre = elegida.get("nombre") or "El artefacto"
    if a["se_traza_con_id"] is not None:
        if int(elegida["version"]) > int(a["se_traza_con_version"]):
            raise ErrorDeArtefactoSinAutorizar(
                f"«{nombre}» v{elegida['version']} está en revisión: se traza con la v{a['se_traza_con_version']}. {_frase_de_lo_que_falta(_lo_que_falta(elegida))}."
            )
        raise ErrorDeArtefactoSinAutorizar(
            f"«{nombre}» v{elegida['version']} ya no se traza: usa la v{a['se_traza_con_version']}, que es la última autorizada."
        )
    raise ErrorDeArtefactoSinAutorizar(f"«{nombre}» no se puede trazar todavía. {_frase_de_lo_que_falta(_lo_que_falta(elegida))}.")


# --- Cambios y versiones ----------------------------------------------------------------------------------------------

_CAMPOS_QUE_CUENTAN = (
    "nombre", "tipo", "material", "ubicacion", "altura_m", "partes", "elementos", "acabado", "capas", "prototipo", "planta", "notas", "por_confirmar",
)


def _plano(v: Any) -> Any:
    if isinstance(v, Mapping):
        return {k: _plano(x) for k, x in sorted(v.items())}
    if isinstance(v, (list, tuple)):
        return [_plano(x) for x in v]
    if isinstance(v, Decimal):
        return str(v.normalize())
    if isinstance(v, str):
        try:
            return str(Decimal(v).normalize()) if v.replace(".", "", 1).replace("-", "", 1).isdigit() else v
        except Exception:  # noqa: BLE001
            return v
    return v


def cambia_la_plantilla(antes: Mapping[str, Any], despues: Mapping[str, Any]) -> bool:
    """¿La plantilla nueva es distinta de la guardada? Solo cuentan el nombre, el tipo, el material, la ubicación, la altura, las
    partes, los elementos, el acabado, las capas, el prototipo y la planta, las notas y si los datos están por confirmar."""
    return any(_plano(antes.get(c)) != _plano(despues.get(c)) for c in _CAMPOS_QUE_CUENTAN)


_CAMPOS_DE_CATALOGO = ("clave", "clave_propuesta", "unidad_id", "familia_id")


def cambia_el_catalogo(antes: Mapping[str, Any], despues: Mapping[str, Any]) -> bool:
    """¿Cambió la clave (o la propuesta), la unidad o la familia del artefacto? Son de catálogo: no cambian ninguna cantidad, así que por sí solas NO crean
    versión ni quitan la validación (la clave definitiva que da Control de obra no invalida lo que ya validó)."""
    return any((str(antes[c]) if antes.get(c) else None) != (str(despues[c]) if despues.get(c) else None) for c in _CAMPOS_DE_CATALOGO)


def requiere_version_nueva(validacion: str) -> bool:
    """Q9: cambiar una plantilla ya validada crea la versión siguiente (los trazos medidos conservan la anterior); una por validar se
    edita en el lugar."""
    if validacion not in ESTADOS_DE_VALIDACION:
        raise ErrorDePlantillaDeMuro(f"La validación es {' o '.join(ESTADOS_DE_VALIDACION)}.")
    return validacion == "validada"


# --- Validación contra la matriz de los conceptos ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConceptoDelElemento:
    """Un concepto que paga una o varias partes del elemento, con su matriz (los insumos de su composición expandida)."""

    clave: str
    toma: frozenset[str]
    estado: str = "autorizado"
    """``autorizado`` (del catálogo), ``propuesto`` (concepto nuevo sin autorizar) o ``sin_matriz`` (del catálogo, pero la base no trae su composición)."""
    contexto: tuple[int | None, int | None, str | None, Decimal | None] = (None, None, None, None)
    matriz: frozenset[str] | None = None
    """Claves de insumo de la matriz del concepto; `None` si el concepto no tiene composición que revisar (uno propuesto)."""


@dataclass(frozen=True, slots=True)
class ElementoParaValidar:
    uid: str
    ref: str
    nombre: str
    clase: str
    partes: Mapping[str, frozenset[str]] = field(default_factory=dict)
    """Cada parte de la receta y los insumos que el elemento eligió para ella (vacío = aún no eligió)."""
    conceptos: Sequence[ConceptoDelElemento] = ()
    provisional: bool = False
    implicito: bool = False
    """El muro que sale del material de la plantilla (tabique rojo → EST-02010, sillar amarillo → BAP-01010) y no se colocó a mano."""


@dataclass(frozen=True, slots=True)
class Alerta:
    nivel: str  # "bloquea" | "alerta"
    codigo: str
    uid: str
    ref: str
    mensaje: str
    parte: str | None = None
    concepto: str | None = None


_ETIQUETAS = {"concreto": "el concreto", "acero": "el acero", "estribos": "los estribos", "alambre": "el alambre", "cimbra": "la cimbra", "muro": "la mampostería"}


def validar_contra_matriz(elementos: Iterable[ElementoParaValidar]) -> list[Alerta]:
    """Lo que no cuadra entre los elementos de la plantilla y la matriz de sus conceptos (M-19). Nunca corrige: avisa.

    - ``sin_concepto`` (**bloquea**, C3): una parte de la receta no la toma ningún concepto (o el elemento no tiene conceptos).
    - ``parte_doble``: dos conceptos toman la misma parte en el mismo contexto (sin ser escalones de una escalera).
    - ``parte_fuera_de_matriz``: el concepto toma una parte cuyo insumo no está en su matriz del catálogo (por revisar).
    - ``concepto_propuesto`` y ``elemento_provisional``: aún no los autoriza Control de obra, así que no hay matriz firme.
    """
    alertas: list[Alerta] = []
    for e in elementos:
        base = {"uid": e.uid, "ref": e.ref}
        if e.provisional:
            alertas.append(Alerta("alerta", "elemento_provisional", mensaje=f"{e.nombre} aún no está autorizado (provisional).", **base))
        for c in e.conceptos:
            if c.estado == "propuesto":
                alertas.append(
                    Alerta("alerta", "concepto_propuesto", concepto=c.clave, mensaje=f"El concepto {c.clave} de {e.nombre} es propuesto: no tiene matriz del catálogo que revisar.", **base)
                )
            elif c.estado == "sin_matriz":
                alertas.append(
                    Alerta("alerta", "concepto_sin_matriz", concepto=c.clave, mensaje=f"El concepto {c.clave} de {e.nombre} no tiene composición (matriz) en la base: no se puede revisar.", **base)
                )
        if not e.conceptos:
            alertas.append(Alerta("bloquea", "sin_concepto", mensaje=f"{e.nombre} no tiene ningún concepto que lo pague.", **base))
            continue
        for parte, insumos in e.partes.items():
            toman = [c for c in e.conceptos if parte in c.toma]
            etiqueta = _ETIQUETAS.get(parte, parte)
            if not toman:
                alertas.append(Alerta("bloquea", "sin_concepto", parte=parte, mensaje=f"{etiqueta.capitalize()} de {e.nombre} no lo toma ningún concepto.", **base))
                continue
            por_contexto: dict[tuple[Any, ...], list[str]] = {}
            for c in toman:
                por_contexto.setdefault(c.contexto, []).append(c.clave)
            for claves in por_contexto.values():
                if len(claves) > 1:
                    alertas.append(
                        Alerta("alerta", "parte_doble", parte=parte, mensaje=f"{etiqueta.capitalize()} de {e.nombre} lo toman dos conceptos a la vez: {', '.join(claves)}.", **base)
                    )
            for c in toman:
                if c.matriz is None or not insumos:
                    continue
                if not {i.upper() for i in insumos} & {i.upper() for i in c.matriz}:
                    alertas.append(
                        Alerta(
                            "alerta", "parte_fuera_de_matriz", parte=parte, concepto=c.clave,
                            mensaje=f"{c.clave} toma {etiqueta} de {e.nombre}, pero ninguno de sus insumos ({', '.join(sorted(insumos))}) está en su matriz: por revisar.",
                            **base,
                        )
                    )
    return alertas


def alertas_del_material(material: str, *, lleva_muro_propio: bool) -> list[Alerta]:
    """La mampostería de la plantilla (su material) también es una parte que necesita concepto (C3, F7).

    - El material con elemento de la biblioteca (tabique rojo → EST-02010, sillar amarillo → BAP-01010) se revisa como cualquier elemento: aquí no avisa.
    - ``material_sin_concepto`` (**bloquea**): el catálogo no tiene concepto para ese material (block hueco): queda por
      capturar y no se inventa uno; la plantilla no se valida hasta que haya concepto (o el muro se coloque con un elemento de la biblioteca).
    - ``material_sin_elemento`` (alerta): el catálogo tiene concepto pero el material aún no es un elemento de la biblioteca (regla F7: si se
      crea el elemento se crea también su concepto); se acepta con casilla. Hoy ningún material con concepto está en ese caso: el sillar
      amarillo (BAP-01010, 19 cm) ya es un elemento, y la alerta queda para un material que gane concepto antes que elemento.
    Si la plantilla ya lleva un elemento de muro propio, el material no necesita uno."""
    if lleva_muro_propio:
        return []
    datos = MATERIALES_DE_MURO[material_valido(material)]
    if datos["elemento"]:
        return []
    base = {"uid": f"material:{material}", "ref": material}
    if datos["concepto"] is None:
        return [
            Alerta(
                "bloquea", "material_sin_concepto",
                mensaje=f"{datos['nombre']} no tiene concepto en el catálogo (por capturar): la mampostería queda sin concepto y no se puede validar.",
                **base,
            )
        ]
    return [
        Alerta(
            "alerta", "material_sin_elemento", concepto=str(datos["concepto"]),
            mensaje=f"{datos['nombre']} tiene el concepto {datos['concepto']} en el catálogo, pero aún no es un elemento de la biblioteca: no hay matriz que revisar.",
            **base,
        )
    ]


def puede_validar(alertas: Iterable[Alerta]) -> bool:
    """Una plantilla se valida si no hay alertas que bloqueen. Las alertas por revisar no impiden validar, pero Control de obra debe
    aceptarlas expresamente."""
    return not any(a.nivel == "bloquea" for a in alertas)

