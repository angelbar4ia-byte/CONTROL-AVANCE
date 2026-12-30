"""Caso de uso: Extracción de un ensamble paramétrico (skill `erp-parametrico`
§6, dirección presupuesto → ensamble).

Spec §5.7-§5.10 · §12.11 (capa de aplicación).

Extracción arma la **plantilla** (ensamble) a partir de lo ya construido: el
llamador decide, renglón por renglón, qué concepto o sub-ensamble entra, con
qué cantidad y con qué origen (§2, "heredada del concepto / heredada de un
destajo / manual") — este caso de uso no camina el árbol del presupuesto ni
inventa esa clasificación por sí solo. Esa es la misma disciplina que el
usuario fijó para `modo_cantidad`: "el sistema interpreta, el usuario decide,
y que sea reversible" — aquí la propuesta de qué renglones extraer y con qué
origen vive aguas arriba (quien llama a `ExtraerEnsamble`), y nada queda
escrito hasta que ese renglón se confirma.

El caso de uso solo **traduce y persiste**: valida cada renglón con el
dominio (`RenglonEnsamble`, que exige concepto XOR sub-ensamble), resuelve
clave→id contra los catálogos, y guarda. La aritmética de la explosión y de
la tasa/dispersión es de `domain.catalogos.ensamble`; aquí no hay ninguna
regla de negocio nueva.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from obractrl.application.casos_uso.calcular_cpu import (
    ConceptoNoEncontrado,
    componentes_por_clave,
)
from obractrl.application.casos_uso.gestionar_partes import PrototipoNoEncontrado
from obractrl.application.puertos.repositorios import (
    RepositorioConceptos,
    RepositorioEnsambles,
    RepositorioGeneracionDePresupuesto,
    RepositorioPrototipos,
    UnidadDeTrabajo,
)
from obractrl.domain.catalogos.apu import ErrorDeAPU, explotar
from obractrl.domain.catalogos.ensamble import (
    AccionResolucion,
    EstadoRenglonGenerado,
    ExplosionEnsambleCalculada,
    PartidaExistente,
    RenglonEnsamble,
    RenglonGenerado,
    ValorPartida,
    acciones_permitidas,
    explotar_ensamble,
    receta_por_concepto,
    reconciliar_generacion,
)
from obractrl.domain.shared.diccionario import OrigenCantidadEnsamble, TipoHijoEnsamble
from obractrl.domain.shared.valores import Dinero, PrecioUnitario

__all__ = [
    "ClaveDeEnsambleEnUso",
    "ComandoExtraerEnsamble",
    "ComandoGenerarDesdeEnsamble",
    "ComandoResolverPendientes",
    "ConceptoNoEncontrado",
    "DecisionAplicada",
    "DecisionDeRenglon",
    "DecisionNoAplicable",
    "EnsambleCreado",
    "EnsambleNoCoincideConInstancia",
    "EnsambleNoEncontrado",
    "ExplotarEnsamble",
    "ExtraerEnsamble",
    "FueraDeLaCohorte",
    "GenerarDesdeEnsamble",
    "InstanciaNoEncontrada",
    "PartidaCambioDesdeQueSeVio",
    "ReporteGeneracion",
    "ReporteResolucion",
    "ResolverPendientesDeGeneracion",
    "SubEnsambleNoEncontrado",
]


class ClaveDeEnsambleEnUso(ErrorDeAPU):
    """Ya existe un ensamble con esta clave (§3.3: la clave es la identidad)."""

    def __init__(self, clave: str) -> None:
        super().__init__(f"Ya existe un ensamble con la clave {clave!r}.")
        self.clave = clave


class SubEnsambleNoEncontrado(LookupError):
    """El sub-ensamble referido por un renglón no existe (o no es visible,
    §12.4 — RLS hace indistinguibles los dos casos a propósito)."""

    def __init__(self, clave: str) -> None:
        super().__init__(f"No existe el ensamble {clave!r} o está fuera de tu alcance.")
        self.clave = clave


class EnsambleNoEncontrado(LookupError):
    """El ensamble que se quiere generar o explotar no existe (o no es
    visible, §12.4 — RLS hace indistinguibles los dos casos a propósito)."""

    def __init__(self, ensamble_id: UUID) -> None:
        super().__init__(
            f"No existe el ensamble {ensamble_id} o está fuera de tu alcance."
        )
        self.ensamble_id = ensamble_id


class InstanciaNoEncontrada(LookupError):
    """El nodo que se quiere regenerar no existe, no es visible, o no es
    una instancia generada por un ensamble (`ensamble_id` nulo, migración
    0062) — regenerarlo no tiene sentido."""

    def __init__(self, prototipo_nodo_id: UUID) -> None:
        super().__init__(
            f"El nodo {prototipo_nodo_id} no existe, no es visible, o no es "
            "una instancia generada por un ensamble."
        )
        self.prototipo_nodo_id = prototipo_nodo_id


class EnsambleNoCoincideConInstancia(ErrorDeAPU):
    """La instancia ya fue generada por OTRO ensamble: regenerarla con uno
    distinto mezclaría dos recetas en el mismo nodo."""

    def __init__(self, prototipo_nodo_id: UUID, ensamble_id: UUID) -> None:
        super().__init__(
            f"El nodo {prototipo_nodo_id} fue generado por otro ensamble, no "
            f"por {ensamble_id}: no se puede regenerar con una plantilla "
            "distinta a la que ya tiene."
        )
        self.prototipo_nodo_id = prototipo_nodo_id
        self.ensamble_id = ensamble_id


class FueraDeLaCohorte(ErrorDeAPU):
    """El prototipo no está en la cohorte declarada del ensamble (§5.7: "fuera
    de ella no se usa", error nº10 del skill).

    No es un dato inválido sino un choque con la declaración de cohorte, y tiene
    dos salidas honestas que el mensaje nombra: declarar el prototipo en la
    cohorte si el ensamble de verdad aplica ahí, o confirmar que se genera fuera
    de ella a propósito (una obra desde cero no tiene prototipo anterior que
    declarar, WORKFLOWS §8.9)."""

    def __init__(
        self, ensamble_clave: str, prototipo_id: UUID, prototipo_clave: str
    ) -> None:
        super().__init__(
            f"El prototipo {prototipo_clave!r} no está en la cohorte declarada del ensamble "
            f"{ensamble_clave!r}, y fuera de ella el ensamble no se usa (§5.7). Si de verdad "
            "aplica ahí, decláralo en la cohorte; si generas fuera de ella a propósito "
            "(por ejemplo, una obra sin prototipo anterior), confírmalo."
        )
        self.ensamble_clave = ensamble_clave
        self.prototipo_id = prototipo_id
        self.prototipo_clave = prototipo_clave


class DecisionNoAplicable(ErrorDeAPU):
    """Se pidió una acción que ese renglón no admite (o el renglón ya no tiene
    nada que resolver). Se reporta en vez de ejecutarse a medias."""

    def __init__(
        self,
        clave_concepto: str,
        estado: EstadoRenglonGenerado | None,
        accion: AccionResolucion,
        permitidas: frozenset[AccionResolucion],
    ) -> None:
        if estado is None:
            detalle = "no tiene nada que resolver en esta instancia (ya no hay pendiente)"
        else:
            admite = ", ".join(sorted(str(a) for a in permitidas)) or "ninguna decisión"
            detalle = f"está {estado} y solo admite: {admite}"
        super().__init__(f"No se puede {accion} en {clave_concepto!r}: {detalle}.")
        self.clave_concepto = clave_concepto
        self.estado = estado
        self.accion = accion


class PartidaCambioDesdeQueSeVio(ErrorDeAPU):
    """Quien decidió vio una cifra, pero la partida ya vale otra: alguien la
    editó en el camino. Escribir encima sería pisar algo que nadie vio, así que
    no se escribe nada (ni las otras decisiones del mismo lote)."""

    def __init__(self, clave_concepto: str) -> None:
        super().__init__(
            f"La partida {clave_concepto!r} cambió desde que se mostró: otra edición se "
            "habría perdido. No se aplicó ninguna decisión; revisa el reporte de nuevo."
        )
        self.clave_concepto = clave_concepto


@dataclass(frozen=True, slots=True)
class ComandoExtraerEnsamble:
    clave: str
    nombre: str
    renglones: Sequence[RenglonEnsamble]
    divisor_concepto_clave: str | None = None
    divisor_nombre: str | None = None
    presupuesto_origen_id: UUID | None = None
    """El presupuesto del que se extrajeron estos renglones (§3: referencia
    informativa, nunca liga estructural — se guarda en cada renglón, no en
    el ensamble, y sobrevive aunque esa partida se borre o reordene)."""
    cohorte_prototipo_ids: Sequence[UUID] = ()
    """Los prototipos que declaran, a mano, pertenecer a la cohorte de este
    ensamble (§5.7: la cohorte nunca se deriva, siempre se declara)."""


@dataclass(frozen=True, slots=True)
class EnsambleCreado:
    id: UUID
    clave: str
    nombre: str
    renglones: int
    cohorte: tuple[UUID, ...]


class ExtraerEnsamble:
    """`POST /ensambles` vía extracción (Control de obra y Super intendente,
    §11.2 — mismo rol que puede escribir presupuesto y catálogo de APU)."""

    def __init__(
        self,
        *,
        ensambles: RepositorioEnsambles,
        conceptos: RepositorioConceptos,
        uow: UnidadDeTrabajo,
    ) -> None:
        self._ensambles = ensambles
        self._conceptos = conceptos
        self._uow = uow

    async def ejecutar(self, cmd: ComandoExtraerEnsamble) -> EnsambleCreado:
        if await self._ensambles.obtener_por_clave(cmd.clave) is not None:
            raise ClaveDeEnsambleEnUso(cmd.clave)

        divisor_concepto_id: UUID | None = None
        if cmd.divisor_concepto_clave is not None:
            divisor = await self._conceptos.obtener_por_clave(cmd.divisor_concepto_clave)
            if divisor is None:
                raise ConceptoNoEncontrado(
                    f"No existe el concepto {cmd.divisor_concepto_clave!r} o está "
                    "fuera de tu alcance (divisor del ensamble)."
                )
            divisor_concepto_id = UUID(str(divisor["id"]))

        renglones_a_guardar = [
            await self._resolver_renglon(renglon, cmd.presupuesto_origen_id)
            for renglon in cmd.renglones
        ]

        async with self._uow:
            ensamble_id = await self._ensambles.crear(
                {
                    "clave": cmd.clave,
                    "nombre": cmd.nombre,
                    "divisor_concepto_id": divisor_concepto_id,
                    "divisor_nombre": cmd.divisor_nombre,
                }
            )
            if renglones_a_guardar:
                await self._ensambles.agregar_renglones(ensamble_id, renglones_a_guardar)
            if cmd.cohorte_prototipo_ids:
                await self._ensambles.agregar_cohorte(
                    ensamble_id, cmd.cohorte_prototipo_ids
                )
            await self._uow.commit()

        return EnsambleCreado(
            id=ensamble_id,
            clave=cmd.clave,
            nombre=cmd.nombre,
            renglones=len(renglones_a_guardar),
            cohorte=tuple(cmd.cohorte_prototipo_ids),
        )

    async def _resolver_renglon(
        self, renglon: RenglonEnsamble, presupuesto_origen_id: UUID | None
    ) -> dict:
        concepto_id: UUID | None = None
        sub_ensamble_id: UUID | None = None

        if renglon.tipo_hijo is TipoHijoEnsamble.CONCEPTO:
            concepto = await self._conceptos.obtener_por_clave(renglon.clave_concepto or "")
            if concepto is None:
                raise ConceptoNoEncontrado(
                    f"No existe el concepto {renglon.clave_concepto!r} o está "
                    "fuera de tu alcance."
                )
            concepto_id = UUID(str(concepto["id"]))
        else:
            sub_ensamble = await self._ensambles.obtener_por_clave(
                renglon.clave_sub_ensamble or ""
            )
            if sub_ensamble is None:
                raise SubEnsambleNoEncontrado(renglon.clave_sub_ensamble or "")
            sub_ensamble_id = UUID(str(sub_ensamble["id"]))

        return {
            "concepto_id": concepto_id,
            "sub_ensamble_id": sub_ensamble_id,
            "cantidad": Decimal(renglon.cantidad),
            "origen": str(renglon.origen),
            "presupuesto_origen_id": presupuesto_origen_id,
            "orden": renglon.orden,
        }


# --- Generación: ensamble → presupuesto (skill §6) -----------------------


def _renglones_por_clave(filas: Sequence[dict]) -> dict[str, list[RenglonEnsamble]]:
    """Traduce filas de `RepositorioEnsambles.renglones_recursivos` al
    lenguaje del dominio (claves, §3.3) — mismo papel que
    `calcular_cpu.componentes_por_clave` para APU."""
    composiciones: dict[str, list[RenglonEnsamble]] = {}
    for fila in filas:
        clave_concepto = fila.get("concepto_clave")
        clave_sub_ensamble = fila.get("sub_ensamble_clave")
        composiciones.setdefault(str(fila["ensamble_clave"]), []).append(
            RenglonEnsamble(
                cantidad=Decimal(str(fila["cantidad"])),
                origen=OrigenCantidadEnsamble(str(fila["origen"])),
                clave_concepto=str(clave_concepto) if clave_concepto else None,
                clave_sub_ensamble=str(clave_sub_ensamble) if clave_sub_ensamble else None,
                orden=int(fila.get("orden") or 0),
            )
        )
    return composiciones


def _concepto_info_por_clave(filas: Sequence[dict]) -> dict[str, tuple[UUID, str]]:
    """``clave de concepto → (id, descripcion)`` — lo que hace falta para
    crear el nodo hoja (`nombre = concepto.descripcion`, mismo criterio que
    cada cargador de presupuesto)."""
    info: dict[str, tuple[UUID, str]] = {}
    for fila in filas:
        clave = fila.get("concepto_clave")
        if clave:
            info[str(clave)] = (
                UUID(str(fila["concepto_id"])),
                str(fila["concepto_descripcion"]),
            )
    return info


async def _precios_concepto(
    conceptos: RepositorioConceptos, filas: Sequence[dict]
) -> dict[str, PrecioUnitario]:
    """CPU vigente de cada concepto hoja alcanzable desde un ensamble: el
    de su propia explosión de APU si la tiene, o su CPU capturado si no
    (un `SUB-` cotizado a tanto alzado, §10.1 — mismo criterio que
    `PublicarVersionCPU`). La usan tanto `ExplotarEnsamble` (preview) como
    `GenerarDesdeEnsamble` (escritura) sobre las mismas filas de
    `renglones_recursivos`."""
    ids = sorted({UUID(str(f["concepto_id"])) for f in filas if f.get("concepto_id")})
    if not ids:
        return {}
    claves = sorted({str(f["concepto_clave"]) for f in filas if f.get("concepto_clave")})
    id_por_clave = {
        str(f["concepto_clave"]): UUID(str(f["concepto_id"]))
        for f in filas
        if f.get("concepto_clave")
    }

    crudas = await conceptos.composicion_recursiva_de(ids)
    composiciones, costos_insumo = componentes_por_clave(crudas)

    precios: dict[str, PrecioUnitario] = {}
    for clave in claves:
        if clave in composiciones:
            precios[clave] = explotar(
                clave, composiciones=composiciones, costos_insumo=costos_insumo
            ).precio
            continue
        capturado = await _precio_capturado(conceptos, id_por_clave[clave])
        if capturado is not None:
            precios[clave] = capturado
    return precios


async def _precio_capturado(
    conceptos: RepositorioConceptos, concepto_id: UUID
) -> PrecioUnitario | None:
    versiones = await conceptos.versiones_cpu(concepto_id)
    vigente = next(
        (v for v in versiones if bool(v.get("vigente")) and v.get("variante") is None),
        None,
    )
    if vigente is None:
        return None
    return PrecioUnitario(
        total=Dinero(Decimal(str(vigente["precio_unitario"]))),
        destajo=Dinero(Decimal(str(vigente["precio_destajo"]))),
    )


class ExplotarEnsamble:
    """`GET /ensambles/{ensamble_id}/explosion` (Control de obra y Super
    intendente, §11.2 — mismo alcance que `/conceptos/{id}/explosion`).

    Solo lectura: previsualiza costo y composición de un ensamble —con el
    `factor` de una instancia hipotética, si se da— sin crear ni tocar
    nada. Comparte la resolución de precios con `GenerarDesdeEnsamble`
    para que "lo que ves antes de generar" y "lo que se escribe al
    generar" nunca se calculen con dos caminos distintos.
    """

    def __init__(
        self, *, ensambles: RepositorioEnsambles, conceptos: RepositorioConceptos
    ) -> None:
        self._ensambles = ensambles
        self._conceptos = conceptos

    async def ejecutar(
        self, ensamble_id: UUID, *, factor: Decimal = Decimal(1)
    ) -> ExplosionEnsambleCalculada:
        ensamble = await self._ensambles.obtener(ensamble_id)
        if ensamble is None:
            raise EnsambleNoEncontrado(ensamble_id)
        clave = str(ensamble["clave"])

        filas = await self._ensambles.renglones_recursivos(ensamble_id)
        composiciones = _renglones_por_clave(filas)
        precios_concepto = await _precios_concepto(self._conceptos, filas)

        return explotar_ensamble(
            clave,
            composiciones=composiciones,
            precios_concepto=precios_concepto,
            factor=factor,
        )


def _existentes_por_clave(
    filas: Sequence[dict],
) -> tuple[dict[str, PartidaExistente], dict[str, UUID]]:
    """Traduce filas de `RepositorioGeneracionDePresupuesto.
    partidas_de_instancia` a lo que pide `reconciliar_generacion`.

    Una fila sin `partida_id` es un concepto de la receta que todavía no
    tiene partida en esta instancia — no es "existente", así que no entra
    al mapa (`reconciliar_generacion` lo clasifica como NUEVO por su sola
    ausencia)."""
    existentes: dict[str, PartidaExistente] = {}
    partida_id_por_clave: dict[str, UUID] = {}
    for fila in filas:
        if fila.get("partida_id") is None:
            continue
        clave = str(fila["concepto_clave"])
        actual = ValorPartida(
            cantidad=Decimal(str(fila["cantidad"])),
            precio_unitario=Decimal(str(fila["precio_unitario"])),
        )
        snapshot = None
        if fila.get("cantidad_generada") is not None:
            snapshot = ValorPartida(
                cantidad=Decimal(str(fila["cantidad_generada"])),
                precio_unitario=Decimal(str(fila["precio_unitario_generado"])),
            )
        existentes[clave] = PartidaExistente(actual=actual, snapshot=snapshot)
        partida_id_por_clave[clave] = UUID(str(fila["partida_id"]))
    return existentes, partida_id_por_clave


async def _receta_de_ensamble(
    *,
    ensambles: RepositorioEnsambles,
    conceptos: RepositorioConceptos,
    ensamble: dict,
    factor: Decimal,
) -> tuple[dict[str, ValorPartida], dict[str, tuple[UUID, str]]]:
    """Lo que el ensamble pide hoy, por concepto hoja, y de dónde sacar el id y
    la descripción de cada uno. Lo comparten Generación y Resolver: lo que se
    resuelve tiene que medirse con la misma receta que se generó."""
    ensamble_id = UUID(str(ensamble["id"]))
    filas = await ensambles.renglones_recursivos(ensamble_id)
    calculada = explotar_ensamble(
        str(ensamble["clave"]),
        composiciones=_renglones_por_clave(filas),
        precios_concepto=await _precios_concepto(conceptos, filas),
        factor=factor,
    )
    return receta_por_concepto(calculada.lineas), _concepto_info_por_clave(filas)


@dataclass(frozen=True, slots=True)
class ComandoGenerarDesdeEnsamble:
    presupuesto_id: UUID
    prototipo_id: UUID
    ensamble_id: UUID
    factor: Decimal
    nombre: str
    prototipo_nodo_id: UUID | None = None
    """El nodo de la instancia a regenerar. `None`: se crea una instancia
    nueva (§6 — Generación y regeneración son el mismo caso de uso; sin
    nodo previo todo concepto de la receta sale NUEVO)."""
    parent_id: UUID | None = None
    """Dónde colgar la instancia nueva en el árbol. Ignorado si
    `prototipo_nodo_id` ya apunta a una instancia existente."""
    orden: int = 0
    fuera_de_cohorte: bool = False
    """Confirma que se genera en un prototipo que no está en la cohorte del
    ensamble. Sin esto, generar fuera de la cohorte se rechaza
    (`FueraDeLaCohorte`): es una decisión explícita, no un descuido."""


@dataclass(frozen=True, slots=True)
class ReporteGeneracion:
    prototipo_nodo_id: UUID
    nuevos: tuple[str, ...]
    actualizados: tuple[str, ...]
    pendientes: tuple[RenglonGenerado, ...]
    """DESVINCULADO/CONFLICTO/SOBRA (skill §6, §8 regla 11): ninguno se
    escribió solo — aquí solo para que quien llama decida."""
    fuera_de_cohorte: bool = False
    """Se generó como extrapolación confirmada, no dentro de la cohorte."""


class GenerarDesdeEnsamble:
    """Botón explícito "Generar"/"Regenerar" (Control de obra y Super
    intendente, §11.2 — mismo rol que Extracción).

    Solo NUEVO y ACTUALIZADO se escriben sin preguntar
    (`domain.catalogos.ensamble.EstadoRenglonGenerado`): lo demás se
    reporta en `pendientes` y nunca se aplica solo — "nada sale del
    presupuesto sin que el usuario lo decida".
    """

    def __init__(
        self,
        *,
        ensambles: RepositorioEnsambles,
        conceptos: RepositorioConceptos,
        generacion: RepositorioGeneracionDePresupuesto,
        prototipos: RepositorioPrototipos,
        uow: UnidadDeTrabajo,
    ) -> None:
        self._ensambles = ensambles
        self._conceptos = conceptos
        self._generacion = generacion
        self._prototipos = prototipos
        self._uow = uow

    async def _comprobar_cohorte(
        self, cmd: ComandoGenerarDesdeEnsamble, ensamble: dict
    ) -> bool:
        """`True` si se genera fuera de la cohorte **con confirmación**.

        Dentro de la cohorte no hay nada que preguntar. Fuera de ella el
        ensamble no se usa (§5.7), salvo que quien genera lo confirme: es la
        salida que necesita una obra desde cero, que no tiene un prototipo
        anterior que declarar (WORKFLOWS §8.9)."""
        cohorte = await self._ensambles.cohorte(cmd.ensamble_id)
        if any(UUID(str(f["prototipo_id"])) == cmd.prototipo_id for f in cohorte):
            return False
        prototipo = await self._prototipos.obtener(cmd.prototipo_id)
        if prototipo is None:
            raise PrototipoNoEncontrado(
                f"El prototipo {cmd.prototipo_id} no existe o está fuera de tu alcance."
            )
        if not cmd.fuera_de_cohorte:
            raise FueraDeLaCohorte(
                str(ensamble["clave"]), cmd.prototipo_id, str(prototipo["clave"])
            )
        return True

    async def ejecutar(self, cmd: ComandoGenerarDesdeEnsamble) -> ReporteGeneracion:
        ensamble = await self._ensambles.obtener(cmd.ensamble_id)
        if ensamble is None:
            raise EnsambleNoEncontrado(cmd.ensamble_id)
        fuera_de_cohorte = await self._comprobar_cohorte(cmd, ensamble)

        receta, concepto_info = await _receta_de_ensamble(
            ensambles=self._ensambles,
            conceptos=self._conceptos,
            ensamble=ensamble,
            factor=cmd.factor,
        )

        async with self._uow:
            instancia_id = await self._resolver_instancia(cmd)

            filas_existentes = await self._generacion.partidas_de_instancia(
                presupuesto_id=cmd.presupuesto_id, instancia_id=instancia_id
            )
            existentes, partida_id_por_clave = _existentes_por_clave(filas_existentes)
            clasificados = reconciliar_generacion(receta=receta, existentes=existentes)

            nuevos: list[str] = []
            actualizados: list[str] = []
            pendientes: list[RenglonGenerado] = []

            for renglon in clasificados:
                if renglon.estado is EstadoRenglonGenerado.NUEVO:
                    assert renglon.receta is not None
                    concepto_id, nombre_concepto = concepto_info[renglon.clave_concepto]
                    await self._generacion.crear_partida_generada(
                        presupuesto_id=cmd.presupuesto_id,
                        prototipo_id=cmd.prototipo_id,
                        instancia_id=instancia_id,
                        concepto_id=concepto_id,
                        nombre=nombre_concepto,
                        cantidad=renglon.receta.cantidad,
                        precio_unitario=renglon.receta.precio_unitario,
                        importe=renglon.receta.cantidad * renglon.receta.precio_unitario,
                    )
                    nuevos.append(renglon.clave_concepto)
                elif renglon.estado is EstadoRenglonGenerado.ACTUALIZADO:
                    assert renglon.receta is not None
                    await self._generacion.actualizar_partida_generada(
                        partida_id_por_clave[renglon.clave_concepto],
                        cantidad=renglon.receta.cantidad,
                        precio_unitario=renglon.receta.precio_unitario,
                        importe=renglon.receta.cantidad * renglon.receta.precio_unitario,
                    )
                    actualizados.append(renglon.clave_concepto)
                else:
                    pendientes.append(renglon)

            await self._uow.commit()

        return ReporteGeneracion(
            prototipo_nodo_id=instancia_id,
            nuevos=tuple(nuevos),
            actualizados=tuple(actualizados),
            pendientes=tuple(pendientes),
            fuera_de_cohorte=fuera_de_cohorte,
        )

    async def _resolver_instancia(self, cmd: ComandoGenerarDesdeEnsamble) -> UUID:
        if cmd.prototipo_nodo_id is None:
            nodo = await self._generacion.crear_instancia(
                prototipo_id=cmd.prototipo_id,
                parent_id=cmd.parent_id,
                nombre=cmd.nombre,
                ensamble_id=cmd.ensamble_id,
                factor=cmd.factor,
                orden=cmd.orden,
            )
            return UUID(str(nodo["id"]))

        instancia = await self._generacion.obtener_instancia(cmd.prototipo_nodo_id)
        if instancia is None:
            raise InstanciaNoEncontrada(cmd.prototipo_nodo_id)
        if UUID(str(instancia["ensamble_id"])) != cmd.ensamble_id:
            raise EnsambleNoCoincideConInstancia(cmd.prototipo_nodo_id, cmd.ensamble_id)

        instancia_id = UUID(str(instancia["id"]))
        if Decimal(str(instancia["ensamble_factor"])) != cmd.factor:
            await self._generacion.actualizar_factor(instancia_id, cmd.factor)
        return instancia_id


# --- Resolver lo que Generación dejó pendiente (skill §6, regla 11) ------


@dataclass(frozen=True, slots=True)
class DecisionDeRenglon:
    """Lo que el usuario decidió para un concepto pendiente."""

    clave_concepto: str
    accion: AccionResolucion
    visto: ValorPartida | None = None
    """Lo que valía la partida cuando el usuario la vio (la cifra `actual` del
    reporte). Obligatorio con `USAR_ENSAMBLE`: es lo que permite no pisar una
    edición que nadie vio."""


@dataclass(frozen=True, slots=True)
class ComandoResolverPendientes:
    ensamble_id: UUID
    presupuesto_id: UUID
    prototipo_nodo_id: UUID
    decisiones: Sequence[DecisionDeRenglon]


@dataclass(frozen=True, slots=True)
class DecisionAplicada:
    clave_concepto: str
    accion: AccionResolucion


@dataclass(frozen=True, slots=True)
class ReporteResolucion:
    prototipo_nodo_id: UUID
    aplicadas: tuple[DecisionAplicada, ...]
    pendientes: tuple[RenglonGenerado, ...]
    """Lo que sigue sin decidir: nada de esto se tocó. "Conservar" es no
    decidir, así que un renglón conservado sigue aquí."""


class ResolverPendientesDeGeneracion:
    """`POST /ensambles/{id}/resolver` (Control de obra).

    Aplica, en lote y **todo o nada**, las decisiones que el usuario tomó sobre
    lo que Generación dejó pendiente. El sistema propuso (el reporte), el
    usuario decide, y lo decidido es reversible: no hay acción que saque algo
    del presupuesto (`AccionResolucion`).

    Cada decisión se vuelve a validar contra el estado de **ahora**: el
    servidor reclasifica la instancia con la receta de hoy y no confía en lo
    que la pantalla creía. Y la que reemplaza una partida solo se aplica si la
    partida sigue valiendo lo que el usuario vio.
    """

    def __init__(
        self,
        *,
        ensambles: RepositorioEnsambles,
        conceptos: RepositorioConceptos,
        generacion: RepositorioGeneracionDePresupuesto,
        uow: UnidadDeTrabajo,
    ) -> None:
        self._ensambles = ensambles
        self._conceptos = conceptos
        self._generacion = generacion
        self._uow = uow

    async def ejecutar(self, cmd: ComandoResolverPendientes) -> ReporteResolucion:
        claves = [d.clave_concepto for d in cmd.decisiones]
        repetidas = sorted({c for c in claves if claves.count(c) > 1})
        if repetidas:
            raise ErrorDeAPU(f"Hay más de una decisión para: {', '.join(repetidas)}.")
        for decision in cmd.decisiones:
            if (
                decision.accion is AccionResolucion.USAR_ENSAMBLE
                and decision.visto is None
            ):
                raise ErrorDeAPU(
                    f"Para usar el ensamble en {decision.clave_concepto!r} hay que mandar "
                    "lo que se vio de la partida (cantidad y precio): sin eso no se puede "
                    "saber si alguien la editó en el camino."
                )

        ensamble = await self._ensambles.obtener(cmd.ensamble_id)
        if ensamble is None:
            raise EnsambleNoEncontrado(cmd.ensamble_id)
        instancia = await self._generacion.obtener_instancia(cmd.prototipo_nodo_id)
        if instancia is None:
            raise InstanciaNoEncontrada(cmd.prototipo_nodo_id)
        if UUID(str(instancia["ensamble_id"])) != cmd.ensamble_id:
            raise EnsambleNoCoincideConInstancia(cmd.prototipo_nodo_id, cmd.ensamble_id)

        instancia_id = UUID(str(instancia["id"]))
        padre = UUID(str(instancia["parent_id"])) if instancia.get("parent_id") else None
        receta, _ = await _receta_de_ensamble(
            ensambles=self._ensambles,
            conceptos=self._conceptos,
            ensamble=ensamble,
            factor=Decimal(str(instancia["ensamble_factor"])),
        )

        async with self._uow:
            filas = await self._generacion.partidas_de_instancia(
                presupuesto_id=cmd.presupuesto_id, instancia_id=instancia_id
            )
            existentes, partida_por_clave = _existentes_por_clave(filas)
            nodo_por_clave = {
                str(f["concepto_clave"]): UUID(str(f["prototipo_nodo_id"]))
                for f in filas
                if f.get("partida_id") is not None
            }
            clasificados = {
                r.clave_concepto: r
                for r in reconciliar_generacion(receta=receta, existentes=existentes)
            }

            aplicadas: list[DecisionAplicada] = []
            for decision in cmd.decisiones:
                clave = decision.clave_concepto
                renglon = clasificados.get(clave)
                permitidas = (
                    acciones_permitidas(renglon.estado)
                    if renglon is not None
                    else frozenset()
                )
                if decision.accion not in permitidas:
                    raise DecisionNoAplicable(
                        clave,
                        renglon.estado if renglon is not None else None,
                        decision.accion,
                        permitidas,
                    )
                assert renglon is not None

                if decision.accion is AccionResolucion.USAR_ENSAMBLE:
                    assert renglon.receta is not None and decision.visto is not None
                    reemplazada = await self._generacion.reemplazar_partida_vista(
                        partida_por_clave[clave],
                        visto_cantidad=decision.visto.cantidad,
                        visto_precio_unitario=decision.visto.precio_unitario,
                        cantidad=renglon.receta.cantidad,
                        precio_unitario=renglon.receta.precio_unitario,
                        importe=renglon.receta.cantidad * renglon.receta.precio_unitario,
                    )
                    if not reemplazada:
                        raise PartidaCambioDesdeQueSeVio(clave)
                else:
                    await self._generacion.dejar_nodo_aparte(
                        nodo_por_clave[clave], parent_id=padre
                    )
                aplicadas.append(DecisionAplicada(clave, decision.accion))

            await self._uow.commit()

        decididas = {a.clave_concepto for a in aplicadas}
        pendientes = tuple(
            r
            for r in clasificados.values()
            if acciones_permitidas(r.estado) and r.clave_concepto not in decididas
        )
        return ReporteResolucion(
            prototipo_nodo_id=instancia_id,
            aplicadas=tuple(aplicadas),
            pendientes=pendientes,
        )
