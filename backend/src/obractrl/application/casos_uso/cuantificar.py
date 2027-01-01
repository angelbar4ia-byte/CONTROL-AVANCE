"""Casos de uso del cuantificador: `plano → medida → cantidad` (cerebro
MODELO.md §1b).

Spec §12.11 (la aplicación orquesta el dominio por puertos).

Tres casos de uso:

- `RegistrarTrazoConEnlaces` — alta de un trazo (WKT) y uno o más enlaces
  vigentes; por cada nodo que resulta, recalcula la cantidad total medida
  y la aplica según a qué mitad del NODO de cerebro apunta (ver abajo).
- `ReemplazarEnlace` — marca un enlace existente `vigente=false` y,
  opcionalmente, crea el reemplazo en la misma llamada; acción EXPLÍCITA y
  manual siempre (MODELO.md §1b: "depende de que quien traza reemplace el
  enlace a mano, nunca de un emparejamiento automático por cercanía
  espacial").
- `RegistrarNotaPlano` — alta simple, sin cantidad.

**El patrón que ninguno de los dos primeros rompe (no autocorrección):**

- `actividad_id` (obra con presupuesto ya congelado): la cantidad medida
  se COMPARA contra `actividad.cant_base`, nunca la reemplaza (mismo
  criterio que `adapters/repos/actividades_sql.py` ~línea 373, "no toca
  cant_base ni cant_ejecutada"). Si se desvía más allá del umbral
  (`domain.presupuesto.rendimiento.desviacion_de`), nace una `Desviacion`
  candidata con `causa=None` — el mismo mecanismo exacto que
  `domain.ingenieria.desviacion.generar_desviaciones_candidatas` ya usa
  para la ingeniería del lote, aplicado aquí a una medida en vez de a una
  reversión por destajo.
- `prototipo_nodo_id` (prototipo "diseño_nuevo" de un solo uso, el que
  `AplicadorIngenieriaLote._aplicar_diseno_nuevo` crea,
  `application/casos_uso/aplicar_carga.py`): ahí SÍ se sobreescribe
  `prototipo_nodo.cantidad` directo, con `modo_cantidad='medida'` — mismo
  mecanismo que esa clase ya usa para `modo_cantidad='cargada'`, reusando
  `RepositorioPrototipoNodo.actualizar_cantidad` sin tocarlo.

**Decisión de diseño no dada 100% explícita por el encargo — gobierno del
camino `prototipo_nodo`:** la política RLS de `prototipo_nodo` (migración
0012) exige `app.es_config()` —Control de obra o Super intendente— para
cualquier `UPDATE`, porque es una tabla de catálogo compartida por muchas
obras, no una tabla operativa de una sola obra. Cerebro dice "trazar:
Costos·Control·Residente·Supervisor" sin distinguir a qué nodo apunta el
trazo; aquí un Residente o Supervisor SÍ puede trazar y enlazar contra una
`actividad` (su obra), pero NO contra un `prototipo_nodo` —la base
rechazaría el `UPDATE` de cualquier forma—. En vez de dejar que eso falle
como un error de permisos opaco a medio camino (el trazo y el enlace ya
insertados, la reclasificación silenciosamente sin efecto), este módulo lo
valida ANTES de escribir nada y lo nombra con un error de dominio claro.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.capturar_avance import ActividadNoEncontrada
from obractrl.application.casos_uso.generar_obra_desde_prototipo import (
    ObraNoEncontrada,
)
from obractrl.application.puertos.circuitos_electricos import (
    RepositorioCircuitosElectricos,
)
from obractrl.application.puertos.cuantificacion import (
    RepositorioEnlacesCuantificacion,
    RepositorioMatrices,
    RepositorioMediciones,
    RepositorioNotasPlano,
    RepositorioPlanos,
    RepositorioTrazos,
)
from obractrl.application.puertos.repositorios import (
    RepositorioActividades,
    RepositorioDesviaciones,
    RepositorioPrototipoNodo,
    UnidadDeTrabajo,
)
from obractrl.domain.cuantificacion.aportes import (
    aporte_de_enlace,
    cantidad_de_la_actividad,
    total_de_enlaces,
)
from obractrl.domain.cuantificacion.carpinteria import (
    alto_de_cancel_de_acceso,
    cadena_intermedia_z_m,
)
from obractrl.domain.cuantificacion.castillos_por_nivel import area_por_tramos
from obractrl.domain.cuantificacion.circuitos_electricos import REGLAS
from obractrl.domain.cuantificacion.colocacion_de_plantilla import alto_de_castillo
from obractrl.domain.cuantificacion.conversion import (
    CAMPOS_POR_MODO,
    MODOS_POR_TIPO,
    altura_de_tramo,
    coincide_la_unidad,
    conversion_por_defecto,
    formula_en_texto,
    medida_natural,
    normalizar_conversion,
)
from obractrl.domain.cuantificacion.escala import escala_desde_referencia
from obractrl.domain.cuantificacion.matriz import NodoDeMatriz, ajuste_por_medicion
from obractrl.domain.cuantificacion.medicion import motivo_de_incompatibilidad
from obractrl.domain.cuantificacion.muro import (
    ParteDeAltura,
    altura_efectiva,
    factor_de_muro,
)
from obractrl.domain.cuantificacion.muro_plantilla import (
    admite_castillos_a_mano,
    clase_de_elemento,
    exigir_que_se_pueda_trazar,
)
from obractrl.domain.cuantificacion.muro_tipo import acabado_normalizado, tipo_valido
from obractrl.domain.cuantificacion.muro_ubicacion import (
    material_valido,
    ubicacion_resultante,
    ubicacion_valida,
    validar_partes_con_caras,
)
from obractrl.domain.cuantificacion.reglas import (
    EnlaceCuantificacion,
    ErrorDeCuantificacion,
)
from obractrl.domain.cuantificacion.vanos_en_tramo import (
    ErrorDeVano,
    posicion_a_la_mitad,
    posicion_desde_nodo,
    validar_vano,
)
from obractrl.domain.desviacion.desviacion import Desviacion
from obractrl.domain.presupuesto.rendimiento import UMBRAL_DESVIACION, desviacion_de
from obractrl.domain.shared.diccionario import (
    MedidaCuantificacion,
    Rol,
    TipoDesviacion,
    TipoNodoCuantificacion,
)

__all__ = [
    "AgregarHuecoATrazo",
    "CalibrarEscalaDePlano",
    "ComandoAgregarHueco",
    "ComandoAgregarVano",
    "ComandoCalibrarEscala",
    "ComandoEliminarTrazo",
    "ComandoFijarVistaDePlano",
    "ComandoReemplazarEnlace",
    "ComandoRegistrarNotaPlano",
    "ComandoRegistrarTrazo",
    "ComandoTransformarTrazos",
    "ConsultarCuantificacion",
    "ConversionDelEnlace",
    "EliminarTrazo",
    "EnlaceNoEncontrado",
    "ErrorDeCuantificacion",
    "EscalaCalibrada",
    "FijarVistaDePlano",
    "GestionarVanos",
    "GobiernoDeCuantificacionInvalido",
    "HuecoAgregado",
    "IntencionEnlace",
    "MatrizQueCuenta",
    "NodoCuantificado",
    "NotaPlanoRegistrada",
    "NuevoEnlace",
    "PlanoNoEncontrado",
    "QuitarHueco",
    "ReemplazarEnlace",
    "RegistrarNotaPlano",
    "RegistrarPlano",
    "RegistrarTrazoConEnlaces",
    "ResultadoDeRecalculo",
    "TransformarTrazos",
    "TrazoEliminado",
    "TrazoRegistrado",
    "TrazoTransformado",
    "TrazosEliminados",
    "VanoCambiado",
    "altura_del_muro",
    "area_de_muro",
]

RADIO_DE_UNION_M = Decimal("0.5")
"""A cuántos metros de un extremo se considera que otro muro se encuentra con él."""

_ROLES_QUE_TOCAN_PROTOTIPO = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE)
"""Quién puede enlazar contra un `prototipo_nodo` (ver docstring del
módulo): los mismos dos roles que `app.es_config()` ya exige para
escribir cualquier catálogo compartido (migración 0011/0012) — esta lista
no inventa un gobierno nuevo, solo lo hace explícito antes de que la base
lo rechace a medio camino."""


class GobiernoDeCuantificacionInvalido(ValueError):
    """Un rol sin permiso de catálogo intentó enlazar contra un
    `prototipo_nodo` (ver docstring del módulo, gobierno del camino
    `prototipo_nodo`)."""


class EnlaceNoEncontrado(LookupError):
    """El enlace a reemplazar no existe o salió del alcance (RLS)."""


class TrazoNoEncontrado(LookupError):
    """El trazo no existe o salió del alcance (RLS): indistinguibles a propósito
    (§12.4)."""


class PlanoSinEscala(ErrorDeCuantificacion):
    """Se intentó trazar una medida (línea o área) en un plano sin escala calibrada (decisión del usuario, 2026-11-22: no se
    traza sin escalar primero). Responde 422 con el motivo y la salida: calibrar la escala del plano."""


class MedicionNoEncontrada(LookupError):
    """La medición no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


class PlanoNoEncontrado(LookupError):
    """El plano no existe o salió del alcance (RLS): indistinguibles a
    propósito (§12.4)."""


@dataclass(frozen=True, slots=True)
class IntencionEnlace:
    """Un enlace querido por quien traza, antes de persistir — exactamente
    uno de `actividad_id`/`prototipo_nodo_id`, validado por
    `domain.cuantificacion.reglas.EnlaceCuantificacion` en cuanto el
    `trazo_id` existe."""

    medida: MedidaCuantificacion
    factor: Decimal
    actividad_id: UUID | None = None
    prototipo_nodo_id: UUID | None = None
    matriz_concepto_id: UUID | None = None
    """Si se mide una matriz interna de la actividad (nervaduras, trabes…) y no la actividad
    entera (D-583). Solo con `actividad_id`."""
    conversion: dict[str, Any] | None = None
    """Cómo cuenta el trazo para el concepto desde que se traza (D-633, D-638): con ella la medida es la natural del
    tipo de trazo y el factor 1; la cantidad la calcula la base. Solo con `actividad_id`."""


@dataclass(frozen=True, slots=True)
class ComandoRegistrarTrazo:
    plano_id: UUID
    version_plano: int
    capa: str | None
    fuente: str
    geometria_wkt: str
    autor_id: UUID
    rol: Rol
    enlaces: tuple[IntencionEnlace, ...] = ()
    grosor_m: Decimal | None = None
    """Grosor en metros de una **línea** (un muro): su área es largo × grosor (0086)."""
    alineacion: str | None = None
    """De qué lado del eje queda el cuerpo de la línea: centro, izquierda o derecha."""
    forma: dict[str, Any] | None = None
    """Plantilla con la que se estampó un **polígono** que nació de un punto con forma."""
    medicion_id: UUID | None = None
    """La medición a la que entra el trazo (0088): hereda los enlaces de su medición y de las que la contienen."""
    pendiente_pct: Decimal | None = None
    """Pendiente en % de una **línea** inclinada: su longitud real es la de la planta × √(1 + p²) (0087)."""
    muro_plantilla_id: UUID | None = None
    """La plantilla de muro (artefacto) con que se traza la línea: su altura base cuenta desde que el muro nace."""
    muro_nivel_id: UUID | None = None
    muro_etapa_id: UUID | None = None
    """El nivel y la etapa EXPLÍCITOS en que se mide el muro (0154); sin ellos se infieren del primer enlace y se avisa."""
    nivel_piso_techo_id: UUID | None = None
    """El nivel (altura de piso a techo, 0214) en que se traza el muro: da su altura cuando no hay losa dibujada encima ni alto a mano."""
    revestimiento_muro_id: UUID | None = None
    revestimiento_cara: str | None = None
    """Un revestimiento (D-645) nace ligado a su muro y a su cara en la MISMA transacción del trazo y sus enlaces (antes: POST y luego PUT)."""
    tramo: tuple[Any, Any] | None = None
    """Un TRAMO de la red de muros (fase 2.1): los dos extremos (`PuntoDeRed`: un nodo o un punto del plano). Con él la geometría es la de los nodos (la que venga en
    `geometria_wkt` se ignora), el grosor es obligatorio y el trazo nace como tramo en la MISMA transacción (con sus nodos y los recortes de sus vecinos)."""


@dataclass(frozen=True, slots=True)
class ComandoAgregarHueco:
    trazo_id: UUID
    geometria_wkt: str
    autor_id: UUID
    rol: Rol


@dataclass(frozen=True, slots=True)
class ComandoAgregarVano:
    trazo_id: UUID
    clave: str
    tipo: str
    ancho_m: Decimal
    alto_m: Decimal | None
    """Sin alto, el cancel de acceso toma el de la cadena intermedia del muro (2.30 m por defecto); los demás vanos lo piden."""
    antepecho_m: Decimal
    piezas: int
    posicion_m: Decimal | None
    autor_id: UUID
    rol: Rol
    lado_muro: int = 0
    elemento_ref: str | None = None
    """Un castillo a mano en un muro con plantilla de «muros y cadena»: la clave del castillo (K-1…) del catálogo que se siembra."""
    version_id: UUID | None = None
    """El tipo de vano del catálogo (P-1, V-2…) del que viene; sin él se busca por la clave."""
    concepto_id: UUID | None = None
    """El concepto por pieza propio de este vano: manda sobre el de su tipo."""
    jambas: bool | None = None
    """Castillos de jamba propios de este vano: nulo sigue al tipo."""
    artefacto: Mapping[str, Any] | None = None
    """El artefacto que se le pone (``artefacto_id``, ``tipo``, ``opciones``…); sin decirlo va el de su tipo."""
    sin_artefacto: bool = False


@dataclass(frozen=True, slots=True)
class VanoCambiado:
    vano_id: UUID
    recalculos: tuple[Any, ...]
    clave: str | None = None
    version_nueva: bool = False
    artefacto: str | None = None
    """El nombre del artefacto que se le puso al colocarlo."""
    aviso_de_artefacto: str | None = None
    """Por qué se colocó sin el artefacto de su tipo."""


@dataclass(frozen=True, slots=True)
class ComandoEliminarTrazo:
    trazo_id: UUID
    usuario_id: UUID
    rol: Rol


@dataclass(frozen=True, slots=True)
class ComandoTransformarTrazos:
    """Mover `(dx, dy)` o girar `grados` (positivo de +x hacia +y, en el sistema del plano)."""

    trazo_ids: tuple[UUID, ...]
    usuario_id: UUID
    rol: Rol
    dx: Decimal = Decimal(0)
    dy: Decimal = Decimal(0)
    grados: Decimal = Decimal(0)
    pivote: tuple[Decimal, Decimal] | None = None


@dataclass(frozen=True, slots=True)
class TrazoTransformado:
    trazo_id: UUID
    pivote: tuple[Decimal, Decimal] | None
    rehecho: bool = False
    """No se movió: es la línea de un recorrido que se rehizo desde su punto (y pudo dejar de existir)."""


