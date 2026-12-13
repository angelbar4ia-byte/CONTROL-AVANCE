"""Aceptación por parte con resumen de diferencias (fase 4.1 del reordenamiento del Cuantificador; modelo D-659 §4).

**Medir no mueve el presupuesto.** Lo medido se compara contra lo presupuestado (`actividad.cant_base`) y cada PARTE (una etapa o un concepto independiente) se acepta por
separado al enviarla a presupuesto, con el resumen de diferencias a la vista: qué sube, qué baja y cuánto cambia el importe. Al aceptar, la cantidad medida de cada renglón de
la parte pasa a ser su cantidad base y queda registrada la aceptación (`parte_aceptacion`, 0179) con lo que cambió.

- **De dónde sale lo medido:** de `ConsultarCuantificacion.estado_de_obra`, la misma lectura que ve el usuario en «Medido contra la base»; la cantidad de cada actividad la decide
  `domain.cuantificacion.aportes.cantidad_de_la_actividad` (única regla de qué cantidad cuenta). Un renglón que nadie ha medido no cuenta como baja a cero.
- **«Comprobar» contra un prototipo compartido** (decisión del usuario, 2026-12-13): el árbol propio de la obra se crea en la primera aceptación que cambia una cantidad. Si la obra ya
  tiene partes asignadas no se clona (eso es control de cambio) y la parte se acepta igual, sobre las actividades de la obra.
- **Una parte asignada no se acepta:** cambiarla es control de cambio. El resto del flujo (autorizar, validar, programar) sigue igual.
- **La desviación con umbral al medir se conserva** (`_recalcular_nodo`): en una obra con árbol compartido el excedente sobre el umbral se sigue proponiendo, además de este resumen.

`AceptacionDeLasPartes.aceptar` NO confirma la transacción: la aceptación y el cambio de estado de la parte son una sola unidad (`CambiarEstadoDePartes`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.arbol_de_obra import ArbolDeObra
from obractrl.application.casos_uso.cuantificar import ConsultarCuantificacion
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.puertos.aceptacion import RepositorioAceptacion
from obractrl.application.puertos.partes import RepositorioPartes
from obractrl.domain.partes.diferencias import (
    LineaDeParte,
    ResumenDeParte,
    Sentido,
    resumir_parte,
)
from obractrl.domain.partes.estado import EstadoDeParte
from obractrl.domain.partes.parte import ActividadParaParte, agrupar_en_partes
from obractrl.domain.shared.diccionario import TipoNodoCuantificacion

__all__ = ["AceptacionDeLasPartes", "ConsultarAceptacionesDePartes", "ConsultarDiferenciasDePartes", "DiferenciasDeParte", "ResultadoDeAceptacion"]

_ESTADOS_QUE_ACEPTAN = (EstadoDeParte.CUANTIFICANDO,)


@dataclass(frozen=True, slots=True)
class DiferenciasDeParte:
    """El resumen de una parte con lo que hace falta para decidir si se acepta."""

    clave: str
    nombre: str
    estado: str
    resumen: ResumenDeParte
    aceptable: bool
    """Está en cuantificando: es el único paso desde el que se envía a presupuesto."""
    motivo: str | None
    arbol_propio: bool
    crearia_arbol_propio: bool
    """Aceptar hoy crearía el árbol propio de la obra (hay cambios y la obra aún usa el árbol compartido del prototipo)."""


@dataclass(frozen=True, slots=True)
class ResultadoDeAceptacion:
    clave: str
    aceptacion_id: UUID
    importe_antes: Decimal
    importe_despues: Decimal
    n_cambios: int
    arbol_propio_creado: bool = False
    renglones: tuple[dict[str, Any], ...] = field(default_factory=tuple)


class AceptacionDeLasPartes:
    def __init__(
        self,
        *,
        partes: RepositorioPartes,
        aceptacion: RepositorioAceptacion,
        cuantificacion: ConsultarCuantificacion,
        arbol: ArbolDeObra,
    ) -> None:
        self._partes = partes
        self._aceptacion = aceptacion
        self._cuantificacion = cuantificacion
        self._arbol = arbol

    async def _medidas(self, obra_id: UUID) -> dict[UUID, Decimal]:
        """`actividad → lo medido`, solo de lo que de verdad se midió."""
        nodos = await self._cuantificacion.estado_de_obra(obra_id)
        return {
            UUID(str(n.nodo_id)): n.cantidad_medida
            for n in nodos
            if n.tipo_nodo == TipoNodoCuantificacion.ACTIVIDAD.value and n.con_medida
        }

    async def _lineas_por_parte(self, obra_id: UUID) -> dict[str, list[LineaDeParte]]:
        medidas = await self._medidas(obra_id)
        por_parte: dict[str, list[LineaDeParte]] = {}
        for r in await self._aceptacion.renglones_de_la_obra(obra_id):
            actividad_id = UUID(str(r["id"]))
            por_parte.setdefault(str(r["clave"]), []).append(
                LineaDeParte(
                    actividad_id=actividad_id,
                    concepto_clave=r["concepto_clave"],
                    descripcion=str(r["descripcion"] or ""),
                    unidad=r["unidad"],
                    modo_cantidad=r["modo_cantidad"],
                    cant_base=Decimal(str(r["cant_base"])),
                    precio_unitario=Decimal(str(r["precio_unitario"] or 0)),
                    cant_medida=medidas.get(actividad_id),
                )
            )
        return por_parte

    async def resumir(self, obra_id: UUID, claves: Sequence[str] | None = None) -> list[DiferenciasDeParte]:
        """El resumen de diferencias de cada parte de la obra (o de las `claves`), en el orden de las partes."""
        arbol_propio = await self._aceptacion.arbol_propio(obra_id)
        if arbol_propio is None:
            raise ObraNoEncontrada(f"Obra {obra_id} no encontrada en tu alcance.")
        actividades = [
            ActividadParaParte(
                id=str(f["id"]),
                descripcion=f["descripcion"],
                avance_pct=Decimal(str(f["avance_pct"] or 0)),
                importe=Decimal(str(f["importe"] or 0)),
                etapa_id=str(f["etapa_id"]) if f["etapa_id"] else None,
                etapa_nombre=f["etapa_nombre"],
                nivel_clave=f["nivel_clave"],
                independiente=bool(f["independiente"]),
                fecha_inicio=f["fecha_inicio"],
            )
            for f in await self._partes.actividades_de_obra(obra_id)
        ]
        partes = agrupar_en_partes(actividades)
        estados = await self._partes.estados_de_obra(obra_id)
        lineas = await self._lineas_por_parte(obra_id)
        hay_asignadas = any(e == EstadoDeParte.ASIGNADA.value for e in estados.values())
        salida: list[DiferenciasDeParte] = []
        for p in partes:
            if claves is not None and p.clave not in claves:
                continue
            estado = EstadoDeParte(estados.get(p.clave, EstadoDeParte.CUANTIFICANDO.value))
            resumen = resumir_parte(p.clave, lineas.get(p.clave, ()))
            salida.append(
                DiferenciasDeParte(
                    clave=p.clave,
                    nombre=p.nombre,
                    estado=estado.value,
                    resumen=resumen,
                    aceptable=estado in _ESTADOS_QUE_ACEPTAN,
                    motivo=_motivo(estado),
                    arbol_propio=arbol_propio,
                    crearia_arbol_propio=resumen.n_cambios > 0 and not arbol_propio and not hay_asignadas,
                )
            )
        return salida

    async def aceptar(
        self, obra_id: UUID, claves: Sequence[str], *, usuario_id: UUID, rol: str, nota: str | None
    ) -> dict[str, ResultadoDeAceptacion]:
        """Acepta lo medido de cada parte: escribe las cantidades, registra la aceptación y, la primera vez que algo cambia en una obra con árbol compartido, crea su árbol propio.
        No confirma la transacción."""
        por_parte = await self._lineas_por_parte(obra_id)
        resumenes = {c: resumir_parte(c, por_parte.get(c, ())) for c in claves}
        creado_de: UUID | None = None
        if any(r.n_cambios > 0 for r in resumenes.values()) and not await self._aceptacion.arbol_propio(obra_id):
            creado_de = await self._arbol.asegurar_propio_al_aceptar(obra_id)
        salida: dict[str, ResultadoDeAceptacion] = {}
        for clave in claves:
            resumen = resumenes[clave]
            medidas = [x for x in por_parte.get(clave, ()) if x.cant_medida is not None]
            # Se escribe lo que cambia y, de lo medido que coincide, la marca de que ya se midió (lo estimado deja de serlo).
            for x in medidas:
                if x.sentido is not Sentido.IGUAL or x.modo_cantidad != "medida":
                    await self._aceptacion.aplicar_cantidad(x.actividad_id, x.cant_despues)
            lineas = [
                {
                    "actividad_id": x.actividad_id, "concepto_clave": x.concepto_clave, "descripcion": x.descripcion, "cant_antes": x.cant_base,
                    "cant_despues": x.cant_despues, "precio": x.precio_unitario, "delta_importe": x.delta_importe.quantize(Decimal("0.01")),
                }
                for x in resumen.lineas
            ]
            aceptacion_id = await self._aceptacion.registrar(
                obra_id=obra_id, clave=clave, usuario_id=usuario_id, rol=rol, nota=nota, importe_antes=resumen.importe_antes,
                importe_despues=resumen.importe_despues, arbol_clonado_de=creado_de, lineas=lineas,
            )
            salida[clave] = ResultadoDeAceptacion(
                clave=clave, aceptacion_id=aceptacion_id, importe_antes=resumen.importe_antes, importe_despues=resumen.importe_despues,
                n_cambios=resumen.n_cambios, arbol_propio_creado=creado_de is not None,
            )
            creado_de = None  # el árbol se crea una vez: lo dice la primera parte aceptada
        return salida


def _motivo(estado: EstadoDeParte) -> str | None:
    if estado is EstadoDeParte.CUANTIFICANDO:
        return None
    if estado is EstadoDeParte.ASIGNADA:
        return "La parte ya está asignada: cambiar su cantidad es control de cambio, no aceptación."
    return f"La parte ya se envió ({estado.value.replace('_', ' ')}): devuélvela a cuantificando para aceptar lo medido de nuevo."


class ConsultarDiferenciasDePartes:
    """`GET /obras/{id}/partes/diferencias`: lo que cambiaría en cada parte si se aceptara lo medido. Solo lee."""

    def __init__(self, *, aceptacion: AceptacionDeLasPartes) -> None:
        self._aceptacion = aceptacion

    async def ejecutar(self, obra_id: UUID, claves: Sequence[str] | None = None) -> list[DiferenciasDeParte]:
        return await self._aceptacion.resumir(obra_id, claves)


class ConsultarAceptacionesDePartes:
    """`GET /obras/{id}/partes/aceptaciones`: lo que cada aceptación cambió, aunque la cantidad vuelva a cambiar después."""

    def __init__(self, *, aceptacion: RepositorioAceptacion) -> None:
        self._aceptacion = aceptacion

    async def ejecutar(self, obra_id: UUID) -> list[dict[str, Any]]:
        if await self._aceptacion.arbol_propio(obra_id) is None:
            raise ObraNoEncontrada(f"Obra {obra_id} no encontrada en tu alcance.")
        return await self._aceptacion.historial(obra_id)
