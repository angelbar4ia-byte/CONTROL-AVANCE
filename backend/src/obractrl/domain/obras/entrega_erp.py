"""Entrega al ERP externo de lo que autorizó una solicitud de cambio (S6, D-660).

El sistema que lleva el control de cambios y extraordinarios es **externo** y el
usuario no puede modificarlo. ObraCtrl **entrega** un archivo; no escribe en ese
sistema ni lo llama, ni depende de él. Todo lo de este módulo es solo lectura
sobre lo ya autorizado: arma filas, las identifica y las describe.

## El paquete

Un paquete es un conjunto de **hojas**. La hoja principal, `lineas`, trae **una
fila por línea autorizada** de una solicitud (cambios, extraordinarios,
sustituciones, altas de catálogo). Va con su `diccionario` (qué es cada campo,
de qué tipo y con qué valores) y con un número de esquema, `ESQUEMA_VERSION`.

* **Versionado.** Si cambia un campo (nombre, tipo, significado) sube la versión
  mayor; si solo se agrega uno al final, la menor. Quien recibe el archivo lee
  `esquema_version` y sabe qué esperar. Los campos nuevos siempre van **al
  final** y nunca se reutiliza un nombre con otro significado.
* **Identidad.** `id_linea` es el identificador estable de la línea: el ERP lo
  usa para no cargar dos veces lo mismo, aunque ObraCtrl lo entregue otra vez.
* **Hash.** El hash del contenido es del contenido canónico (campos y filas,
  en orden), no del archivo: el mismo contenido tiene el mismo hash en CSV, JSON
  y Excel.

## Punto de extensión

`HOJAS` es el registro de hojas del paquete. Hoy solo la hoja `lineas`. Las
salidas de ingeniería para compras (S4: lista de insumos del delta autorizado y
requisición) entran como una hoja más —con su propio diccionario— sin tocar el
resto: se agrega aquí su definición y el caso de uso le pasa sus filas.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date
from decimal import Decimal
from typing import Any, Final

from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "CAMPOS_DE_LINEAS",
    "ESQUEMA_VERSION",
    "HOJAS",
    "ROLES_QUE_ENTREGAN",
    "Campo",
    "ErrorDeEntregaAlErp",
    "Hoja",
    "armar_fila",
    "diccionario_de",
    "exigir_que_entregue",
    "exigir_rango",
    "folio_de_solicitud",
    "hash_del_contenido",
    "puede_entregar",
    "quien_paga_de_la_causa",
]

ESQUEMA_VERSION: Final = "1.0"
"""Versión del esquema de la entrega. Ver el encabezado del módulo."""

ROLES_QUE_ENTREGAN: Final = (Rol.CONTROL_OBRA, Rol.COSTOS)
"""Quién baja los datos para el ERP: Control de obra y Costos (decisión del
usuario, 2026-12). El Super intendente también autoriza solicitudes pero no
entrega; queda como pregunta abierta."""


class ErrorDeEntregaAlErp(ValueError):
    """Una regla de la entrega al ERP rota (rol, filtros, doble entrega)."""

    def __init__(self, mensaje: str, campo: str) -> None:
        super().__init__(mensaje)
        self.campo = campo


def puede_entregar(rol: Rol) -> bool:
    return rol in ROLES_QUE_ENTREGAN


def exigir_que_entregue(rol: Rol) -> None:
    if not puede_entregar(rol):
        raise ErrorDeEntregaAlErp(
            f"Un {rol.value} no entrega datos al ERP; lo hacen Control de obra "
            f"y Costos.",
            campo="rol",
        )


@dataclass(frozen=True, slots=True)
class Campo:
    nombre: str
    tipo: str
    """`texto`, `entero`, `decimal` (texto con punto decimal, sin separador de
    miles), `fecha_hora` (ISO 8601 en UTC, con `Z`) o `uuid`."""
    descripcion: str
    obligatorio: bool = True
    valores: tuple[str, ...] = ()
    ejemplo: str = ""


@dataclass(frozen=True, slots=True)
class Hoja:
    nombre: str
    descripcion: str
    campos: tuple[Campo, ...]


_TIPOS_DE_LINEA: Final = (
    "extra_catalogo",
    "alta_catalogo",
    "fuera_catalogo",
    "sustitucion",
)

CAMPOS_DE_LINEAS: Final[tuple[Campo, ...]] = (
    Campo("folio_solicitud", "texto", "Folio de la solicitud de cambio en ObraCtrl (SC-000123). Varias líneas comparten folio.", ejemplo="SC-000123"),
    Campo("numero_linea", "entero", "Posición de la línea dentro de su solicitud, desde 1.", ejemplo="2"),
    Campo("id_linea", "uuid", "Identificador estable de la línea. Es la llave para no cargar dos veces lo mismo.", ejemplo="3f2b8c1e-0000-4000-8000-000000000001"),
    Campo("id_solicitud", "uuid", "Identificador estable de la solicitud.", ejemplo="9a1d7c40-0000-4000-8000-000000000002"),
    Campo("obra", "texto", "Clave de la obra.", ejemplo="FRESNO 01"),
    Campo("nivel", "texto", "Clave del nivel (frente) de la solicitud; vacío si no se indicó.", obligatorio=False, ejemplo="NIV-PB"),
    Campo("etapa", "texto", "Clave de la etapa constructiva (sub-frente) de la solicitud; vacío si no se indicó.", obligatorio=False, ejemplo="ECO-ALB"),
    Campo(
        "tipo_linea",
        "texto",
        "Qué se autorizó. `extra_catalogo`: más cantidad de algo que ya estaba; `alta_catalogo`: una partida del catálogo que no estaba en la obra; `fuera_catalogo`: trabajo sin concepto en el catálogo (extraordinario); `sustitucion`: cambiar una partida por otra. La lista puede crecer (ampliación de construcción): quien recibe debe tolerar valores nuevos.",
        valores=_TIPOS_DE_LINEA,
        ejemplo="extra_catalogo",
    ),
    Campo("concepto_clave", "texto", "Clave del concepto del catálogo. Vacía en lo fuera de catálogo: no se inventan claves.", obligatorio=False, ejemplo="MUR-102"),
    Campo("concepto_descripcion", "texto", "Descripción del concepto o del trabajo.", ejemplo="Muro de tabique 12 cm"),
    Campo("unidad", "texto", "Clave de la unidad de medida.", obligatorio=False, ejemplo="m2"),
    Campo("cantidad_anterior", "decimal", "Cantidad que ya estaba autorizada antes de esta línea (el techo previo). 0 en lo que no existía.", ejemplo="100"),
    Campo("cantidad_autorizada", "decimal", "Cantidad total autorizada después de esta línea. En `extra_catalogo` es el nuevo techo; en los demás tipos, la cantidad del trabajo nuevo.", ejemplo="130"),
    Campo("cantidad_delta", "decimal", "Lo que esta línea agrega: `cantidad_autorizada` menos `cantidad_anterior`. Puede ser negativa si el techo bajó.", ejemplo="30"),
    Campo("precio_unitario", "decimal", "Precio por unidad; vacío si no hay.", obligatorio=False, ejemplo="125.5"),
    Campo(
        "precio_fuente",
        "texto",
        "De dónde sale el precio: `autorizado_por_control` (lo fijó Control de obra al autorizar), `estimado_del_residente` (solo referencia) o `sin_precio`.",
        valores=("autorizado_por_control", "estimado_del_residente", "sin_precio"),
        ejemplo="autorizado_por_control",
    ),
    Campo("importe", "decimal", "`cantidad_delta` por `precio_unitario`; vacío si no hay precio.", obligatorio=False, ejemplo="3765"),
    Campo(
        "causa",
        "texto",
        "Una de las nueve causas de CONOCIMIENTO §13.6, la que Control de obra confirmó al autorizar.",
        valores=(
            "error_de_ejecucion",
            "necesario_para_ejecutar",
            "omision_de_presupuesto",
            "omision_de_proyecto",
            "peticion_nueva_del_cliente",
            "contrato_cambiado_sin_propagar",
            "falta_de_insumos",
            "temporalidad_o_clima",
            "mejora_de_proyecto",
        ),
        ejemplo="peticion_nueva_del_cliente",
    ),
    Campo(
        "quien_paga",
        "texto",
        "Quién absorbe el costo según la causa (D-559). `contratista`: el que cometió el error; `empresa`; `cliente`; `no_aplica`: la causa es de tiempo, no de costo; `depende_de_dano`: temporalidad o clima, según si dañó.",
        valores=("contratista", "empresa", "cliente", "no_aplica", "depende_de_dano"),
        ejemplo="cliente",
    ),
    Campo("orden_cambio", "texto", "Orden de cambio que documenta la autorización.", ejemplo="OC-2026-014"),
    Campo("impacto", "texto", "Lo que Control de obra anotó al autorizar: cuánto y a quién le mueve.", ejemplo="Sube 30 m2 de muro; lo paga el cliente."),
    Campo("motivo", "texto", "Por qué se pidió, según el residente."),
    Campo("justificacion", "texto", "Justificación de la línea."),
    Campo("origen", "texto", "`tecleada` o `plano` (se midió con marcas sobre el plano).", valores=("tecleada", "plano"), ejemplo="tecleada"),
    Campo("sustituye_a", "texto", "En una sustitución, la partida que se reemplaza.", obligatorio=False),
    Campo("estatus_solicitud", "texto", "`autorizada` (todas las líneas) o `parcial` (Control rechazó alguna). Solo se entregan líneas autorizadas.", valores=("autorizada", "parcial"), ejemplo="autorizada"),
    Campo("solicitado_por", "texto", "Quién pidió el cambio."),
    Campo("solicitado_en", "fecha_hora", "Cuándo se pidió (UTC).", ejemplo="2026-12-14T16:00:00Z"),
    Campo("autorizado_por", "texto", "Quién autorizó la línea."),
    Campo("autorizado_en", "fecha_hora", "Cuándo se autorizó la línea (UTC).", ejemplo="2026-12-15T18:30:00Z"),
    Campo("id_control_cambio", "uuid", "Control de cambio de ObraCtrl que aplicó el efecto (uno por tipo de línea).", obligatorio=False),
)
"""Las columnas de la hoja `lineas`, en el orden del archivo. Agregar solo al final."""

HOJAS: Final[dict[str, Hoja]] = {
    "lineas": Hoja(
        nombre="lineas",
        descripcion="Una fila por línea autorizada de una solicitud de cambio.",
        campos=CAMPOS_DE_LINEAS,
    ),
}
"""Registro de hojas del paquete. Punto de extensión de S4 (insumos y requisición)."""


def diccionario_de(hoja: str) -> list[dict[str, Any]]:
    """El diccionario de campos de una hoja, listo para escribirse en cualquier formato."""
    return [
        {
            "campo": c.nombre,
            "tipo": c.tipo,
            "obligatorio": "si" if c.obligatorio else "no",
            "valores": " | ".join(c.valores),
            "ejemplo": c.ejemplo,
            "descripcion": c.descripcion,
        }
        for c in HOJAS[hoja].campos
    ]


def folio_de_solicitud(numero: int) -> str:
    """`SC-000123`: el número es el de la solicitud, estable y único."""
    return f"SC-{numero:06d}"


_PAGA: Final[dict[str, str]] = {
    "error_de_ejecucion": "contratista",
    "necesario_para_ejecutar": "empresa",
    "omision_de_presupuesto": "empresa",
    "omision_de_proyecto": "empresa",
    "peticion_nueva_del_cliente": "cliente",
    "contrato_cambiado_sin_propagar": "cliente",
    "falta_de_insumos": "no_aplica",
    "temporalidad_o_clima": "depende_de_dano",
    "mejora_de_proyecto": "empresa",
}


def quien_paga_de_la_causa(causa: str | None) -> str:
    """Quién paga según la causa (D-559; la misma tabla que ve la pantalla de solicitudes).

    La mejora de proyecto la paga la empresa (D-559) y el error de ejecución el
    contratista que lo cometió. Una causa que no se conoce se deja vacía en vez
    de inventarla.
    """
    return _PAGA.get(causa or "", "")


def _decimal(valor: Any) -> str:
    """Decimal en texto con punto, sin exponente ni ceros de sobra."""
    if valor is None or valor == "":
        return ""
    d = Decimal(str(valor))
    texto = format(d.normalize(), "f")
    return "0" if texto in ("-0", "") else texto


def _fecha_hora(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=UTC)
    return valor.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor).strip()


def armar_fila(r: dict[str, Any]) -> dict[str, str]:
    """Una fila de la hoja `lineas` desde el registro que lee el repositorio.

    Todo es texto: igual en CSV, JSON y Excel, y el hash no depende del formato.
    El delta y el importe se calculan aquí, una sola vez.
    """
    tipo = _texto(r["tipo"])
    cantidad = Decimal(str(r["cantidad"]))
    if tipo == "extra_catalogo":
        if r.get("origen") == "plano" and r.get("cantidad_medida") is not None:
            anterior = cantidad - Decimal(str(r["cantidad_medida"]))
        elif r.get("cantidad_techo_anterior") is not None:
            anterior = Decimal(str(r["cantidad_techo_anterior"]))
        elif r.get("cant_base") is not None:
            anterior = Decimal(str(r["cant_base"]))
        else:
            anterior = Decimal(0)
    else:
        anterior = Decimal(0)
    delta = cantidad - anterior

    precio: Decimal | None
    if r.get("precio_autorizado") is not None:
        precio, fuente = Decimal(str(r["precio_autorizado"])), "autorizado_por_control"
    elif Decimal(str(r.get("precio_unitario") or 0)) > 0:
        precio, fuente = Decimal(str(r["precio_unitario"])), "estimado_del_residente"
    else:
        precio, fuente = None, "sin_precio"
    importe = delta * precio if precio is not None else None

    return {
        "folio_solicitud": folio_de_solicitud(int(r["folio"])),
        "numero_linea": str(int(r["orden"]) + 1),
        "id_linea": _texto(r["id"]),
        "id_solicitud": _texto(r["solicitud_id"]),
        "obra": _texto(r["obra_clave"]),
        "nivel": _texto(r.get("nivel_clave")),
        "etapa": _texto(r.get("etapa_clave")),
        "tipo_linea": tipo,
        "concepto_clave": _texto(r.get("concepto_clave")),
        "concepto_descripcion": _texto(r.get("concepto_descripcion")),
        "unidad": _texto(r.get("unidad_clave")),
        "cantidad_anterior": _decimal(anterior),
        "cantidad_autorizada": _decimal(cantidad),
        "cantidad_delta": _decimal(delta),
        "precio_unitario": _decimal(precio),
        "precio_fuente": fuente,
        "importe": _decimal(importe),
        "causa": _texto(r.get("causa")),
        "quien_paga": quien_paga_de_la_causa(r.get("causa")),
        "orden_cambio": _texto(r.get("orden_cambio")),
        "impacto": _texto(r.get("impacto")),
        "motivo": _texto(r.get("motivo")),
        "justificacion": _texto(r.get("justificacion")),
        "origen": _texto(r.get("origen")),
        "sustituye_a": _texto(r.get("sustituye_descripcion")),
        "estatus_solicitud": _texto(r["estatus_solicitud"]),
        "solicitado_por": _texto(r.get("solicitado_por_nombre")),
        "solicitado_en": _fecha_hora(r.get("solicitado_en")),
        "autorizado_por": _texto(r.get("autorizado_por_nombre")),
        "autorizado_en": _fecha_hora(r.get("autorizado_en")),
        "id_control_cambio": _texto(r.get("id_control_cambio")),
    }


def hash_del_contenido(hoja: str, filas: list[dict[str, str]]) -> str:
    """SHA-256 del contenido canónico: versión del esquema, nombres de campo y filas, en orden.

    No depende del formato del archivo ni de la hora en que se generó: dos
    entregas con las mismas filas tienen el mismo hash, que es lo que permite
    decir «esto ya se entregó».
    """
    campos = [c.nombre for c in HOJAS[hoja].campos]
    canon = {
        "esquema_version": ESQUEMA_VERSION,
        "hoja": hoja,
        "campos": campos,
        "filas": [[f.get(c, "") for c in campos] for f in filas],
    }
    cuerpo = json.dumps(canon, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(cuerpo.encode("utf-8")).hexdigest()


def exigir_rango(desde: date | None, hasta: date | None) -> None:
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorDeEntregaAlErp("`desde` no puede ser posterior a `hasta`.", campo="desde")