@dataclass(frozen=True, slots=True)
class TrazoEliminado:
    trazo_id: UUID
    recalculos: tuple[ResultadoDeRecalculo, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class TrazosEliminados:
    eliminados: tuple[UUID, ...]
    con_su_mueble: tuple[UUID, ...] = ()
    recalculos: tuple[ResultadoDeRecalculo, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class HuecoAgregado:
    hueco_id: UUID
    recalculos: tuple[ResultadoDeRecalculo, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class ResultadoDeRecalculo:
    """Lo que `_recalcular_nodo` hizo con la cantidad total de un nodo —a
    lo sumo una de las dos, nunca las dos (ver docstring del módulo)."""

    cantidad_total: Decimal
    desviacion_id: UUID | None = None
    prototipo_nodo_actualizado: UUID | None = None


@dataclass(frozen=True, slots=True)
class TrazoRegistrado:
    trazo_id: UUID
    enlace_ids: tuple[UUID, ...]
    recalculos: tuple[ResultadoDeRecalculo, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class NuevoEnlace:
    """El reemplazo, cuando `ReemplazarEnlace` lo crea en la misma
    llamada. Apunta a un trazo YA registrado —nunca dibuja uno nuevo, eso
    es `RegistrarTrazoConEnlaces`— y hereda el nodo del enlace que
    reemplaza: reemplazar es sobre la MISMA instancia física (MODELO.md
    §1b), nunca una forma de mover la medida a otro nodo."""

    trazo_id: UUID
    medida: MedidaCuantificacion
    factor: Decimal
    conversion: dict[str, Any] | None = None
    """Cómo cuenta el trazo para el concepto (D-633): con ella el factor es 1 y la cantidad la calcula la base."""


@dataclass(frozen=True, slots=True)
class ComandoReemplazarEnlace:
    enlace_id: UUID
    rol: Rol
    nuevo: NuevoEnlace | None = None
    usuario_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ComandoRegistrarNotaPlano:
    plano_id: UUID
    version_plano: int
    ubicacion_wkt: str
    autor_id: UUID
    texto: str
    actividad_id: UUID | None = None
    tipo: str = "nota"
    """`nota`, `texto`, `flecha` o `llamada` (0087)."""
    destino_wkt: str | None = None
    """A dónde apunta una `flecha` o una `llamada`."""


@dataclass(frozen=True, slots=True)
class NotaPlanoRegistrada:
    nota_id: UUID


def _exigir_gobierno(rol: Rol, intenciones: tuple[IntencionEnlace, ...] | tuple[()]) -> None:
    apunta_a_prototipo = any(i.prototipo_nodo_id is not None for i in intenciones)
    if apunta_a_prototipo and rol not in _ROLES_QUE_TOCAN_PROTOTIPO:
        permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
        raise GobiernoDeCuantificacionInvalido(
            f"Enlazar contra un prototipo_nodo (camino 'diseño_nuevo') exige "
            f"{permitidos}: el rol {rol.value!r} no puede — "
            f"`prototipo_nodo` es un catálogo compartido y su UPDATE ya "
            f"exige ese mismo gobierno (migración 0011/0012)."
        )


def _desviacion_a_datos(d: Desviacion) -> dict[str, object]:
    return {
        "insumo_id": d.insumo_id,
        "concepto_id": d.concepto_id,
        "obra_id": d.obra_id,
        "tipo": str(d.tipo),
        "monto": d.monto,
        "cantidad_plan": d.cantidad_plan,
        "cantidad_real": d.cantidad_real,
        "precio_plan": d.precio_plan,
        "precio_real": d.precio_real,
        "detectada_en": d.detectada_en,
    }


async def _cantidad_de_la_actividad(
    matrices: RepositorioMatrices, actividad_id: UUID, total_de_los_enlaces: Decimal, *, hay_enlaces_vigentes: bool
) -> tuple[Decimal, bool]:
    """La cantidad que cuenta de una actividad y si de verdad se midió: lee su matriz que cuenta y lo que su concepto toma de un elemento, y deja la decisión a
    `domain.cuantificacion.aportes.cantidad_de_la_actividad`."""
    cuenta = await matrices.la_que_cuenta(actividad_id)
    propia = None
    if cuenta is None and not hay_enlaces_vigentes:
        propia = await matrices.de_si_misma(actividad_id)
    return cantidad_de_la_actividad(
        total_de_los_enlaces,
        hay_enlaces_vigentes=hay_enlaces_vigentes,
        hay_matriz_que_cuenta=cuenta is not None,
        de_la_matriz_que_cuenta=(Decimal(str(cuenta["cantidad"])) if cuenta is not None and cuenta["cantidad"] is not None else None),
        propia=propia,
    )


async def _recalcular_nodo(
    *,
    tipo_nodo: TipoNodoCuantificacion,
    actividad_id: UUID | None,
    prototipo_nodo_id: UUID | None,
    enlaces: RepositorioEnlacesCuantificacion,
    actividades: RepositorioActividades,
    prototipo_nodos: RepositorioPrototipoNodo,
    desviaciones: RepositorioDesviaciones,
    detectada_en: datetime,
    umbral: Decimal = UMBRAL_DESVIACION,
    matriz_concepto_id: UUID | None = None,
    matrices: RepositorioMatrices | None = None,
    proponer_desviacion: bool = True,
) -> ResultadoDeRecalculo:
    """Suma la cantidad vigente del nodo y aplica la consecuencia que le
    toca (ver docstring del módulo) — compartido por
    `RegistrarTrazoConEnlaces` y `ReemplazarEnlace` para no duplicar esta
    secuencia en los dos."""
    filas = await enlaces.enlaces_de_nodo(
        tipo_nodo=tipo_nodo.value,
        actividad_id=actividad_id,
        prototipo_nodo_id=prototipo_nodo_id,
        matriz_concepto_id=matriz_concepto_id,
    )
    # Los enlaces del nodo, como aportes de trazo simple o de medición: la suma es la misma función del dominio que usa toda la escritura de cantidades.
    aportes = tuple(
        aporte_de_enlace(
            medida_valor=Decimal(str(fila["medida_valor"])),
            factor=Decimal(str(fila["factor"])),
            vigente=bool(fila["vigente"]),
            trazo_id=fila.get("trazo_id"),
            asignacion_id=fila.get("asignacion_id"),
            actividad_id=actividad_id,
            matriz_concepto_id=matriz_concepto_id,
        )
        for fila in filas
    )
    cantidad_total = total_de_enlaces(aportes)

    if matriz_concepto_id is not None:
        # Una matriz interna de la actividad (nervaduras, trabes…, D-583): su cantidad es de esta
        # obra y no reescribe ni la cantidad de la actividad ni el catálogo. Se guarda derivada.
        if matrices is not None:
            # Sin ningún enlace vigente la matriz vuelve a estar sin medir (no «medida en cero»).
            await matrices.fijar_cantidad(
                actividad_id=actividad_id,  # type: ignore[arg-type]
                concepto_id=matriz_concepto_id,
                cantidad=cantidad_total if any(a.vigente for a in aportes) else None,
            )
            # Si es la matriz que cuenta para el concepto (D-636), la cantidad de la actividad se rehace con ella.
            cuenta = await matrices.la_que_cuenta(actividad_id)  # type: ignore[arg-type]
            if cuenta is not None and UUID(str(cuenta["concepto_id"])) == UUID(str(matriz_concepto_id)):
                de_la_actividad = await _recalcular_nodo(
                    tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD,
                    actividad_id=actividad_id,
                    prototipo_nodo_id=None,
                    enlaces=enlaces,
                    actividades=actividades,
                    prototipo_nodos=prototipo_nodos,
                    desviaciones=desviaciones,
                    detectada_en=detectada_en,
                    umbral=umbral,
                    matrices=matrices,
                    proponer_desviacion=proponer_desviacion,
                )
                return ResultadoDeRecalculo(
                    cantidad_total=cantidad_total,
                    desviacion_id=de_la_actividad.desviacion_id,
                )
        return ResultadoDeRecalculo(cantidad_total=cantidad_total)

    if tipo_nodo is TipoNodoCuantificacion.ACTIVIDAD and matrices is not None:
        # Con una matriz que cuenta (D-636) la actividad toma su cantidad, no la suma de sus trazos propios; sin trazos directos, el concepto puede tomar su cantidad de un
        # elemento colocado (D-639). La regla es una sola (`cantidad_de_la_actividad`), la misma con la que se lee el estado de cuantificación.
        cantidad_total, _ = await _cantidad_de_la_actividad(
            matrices, actividad_id, cantidad_total, hay_enlaces_vigentes=any(a.vigente for a in aportes)  # type: ignore[arg-type]
        )

    if tipo_nodo is TipoNodoCuantificacion.ACTIVIDAD:
        actividad = await actividades.obtener(actividad_id)  # type: ignore[arg-type]
        # Medir NO mueve el presupuesto (fase 4.1, D-659 §4): `cant_base` solo cambia cuando la parte se acepta al enviarla a presupuesto, con su resumen de diferencias
        # (`AceptacionDeLasPartes`). Aquí solo se compara, y solo en una obra que aún usa el árbol compartido del prototipo («Comprobar»): ahí la diferencia que pasa del
        # umbral se propone como desviación. En una obra con árbol propio (la que se genera o ya aceptó una parte) lo medido es el siguiente presupuesto y se ve en el resumen.
        if actividad is None or actividad.get("arbol_propio"):
            return ResultadoDeRecalculo(cantidad_total=cantidad_total)
        # Sin fila o sin concepto de catálogo (actividad extra-catálogo,
        # §5.1) no hay con qué construir una `Desviacion` válida —exige
        # `concepto_id`, §3.3 lo resuelve el borde— así que no se levanta
        # ningún error: simplemente no hay nada que proponer todavía.
        if actividad.get("concepto_id") is None:
            return ResultadoDeRecalculo(cantidad_total=cantidad_total)

        # Al borrar el último trazo del nodo la cantidad vuelve a «sin medir»: eso no es una
        # desviación de -100 %, es que ya no hay medida con qué comparar.
        if not proponer_desviacion:
            return ResultadoDeRecalculo(cantidad_total=cantidad_total)

        cant_base = Decimal(str(actividad["cant_base"]))
        precio = Decimal(str(actividad["precio_unitario"]))
        medida_desv = desviacion_de(
            importe_presupuestado=cant_base * precio,
            importe_ejecutado=cantidad_total * precio,
            umbral=umbral,
        )
        if not medida_desv.relevante:
            return ResultadoDeRecalculo(cantidad_total=cantidad_total)

        desviacion = Desviacion(
            insumo_id=None,
            concepto_id=str(actividad["concepto_id"]),
            obra_id=str(actividad["obra_id"]),
            tipo=TipoDesviacion.CONSUMO,
            monto=medida_desv.importe,
            cantidad_plan=cant_base,
            cantidad_real=cantidad_total,
            precio_plan=None,
            precio_real=None,
            detectada_en=detectada_en,
            causa=None,
        )
        desviacion_id = await desviaciones.crear(_desviacion_a_datos(desviacion))
        return ResultadoDeRecalculo(
            cantidad_total=cantidad_total, desviacion_id=desviacion_id
        )

    # prototipo_nodo: se sobreescribe directo (ver docstring del módulo).
    nodo = await prototipo_nodos.obtener(prototipo_nodo_id)  # type: ignore[arg-type]
    if nodo is None:
        return ResultadoDeRecalculo(cantidad_total=cantidad_total)

    actualizado = await prototipo_nodos.actualizar_cantidad(
        UUID(str(nodo["prototipo_id"])),
        parent_id=UUID(str(nodo["parent_id"])) if nodo.get("parent_id") else None,
        clave=str(nodo["clave"]),
        cantidad=cantidad_total,
        modo_cantidad="medida",
    )
    return ResultadoDeRecalculo(
        cantidad_total=cantidad_total,
        prototipo_nodo_actualizado=(
            UUID(str(nodo["id"])) if actualizado is not None else None
        ),
    )


#: Un nodo que hay que recalcular: (actividad, matriz).
NodoActividad = tuple[UUID, UUID | None]


async def aplicar_asignaciones_a_trazo(
    *,
    trazo_id: UUID,
    medicion_id: UUID,
    mediciones: RepositorioMediciones,
    enlaces: RepositorioEnlacesCuantificacion,
) -> set[NodoActividad]:
    """Crea los enlaces que le tocan a un trazo por estar en una medición: los de ella y los de las
    que la contienen. No repite un enlace que el trazo ya tiene. Devuelve los nodos que tocó."""
    tocados: set[NodoActividad] = set()
    asignaciones = await mediciones.asignaciones_de(await mediciones.con_ancestros(medicion_id))
    for a in asignaciones:
        if await mediciones.enlace_vigente_equivalente(
            trazo_id=trazo_id,
            actividad_id=a["actividad_id"],
            matriz_concepto_id=a["matriz_concepto_id"],
            medida=a["medida"],
        ):
            continue
        validado = EnlaceCuantificacion(
            trazo_id=str(trazo_id),
            actividad_id=str(a["actividad_id"]),
            prototipo_nodo_id=None,
            medida=MedidaCuantificacion(a["medida"]),
            factor=Decimal(str(a["factor"])),
            matriz_concepto_id=str(a["matriz_concepto_id"]) if a["matriz_concepto_id"] else None,
            derivado=bool(a.get("usa_peso")),
        )
        await enlaces.crear(
            trazo_id=trazo_id,
            actividad_id=a["actividad_id"],
            prototipo_nodo_id=None,
            matriz_concepto_id=a["matriz_concepto_id"],
            medida=validado.medida.value,
            factor=validado.factor,
            asignacion_id=a["id"],
        )
        tocados.add((a["actividad_id"], a["matriz_concepto_id"]))
    return tocados


async def conversion_con_altura_base(
    enlaces: Any, tramos_de_zona: Callable[[UUID], Awaitable[list[dict[str, Any]] | None]] | None, trazo_id: UUID, tipo: str, conversion: dict[str, Any]
) -> dict[str, Any]:
    """Una conversión NUEVA de una línea que mide por altura y no trae la suya (ni partes) nace con la altura de la zona de losa
    bajo la que cae (zonas de losa 1.1); si cruza varias zonas, con sus tramos lógicos (`conversion.tramos`); sin zona, con la
    altura base (la de la plantilla de su trazo y, sin ella, la de la herramienta, 3.00 m; NUNCA el driver `altura_estandar`), no con los 2.6 m de antes. Solo vale para lo que nace aquí: lo ya
    guardado conserva la suya (Q1) y `app.cantidad_conversion` sigue respaldando con 2.6 m las conversiones viejas sin `alt`."""
    if tipo not in ("muro", "linea") or conversion.get("modo") not in ("area", "vol"):
        return conversion
    if conversion.get("partes") or conversion.get("alt") not in (None, "") or conversion.get("tramos"):
        return conversion
    tramos = await tramos_de_zona(trazo_id) if tramos_de_zona is not None else None
    if tramos:
        if len(tramos) == 1 and "alt_fin" not in tramos[0]:
            t = tramos[0]
            return {**conversion, "partes": t["partes"]} if "partes" in t else {**conversion, "alt": t["alt"]}
        altura = max(altura_de_tramo(t) for t in tramos)
        return {**conversion, "alt": altura, "tramos": tramos}
    return {**conversion, "alt": float(await enlaces.altura_base_de_trazo(trazo_id))}


class RegistrarTrazoConEnlaces:
    """Alta de un trazo (WKT) con uno o más enlaces vigentes (MODELO.md
    §1b: "un trazo, varios enlaces")."""

    def __init__(
        self,
        *,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        planos: RepositorioPlanos,
        matrices: RepositorioMatrices | None = None,
        mediciones: RepositorioMediciones | None = None,
        tramos_de_zona: Callable[[UUID], Awaitable[list[dict[str, Any]] | None]] | None = None,
        mamposteria: Any | None = None,
        tomas: Any | None = None,
        red: Any | None = None,
    ) -> None:
        # Un muro con plantilla: el artefacto enlaza su mampostería (F2) y se rehacen las tomas de la obra (F3).
        self._mamposteria = mamposteria
        self._tomas = tomas
        # La red de muros por nodos (fase 2.1): con ella un trazo puede nacer como tramo que comparte nodos.
        self._red = red
        self._planos = planos
        self._trazos = trazos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        self._mediciones = mediciones
        self._tramos_de_zona = tramos_de_zona

    async def _exigir_escala(self, cmd: ComandoRegistrarTrazo, tipo: str) -> None:
        """No se traza sin escalar primero: una línea o un área en un plano sin calibrar miden unidades de plano, no metros.

        Solo el **conteo de piezas** (un punto) no depende de la escala —cuenta, no mide— y se permite siempre. Una forma estampada llega
        como polígono (en metros) y sí la necesita. Los trazos que ya existen en un plano sin escala no se tocan."""
        if tipo == "ST_Point":
            return
        plano = await self._planos.obtener(cmd.plano_id)
        if plano is not None and plano.get("escala_m_por_unidad") is None:
            raise PlanoSinEscala(
                "Este plano no tiene escala calibrada: calibra la escala (dos puntos de una distancia conocida) antes de trazar. "
                "Solo el conteo de piezas se puede marcar sin escala."
            )

    async def _con_altura_base(self, trazo_id: UUID, tipo: str, conversion: dict[str, Any]) -> dict[str, Any]:
        """Ver `conversion_con_altura_base`: la conversión nueva de un muro nace con su altura de zona, de artefacto o de herramienta."""
        return await conversion_con_altura_base(self._enlaces, self._tramos_de_zona, trazo_id, tipo, conversion)

    async def _exigir_muro_del_revestimiento(self, cmd: ComandoRegistrarTrazo, tipo: str) -> None:
        """Las mismas reglas de `ligar_revestimiento`, ANTES de abrir la transacción: el revestimiento es una línea, su muro es otra línea del
        mismo plano y no es, a su vez, un revestimiento. Si algo no vale, el trazo no nace."""
        if cmd.revestimiento_cara not in ("interior", "fachada"):
            raise ErrorDeCuantificacion("La cara del revestimiento es interior o fachada.")
        if tipo != "ST_LineString":
            raise ErrorDeCuantificacion("El revestimiento y su muro son líneas.")
        muro_id = cmd.revestimiento_muro_id
        assert muro_id is not None
        muro = await self._trazos.revestimiento_de_trazo(muro_id)
        if muro["plano_id"] is None or await self._trazos.obtener(muro_id) is None:
            raise TrazoNoEncontrado(f"El muro {muro_id} no existe o no está en tu alcance.")
        if muro["plano_id"] != cmd.plano_id:
            raise ErrorDeCuantificacion("El revestimiento y su muro deben estar en el mismo plano.")
        if not await self._trazos.es_linea(muro_id):
            raise ErrorDeCuantificacion("El revestimiento y su muro son líneas.")
        if muro["muro_id"] is not None:
            raise ErrorDeCuantificacion("Un revestimiento no puede ser el muro de otro revestimiento.")

    async def ejecutar(
        self, cmd: ComandoRegistrarTrazo, *, detectada_en: datetime
    ) -> TrazoRegistrado:
        _exigir_gobierno(cmd.rol, cmd.enlaces)

        plan_de_tramo = None
        if cmd.tramo is not None:
            if self._red is None:
                raise ErrorDeCuantificacion("La red de muros no está disponible.")
            if cmd.medicion_id is not None or cmd.forma is not None or cmd.pendiente_pct is not None or cmd.revestimiento_muro_id is not None:
                raise ErrorDeCuantificacion("Un tramo de muro no lleva medición, forma, pendiente ni es revestimiento.")
            # Los extremos se resuelven ANTES de abrir la transacción (solo lectura): un nodo existente, el más cercano a menos de 5 cm o uno nuevo. La geometría del tramo
            # es la de sus nodos y el alta del tramo valida el grosor, el largo mínimo y que no se repita.
            plan_de_tramo = await self._red.preparar_tramo(cmd.plano_id, cmd.version_plano, cmd.tramo[0], cmd.tramo[1], cmd.grosor_m)
            cmd = replace(cmd, geometria_wkt=plan_de_tramo.geometria_wkt, alineacion=cmd.alineacion or "centro")

        # Antes de abrir la transacción: una geometría inválida se rechaza con un
        # motivo legible, no se acepta para medir cero ni revienta como un 500.
        motivo = await self._trazos.motivo_de_geometria_invalida(cmd.geometria_wkt)
        if motivo is not None:
            raise ErrorDeCuantificacion(f"El trazo no se puede medir. {motivo}")

        # El grosor es de una línea y la forma de un polígono: en otra geometría no
        # significan nada y se rechazan en vez de guardarse callados.
        tipo = await self._trazos.tipo_de_geometria(cmd.geometria_wkt)
        await self._exigir_escala(cmd, tipo)
        if (cmd.grosor_m is not None or cmd.alineacion is not None) and tipo != "ST_LineString":
            raise ErrorDeCuantificacion("El grosor y la alineación son de una línea (un muro).")
        if (cmd.grosor_m is None) != (cmd.alineacion is None):
            raise ErrorDeCuantificacion("El grosor y la alineación van juntos.")
        if cmd.forma is not None and tipo != "ST_Polygon":
            raise ErrorDeCuantificacion("La forma es de un trazo cerrado (un polígono).")
        if cmd.pendiente_pct is not None:
            if tipo != "ST_LineString":
                raise ErrorDeCuantificacion("La pendiente es de una línea (un tramo inclinado).")
            if cmd.pendiente_pct <= 0:
                raise ErrorDeCuantificacion("La pendiente debe ser mayor que cero.")
        if cmd.muro_plantilla_id is not None and tipo != "ST_LineString":
            raise ErrorDeCuantificacion("La plantilla de muro es de una línea (un muro).")
        if cmd.muro_plantilla_id is not None:
            # Solo se traza lo autorizado (D-661): se revisa antes de escribir nada.
            versiones = await self._trazos.versiones_de_la_plantilla(cmd.muro_plantilla_id)
            if not versiones:
                raise ErrorDeCuantificacion("La plantilla de muro no existe o está fuera de tu alcance.")
            exigir_que_se_pueda_trazar(cmd.muro_plantilla_id, versiones)
        if cmd.revestimiento_muro_id is not None:
            await self._exigir_muro_del_revestimiento(cmd, tipo)
        if cmd.medicion_id is not None:
            if self._mediciones is None:
                raise ErrorDeCuantificacion("Las mediciones no están disponibles.")
            medicion = await self._mediciones.obtener(cmd.medicion_id)
            if medicion is None:
                raise MedicionNoEncontrada(f"La medición {cmd.medicion_id} no existe o está fuera de tu alcance.")
            if medicion["plano_id"] != cmd.plano_id:
                raise ErrorDeCuantificacion("La medición es de otro plano.")
            motivo_medicion = motivo_de_incompatibilidad(medicion["tipo"], tipo, cmd.forma is not None)
            if motivo_medicion is not None:
                raise ErrorDeCuantificacion(motivo_medicion)

        async with self._uow:
            trazo_id = await self._trazos.crear(
                plano_id=cmd.plano_id,
                version_plano=cmd.version_plano,
                capa=cmd.capa,
                geometria_wkt=cmd.geometria_wkt,
                fuente=cmd.fuente,
                autor_id=cmd.autor_id,
                grosor_m=cmd.grosor_m,
                alineacion=cmd.alineacion,
                forma=cmd.forma,
                pendiente_pct=cmd.pendiente_pct,
            )
            vecinos: list[UUID] = []
            if cmd.muro_plantilla_id is not None:
                # La altura base del artefacto cuenta desde que el muro nace (cadena: trazo > zona > artefacto > herramienta). Y va ANTES de dar de alta el tramo: los castillos de
                # la red salen del artefacto del muro (su tipo y su separación) y se rehacen al nacer el tramo.
                await self._trazos.fijar_plantilla_del_trazo(trazo_id, cmd.muro_plantilla_id)
            if cmd.nivel_piso_techo_id is not None:
                # El nivel elegido va ANTES de medir y de dar de alta el tramo: su altura es la base con que nace la conversión (alto a mano > losa dibujada > nivel elegido > planta > artefacto > herramienta).
                await self._trazos.fijar_nivel_piso_techo(trazo_id, cmd.nivel_piso_techo_id)
            if plan_de_tramo is not None:
                # El tramo y sus nodos nacen con el trazo; los recortes se escriben ANTES de medir (la cantidad se lee de la base).
                vecinos = await self._red.dar_de_alta(trazo_id, plan_de_tramo)
                await self._red.exigir_gobierno_de_vecinos(vecinos, cmd.rol)
            if (cmd.muro_nivel_id is not None or cmd.muro_etapa_id is not None) and self._mamposteria is not None:
                await self._mamposteria.fijar_contexto(trazo_id, nivel_id=cmd.muro_nivel_id, etapa_id=cmd.muro_etapa_id)
            if cmd.revestimiento_muro_id is not None:
                await self._trazos.ligar_revestimiento(trazo_id=trazo_id, muro_id=cmd.revestimiento_muro_id, cara=cmd.revestimiento_cara)

            enlace_ids: list[UUID] = []
            nodos_tocados: dict[
                tuple[TipoNodoCuantificacion, UUID | None, UUID | None, UUID | None], None
            ] = {}
            for intencion in cmd.enlaces:
                # Valida exclusividad de nodo, factor positivo y la
                # coherencia de conteo ANTES de escribir — mismo criterio
                # que el resto del repo (§12.11: el dominio decide, el
                # repo solo ejecuta).
                if intencion.matriz_concepto_id is not None and self._matrices is not None:
                    arbol = await self._matrices.arbol_de_actividad(intencion.actividad_id)  # type: ignore[arg-type]
                    if arbol is None or intencion.matriz_concepto_id not in {
                        m["concepto_id"] for m in arbol["matrices"]
                    }:
                        raise ErrorDeCuantificacion(
                            "Esa no es una matriz interna del concepto de la actividad: solo se "
                            "miden las que su receta contiene (D-583)."
                        )
                validado = EnlaceCuantificacion(
                    trazo_id=str(trazo_id),
                    actividad_id=(
                        str(intencion.actividad_id) if intencion.actividad_id else None
                    ),
                    prototipo_nodo_id=(
                        str(intencion.prototipo_nodo_id)
                        if intencion.prototipo_nodo_id
                        else None
                    ),
                    medida=intencion.medida,
                    factor=intencion.factor,
                    matriz_concepto_id=(
                        str(intencion.matriz_concepto_id) if intencion.matriz_concepto_id else None
                    ),
                )
                conversion = None
                medida_guardada, factor_guardado = validado.medida.value, validado.factor
                if intencion.conversion is not None:
                    if intencion.actividad_id is None:
                        raise ErrorDeCuantificacion("La conversión se fija sobre el enlace a un concepto.")
                    tipo = str((await self._enlaces.calcular_conversion(trazo_id, {"modo": "largo"}))["tipo"])
                    conversion = normalizar_conversion(
                        tipo, await self._con_altura_base(trazo_id, tipo, intencion.conversion)
                    )
                    medida_guardada, factor_guardado = medida_natural(tipo), Decimal(1)
                enlace_id = await self._enlaces.crear(
                    trazo_id=trazo_id,
                    actividad_id=intencion.actividad_id,
                    prototipo_nodo_id=intencion.prototipo_nodo_id,
                    matriz_concepto_id=intencion.matriz_concepto_id,
                    medida=medida_guardada,
                    factor=factor_guardado,
                    **({"conversion": conversion} if conversion is not None else {}),
                )
                enlace_ids.append(enlace_id)
                nodos_tocados[
                    (
                        validado.tipo_nodo,
                        intencion.actividad_id,
                        intencion.prototipo_nodo_id,
                        intencion.matriz_concepto_id,
                    )
                ] = None

            if cmd.muro_plantilla_id is not None and self._mamposteria is not None and not cmd.enlaces and cmd.medicion_id is None:
                # Un muro con plantilla y sin actividad elegida: el artefacto enlaza su mampostería por material y nivel, en medida Eje (F2).
                await self._mamposteria.asegurar(trazo_id, detectada_en=detectada_en)
            obra_sincronizada: UUID | None = None
            if (cmd.muro_plantilla_id is not None or cmd.tramo is not None or cmd.revestimiento_muro_id is not None) and self._tomas is not None:
                # Registrar un muro con plantilla, o un tramo de la red (sin artefacto lleva los castillos de la hoja), cambia lo que toman sus castillos y cadenas:
                # se rehace dentro de la transacción (F3). Un revestimiento quita a su muro el acabado de esa cara.
                obra_sincronizada = await self._tomas.del_trazo_si_aplica(trazo_id)
            if vecinos:
                # El tramo recortó (o dejó de recortar) a sus vecinos: lo que ellos miden cambió y se recalcula con la misma función de aportes.
                for clave in await self._red.nodos_de_cuantificacion(vecinos):
                    nodos_tocados[clave] = None
                if self._tomas is not None:
                    plano = await self._planos.obtener(cmd.plano_id)
                    # Una sola vez por acción: si la plantilla ya rehízo la obra, los vecinos no la repiten (nada cambió entre las dos).
                    if plano is not None and UUID(str(plano["obra_id"])) != obra_sincronizada:
                        await self._tomas.de_la_obra(UUID(str(plano["obra_id"])))

            if cmd.medicion_id is not None and self._mediciones is not None:
                await self._mediciones.poner_trazo(trazo_id, cmd.medicion_id)
                for actividad_id, matriz_id in await aplicar_asignaciones_a_trazo(
                    trazo_id=trazo_id,
                    medicion_id=cmd.medicion_id,
                    mediciones=self._mediciones,
                    enlaces=self._enlaces,
                ):
                    nodos_tocados[(TipoNodoCuantificacion.ACTIVIDAD, actividad_id, None, matriz_id)] = None

            recalculos = tuple(
                [
                    await _recalcular_nodo(
                        tipo_nodo=tipo_nodo,
                        actividad_id=actividad_id,
                        prototipo_nodo_id=prototipo_nodo_id,
                        matriz_concepto_id=matriz_concepto_id,
                        enlaces=self._enlaces,
                        actividades=self._actividades,
                        prototipo_nodos=self._prototipo_nodos,
                        desviaciones=self._desviaciones,
                        detectada_en=detectada_en,
                        matrices=self._matrices,
                    )
                    for (
                        tipo_nodo,
                        actividad_id,
                        prototipo_nodo_id,
                        matriz_concepto_id,
                    ) in nodos_tocados
                ]
            )

            await self._uow.commit()

        return TrazoRegistrado(
            trazo_id=trazo_id, enlace_ids=tuple(enlace_ids), recalculos=recalculos
        )


class ReemplazarEnlace:
    """Marca un enlace `vigente=false` y, opcionalmente, crea el
    reemplazo vigente en la misma llamada (MODELO.md §1b): acción
    EXPLÍCITA y manual, nunca un emparejamiento automático por cercanía
    espacial."""

    def __init__(
        self,
        *,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
        tomas: Any | None = None,
    ) -> None:
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        # Reemplazar un enlace (aplicar una conversión o altura, cambiar de nivel) cambia lo que un muro con plantilla toma: se rehace (F3).
        self._tomas = tomas

    async def ejecutar(
        self, cmd: ComandoReemplazarEnlace, *, detectada_en: datetime
    ) -> ResultadoDeRecalculo:
        anterior = await self._enlaces.obtener(cmd.enlace_id)
        if anterior is None:
            raise EnlaceNoEncontrado(
                f"El enlace {cmd.enlace_id} no existe o está fuera de tu alcance."
            )

        tipo_nodo = TipoNodoCuantificacion(str(anterior["tipo_nodo"]))
        actividad_id = anterior["actividad_id"]
        prototipo_nodo_id = anterior["prototipo_nodo_id"]
        matriz_concepto_id = anterior.get("matriz_concepto_id")

        if (
            tipo_nodo is TipoNodoCuantificacion.PROTOTIPO_NODO
            and cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO
        ):
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Reemplazar un enlace de prototipo_nodo exige {permitidos}: "
                f"el rol {cmd.rol.value!r} no puede."
            )

        async with self._uow:
            await self._enlaces.marcar_no_vigente(cmd.enlace_id)

            if cmd.nuevo is not None:
                # Valida factor/medida del reemplazo — el nodo lo hereda
                # del enlace anterior, nunca lo re-declara (ver docstring
                # de `NuevoEnlace`).
                EnlaceCuantificacion(
                    trazo_id=str(cmd.nuevo.trazo_id),
                    actividad_id=str(actividad_id) if actividad_id else None,
                    prototipo_nodo_id=(
                        str(prototipo_nodo_id) if prototipo_nodo_id else None
                    ),
                    medida=cmd.nuevo.medida,
                    factor=cmd.nuevo.factor,
                    matriz_concepto_id=str(matriz_concepto_id) if matriz_concepto_id else None,
                )
                await self._enlaces.crear(
                    trazo_id=cmd.nuevo.trazo_id,
                    actividad_id=actividad_id,
                    prototipo_nodo_id=prototipo_nodo_id,
                    matriz_concepto_id=matriz_concepto_id,
                    medida=cmd.nuevo.medida.value,
                    factor=cmd.nuevo.factor,
                    **({"conversion": cmd.nuevo.conversion} if cmd.nuevo.conversion is not None else {}),
                )

            resultado = await _recalcular_nodo(
                tipo_nodo=tipo_nodo,
                actividad_id=actividad_id,
                prototipo_nodo_id=prototipo_nodo_id,
                matriz_concepto_id=matriz_concepto_id,
                enlaces=self._enlaces,
                actividades=self._actividades,
                prototipo_nodos=self._prototipo_nodos,
                desviaciones=self._desviaciones,
                detectada_en=detectada_en,
                matrices=self._matrices,
            )
            if self._tomas is not None and anterior.get("trazo_id") is not None:
                await self._tomas.del_trazo_si_aplica(UUID(str(anterior["trazo_id"])))

            await self._uow.commit()

        return resultado


@dataclass(frozen=True, slots=True)
class ComandoTraerTrazo:
    trazo_id: UUID
    plano_destino_id: UUID
    usuario_id: UUID
    rol: Rol
    dx: Decimal = Decimal(0)
    dy: Decimal = Decimal(0)
    """Cuánto se corre el trazo al pasarlo (unidades de plano): el alineado de una versión con otra."""


@dataclass(frozen=True, slots=True)
class TrazoTraido:
    trazo_id: UUID
    enlace_ids: tuple[UUID, ...]
    huecos: int
    recalculos: tuple[ResultadoDeRecalculo, ...] = field(default_factory=tuple)
    comparacion: tuple[tuple[str, Decimal, Decimal], ...] = ()
    """Por cada medida que el trazo alimenta: (medida, antes, después). Si difiere, se revisa a mano (D-113)."""


class TraerTrazoAOtraVersion:
    """Pasa un trazo de una versión anterior del plano a la versión nueva (empalme de versiones).

    Es la acción **explícita y manual** de siempre (MODELO.md §1b, «Si el plano cambia»): nunca se
    empareja solo por cercanía. El trazo se repite en la versión nueva —corrido lo que se diga, con
    sus huecos y sus enlaces vigentes— y los enlaces del trazo viejo dejan de ser vigentes (el trazo y
    sus enlaces se quedan como evidencia), de modo que **lo medido no se cuenta dos veces**. No se
    traen las pertenencias a una medición: la capa sombra es de cada plano.
    """

    def __init__(
        self,
        *,
        trazos: RepositorioTrazos,
        planos: RepositorioPlanos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
    ) -> None:
        self._trazos = trazos
        self._planos = planos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices

    async def ejecutar(self, cmd: ComandoTraerTrazo, *, detectada_en: datetime) -> TrazoTraido:
        origen = await self._trazos.para_traer(cmd.trazo_id)
        if origen is None:
            raise TrazoNoEncontrado(f"El trazo {cmd.trazo_id} no existe o está fuera de tu alcance.")
        if origen["hueco_de"] is not None:
            raise ErrorDeCuantificacion("Un hueco viaja con su trazo: trae el trazo, no el hueco.")
        plano_origen = await self._planos.obtener(origen["plano_id"])
        destino = await self._planos.obtener(cmd.plano_destino_id)
        if plano_origen is None or destino is None:
            raise PlanoNoEncontrado("El plano no existe o está fuera de tu alcance.")
        if plano_origen["obra_id"] != destino["obra_id"] or plano_origen["nombre"] != destino["nombre"]:
            raise ErrorDeCuantificacion("Solo se trae de una versión a otra del mismo plano de la obra.")
        if int(destino["version"]) <= int(plano_origen["version"]):
            raise ErrorDeCuantificacion("Se trae de una versión anterior a una más nueva, no al revés.")

        vigentes = await self._enlaces.vigentes_de_trazo(cmd.trazo_id)
        intenciones = tuple(
            IntencionEnlace(
                medida=MedidaCuantificacion(str(e["medida"])),
                factor=Decimal(str(e["factor"])),
                actividad_id=e["actividad_id"],
                prototipo_nodo_id=e["prototipo_nodo_id"],
                matriz_concepto_id=e["matriz_concepto_id"],
            )
            for e in vigentes
        )
        _exigir_gobierno(cmd.rol, intenciones)

        geometria = await self._trazos.trasladar(origen["geometria_wkt"], cmd.dx, cmd.dy)
        huecos = [await self._trazos.trasladar(h, cmd.dx, cmd.dy) for h in await self._trazos.huecos_de(cmd.trazo_id)]

        async with self._uow:
            nuevo_id = await self._trazos.crear(
                plano_id=cmd.plano_destino_id,
                version_plano=int(destino["version"]),
                capa=origen["capa"],
                geometria_wkt=geometria,
                fuente=str(origen["fuente"]),
                autor_id=cmd.usuario_id,
                grosor_m=origen["grosor_m"],
                alineacion=origen["alineacion"],
                forma=origen["forma"],
                pendiente_pct=origen["pendiente_pct"],
            )
            for hueco in huecos:
                await self._trazos.crear_hueco(trazo_id=nuevo_id, geometria_wkt=hueco, autor_id=cmd.usuario_id)

            enlace_ids: list[UUID] = []
            nodos: dict[tuple[TipoNodoCuantificacion, UUID | None, UUID | None, UUID | None], None] = {}
            for viejo, intencion in zip(vigentes, intenciones, strict=True):
                validado = EnlaceCuantificacion(
                    trazo_id=str(nuevo_id),
                    actividad_id=str(intencion.actividad_id) if intencion.actividad_id else None,
                    prototipo_nodo_id=str(intencion.prototipo_nodo_id) if intencion.prototipo_nodo_id else None,
                    medida=intencion.medida,
                    factor=intencion.factor,
                    matriz_concepto_id=str(intencion.matriz_concepto_id) if intencion.matriz_concepto_id else None,
                )
                enlace_ids.append(
                    await self._enlaces.crear(
                        trazo_id=nuevo_id,
                        actividad_id=intencion.actividad_id,
                        prototipo_nodo_id=intencion.prototipo_nodo_id,
                        matriz_concepto_id=intencion.matriz_concepto_id,
                        medida=validado.medida.value,
                        factor=validado.factor,
                    )
                )
                await self._enlaces.marcar_no_vigente(viejo["id"])
                nodos[
                    (validado.tipo_nodo, intencion.actividad_id, intencion.prototipo_nodo_id, intencion.matriz_concepto_id)
                ] = None

            # D-113: lo retrazado se compara con lo anterior; las medidas se leen del servidor, ya con huecos y vanos.
            nuevos = await self._enlaces.vigentes_de_trazo(nuevo_id)
            comparacion = tuple(
                (str(viejo["medida"]), Decimal(str(viejo.get("medida_valor") or 0)), Decimal(str(nuevo.get("medida_valor") or 0)))
                for viejo, nuevo in zip(vigentes, nuevos, strict=False)
            )
            recalculos = tuple(
                [
                    await _recalcular_nodo(
                        tipo_nodo=tipo_nodo,
                        actividad_id=actividad_id,
                        prototipo_nodo_id=prototipo_nodo_id,
                        matriz_concepto_id=matriz_concepto_id,
                        enlaces=self._enlaces,
                        actividades=self._actividades,
                        prototipo_nodos=self._prototipo_nodos,
                        desviaciones=self._desviaciones,
                        detectada_en=detectada_en,
                        matrices=self._matrices,
                    )
                    for (tipo_nodo, actividad_id, prototipo_nodo_id, matriz_concepto_id) in nodos
                ]
            )
            await self._uow.commit()

        return TrazoTraido(
            trazo_id=nuevo_id,
            enlace_ids=tuple(enlace_ids),
            huecos=len(huecos),
            recalculos=recalculos,
            comparacion=comparacion,
        )


@dataclass(frozen=True, slots=True)
class ComandoCalibrarEscala:
    plano_id: UUID
    punto_a: tuple[float, float]
    punto_b: tuple[float, float]
    distancia_m: Decimal
    usuario_id: UUID
    rol: Rol


@dataclass(frozen=True, slots=True)
class EscalaCalibrada:
    escala_m_por_unidad: Decimal
    recalculos: tuple[ResultadoDeRecalculo, ...] = field(default_factory=tuple)


class CalibrarEscalaDePlano:
    """`PUT /planos/{id}/escala`: dos puntos de una distancia conocida y los
    metros que son (migración 0069).

    Sin escala, la cantidad que se mide es un número en unidades de plano —píxeles
    del visor, o lo que el CAD traiga— y compararla contra la `cant_base` del
    presupuesto (m², ml) no significa nada. La medida se lee ya escalada, así que
    calibrar corrige de golpe todos los trazos del plano; lo que hay que hacer
    aquí es **recalcular** cada nodo que esos trazos alimentan, porque su cantidad
    total cambió: la actividad se vuelve a comparar contra su `cant_base` (y puede
    levantar una desviación nueva; las anteriores, medidas con la escala vieja,
    quedan como historia) y el `prototipo_nodo` se vuelve a sobreescribir.

    Recalibrar sobre un plano con enlaces a `prototipo_nodo` toca un catálogo
    compartido, así que tiene el mismo gobierno que enlazarlos: Control de obra o
    Super intendente. Se valida **antes** de escribir.
    """

    def __init__(
        self,
        *,
        planos: RepositorioPlanos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
        tomas: Any | None = None,
        al_cambiar_la_escala: Callable[[UUID, Decimal], Awaitable[None]] | None = None,
    ) -> None:
        self._planos = planos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        # Lo que un artefacto colocado mide (su largo, su área) cambia con esto: se rehace (0231).
        self._tomas = tomas
        # Lo guardado en metros que sale del dibujo sigue a la escala nueva: lo colocado sobre un muro se queda en su lugar y los m² y castillos por regla se vuelven a medir.
        self._al_cambiar_la_escala = al_cambiar_la_escala

    async def ejecutar(
        self, cmd: ComandoCalibrarEscala, *, detectada_en: datetime
    ) -> EscalaCalibrada:
        plano = await self._planos.obtener(cmd.plano_id)
        if plano is None:
            raise PlanoNoEncontrado(
                f"El plano {cmd.plano_id} no existe o está fuera de tu alcance."
            )
        # Sin escala se dibuja como 1 (0069).
        anterior = Decimal(str(plano["escala_m_por_unidad"] or 1))

        escala = escala_desde_referencia(cmd.punto_a, cmd.punto_b, cmd.distancia_m)

        nodos = await self._enlaces.nodos_vigentes_de_plano(cmd.plano_id)
        if (
            any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos)
            and cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO
        ):
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Este plano alimenta cantidades de un prototipo_nodo: recalibrarlo "
                f"las cambia, y eso exige {permitidos}; el rol {cmd.rol.value!r} no puede."
            )

        async with self._uow:
            await self._planos.fijar_escala(
                cmd.plano_id,
                escala_m_por_unidad=escala,
                referencia={
                    "punto_a": list(cmd.punto_a),
                    "punto_b": list(cmd.punto_b),
                    "distancia_m": str(cmd.distancia_m),
                },
                usuario_id=cmd.usuario_id,
            )
            # Antes de recalcular y de rehacer las tomas: las dos leen lo que aquí se vuelve a medir.
            if self._al_cambiar_la_escala is not None:
                await self._al_cambiar_la_escala(cmd.plano_id, escala / anterior)
            recalculos = tuple(
                [
                    await _recalcular_nodo(
                        tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                        actividad_id=n["actividad_id"],
                        prototipo_nodo_id=n["prototipo_nodo_id"],
                        matriz_concepto_id=n.get("matriz_concepto_id"),
                        enlaces=self._enlaces,
                        actividades=self._actividades,
                        prototipo_nodos=self._prototipo_nodos,
                        desviaciones=self._desviaciones,
                        detectada_en=detectada_en,
                        matrices=self._matrices,
                    )
                    for n in nodos
                ]
            )
            if self._tomas is not None:
                await self._tomas.del_plano(cmd.plano_id)
            await self._uow.commit()

        return EscalaCalibrada(escala_m_por_unidad=escala, recalculos=recalculos)


@dataclass(frozen=True, slots=True)
class ComandoAprobarTrazo:
    trazo_id: UUID
    aprobador_id: UUID


@dataclass(frozen=True, slots=True)
class TrazoAprobado:
    trazo_id: UUID
    aprobado_por: UUID
    aprobado_en: datetime
    ya_estaba_aprobado: bool


class AprobarTrazo:
    """`aprobar_trazo`: Control de obra marca un trazo como revisado (cerebro
    MODELO.md §1b). El rol lo impone el endpoint; aquí vive el hecho.

    Es una **marca de revisión, no una compuerta**: un trazo cuenta en la
    cantidad desde que se guarda, aprobado o no (ver migración 0065 — el
    cerebro no define lo contrario). Por eso aprobar no recalcula nada.

    Idempotente: aprobar de nuevo no pisa quién ni cuándo aprobó primero.
    """

    def __init__(self, *, trazos: RepositorioTrazos, uow: UnidadDeTrabajo) -> None:
        self._trazos = trazos
        self._uow = uow

    async def ejecutar(self, cmd: ComandoAprobarTrazo) -> TrazoAprobado:
        if await self._trazos.obtener(cmd.trazo_id) is None:
            raise TrazoNoEncontrado(
                f"El trazo {cmd.trazo_id} no existe o no está en tu alcance."
            )

        async with self._uow:
            aprobado_ahora = await self._trazos.aprobar(
                trazo_id=cmd.trazo_id, aprobador_id=cmd.aprobador_id
            )
            await self._uow.commit()

        trazo = await self._trazos.obtener(cmd.trazo_id)
        assert trazo is not None and trazo["aprobado_por"] is not None
        return TrazoAprobado(
            trazo_id=cmd.trazo_id,
            aprobado_por=trazo["aprobado_por"],
            aprobado_en=trazo["aprobado_en"],
            ya_estaba_aprobado=not aprobado_ahora,
        )


class AgregarHuecoATrazo:
    """Abre un hueco en un área ya trazada (la ventana de un muro, el cubo de una escalera).

    La geometría de un trazo no se toca (0057): el hueco es un trazo hijo y lo que se mide
    es la geometría efectiva, la del área menos sus huecos (0086). Como cambia lo que el
    área mide, cada nodo que alimenta se **recalcula**: la actividad se vuelve a comparar
    contra su `cant_base` (y puede levantar una desviación) y el `prototipo_nodo` se vuelve
    a sobreescribir. Si el área alimenta un `prototipo_nodo`, tiene el mismo gobierno que
    enlazarlo: Control de obra o Super intendente.
    """

    def __init__(
        self,
        *,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
        tomas: Any | None = None,
    ) -> None:
        self._trazos = trazos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        # Lo que un artefacto colocado mide (su largo, su área) cambia con esto: se rehace (0231).
        self._tomas = tomas

    async def ejecutar(
        self, cmd: ComandoAgregarHueco, *, detectada_en: datetime
    ) -> HuecoAgregado:
        if await self._trazos.obtener(cmd.trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {cmd.trazo_id} no existe o no está en tu alcance.")

        motivo = await self._trazos.motivo_de_geometria_invalida(cmd.geometria_wkt)
        if motivo is not None:
            raise ErrorDeCuantificacion(f"El hueco no se puede medir. {motivo}")
        motivo = await self._trazos.motivo_de_hueco_invalido(cmd.trazo_id, cmd.geometria_wkt)
        if motivo is not None:
            raise ErrorDeCuantificacion(motivo)

        nodos = await self._enlaces.nodos_vigentes_de_trazo(cmd.trazo_id)
        if (
            any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos)
            and cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO
        ):
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Esta área alimenta la cantidad de un prototipo_nodo: abrirle un hueco la "
                f"cambia, y eso exige {permitidos}; el rol {cmd.rol.value!r} no puede."
            )

        async with self._uow:
            hueco_id = await self._trazos.crear_hueco(
                trazo_id=cmd.trazo_id, geometria_wkt=cmd.geometria_wkt, autor_id=cmd.autor_id
            )
            recalculos = tuple(
                [
                    await _recalcular_nodo(
                        tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                        actividad_id=n["actividad_id"],
                        prototipo_nodo_id=n["prototipo_nodo_id"],
                        matriz_concepto_id=n.get("matriz_concepto_id"),
                        enlaces=self._enlaces,
                        actividades=self._actividades,
                        prototipo_nodos=self._prototipo_nodos,
                        desviaciones=self._desviaciones,
                        detectada_en=detectada_en,
                        matrices=self._matrices,
                    )
                    for n in nodos
                ]
            )
            if self._tomas is not None:
                await self._tomas.del_trazo_con_artefacto(cmd.trazo_id)
            await self._uow.commit()

        return HuecoAgregado(hueco_id=hueco_id, recalculos=recalculos)


async def altura_sin_propia(trazos: Any, trazo_id: UUID) -> Decimal:
    """La altura de un muro que no trae la suya: la que ya usa su conversión guardada (Q1: lo guardado la conserva) o, si nace sin ella, la
    altura base (la del artefacto o la de la herramienta; no el driver)."""
    de_la_conversion = await trazos.altura_de_la_conversion(trazo_id)
    return de_la_conversion if de_la_conversion is not None else await trazos.altura_base_de_trazo(trazo_id)


async def area_de_muro(trazos: Any, trazo_id: UUID, largo_m: Decimal, altura_m: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """(bruto, vanos, neto) en m² de un muro. El muro es **bruto** (largo × alto) hasta que se coloca un vano; entonces es **neto**: se le
    restan los m² de los vanos ya colocados (puertas, ventanas, pasos…: ancho × alto × piezas). Los castillos no cuentan aquí: no son
    aperturas. Sin vanos, neto = bruto. Es la base con que la regla «total» de un castillo reparte los metros del prototipo."""
    # Un muro que cruza de un nivel a otro mide cada tramo lógico con su altura (no largo × la altura mayor): la misma cuenta con la que se mide su mampostería.
    conversion = await trazos.conversion_de_altura(trazo_id) if hasattr(trazos, "conversion_de_altura") else None
    bruto = area_por_tramos(conversion, largo_m, altura_m)
    vanos = sum(
        (Decimal(str(v["ancho_m"])) * Decimal(str(v["alto_m"])) * Decimal(int(v["piezas"])) for v in await trazos.vanos_de_trazo(trazo_id) if v["tipo"] != "castillo"),
        Decimal(0),
    )
    vanos = min(vanos, bruto)
    return bruto, vanos, bruto - vanos


async def altura_del_muro(trazos: Any, trazo_id: UUID) -> Decimal:
    """Lo alto del muro: el tope de sus partes o su altura única; sin ninguna, la altura base (la del artefacto o la de la herramienta, 3.00 m; no el driver). Lo que sube un castillo. Un muro que ya trae su altura la conserva (Q1)."""
    muro = await trazos.muro_de_trazo(trazo_id)
    partes = muro.get("partes")
    if partes:
        return max(Decimal(str(p["hasta_m"])) for p in partes)
    altura = muro.get("altura_m")
    if altura is not None:
        return Decimal(str(altura))
    return await altura_sin_propia(trazos, trazo_id)


class GestionarVanos(AgregarHuecoATrazo):
    """Coloca o quita un vano (puerta, ventana, paso) sobre una línea.

    Cambia lo que la línea mide (el servidor lo descuenta al medir, 0103), así que cada nodo que la línea
    alimenta se **recalcula**, igual que con un hueco; y si alimenta un `prototipo_nodo` tiene el mismo gobierno.

    Un castillo colocado en un muro con plantilla es una **instancia** del castillo de la plantilla (`elemento_uid`, 0135, Ola 4C):
    sube lo alto del muro menos su arranque y, al cambiar, rehace lo que los conceptos toman de los elementos (`tomas`).
    """

    def __init__(
        self, *, tomas: Any | None = None, elementos: Any | None = None, red: Any | None = None, artefactos: Any | None = None, **deps: Any
    ) -> None:
        super().__init__(**deps)
        # Poner a la puerta o ventana recién colocada su artefacto (A3), en la misma transacción.
        self._artefactos = artefactos
        # Un tramo de la red de muros no tiene uniones capturadas ni se fusiona: sus uniones salen del nodo (fase 2.1).
        self._red = red
        # Lo que un concepto toma de lo colocado en el plano (SincronizarTomas): con él, cambiar un castillo de una plantilla rehace la toma.
        self._tomas = tomas
        # El catálogo de elementos: el castillo a mano elige cualquier K de él.
        self._elementos = elementos

    async def _es_tramo(self, trazo_id: UUID) -> bool:
        return self._red is not None and await self._red.es_tramo(trazo_id)

    async def _rehacer_tomas(self, trazo_id: UUID) -> None:
        """Si el muro lleva plantilla, los castillos colocados alimentan conceptos; y un vano de un tramo de la red alimenta el concepto por pieza de su tipo (fase 2.3): se rehace la
        toma de la obra (dentro de la misma transacción), que pasa por la función de aportes."""
        if self._tomas is not None and (await self._es_tramo(trazo_id) or await self._trazos.plantilla_de_muro(trazo_id) is not None):
            await self._tomas.de_la_obra_del_trazo(trazo_id)

    async def _contexto_del_tramo(self, trazo_id: UUID, *, sin_vano: UUID | None = None) -> dict[str, Any]:
        """El tramo donde va un vano y lo que lo ocupa. Un vano solo existe sobre un tramo de la red: sobre un muro suelto, una polilínea o un área no se coloca."""
        contexto = await self._red.contexto_de_vanos(trazo_id, sin_vano=sin_vano) if self._red is not None else None
        if contexto is None:
            raise ErrorDeCuantificacion(
                "Un vano solo se coloca sobre un tramo de la red de muros: traza el muro con «Trazar muro» (o adopta el muro suelto a la red) y pon el vano sobre él."
            )
        return contexto

    @staticmethod
    def _validar(contexto: dict[str, Any], *, centro_m: Decimal, ancho_m: Decimal) -> None:
        try:
            validar_vano(
                largo_m=contexto["largo_m"], centro_m=centro_m, ancho_m=ancho_m, recorte_ini_m=contexto["recorte_ini_m"], recorte_fin_m=contexto["recorte_fin_m"],
                castillos=contexto["castillos"], vanos=contexto["vanos"],
            )
        except ErrorDeVano as e:
            raise ErrorDeCuantificacion(str(e)) from e

    async def _cambiar(
        self, trazo_id: UUID, rol: Rol, autor_id: UUID, detectada_en: datetime, accion: Any
    ) -> VanoCambiado:
        nodos = await self._enlaces.nodos_vigentes_de_trazo(trazo_id)
        if (
            any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos)
            and rol not in _ROLES_QUE_TOCAN_PROTOTIPO
        ):
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Esta línea alimenta la cantidad de un prototipo_nodo: cambiarle un vano la cambia, y eso exige "
                f"{permitidos}; el rol {rol.value!r} no puede."
            )
        async with self._uow:
            vano_id = await accion()
            # Las jambas cuelgan de los vanos y la separación de los castillos los rodea (fase 2.3): con cada cambio de un vano del tramo los castillos de la hoja se rehacen, y los
            # tramos cuyo ancho cargado cambió también se recalculan.
            if await self._es_tramo(trazo_id):
                vecinos = [t for t in await self._red.rehacer_castillos_del_tramo(trazo_id) if t != trazo_id]
                if vecinos:
                    await self._red.exigir_gobierno_de_vecinos(vecinos, rol)
                    for t in vecinos:
                        nodos = [*nodos, *await self._enlaces.nodos_vigentes_de_trazo(t)]
            recalculos = tuple(
                [
                    await _recalcular_nodo(
                        tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                        actividad_id=n["actividad_id"],
                        prototipo_nodo_id=n["prototipo_nodo_id"],
                        matriz_concepto_id=n.get("matriz_concepto_id"),
                        enlaces=self._enlaces,
                        actividades=self._actividades,
                        prototipo_nodos=self._prototipo_nodos,
                        desviaciones=self._desviaciones,
                        detectada_en=detectada_en,
                        matrices=self._matrices,
                    )
                    for n in nodos
                ]
            )
            await self._rehacer_tomas(trazo_id)
            await self._uow.commit()
        return VanoCambiado(vano_id=vano_id, recalculos=recalculos)

    async def _cambiar_varios(self, trazos: list[UUID], rol: Rol, detectada_en: datetime, accion: Any) -> None:
        """Como `_cambiar`, para varios muros de una misma hoja: una sola transacción, los castillos de la hoja se rehacen una vez y la toma de la
        obra también."""
        nodos: list[dict[str, Any]] = []
        for trazo_id in trazos:
            nodos += await self._enlaces.nodos_vigentes_de_trazo(trazo_id)
        if any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos) and rol not in _ROLES_QUE_TOCAN_PROTOTIPO:
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Estas líneas alimentan la cantidad de un prototipo_nodo: cambiarlas la cambia, y eso exige {permitidos}; "
                f"el rol {rol.value!r} no puede."
            )
        async with self._uow:
            await accion()
            tramo = None
            for t in trazos:
                if await self._es_tramo(t):
                    tramo = t
                    break
            if tramo is not None:
                assert self._red is not None  # `_es_tramo` solo dice que sí cuando hay red
                vecinos = [t for t in await self._red.rehacer_castillos_del_tramo(tramo) if t not in trazos]
                if vecinos:
                    await self._red.exigir_gobierno_de_vecinos(vecinos, rol)
                    for t in vecinos:
                        nodos += await self._enlaces.nodos_vigentes_de_trazo(t)
            distintos = {(n["tipo_nodo"], n["actividad_id"], n["prototipo_nodo_id"], n.get("matriz_concepto_id")): n for n in nodos}
            for n in distintos.values():
                await _recalcular_nodo(
                    tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                    actividad_id=n["actividad_id"],
                    prototipo_nodo_id=n["prototipo_nodo_id"],
                    matriz_concepto_id=n.get("matriz_concepto_id"),
                    enlaces=self._enlaces,
                    actividades=self._actividades,
                    prototipo_nodos=self._prototipo_nodos,
                    desviaciones=self._desviaciones,
                    detectada_en=detectada_en,
                    matrices=self._matrices,
                )
            await self._rehacer_tomas(tramo or trazos[0])
            await self._uow.commit()

    async def agregar(self, cmd: ComandoAgregarVano, *, detectada_en: datetime) -> VanoCambiado:
        if await self._trazos.obtener(cmd.trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {cmd.trazo_id} no existe o no está en tu alcance.")
        contexto: dict[str, Any] | None = None
        posicion_m = cmd.posicion_m
        version = None
        if cmd.tipo != "castillo":
            # Un vano (puerta, ventana, paso…) solo existe sobre un tramo de la red, con su posición, su ancho, su alto y su antepecho (fase 2.3).
            contexto = await self._contexto_del_tramo(cmd.trazo_id)
            if cmd.version_id is not None:
                version = await self._trazos.version_de_vano(version_id=cmd.version_id)
                if version is None:
                    raise ErrorDeCuantificacion("El tipo de vano no existe en el catálogo de tu organización.")
                if version["tipo"] != cmd.tipo:
                    raise ErrorDeCuantificacion(f"El tipo {version['clave']} es de {version['tipo']}, no de {cmd.tipo}.")
            else:
                version = await self._trazos.version_de_vano(clave=cmd.clave.strip(), tipo=cmd.tipo)
            if cmd.concepto_id is not None and not await self._trazos.concepto_existe(cmd.concepto_id):
                raise ErrorDeCuantificacion("Ese concepto no existe en el catálogo de tu organización.")
            if posicion_m is None:
                posicion_m = posicion_a_la_mitad(contexto["largo_m"])
            self._validar(contexto, centro_m=posicion_m, ancho_m=cmd.ancho_m)
        elif not await self._trazos.admite_vano(cmd.trazo_id):
            raise ErrorDeCuantificacion("Un vano se coloca sobre una línea (un muro) o sobre un área.")

        alto_m = cmd.alto_m
        if cmd.tipo == "cancel_acceso":
            # El cancel de acceso corredizo sale de piso a cadena: sin antepecho y, por defecto, con la altura de la cadena intermedia del muro (2.30 m; editable).
            if cmd.antepecho_m != 0:
                raise ErrorDeCuantificacion("Un cancel de acceso sale del piso: no lleva antepecho.")
            if alto_m is None:
                plantilla_del_muro = await self._trazos.plantilla_de_muro(cmd.trazo_id)
                alto_m = alto_de_cancel_de_acceso(cadena_intermedia_z_m((plantilla_del_muro or {}).get("elementos")))
        if alto_m is None:
            raise ErrorDeCuantificacion("Falta el alto del vano.")
        if cmd.tipo in ("cancel_bano", "domo"):
            raise ErrorDeCuantificacion("El cancel de baño y el domo no son vanos de un muro: se colocan con su herramienta (en un baño o sobre la losa).")
        elemento_uid: str | None = None
        if cmd.tipo == "castillo":
            # Un castillo se coloca según los elementos de la plantilla del muro (0133, M-4) y sube hasta lo alto del muro.
            if not await self._trazos.es_linea(cmd.trazo_id):
                raise ErrorDeCuantificacion("Un castillo se coloca sobre una línea (un muro).")
            if self._red is not None and await self._red.es_tramo(cmd.trazo_id):
                raise ErrorDeCuantificacion(
                    "Un tramo de la red de muros no lleva castillos sembrados como vano: sus castillos son de la red (reglas de la hoja, o agrégalos con la herramienta de castillos)."
                )
            plantilla = await self._trazos.plantilla_de_muro(cmd.trazo_id)
            if plantilla is not None:
                if not admite_castillos_a_mano(str(plantilla["tipo"])):
                    raise ErrorDeCuantificacion(
                        f"La plantilla «{plantilla['nombre']}» del muro es de muro confinado: sus castillos se estiman por regla y no se "
                        "colocan a mano. Cambia el muro a una plantilla de «muros y cadena» (muro con cadena) para sembrar los castillos del plano."
                    )
            elif (await self._trazos.clasificacion_de_muro(cmd.trazo_id))["tipo"] != "con_cadena":
                # Sin plantilla se conserva la regla de siempre: el muro debe ser «con cadena».
                raise ErrorDeCuantificacion(
                    "Los castillos se colocan en un muro «con cadena» o con una plantilla de «muros y cadena»: "
                    "cambia el tipo del muro o elige una plantilla y vuelve a colocarlos."
                )
            alto_m = await self._altura_del_muro(cmd.trazo_id)
            if plantilla is not None:
                elemento_uid, alto_m = await self._castillo_de_la_plantilla(plantilla, cmd.elemento_ref, alto_m)
            elif cmd.elemento_ref:
                raise ErrorDeCuantificacion(
                    "Elegir el castillo (K-1…) pide una plantilla de «muros y cadena» en el muro: sin plantilla el castillo no lleva elemento."
                )

        puesto: list[tuple[str | None, str | None]] = []

        async def crear() -> UUID:
            vano_id = await self._trazos.crear_vano(
                trazo_id=cmd.trazo_id,
                clave=cmd.clave.strip(),
                tipo=cmd.tipo,
                ancho_m=cmd.ancho_m,
                alto_m=alto_m,
                antepecho_m=cmd.antepecho_m,
                piezas=cmd.piezas,
                posicion_m=posicion_m,
                autor_id=cmd.autor_id,
                lado_muro=cmd.lado_muro,
                **({"elemento_uid": elemento_uid} if elemento_uid is not None else {}),
                **(
                    {"version_id": UUID(str(version["id"])) if version else None, "concepto_id": cmd.concepto_id, "jambas": cmd.jambas}
                    if cmd.tipo != "castillo" else {}
                ),
            )
            if cmd.tipo in ("ventanal", "cancel_acceso") and version is not None and (
                Decimal(str(version["alto_m"])) != alto_m or Decimal(str(version["ancho_m"])) != cmd.ancho_m
            ):
                # Una pieza con otras medidas sigue siendo una pieza del catálogo: pasa al tipo con esas medidas, o lo crea (un concepto por tipo y medida).
                await self._trazos.fijar_medidas_vano(vano_id, cmd.autor_id, ancho_m=cmd.ancho_m, alto_m=alto_m, antepecho_m=cmd.antepecho_m)
            if self._artefactos is not None and cmd.tipo != "castillo" and not cmd.sin_artefacto:
                puesto.append(await self._artefactos.al_colocar_un_vano(vano_id, cmd.artefacto, autor_id=cmd.autor_id))
            return vano_id

        r = await self._cambiar(cmd.trazo_id, cmd.rol, cmd.autor_id, detectada_en, crear)
        nombre, aviso = puesto[0] if puesto else (None, None)
        return replace(r, artefacto=nombre, aviso_de_artefacto=aviso)

    async def _castillo_de_la_plantilla(
        self, plantilla: dict[str, Any], elemento_ref: str | None, altura_m: Decimal
    ) -> tuple[str, Decimal]:
        """(uid, alto) del castillo que se siembra en un muro con plantilla. Con un K elegido (`elemento_ref`) vale cualquier castillo del
        catálogo: si la plantilla lo trae toma ese uso (su arranque z); si no, el castillo nace con su clave por uid. Sin K elegido, el primer
        castillo ubicado de la plantilla (como antes); una plantilla sin castillos pide que se elija."""
        instancias = [e for e in (plantilla["elementos"] or []) if e.get("clase") == "castillo"]
        if elemento_ref:
            if self._elementos is None:
                raise ErrorDeCuantificacion("No se puede elegir el castillo: falta el catálogo de elementos.")
            clave = elemento_ref.strip().upper()
            # Rehacer un castillo quitado (deshacer) manda el uid de su uso en la plantilla (K-1#2…): vale igual que la clave.
            por_uid = next((e for e in instancias if str(e["uid"]).upper() == clave and e.get("modo") == "ubicado"), None)
            if por_uid is not None:
                return str(por_uid["uid"]), alto_de_castillo(altura_m, Decimal(str(por_uid.get("z_m") or 0)))
            catalogo = {str(e["clave"]).upper(): e for e in await self._elementos.listar()}
            el = catalogo.get(clave)
            if el is None or clase_de_elemento(str(el["categoria"]), str(el["subcategoria"])) != "castillo":
                raise ErrorDeCuantificacion(f"«{elemento_ref}» no es un castillo del catálogo: elige uno de los castillos (K-1…).")
            propio = next((e for e in instancias if str(e["ref"]).upper() == clave and e.get("modo") == "ubicado"), None)
            if propio is not None:
                return str(propio["uid"]), alto_de_castillo(altura_m, Decimal(str(propio.get("z_m") or 0)))
            return str(el["clave"]), alto_de_castillo(altura_m)
        ubicado = next((e for e in instancias if e.get("modo") == "ubicado"), None)
        if ubicado is None:
            raise ErrorDeCuantificacion(
                f"La plantilla «{plantilla['nombre']}» no lleva castillos: elige el castillo (K-1…) que vas a sembrar en el plano."
            )
        return str(ubicado["uid"]), alto_de_castillo(altura_m, Decimal(str(ubicado.get("z_m") or 0)))

    async def _altura_del_muro(self, trazo_id: UUID) -> Decimal:
        return await altura_del_muro(self._trazos, trazo_id)

    async def _altura_sin_propia(self, trazo_id: UUID) -> Decimal:
        return await altura_sin_propia(self._trazos, trazo_id)

    async def quitar(
        self, vano_id: UUID, *, autor_id: UUID, rol: Rol, detectada_en: datetime
    ) -> VanoCambiado:
        trazo_id = await self._trazos.trazo_del_vano(vano_id)
        if trazo_id is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")

        async def borrar() -> UUID:
            await self._trazos.quitar_vano(vano_id)
            return vano_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, borrar)

    async def cambiar_ancho(
        self, vano_id: UUID, ancho_m: Decimal, *, autor_id: UUID, rol: Rol, detectada_en: datetime
    ) -> VanoCambiado:
        """Ensancha o angosta un vano: cambia lo que descuenta, así que recalcula lo que alimenta la línea."""
        trazo_id = await self._trazos.trazo_del_vano(vano_id)
        if trazo_id is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        if ancho_m <= 0:
            raise ErrorDeCuantificacion("El ancho del vano debe ser mayor que cero.")
        await self._exigir_que_cabe(vano_id, ancho_m=ancho_m)

        resultado: dict[str, Any] = {}

        async def guardar() -> UUID:
            resultado.update(await self._trazos.fijar_ancho_vano(vano_id, ancho_m, autor_id))
            return vano_id

        r = await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)
        return VanoCambiado(
            vano_id=r.vano_id, recalculos=r.recalculos, clave=resultado.get("clave"), version_nueva=bool(resultado.get("version_nueva"))
        )

    async def cambiar_medidas(
        self, vano_id: UUID, *, ancho_m: Decimal | None, alto_m: Decimal | None, antepecho_m: Decimal | None, autor_id: UUID, rol: Rol, detectada_en: datetime
    ) -> VanoCambiado:
        """Cambia el ancho, el alto o el antepecho de UNA pieza (no del catálogo): su tipo sigue a sus medidas (pasa al tipo con esas medidas o crea uno)."""
        trazo_id = await self._trazos.trazo_del_vano(vano_id)
        if trazo_id is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        for nombre, valor in (("ancho", ancho_m), ("alto", alto_m)):
            if valor is not None and valor <= 0:
                raise ErrorDeCuantificacion(f"El {nombre} del vano debe ser mayor que cero.")
        if antepecho_m is not None and antepecho_m < 0:
            raise ErrorDeCuantificacion("El antepecho no puede ser negativo.")
        if ancho_m is not None:
            await self._exigir_que_cabe(vano_id, ancho_m=ancho_m)
        resultado: dict[str, Any] = {}

        async def guardar() -> UUID:
            resultado.update(await self._trazos.fijar_medidas_vano(vano_id, autor_id, ancho_m=ancho_m, alto_m=alto_m, antepecho_m=antepecho_m))
            return vano_id

        r = await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)
        return VanoCambiado(vano_id=r.vano_id, recalculos=r.recalculos, clave=resultado.get("clave"), version_nueva=bool(resultado.get("version_nueva")))

    async def cambiar_piezas(
        self, vano_id: UUID, piezas: int, *, autor_id: UUID, rol: Rol, detectada_en: datetime
    ) -> VanoCambiado:
        """Cuántas piezas idénticas son: cambia lo que descuenta y recalcula lo que alimenta la línea."""
        trazo_id = await self._trazos.trazo_del_vano(vano_id)
        if trazo_id is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        if not 1 <= piezas <= 999:
            raise ErrorDeCuantificacion("Las piezas van de 1 a 999.")

        async def guardar() -> UUID:
            await self._trazos.fijar_piezas_vano(vano_id, piezas)
            return vano_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def del_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        return await self._trazos.vanos_del_plano(plano_id)

    async def muro(self, trazo_id: UUID) -> dict[str, Any]:
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        return {
            **await self._trazos.muro_de_trazo(trazo_id),
            "altura_base_m": await self._altura_sin_propia(trazo_id),
        }

    async def _exigir_que_no_sea_tramo(self, trazo_id: UUID) -> None:
        if self._red is not None and await self._red.es_tramo(trazo_id):
            raise ErrorDeCuantificacion(
                "Este muro es un tramo de la red: sus uniones (esquina, T, cruce) salen de sus nodos y no se capturan ni se fusionan; mueve o junta los nodos."
            )

    async def uniones(self, trazo_id: UUID) -> dict[str, Any]:
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if self._red is not None and await self._red.es_tramo(trazo_id):
            return {"extremos": [], "candidatos": []}
        return {
            "extremos": await self._trazos.uniones_de_trazo(trazo_id),
            "candidatos": await self._trazos.candidatos_de_union(trazo_id, RADIO_DE_UNION_M),
        }

    async def fijar_union(
        self,
        trazo_id: UUID,
        *,
        extremo: str,
        op: str | None,
        con_trazo_id: UUID | None,
        autor_id: UUID,
        rol: Rol,
        detectada_en: datetime,
    ) -> VanoCambiado:
        """Qué pasa en un extremo del muro cuando llega a otro (D-629): conexión, unión a tope o empalme. `op=None` la
        quita. Cambia lo que mide el largo del muro, así que se recalcula lo que alimenta, como con un vano."""
        if extremo not in ("ini", "fin"):
            raise ErrorDeCuantificacion("El extremo es el inicio o el final del muro.")
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        await self._exigir_que_no_sea_tramo(trazo_id)
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("Las uniones se fijan sobre una línea (un muro).")
        if op is not None:
            if op not in ("conexion", "union", "empalme"):
                raise ErrorDeCuantificacion("La unión es conexión, unión a tope o empalme (la fusión es otra acción).")
            if con_trazo_id is None or con_trazo_id == trazo_id:
                raise ErrorDeCuantificacion("Elige el otro muro con el que se encuentra.")
            if not any(
                c["extremo"] == extremo and UUID(str(c["trazo_id"])) == con_trazo_id
                for c in await self._trazos.candidatos_de_union(trazo_id, RADIO_DE_UNION_M)
            ):
                raise ErrorDeCuantificacion("Ese muro no se encuentra con este extremo.")

        async def guardar() -> UUID:
            if op is None:
                await self._trazos.quitar_union(trazo_id=trazo_id, extremo=extremo)
            else:
                await self._trazos.fijar_union(
                    trazo_id=trazo_id, extremo=extremo, op=op, con_trazo_id=con_trazo_id, autor_id=autor_id  # type: ignore[arg-type]
                )
            return trazo_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def fusionar(
        self, trazo_id: UUID, con_trazo_id: UUID, *, autor_id: UUID, rol: Rol, detectada_en: datetime
    ) -> VanoCambiado:
        """Los dos muros pasan a ser uno (D-629): el primero conserva su identidad y absorbe al segundo."""
        for t in (trazo_id, con_trazo_id):
            if await self._trazos.obtener(t) is None:
                raise TrazoNoEncontrado(f"El trazo {t} no existe o no está en tu alcance.")
            await self._exigir_que_no_sea_tramo(t)
        if trazo_id == con_trazo_id:
            raise ErrorDeCuantificacion("Elige otro muro para fusionar.")

        async def juntar() -> UUID:
            motivo = await self._trazos.fusionar(
                trazo_id=trazo_id, con_trazo_id=con_trazo_id, tolerancia_m=RADIO_DE_UNION_M
            )
            if motivo is not None:
                raise ErrorDeCuantificacion(motivo)
            return trazo_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, juntar)

    async def fijar_muro(
        self,
        trazo_id: UUID,
        *,
        altura_m: Decimal | None,
        caras: int,
        cara: str | None,
        partes: Sequence[ParteDeAltura] | None,
        autor_id: UUID,
        rol: Rol,
        detectada_en: datetime,
    ) -> VanoCambiado:
        """Cómo cuenta un muro (D-627): altura única o por partes y una o dos caras. Rehace el factor de sus enlaces de
        largo en m² y recalcula los nodos que alimenta, igual que un vano."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("Cómo cuenta el muro se fija sobre una línea.")
        # Un muro sin altura propia nace con su altura base (artefacto o herramienta) y la GUARDA (Q1): cambiar la plantilla después no mueve
        # un muro ya fijado.
        base = await self._altura_sin_propia(trazo_id)
        altura_propia = altura_m if altura_m is not None or partes else base
        factor = factor_de_muro(altura_efectiva(altura_propia, partes, base), caras)
        guardar_partes = (
            validar_partes_con_caras(
                [
                    {
                        "nombre": p.nombre, "desde_m": p.desde_m, "hasta_m": p.hasta_m, "suma": p.suma,
                        "rol": p.rol, "cara_a": p.cara_a, "cara_b": p.cara_b, "elemento_ref": p.elemento_ref,
                    }
                    for p in partes
                ]
            )
            if partes
            else None
        )

        async def guardar() -> UUID:
            await self._trazos.fijar_muro(
                trazo_id=trazo_id,
                altura_m=None if partes else altura_propia,
                caras=caras,
                cara=cara if caras == 1 else None,
                partes=guardar_partes,
                factor=factor,
            )
            # Regla 3 de la ubicación (M-6): si una parte trae una cara distinta de la que fija la ubicación, pasa a «personalizada».
            clasificacion = await self._trazos.clasificacion_de_muro(trazo_id)
            if guardar_partes and clasificacion["ubicacion"] is not None:
                resultante = ubicacion_resultante(clasificacion["ubicacion"], guardar_partes)
                if resultante != clasificacion["ubicacion"]:
                    await self._trazos.fijar_ubicacion_de_muro(trazo_id, resultante)
            return trazo_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def ligar_revestimiento(self, trazo_id: UUID, *, muro_id: UUID | None, cara: str | None) -> dict[str, Any]:
        """Un revestimiento (D-645): una línea con su concepto del catálogo, ligada a un muro y a una de sus caras. No cambia lo
        que mide: la línea ya mide largo × altura en m² con su propio enlace. Con ``muro_id`` ``None`` se desliga."""
        actual = await self._trazos.revestimiento_de_trazo(trazo_id)
        if actual["plano_id"] is None or await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if muro_id is None:
            async with self._uow:
                await self._trazos.ligar_revestimiento(trazo_id=trazo_id, muro_id=None, cara=None)
                await self._rehacer_por_el_revestimiento(trazo_id)
                await self._uow.commit()
            return {"muro_id": None, "cara": None}
        if cara not in ("interior", "fachada"):
            raise ErrorDeCuantificacion("La cara del revestimiento es interior o fachada.")
        if muro_id == trazo_id:
            raise ErrorDeCuantificacion("Un revestimiento no puede ser su propio muro.")
        muro = await self._trazos.revestimiento_de_trazo(muro_id)
        if muro["plano_id"] is None or await self._trazos.obtener(muro_id) is None:
            raise TrazoNoEncontrado(f"El muro {muro_id} no existe o no está en tu alcance.")
        if muro["plano_id"] != actual["plano_id"]:
            raise ErrorDeCuantificacion("El revestimiento y su muro deben estar en el mismo plano.")
        if not await self._trazos.es_linea(trazo_id) or not await self._trazos.es_linea(muro_id):
            raise ErrorDeCuantificacion("El revestimiento y su muro son líneas.")
        if muro["muro_id"] is not None:
            raise ErrorDeCuantificacion("Un revestimiento no puede ser el muro de otro revestimiento.")
        async with self._uow:
            await self._trazos.ligar_revestimiento(trazo_id=trazo_id, muro_id=muro_id, cara=cara)
            await self._rehacer_por_el_revestimiento(trazo_id)
            await self._uow.commit()
        return {"muro_id": muro_id, "cara": cara}

    async def _rehacer_por_el_revestimiento(self, trazo_id: UUID) -> None:
        """Ligar o soltar un revestimiento cambia el acabado que mide su muro: se rehace la obra dentro de la transacción."""
        if self._tomas is not None:
            await self._tomas.de_la_obra_del_trazo(trazo_id)

    async def clasificacion(self, trazo_id: UUID) -> dict[str, Any]:
        """Tipo de muro y acabado del trazo; el acabado ya completo (lo que falta, el defecto)."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        c = await self._trazos.clasificacion_de_muro(trazo_id)
        return {**c, "acabado": acabado_normalizado(c["acabado"]) if c["tipo"] else None}

    async def clasificar(
        self,
        trazo_id: UUID,
        *,
        tipo: str | None,
        acabado: dict[str, Any] | None,
        material: str | None = None,
        ubicacion: str | None = None,
    ) -> dict[str, Any]:
        """El paramétrico de muro (F-22): cómo se construye el muro, de qué material, dónde está y qué capas de acabado lleva.
        Solo clasifica: no cambia lo que mide ni recalcula nada. Si la clasificación ya no coincide con la plantilla que eligió el
        trazo, la plantilla se desliga (el muro vuelve a la regla de siempre)."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("El tipo de muro se fija sobre una línea.")
        tipo = tipo_valido(tipo)
        if tipo is None:
            material = ubicacion = None
        else:
            material = material_valido(material) if material else None
            ubicacion = ubicacion_valida(ubicacion) if ubicacion else None
        completo = acabado_normalizado(acabado) if tipo else None
        plantilla = await self._trazos.plantilla_de_muro(trazo_id)
        sigue = (
            plantilla is not None
            and tipo == plantilla["tipo"]
            and material == plantilla["material"]
            and ubicacion == plantilla["ubicacion"]
        )
        plantilla_id = plantilla["id"] if sigue and plantilla is not None else None
        async with self._uow:
            await self._trazos.clasificar_muro(
                trazo_id=trazo_id, tipo=tipo, acabado=completo, material=material, ubicacion=ubicacion, plantilla_id=plantilla_id
            )
            await self._uow.commit()
        return {
            "tipo": tipo, "acabado": completo, "material": material, "ubicacion": ubicacion, "plantilla_id": plantilla_id,
            "tipo_por_confirmar": False,
        }

    async def fijar_hoja(self, vano_id: UUID, *, bisagra: int, lado_hoja: int, apertura_grados: int) -> None:
        """La hoja de una puerta (D-632): bisagra, lado y apertura. Es dibujo y especificación: no cambia lo que descuenta."""
        if await self._trazos.trazo_del_vano(vano_id) is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        if bisagra not in (-1, 1) or lado_hoja not in (-1, 1):
            raise ErrorDeCuantificacion("La bisagra y el lado de la hoja son 1 o -1.")
        if not 0 <= apertura_grados <= 180:
            raise ErrorDeCuantificacion("La apertura va de 0° a 180°.")
        async with self._uow:
            await self._trazos.fijar_hoja(vano_id, bisagra=bisagra, lado_hoja=lado_hoja, apertura_grados=apertura_grados)
            await self._uow.commit()

    async def _exigir_que_cabe(self, vano_id: UUID, *, ancho_m: Decimal | None = None, centro_m: Decimal | None = None) -> None:
        """Un vano que cambia de ancho o de lugar sigue cabiendo en su tramo: ni sobre el nodo, ni sobre un castillo, ni sobre otro vano. Un castillo sembrado como vano (anterior a
        la fase 2.2) o un vano de legado que no está en un tramo no se valida."""
        datos = await self._trazos.datos_del_vano(vano_id)
        if datos is None or datos["tipo"] == "castillo" or not await self._es_tramo(UUID(str(datos["trazo_id"]))):
            return
        contexto = await self._contexto_del_tramo(UUID(str(datos["trazo_id"])), sin_vano=vano_id)
        centro = centro_m if centro_m is not None else (Decimal(str(datos["posicion_m"])) if datos["posicion_m"] is not None else posicion_a_la_mitad(contexto["largo_m"]))
        self._validar(contexto, centro_m=centro, ancho_m=ancho_m if ancho_m is not None else Decimal(str(datos["ancho_m"])))

    async def mover(
        self, vano_id: UUID, posicion_m: Decimal | None = None, *, autor_id: UUID, rol: Rol, detectada_en: datetime,
        distancia_m: Decimal | None = None, desde: str = "ini",
    ) -> VanoCambiado:
        """Corre un vano por su tramo, sin salirse de él ni caer sobre un nodo, un castillo u otro vano. Se da el centro (`posicion_m`) o, como se teclea en obra, la distancia de su
        borde más cercano a un nodo (`distancia_m` desde el nodo inicial o el final). Las jambas lo siguen."""
        datos = await self._trazos.datos_del_vano(vano_id)
        if datos is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        trazo_id = UUID(str(datos["trazo_id"]))
        if (posicion_m is None) == (distancia_m is None):
            raise ErrorDeCuantificacion("Da el centro del vano (posicion_m) o su distancia a un nodo (distancia_m), una de las dos.")
        if desde not in ("ini", "fin"):
            raise ErrorDeCuantificacion("La distancia se mide desde el nodo inicial (ini) o el final (fin) del tramo.")
        if (posicion_m is not None and posicion_m < 0) or (distancia_m is not None and distancia_m < 0):
            raise ErrorDeCuantificacion("La posición del vano no puede ser negativa.")
        if datos["tipo"] != "castillo" and await self._es_tramo(trazo_id):
            contexto = await self._contexto_del_tramo(trazo_id, sin_vano=vano_id)
            ancho = Decimal(str(datos["ancho_m"]))
            centro = posicion_m if posicion_m is not None else posicion_desde_nodo(distancia_m or Decimal(0), ancho, desde_el_final=desde == "fin", largo_m=contexto["largo_m"])
            self._validar(contexto, centro_m=centro, ancho_m=ancho)
        elif posicion_m is not None:
            centro = posicion_m
        else:
            raise ErrorDeCuantificacion("La distancia a un nodo solo se teclea en un vano de un tramo de la red.")

        async def guardar() -> UUID:
            await self._trazos.mover_vano(vano_id, centro)
            return vano_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def cambiar_concepto(self, vano_id: UUID, concepto_id: UUID | None, *, autor_id: UUID, rol: Rol, detectada_en: datetime) -> VanoCambiado:
        """El concepto por pieza de ESTE vano (distinto del de su tipo); `None` lo devuelve al de su tipo. Cambia lo que cuenta la partida: se rehacen las tomas de la obra."""
        trazo_id = await self._trazos.trazo_del_vano(vano_id)
        if trazo_id is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        if concepto_id is not None and not await self._trazos.concepto_existe(concepto_id):
            raise ErrorDeCuantificacion("Ese concepto no existe en el catálogo de tu organización.")

        async def guardar() -> UUID:
            await self._trazos.fijar_concepto_o_jambas_del_vano(vano_id, concepto=(concepto_id,))
            return vano_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def cambiar_jambas(self, vano_id: UUID, jambas: bool | None, *, autor_id: UUID, rol: Rol, detectada_en: datetime) -> VanoCambiado:
        """Los castillos de jamba de ESTE vano: sí, no, o `None` para que siga a su tipo. Coloca (o quita) los castillos a sus lados por la regla de la fase 2.2."""
        trazo_id = await self._trazos.trazo_del_vano(vano_id)
        if trazo_id is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")

        async def guardar() -> UUID:
            await self._trazos.fijar_concepto_o_jambas_del_vano(vano_id, jambas=(jambas,))
            return vano_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def rehacer_por_cambio_de_tipo(self, version_id: UUID, *, autor_id: UUID, rol: Rol, detectada_en: datetime) -> tuple[int, int]:
        """El tipo de vano (P-1, V-2…) cambió de concepto por pieza o de jambas: los tramos que tienen vanos de ese tipo rehacen sus castillos y recalculan lo que miden y lo que toman, por
        el mismo camino de siempre. Devuelve `(rehechos, omitidos)`: un tramo que el rol no puede tocar (alimenta un prototipo_nodo) se omite y se cuenta, no tumba el cambio del catálogo."""
        rehechos = omitidos = 0
        for trazo_id in await self._trazos.trazos_con_vanos_del_tipo(version_id):

            async def nada(t: UUID = trazo_id) -> UUID:
                return t

            try:
                await self._cambiar(trazo_id, rol, autor_id, detectada_en, nada)
                rehechos += 1
            except GobiernoDeCuantificacionInvalido:
                omitidos += 1
        # El cancel de baño y el domo (fase 2.6) no cuelgan de un muro: sus tomas se rehacen por obra.
        for obra_id in await self._trazos.obras_con_piezas_del_tipo(version_id):
            await self._tomas.de_la_obra(obra_id)
            await self._uow.commit()
            rehechos += 1
        return rehechos, omitidos

    async def cambiar_tipo(self, vano_id: UUID, version_id: UUID, *, autor_id: UUID, rol: Rol, detectada_en: datetime) -> VanoCambiado:
        """Cambia el tipo de vano (P-1 → P-2): el vano toma la clave y las medidas del tipo (ancho, alto, antepecho) y, mientras no tenga lo suyo, su concepto y sus jambas. Debe seguir
        cabiendo en su tramo."""
        datos = await self._trazos.datos_del_vano(vano_id)
        if datos is None:
            raise TrazoNoEncontrado(f"El vano {vano_id} no existe o está fuera de tu alcance.")
        version = await self._trazos.version_de_vano(version_id=version_id)
        if version is None:
            raise ErrorDeCuantificacion("El tipo de vano no existe en el catálogo de tu organización.")
        if datos["tipo"] == "castillo" or version["tipo"] == "castillo":
            raise ErrorDeCuantificacion("Un castillo no cambia de tipo de vano.")
        await self._exigir_que_cabe(vano_id, ancho_m=Decimal(str(version["ancho_m"])))
        trazo_id = UUID(str(datos["trazo_id"]))

        async def guardar() -> UUID:
            await self._trazos.fijar_tipo_del_vano(vano_id, version_id)
            return vano_id

        return await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)

    async def listar(self, trazo_id: UUID) -> list[dict[str, Any]]:
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        return await self._trazos.vanos_de_trazo(trazo_id)


class EliminarTrazo:
    """Borra un trazo (un punto, una línea, un área) con sus enlaces y sus huecos.

    Quien lo borra: Control de obra y Super intendente cualquiera; los demás roles, solo uno
    suyo que aún no esté aprobado (aprobar deja constancia de una revisión que no se desharía
    en silencio). Si el trazo alimenta un `prototipo_nodo`, tiene el mismo gobierno que
    enlazarlo. Cada nodo que alimentaba se **recalcula**; si era su último trazo vuelve a «sin
    medir» y no levanta una desviación.
    """

    def __init__(
        self,
        *,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
        tomas: Any | None = None,
        red: Any | None = None,
        muebles: Any | None = None,
        origenes: Any | None = None,
        autotrazo: Any | None = None,
    ) -> None:
        self._trazos = trazos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        # Borrar el punto de un origen es quitar el origen: sus recorridos buscan otro o se quitan.
        self._origenes = origenes
        self._autotrazo = autotrazo
        # Los recorridos que salieron con un mueble se van con él (I1).
        self._muebles = muebles
        # Borrar un elemento colocado cambia lo que las matrices toman de él (D-639).
        self._tomas = tomas
        # Borrar un tramo de la red cambia lo que recortan sus vecinos y quita los nodos que se quedan solos (fase 2.1).
        self._red = red

    async def ejecutar(
        self, cmd: ComandoEliminarTrazo, *, detectada_en: datetime
    ) -> TrazoEliminado:
        nodos = await self._exigir_que_puede(cmd)
        if self._autotrazo is not None and await self._autotrazo.arcos_de_circuito([cmd.trazo_id]):
            raise GobiernoDeCuantificacionInvalido("Esa línea la traza su circuito y se rehace sola: quita la salida, o ajústala a mano.")
        async with self._uow:
            if self._autotrazo is not None:
                await self._autotrazo.quitar_recorridos(await self._autotrazo.recorridos_de_salidas([cmd.trazo_id]))
            if self._muebles is not None:
                await self._muebles.al_borrar_trazos([cmd.trazo_id])
            recalculos = await self._quitar([cmd], {cmd.trazo_id: nodos}, detectada_en)
            await self._uow.commit()
        return TrazoEliminado(trazo_id=cmd.trazo_id, recalculos=recalculos)

    async def ejecutar_varios(
        self, trazo_ids: Sequence[UUID], *, usuario_id: UUID, rol: Rol, detectada_en: datetime
    ) -> TrazosEliminados:
        """Varios de una vez, con las mismas reglas para cada uno: en una transacción (todos o ninguno), con un solo recálculo de cada nodo y de cada obra."""
        ids = list(dict.fromkeys(trazo_ids))
        # Las líneas de recorrido de un mueble o de una salida de la selección se van con ellos: no se piden por separado.
        con_su_mueble = await self._muebles.lineas_que_se_van(ids) if self._muebles is not None else set()
        de_salidas = await self._autotrazo.recorridos_de_salidas(ids) if self._autotrazo is not None else []
        con_su_mueble |= {UUID(str(r["trazo_id"])) for _, r in de_salidas}
        # Los arcos de las salidas que se quedan los lleva su circuito (0243): ni se borran ni se vuelven a crear al deshacer.
        if self._autotrazo is not None:
            con_su_mueble |= await self._autotrazo.arcos_de_circuito(ids)
        cmds = [ComandoEliminarTrazo(trazo_id=t, usuario_id=usuario_id, rol=rol) for t in ids if t not in con_su_mueble]
        nodos = {c.trazo_id: await self._exigir_que_puede(c) for c in cmds}
        async with self._uow:
            if self._autotrazo is not None:
                await self._autotrazo.quitar_recorridos(de_salidas)
            if self._muebles is not None:
                await self._muebles.al_borrar_trazos([c.trazo_id for c in cmds])
            recalculos = await self._quitar(cmds, nodos, detectada_en)
            await self._uow.commit()
        return TrazosEliminados(
            eliminados=tuple(c.trazo_id for c in cmds), con_su_mueble=tuple(sorted(con_su_mueble, key=str)), recalculos=recalculos
        )

    async def _exigir_que_puede(self, cmd: ComandoEliminarTrazo) -> list[dict[str, Any]]:
        """Lo que se revisa antes de borrar uno; devuelve los nodos que alimenta."""
        trazo = await self._trazos.obtener(cmd.trazo_id)
        if trazo is None or trazo.get("hueco_de") is not None:
            raise TrazoNoEncontrado(f"El trazo {cmd.trazo_id} no existe o no está en tu alcance.")

        if cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO and (
            trazo.get("autor_id") != cmd.usuario_id or trazo.get("aprobado_por") is not None
        ):
            raise GobiernoDeCuantificacionInvalido(
                "Solo puedes borrar un trazo tuyo que todavía no esté aprobado; "
                "Control de obra y Super intendente borran cualquiera."
            )

        nodos = await self._enlaces.nodos_vigentes_de_trazo(cmd.trazo_id)
        if (
            any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos)
            and cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO
        ):
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Este trazo alimenta la cantidad de un prototipo_nodo: borrarlo la cambia, "
                f"y eso exige {permitidos}; el rol {cmd.rol.value!r} no puede."
            )
        return list(nodos)

    async def _quitar(
        self, cmds: Sequence[ComandoEliminarTrazo], nodos_de: Mapping[UUID, list[dict[str, Any]]], detectada_en: datetime
    ) -> tuple[ResultadoDeRecalculo, ...]:
        """Borra (dentro de la transacción de quien llama) y recalcula una vez lo que alimentaban."""
        recalculos: list[ResultadoDeRecalculo] = []
        obras_a_rehacer: dict[UUID, None] = {}
        alimentados: dict[tuple[Any, ...], dict[str, Any]] = {}
        # (hoja, servicio) de los orígenes cuyo punto se borra; se rehacen al final, ya sin ninguno de los trazos pedidos.
        sin_origen: dict[tuple[UUID, str], UUID] = {}
        # Las líneas principales que se borran, leídas antes de borrarlas (I2): sus recorridos buscan otra línea o su origen.
        sin_linea = await self._autotrazo.lineas_tocadas(trazos=[c.trazo_id for c in cmds]) if self._autotrazo is not None and cmds else set()
        for cmd in cmds:
            if self._origenes is not None and (origen := await self._origenes.de_trazo(cmd.trazo_id)) is not None:
                sin_origen[(origen["plano_id"], origen["servicio"])] = cmd.usuario_id
            obra_de_la_toma = await self._tomas.obra_si_se_borra(cmd.trazo_id) if self._tomas is not None else None
            if obra_de_la_toma is not None:
                obras_a_rehacer[obra_de_la_toma] = None
            tramo = await self._red.antes_de_quitar(cmd.trazo_id) if self._red is not None else None
            await self._trazos.eliminar(cmd.trazo_id)
            if tramo is not None:
                vecinos = await self._red.al_quitar(tramo)
                if vecinos:
                    await self._red.exigir_gobierno_de_vecinos(vecinos, cmd.rol)
                    recalculos.extend(await self._red.recalcular(await self._red.nodos_de_cuantificacion(vecinos), detectada_en))
                    if self._tomas is not None:
                        obra_de_vecinos = await self._tomas.obra_del_trazo(vecinos[0])
                        if obra_de_vecinos is not None:
                            obras_a_rehacer[obra_de_vecinos] = None
            for n in nodos_de[cmd.trazo_id]:
                alimentados[(str(n["tipo_nodo"]), n["actividad_id"], n["prototipo_nodo_id"], n.get("matriz_concepto_id"))] = n
        for n in alimentados.values():
            tipo = TipoNodoCuantificacion(str(n["tipo_nodo"]))
            quedan = await self._enlaces.enlaces_de_nodo(
                tipo_nodo=tipo.value,
                actividad_id=n["actividad_id"],
                prototipo_nodo_id=n["prototipo_nodo_id"],
                matriz_concepto_id=n.get("matriz_concepto_id"),
            )
            recalculos.append(
                await _recalcular_nodo(
                    tipo_nodo=tipo,
                    actividad_id=n["actividad_id"],
                    prototipo_nodo_id=n["prototipo_nodo_id"],
                    matriz_concepto_id=n.get("matriz_concepto_id"),
                    enlaces=self._enlaces,
                    actividades=self._actividades,
                    prototipo_nodos=self._prototipo_nodos,
                    desviaciones=self._desviaciones,
                    detectada_en=detectada_en,
                    matrices=self._matrices,
                    proponer_desviacion=any(bool(f["vigente"]) for f in quedan),
                )
            )
        if self._autotrazo is not None:
            for (plano_id, servicio), autor_id in sin_origen.items():
                await self._autotrazo.retrazar_servicio(plano_id, servicio, autor_id=autor_id)
            if sin_linea - set(sin_origen):
                await self._autotrazo.rehacer_lineas(sin_linea - set(sin_origen), autor_id=cmds[0].usuario_id)
                for plano_id, _ in sin_linea - set(sin_origen):
                    if self._tomas is not None and (obra := await self._autotrazo.obra_del_plano(plano_id)) is not None:
                        obras_a_rehacer[obra] = None
        # Una sola sincronización por obra, al final: los vecinos y la toma del muro borrado eran la misma obra.
        for obra in obras_a_rehacer:
            await self._tomas.de_la_obra(obra)  # type: ignore[union-attr]
        return tuple(recalculos)


class QuitarHueco:
    """Quita un hueco de un área (deshacer abrirlo, o corregirlo): el área vuelve a medir lo que medía.
    Mismo gobierno que borrar el trazo, y los nodos que el área alimenta se recalculan."""

    def __init__(
        self,
        *,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        uow: UnidadDeTrabajo,
        matrices: RepositorioMatrices | None = None,
        tomas: Any | None = None,
    ) -> None:
        self._trazos = trazos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._uow = uow
        self._matrices = matrices
        # Lo que un artefacto colocado mide (su largo, su área) cambia con esto: se rehace (0231).
        self._tomas = tomas

    async def ejecutar(
        self, *, trazo_id: UUID, hueco_id: UUID, usuario_id: UUID, rol: Rol, detectada_en: datetime
    ) -> TrazoEliminado:
        padre = await self._trazos.obtener(trazo_id)
        hueco = await self._trazos.obtener(hueco_id)
        if padre is None or hueco is None or hueco.get("hueco_de") != trazo_id:
            raise TrazoNoEncontrado(f"El hueco {hueco_id} no existe en el trazo {trazo_id}.")
        if rol not in _ROLES_QUE_TOCAN_PROTOTIPO and (
            padre.get("autor_id") != usuario_id or padre.get("aprobado_por") is not None
        ):
            raise GobiernoDeCuantificacionInvalido(
                "Solo puedes cambiar un trazo tuyo que todavía no esté aprobado; "
                "Control de obra y Super intendente cambian cualquiera."
            )
        nodos = await self._enlaces.nodos_vigentes_de_trazo(trazo_id)
        if (
            any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos)
            and rol not in _ROLES_QUE_TOCAN_PROTOTIPO
        ):
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Esta área alimenta la cantidad de un prototipo_nodo: cambiarla exige "
                f"{permitidos}; el rol {rol.value!r} no puede."
            )
        async with self._uow:
            await self._trazos.eliminar(hueco_id)
            recalculos = tuple(
                [
                    await _recalcular_nodo(
                        tipo_nodo=TipoNodoCuantificacion(str(n["tipo_nodo"])),
                        actividad_id=n["actividad_id"],
                        prototipo_nodo_id=n["prototipo_nodo_id"],
                        matriz_concepto_id=n.get("matriz_concepto_id"),
                        enlaces=self._enlaces,
                        actividades=self._actividades,
                        prototipo_nodos=self._prototipo_nodos,
                        desviaciones=self._desviaciones,
                        detectada_en=detectada_en,
                        matrices=self._matrices,
                    )
                    for n in nodos
                ]
            )
            if self._tomas is not None:
                await self._tomas.del_trazo_con_artefacto(trazo_id)
            await self._uow.commit()
        return TrazoEliminado(trazo_id=trazo_id, recalculos=recalculos)


_TIPOS_DE_ANOTACION = ("nota", "texto", "flecha", "llamada")


@dataclass(frozen=True, slots=True)
class ComandoFijarVistaDePlano:
    plano_id: UUID
    rotacion_grados: int
    volteo_horizontal: bool
    volteo_vertical: bool


class FijarVistaDePlano:
    """`PUT /planos/{id}/vista`: cómo se ve el plano —girado y/o en espejo— (migración 0087).

    Es presentación: no toca la geometría de los trazos ni ninguna cantidad, así que no recalcula
    nada y no pide más gobierno que poder trazar sobre el plano."""

    def __init__(self, *, planos: RepositorioPlanos, uow: UnidadDeTrabajo) -> None:
        self._planos = planos
        self._uow = uow

    async def ejecutar(self, cmd: ComandoFijarVistaDePlano) -> None:
        if cmd.rotacion_grados not in (0, 90, 180, 270):
            raise ErrorDeCuantificacion("El plano solo gira de 90 en 90 grados.")
        if await self._planos.obtener(cmd.plano_id) is None:
            raise PlanoNoEncontrado(
                f"El plano {cmd.plano_id} no existe o está fuera de tu alcance."
            )
        async with self._uow:
            await self._planos.fijar_vista(
                cmd.plano_id,
                rotacion_grados=cmd.rotacion_grados,
                volteo_horizontal=cmd.volteo_horizontal,
                volteo_vertical=cmd.volteo_vertical,
            )
            await self._uow.commit()


class RegistrarNotaPlano:
    """Alta simple de una anotación sobre el plano (MODELO.md §1b): nunca
    produce cantidad, nunca tiene enlace."""

    def __init__(self, *, notas: RepositorioNotasPlano, uow: UnidadDeTrabajo) -> None:
        self._notas = notas
        self._uow = uow

    async def ejecutar(self, cmd: ComandoRegistrarNotaPlano) -> NotaPlanoRegistrada:
        texto = cmd.texto.strip()
        if cmd.tipo not in _TIPOS_DE_ANOTACION:
            raise ErrorDeCuantificacion(f"Tipo de anotación desconocido: {cmd.tipo!r}.")
        # Una flecha puede ir sin palabras; todo lo demás necesita texto.
        if not texto and cmd.tipo != "flecha":
            raise ErrorDeCuantificacion(
                "La anotación necesita texto: nota_plano.texto es not null "
                "(MODELO.md §1b)."
            )
        if (cmd.tipo in ("flecha", "llamada")) != (cmd.destino_wkt is not None):
            raise ErrorDeCuantificacion(
                "Solo una flecha o una llamada apuntan a un destino, y las dos lo necesitan."
            )

        async with self._uow:
            nota_id = await self._notas.crear(
                plano_id=cmd.plano_id,
                version_plano=cmd.version_plano,
                ubicacion_wkt=cmd.ubicacion_wkt,
                autor_id=cmd.autor_id,
                texto=texto,
                actividad_id=cmd.actividad_id,
                tipo=cmd.tipo,
                destino_wkt=cmd.destino_wkt,
            )
            await self._uow.commit()

        return NotaPlanoRegistrada(nota_id=nota_id)


class RegistrarPlano:
    """Alta de metadatos de un plano (MODELO.md §1b, hueco 1 de la
    cabecera de la migración 0057): el archivo ya está subido a R2 con
    `POST /evidencias/presigned`, mismo patrón que
    `application.casos_uso.gestionar_expediente.AgregarDocumento`."""

    def __init__(self, *, planos: RepositorioPlanos, uow: UnidadDeTrabajo) -> None:
        self._planos = planos
        self._uow = uow

    async def ejecutar(
        self,
        *,
        obra_id: UUID,
        nombre: str,
        archivo_url: str,
        version: int,
        capas: list[str] | None,
        subido_por: UUID,
    ) -> UUID:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ErrorDeCuantificacion(
                "El plano necesita un nombre: plano.nombre es not null "
                "(MODELO.md §1b)."
            )
        url_limpia = archivo_url.strip()
        if not url_limpia:
            raise ErrorDeCuantificacion(
                "El plano necesita la clave del objeto ya subido a R2; "
                "plano.archivo_url es not null (§12.2)."
            )
        if version <= 0:
            raise ErrorDeCuantificacion("La version de un plano debe ser positiva.")

        async with self._uow:
            plano_id = await self._planos.crear(
                obra_id=obra_id,
                nombre=nombre_limpio,
                archivo_url=url_limpia,
                version=version,
                capas=capas,
                subido_por=subido_por,
            )
            await self._uow.commit()

        return plano_id


@dataclass(frozen=True, slots=True)
class NodoCuantificado:
    """Cómo va la cuantificación de un nodo (`actividad` o `prototipo_nodo`).

    `cant_base` es lo que el presupuesto trae para ese nodo y `cantidad_medida`
    lo que suman sus enlaces vigentes; la diferencia **informa**, no corrige:
    sobre una actividad la medida se compara y nunca reemplaza a `cant_base`
    (migración 0057, hueco 2) hasta que su parte se acepta al enviarla a presupuesto
    (fase 4.1, `AceptacionDeLasPartes`).
    """

    tipo_nodo: str
    nodo_id: UUID
    descripcion: str | None
    cant_base: Decimal | None
    cantidad_medida: Decimal
    enlaces_vigentes: int
    enlaces_reemplazados: int
    trazos_por_revisar: int
    """Enlaces vigentes cuyo trazo se hizo sobre una versión anterior del
    plano: su cantidad **no** se recalculó sola (MODELO.md §1b)."""
    con_medida: bool = True
    """Falso si la actividad aparece solo por enlaces reemplazados, sin matriz que cuente ni elemento: no se ha medido, y aceptar la parte no la lleva al presupuesto."""

    @property
    def diferencia(self) -> Decimal | None:
        if self.cant_base is None:
            return None
        return self.cantidad_medida - self.cant_base


class ConsultarCuantificacion:
    """Lecturas del cuantificador: planos de una obra, los trazos de un plano
    como GeoJSON y cómo va la cuantificación nodo por nodo.

    **Lectura abierta a quien tiene acceso a la obra** (MODELO.md §1b: "ver
    cómo está cuantificada la obra ... es lectura, no un permiso aparte"): no
    hay guarda de rol; el alcance lo impone RLS (§12.4).
    """

    def __init__(
        self,
        *,
        planos: RepositorioPlanos,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        notas: RepositorioNotasPlano,
        matrices: RepositorioMatrices | None = None,
        circuitos: RepositorioCircuitosElectricos | None = None,
    ) -> None:
        self._planos = planos
        self._trazos = trazos
        self._enlaces = enlaces
        self._notas = notas
        self._matrices = matrices
        self._circuitos = circuitos

    async def planos_de_obra(self, obra_id: UUID) -> list[dict]:
        await self._exigir_obra(obra_id)
        return await self._planos.listar_de_obra(obra_id)

    async def trazos_de_plano(self, plano_id: UUID) -> tuple[dict, list[dict]]:
        """`(plano, trazos)`; cada trazo trae su geometría GeoJSON y sus
        enlaces con `medida_valor`."""
        plano = await self._planos.obtener(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(
                f"El plano {plano_id} no existe o no está en tu alcance."
            )
        trazos = await self._trazos.de_plano(plano_id)
        if self._circuitos is not None and (en_circuito := await self._circuitos.de_los_trazos(plano_id)):
            # La eléctrica: el número de su circuito y si su línea va por la losa de arriba o por el piso (0243).
            trazos = [
                {**t, "circuito": c[0], "va_por": REGLAS[c[1]].va_por} if (c := en_circuito.get(UUID(str(t["id"])))) else t for t in trazos
            ]
        return plano, trazos

    async def notas_de_plano(self, plano_id: UUID) -> list[dict]:
        """Las notas del plano; leerlas no pide rol (solo anotar lo pide)."""
        if await self._planos.obtener(plano_id) is None:
            raise PlanoNoEncontrado(
                f"El plano {plano_id} no existe o no está en tu alcance."
            )
        return await self._notas.de_plano(plano_id)

    async def estado_de_obra(self, obra_id: UUID) -> list[NodoCuantificado]:
        await self._exigir_obra(obra_id)
        filas = await self._enlaces.de_obra(obra_id)

        por_nodo: dict[tuple[str, UUID], list[dict]] = {}
        for fila in filas:
            if fila.get("matriz_concepto_id") is not None:
                continue  # las matrices internas se leen aparte (`ConsultarMatrices`, D-583)
            nodo_id = fila["actividad_id"] or fila["prototipo_nodo_id"]
            por_nodo.setdefault((str(fila["tipo_nodo"]), nodo_id), []).append(fila)

        nodos: list[NodoCuantificado] = []
        for (tipo_nodo, nodo_id), enlaces in por_nodo.items():
            vigentes = [e for e in enlaces if e["vigente"]]
            primero = enlaces[0]
            medida_del_nodo = total_de_enlaces(
                aporte_de_enlace(
                    medida_valor=Decimal(str(e["medida_valor"])),
                    factor=Decimal(str(e["factor"])),
                    vigente=bool(e["vigente"]) and not e.get("de_elemento"),  # H3: el trazo que es elemento no suma por su enlace
                )
                for e in enlaces
            )
            con_medida = True
            if self._matrices is not None and tipo_nodo == TipoNodoCuantificacion.ACTIVIDAD.value:
                # Con una matriz que cuenta (D-636) la cantidad del concepto es la de esa matriz; sin ella, y sin enlaces vigentes, lo que toma de un elemento (D-639).
                medida_del_nodo, con_medida = await _cantidad_de_la_actividad(
                    self._matrices, nodo_id, medida_del_nodo, hay_enlaces_vigentes=bool(vigentes)
                )
            nodos.append(
                NodoCuantificado(
                    tipo_nodo=tipo_nodo,
                    nodo_id=nodo_id,
                    descripcion=primero["descripcion"],
                    cant_base=(
                        Decimal(str(primero["cant_base"]))
                        if primero["cant_base"] is not None
                        else None
                    ),
                    # El dominio suma; el SQL solo midió (§12.11).
                    cantidad_medida=medida_del_nodo,
                    enlaces_vigentes=len(vigentes),
                    enlaces_reemplazados=len(enlaces) - len(vigentes),
                    trazos_por_revisar=sum(1 for e in vigentes if e["por_revisar"]),
                    con_medida=con_medida,
                )
            )
        if self._matrices is not None:
            # Un concepto que toma de un elemento y no tiene ningún enlace aún no aparece arriba: se agrega con lo que toma.
            presentes = {n.nodo_id for n in nodos}
            for t in await self._matrices.tomas_propias(obra_id):
                if t["actividad_id"] in presentes:
                    continue
                nodos.append(
                    NodoCuantificado(
                        tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD.value,
                        nodo_id=t["actividad_id"],
                        descripcion=t["descripcion"],
                        cant_base=Decimal(str(t["cant_base"])) if t["cant_base"] is not None else None,
                        cantidad_medida=Decimal(str(t["cantidad"])),
                        enlaces_vigentes=0,
                        enlaces_reemplazados=0,
                        trazos_por_revisar=0,
                    )
                )
        return nodos

    async def _exigir_obra(self, obra_id: UUID) -> None:
        if not await self._planos.obra_visible(obra_id):
            raise ObraNoEncontrada(
                f"La obra {obra_id} no existe o no está en tu alcance."
            )


class ConsultarMatrices:
    """`GET /actividades/{id}/matrices`: las matrices internas de una actividad (D-583).

    El concepto es la matriz madre y un insumo puede ser otra matriz (nervaduras, trabes,
    bastones), a cualquier profundidad. Cada una trae lo que el catálogo implicaba para esta
    actividad, lo que se midió y la diferencia; y el importe de la actividad **ajustado** por lo
    medido, sin tocar su cantidad base.
    """

    def __init__(self, *, matrices: RepositorioMatrices) -> None:
        self._matrices = matrices

    async def ejecutar(self, actividad_id: UUID) -> dict:
        arbol = await self._matrices.arbol_de_actividad(actividad_id)
        if arbol is None:
            raise ActividadNoEncontrada(
                f"La actividad {actividad_id} no existe o está fuera de tu alcance."
            )
        cant_base = Decimal(str(arbol["cant_base"]))
        precio = Decimal(str(arbol["precio_unitario"] or 0))
        filas = arbol["matrices"]
        nodos = [
            NodoDeMatriz(
                concepto_id=str(f["concepto_id"]),
                ruta=tuple(str(x) for x in f["ruta"]),
                acumulada=Decimal(str(f["acumulada"])),
                precio_unitario=Decimal(str(f["precio_unitario"])),
                cantidad_medida=(
                    Decimal(str(f["cantidad_medida"])) if f["cantidad_medida"] is not None else None
                ),
            )
            for f in filas
        ]
        ajuste = ajuste_por_medicion(nodos, cant_base=cant_base)
        importe = cant_base * precio
        matrices = []
        for f, n in zip(filas, nodos, strict=True):
            catalogo = n.catalogo(cant_base)
            matrices.append(
                {
                    "concepto_id": f["concepto_id"],
                    "padre_id": f["padre_id"],
                    "nivel": f["nivel"],
                    "clave": f["clave"],
                    "descripcion": f["descripcion"],
                    "unidad": f["unidad"],
                    "cantidad_unitaria": f["unitaria"],
                    "formula": f.get("formula"),
                    "cantidad_catalogo": catalogo,
                    "precio_unitario": f["precio_unitario"],
                    "cantidad_medida": n.cantidad_medida,
                    "cantidad_origen": f.get("cantidad_origen") or "trazos",
                    "diferencia": (
                        n.cantidad_medida - catalogo if n.cantidad_medida is not None else None
                    ),
                }
            )
        return {
            "actividad_id": actividad_id,
            "concepto_id": arbol["concepto_id"],
            "concepto_clave": arbol["concepto_clave"],
            "descripcion": arbol["descripcion"],
            "cant_base": cant_base,
            "importe": importe,
            "importe_ajuste": ajuste.importe_ajuste,
            "importe_ajustado": importe + ajuste.importe_ajuste,
            "medidas": ajuste.medidas,
            "matriz_cuenta_id": arbol.get("matriz_cuenta_id"),
            "matrices": matrices,
        }


class MatrizQueCuenta(AgregarHuecoATrazo):
    """Qué matriz da la cantidad del concepto (D-636): con una puesta, la actividad toma la cantidad de esa matriz y no
    la suma de sus trazos propios; sin ella (`None`) cuentan los trazos propios. Debe ser de la misma unidad que el
    concepto. Cambiar de quién viene la cantidad la recalcula, con el mismo gobierno que enlazar."""

    async def poner(
        self,
        actividad_id: UUID,
        matriz_id: UUID | None,
        *,
        rol: Rol,
        detectada_en: datetime,
    ) -> ResultadoDeRecalculo:
        if self._matrices is None:
            raise ErrorDeCuantificacion("Las matrices de la actividad no están disponibles.")
        arbol = await self._matrices.arbol_de_actividad(actividad_id)
        if arbol is None:
            raise ActividadNoEncontrada(f"La actividad {actividad_id} no existe o está fuera de tu alcance.")
        if matriz_id is not None:
            if not any(UUID(str(m["concepto_id"])) == matriz_id for m in arbol["matrices"]):
                raise ErrorDeCuantificacion("Esa matriz no es de este concepto.")
            de_la_matriz, del_concepto = await self._matrices.unidades(actividad_id, matriz_id)
            if not coincide_la_unidad(de_la_matriz or "", del_concepto):
                raise ErrorDeCuantificacion(
                    f"La matriz se mide en {de_la_matriz or '—'} y el concepto en {del_concepto or '—'}: "
                    "para que cuente debe ser de la misma unidad."
                )
        async with self._uow:
            await self._matrices.fijar_la_que_cuenta(actividad_id, matriz_id)
            resultado = await _recalcular_nodo(
                tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD,
                actividad_id=actividad_id,
                prototipo_nodo_id=None,
                enlaces=self._enlaces,
                actividades=self._actividades,
                prototipo_nodos=self._prototipo_nodos,
                desviaciones=self._desviaciones,
                detectada_en=detectada_en,
                matrices=self._matrices,
            )
            await self._uow.commit()
        return resultado


class TransformarTrazos:
    """Mueve o gira trazos, con sus huecos, sin cambiar su cantidad.

    Mismo gobierno que borrar: Control de obra y Super intendente cualquiera; los demás roles,
    solo un trazo suyo que aún no esté aprobado (aprobar deja constancia de una revisión). Un trazo
    que alimenta un `prototipo_nodo` exige Control de obra o Super intendente. Todo o nada: si
    uno de los trazos no se puede tocar, no se mueve ninguno. Un largo o un área no cambian al
    mover ni al girar, así que no hay nada que recalcular.
    """

    def __init__(
        self,
        *,
        trazos: RepositorioTrazos,
        enlaces: RepositorioEnlacesCuantificacion,
        uow: UnidadDeTrabajo,
        tomas: Any | None = None,
        red: Any | None = None,
        autotrazo: Any | None = None,
    ) -> None:
        self._trazos = trazos
        self._enlaces = enlaces
        self._uow = uow
        # Mover o girar la salida o el origen de una instalación acomoda sus recorridos autotrazados (fase 3.3); mover un recorrido automático lo pasa a manual.
        self._autotrazo = autotrazo
        # Mover o girar un muro con plantilla puede cambiar su zona de losa o su espacio: se rehacen las tomas de la obra (F3).
        self._tomas = tomas
        # Los tramos de la red se mueven por sus nodos (fase 2.1).
        self._red = red

    async def ejecutar(self, cmd: ComandoTransformarTrazos) -> list[TrazoTransformado]:
        # Una línea de recorrido automático que va junto con su punto no se transforma (se movería dos veces): se rehace desde el punto ya movido.
        se_rehacen: set[UUID] = set()
        if self._autotrazo is not None and len(cmd.trazo_ids) > 1:
            se_rehacen = await self._autotrazo.se_rehacen_desde_su_punto(list(cmd.trazo_ids))
        for trazo_id in cmd.trazo_ids:
            trazo = await self._trazos.obtener(trazo_id)
            if trazo is None or trazo.get("hueco_de") is not None:
                raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
            if trazo_id in se_rehacen:
                continue
            if cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO and (
                trazo.get("autor_id") != cmd.usuario_id or trazo.get("aprobado_por") is not None
            ):
                raise GobiernoDeCuantificacionInvalido(
                    "Solo puedes mover o girar un trazo tuyo que todavía no esté aprobado; "
                    "Control de obra y Super intendente tocan cualquiera."
                )
            nodos = await self._enlaces.nodos_vigentes_de_trazo(trazo_id)
            if (
                any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos)
                and cmd.rol not in _ROLES_QUE_TOCAN_PROTOTIPO
            ):
                permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
                raise GobiernoDeCuantificacionInvalido(
                    f"Este trazo alimenta la cantidad de un prototipo_nodo: tocarlo exige "
                    f"{permitidos}; el rol {cmd.rol.value!r} no puede."
                )

        resultado: list[TrazoTransformado] = []
        tramos = [t for t in cmd.trazo_ids if self._red is not None and await self._red.es_tramo(t)]
        async with self._uow:
            if tramos:
                # Los tramos de la red se mueven o giran POR SUS NODOS, como un cuerpo rígido (un grupo cerrado: si comparten un nodo con otro tramo que no se
                # selecciona, se pide mover el nodo). Un movimiento rígido no cambia ningún largo ni recorte.
                pivote_de_tramos = await self._red.mover_grupo(tramos, dx=cmd.dx, dy=cmd.dy, grados=cmd.grados, pivote=cmd.pivote)
                resultado.extend(TrazoTransformado(trazo_id=t, pivote=pivote_de_tramos) for t in tramos)
            obras_a_rehacer: dict[UUID, None] = {}
            movidos = [t for t in cmd.trazo_ids if t not in se_rehacen]
            for trazo_id in movidos:
                if trazo_id in tramos:
                    if self._tomas is not None:
                        obra = await self._tomas.obra_si_es_elemento(trazo_id)
                        if obra is not None:
                            obras_a_rehacer[obra] = None
                    continue
                pivote = await self._trazos.transformar(
                    trazo_id, dx=cmd.dx, dy=cmd.dy, grados=cmd.grados, pivote=cmd.pivote
                )
                resultado.append(TrazoTransformado(trazo_id=trazo_id, pivote=pivote))
                if self._tomas is not None:
                    obra = await self._tomas.obra_si_es_elemento(trazo_id)
                    if obra is not None:
                        obras_a_rehacer[obra] = None
                if self._autotrazo is not None:
                    await self._autotrazo.al_mover(trazo_id, autor_id=cmd.usuario_id, ajusta_a_mano=cmd.rol is Rol.CONTROL_OBRA)
            if self._autotrazo is not None:
                await self._autotrazo.al_mover_muebles(movidos, autor_id=cmd.usuario_id)
                # Mover una línea principal rehace, una vez, los recorridos que llegan a ella (I2).
                lineas_movidas = await self._autotrazo.lineas_tocadas(trazos=movidos)
                await self._autotrazo.rehacer_lineas(lineas_movidas, autor_id=cmd.usuario_id)
                for plano_id, _ in lineas_movidas:
                    if self._tomas is not None and (obra := await self._autotrazo.obra_del_plano(plano_id)) is not None:
                        obras_a_rehacer[obra] = None
            # La respuesta trae todo lo pedido, también lo que se rehízo en vez de moverse.
            if se_rehacen:
                pivote = cmd.pivote or (resultado[0].pivote if resultado else (Decimal(0), Decimal(0)))
                resultado.extend(TrazoTransformado(trazo_id=t, pivote=pivote, rehecho=True) for t in cmd.trazo_ids if t in se_rehacen)
            # Cada obra se rehace UNA vez, al final, y no una por cada trazo movido.
            for obra in obras_a_rehacer:
                await self._tomas.de_la_obra(obra)  # type: ignore[union-attr]
            await self._uow.commit()
        return resultado


class ConversionDelEnlace:
    """Cómo cuenta un trazo para su concepto (D-633): ver, calcular y aplicar la conversión de un enlace.

    **Aplicar** es un reemplazo explícito: crea un enlace nuevo con la conversión y el anterior queda como evidencia
    (`vigente=false`) y deja de sumar. Con `a_todos`, lo mismo para los demás trazos del mismo tipo del concepto.
    """

    def __init__(self, *, enlaces: RepositorioEnlacesCuantificacion, reemplazar: ReemplazarEnlace) -> None:
        self._enlaces = enlaces
        self._reemplazar = reemplazar

    async def _enlace_vigente(self, enlace_id: UUID) -> dict[str, Any]:
        e = await self._enlaces.obtener(enlace_id)
        if e is None:
            raise EnlaceNoEncontrado(f"El enlace {enlace_id} no existe o está fuera de tu alcance.")
        if not e["vigente"]:
            raise ErrorDeCuantificacion("Ese enlace ya fue reemplazado: elige el vigente.")
        return e

    async def _tipo(self, e: dict[str, Any]) -> str:
        return str((await self._enlaces.calcular_conversion(e["trazo_id"], {"modo": "largo"}))["tipo"])

    async def ver(self, enlace_id: UUID) -> dict[str, Any]:
        e = await self._enlace_vigente(enlace_id)
        unidad = await self._enlaces.unidad_del_concepto(e)
        tipo = await self._tipo(e)
        actual = e.get("conversion") or conversion_por_defecto(
            tipo, unidad, float(await self._enlaces.altura_base_de_trazo(e["trazo_id"]))
        )
        con_modos = tipo in MODOS_POR_TIPO
        return {
            "enlace_id": enlace_id,
            "tipo": tipo,
            "unidad_del_concepto": unidad,
            "conversion": normalizar_conversion(tipo, actual) if con_modos else None,
            "es_la_de_hoy": e.get("conversion") is not None,
            "modos": [{"clave": k, "nombre": n} for k, n in MODOS_POR_TIPO.get(tipo, ())],
            "campos": {
                m: [{"clave": c, "etiqueta": et, "unidad": u} for c, et, u in CAMPOS_POR_MODO.get(f"{tipo}/{m}", ())]
                for m, _ in MODOS_POR_TIPO.get(tipo, ())
            },
        }

    async def calcular(self, enlace_id: UUID, conversion: dict[str, Any]) -> dict[str, Any]:
        e = await self._enlace_vigente(enlace_id)
        tipo = await self._tipo(e)
        limpia = normalizar_conversion(tipo, conversion)
        c = await self._enlaces.calcular_conversion(e["trazo_id"], limpia)
        unidad = await self._enlaces.unidad_del_concepto(e)
        return {
            "valor": float(c["valor"]),
            "unidad": str(c["unidad"]),
            "formula": formula_en_texto(c, limpia),
            "unidad_del_concepto": unidad,
            "coincide": coincide_la_unidad(str(c["unidad"]), unidad),
            "conversion": limpia,
            "componentes": c,
        }

    async def aplicar(
        self, enlace_id: UUID, conversion: dict[str, Any], *, a_todos: bool, rol: Rol, usuario_id: UUID | None, detectada_en: datetime
    ) -> dict[str, Any]:
        e = await self._enlace_vigente(enlace_id)
        tipo = await self._tipo(e)
        limpia = normalizar_conversion(tipo, conversion)
        objetivos = [e]
        if a_todos:
            for h in await self._enlaces.hermanos_del_mismo_tipo(e):
                objetivos.append(await self._enlace_vigente(h["id"]))
        resultado = None
        for o in objetivos:
            resultado = await self._reemplazar.ejecutar(
                ComandoReemplazarEnlace(
                    enlace_id=o["id"],
                    rol=rol,
                    usuario_id=usuario_id,
                    nuevo=NuevoEnlace(
                        trazo_id=o["trazo_id"],
                        medida=MedidaCuantificacion(medida_natural(tipo)),
                        factor=Decimal(1),
                        conversion=limpia,
                    ),
                ),
                detectada_en=detectada_en,
            )
        assert resultado is not None
        return {"aplicados": len(objetivos), "resultado": resultado}
