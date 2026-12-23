"""Puertos del cuantificador (`plano`, `trazo`, `enlace_cuantificacion`,
`nota_plano`, migración 0057).

Spec §12.11 (inversión de dependencias: los puertos se declaran en la
aplicación y se implementan en el borde) · cerebro MODELO.md §1b.

Separados de `repositorios.py` por el mismo criterio que ya usa
`cargadores.py`: es un contexto propio (Cuantificación), con sus cuatro
tablas nuevas, y no una extensión de un puerto ya existente.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from obractrl.domain.cuantificacion.aportes import Aporte, AvisoDeToma
from obractrl.domain.cuantificacion.plan_de_escritura import PlanDeEscritura

__all__ = [
    "RepositorioEnlacesCuantificacion",
    "RepositorioNotasPlano",
    "RepositorioPlanos",
    "RepositorioTrazos",
]


@runtime_checkable
class RepositorioPlanos(Protocol):
    """Metadatos del plano ejecutivo (`plano`, migración 0057).

    El archivo ya está subido a R2 por `POST /evidencias/presigned`
    (mismo patrón que `expediente_doc`): `archivo_url` es la clave del
    objeto, nunca el binario.
    """

    async def crear(
        self,
        *,
        obra_id: UUID,
        nombre: str,
        archivo_url: str,
        version: int,
        capas: list[str] | None,
        subido_por: UUID,
    ) -> UUID: ...

    async def obtener(self, plano_id: UUID) -> dict[str, Any] | None: ...

    async def fijar_escala(
        self,
        plano_id: UUID,
        *,
        escala_m_por_unidad: Decimal,
        referencia: dict[str, Any],
        usuario_id: UUID,
    ) -> None:
        """Calibra (o recalibra) el plano (migración 0069). La geometría de los
        trazos no se toca: la escala se aplica al leer la medida."""
        ...

    async def fijar_vista(
        self,
        plano_id: UUID,
        *,
        rotacion_grados: int,
        volteo_horizontal: bool,
        volteo_vertical: bool,
    ) -> None:
        """Cómo se ve el plano (migración 0087): rotación y espejo. Solo presentación."""
        ...

    async def obra_visible(self, obra_id: UUID) -> bool:
        """¿La obra existe y entra en el alcance de quien consulta (RLS)?
        Para responder 404 en vez de una lista vacía que se confunde con "esta
        obra no tiene planos"."""
        ...

    async def listar_de_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Planos de una obra con `n_trazos` y `n_trazos_por_revisar` (los
        trazados sobre una versión anterior del plano, MODELO.md §1b "Si el
        plano cambia")."""
        ...


@runtime_checkable
class RepositorioTrazos(Protocol):
    """Geometrías trazadas sobre un plano (`trazo`, migración 0057).

    `crear` recibe la geometría como **WKT** (MODELO.md §1b, Decisión 3 de
    3: "la secuencia de puntos se arma directo como texto WKT ... y
    `ST_GeomFromText` la convierte a geometría nativa de un solo golpe") y
    persiste el tipo nativo de PostGIS — el texto se descarta, nunca es una
    copia paralela de la fuente de verdad.
    """

    async def crear(
        self,
        *,
        plano_id: UUID,
        version_plano: int,
        capa: str | None,
        geometria_wkt: str,
        fuente: str,
        autor_id: UUID,
        grosor_m: Decimal | None = None,
        alineacion: str | None = None,
        forma: dict[str, Any] | None = None,
        pendiente_pct: Decimal | None = None,
    ) -> UUID: ...

    async def tipo_de_geometria(self, geometria_wkt: str) -> str:
        """`ST_GeometryType` del WKT: `ST_Polygon`, `ST_LineString`, `ST_Point`..."""
        ...

    async def motivo_de_hueco_invalido(self, trazo_id: UUID, geometria_wkt: str) -> str | None:
        """Por qué ese WKT no puede ser un hueco del trazo, o `None` si puede."""
        ...

    async def eliminar(self, trazo_id: UUID) -> None:
        """Borra el trazo con sus enlaces y huecos (cascada)."""
        ...

    async def transformar(
        self,
        trazo_id: UUID,
        *,
        dx: Decimal,
        dy: Decimal,
        grados: Decimal,
        pivote: tuple[Decimal, Decimal] | None,
    ) -> tuple[Decimal, Decimal] | None:
        """Mueve el trazo `(dx, dy)` unidades de plano, o lo gira `grados` alrededor de `pivote`
        (el centro de su caja si no se da), **junto con sus huecos**. Una cosa o la otra: con
        `grados` distinto de cero gira y `dx`, `dy` se ignoran. Un punto con forma recibe también el
        giro en `forma.rotacion_grados`, para que copiarlo conserve su orientación. Devuelve el
        pivote usado cuando giró (lo necesita quien quiera deshacerlo), o `None` si solo movió."""
        ...

    async def es_linea(self, trazo_id: UUID) -> bool:
        """Si el trazo es una línea (un muro): lo único donde se coloca un vano."""
        ...

    async def crear_vano(
        self,
        *,
        trazo_id: UUID,
        clave: str,
        tipo: str,
        ancho_m: Decimal,
        alto_m: Decimal,
        antepecho_m: Decimal,
        piezas: int,
        posicion_m: Decimal | None,
        autor_id: UUID,
        lado_muro: int = 0,
        elemento_uid: str | None = None,
        version_id: UUID | None = None,
        concepto_id: UUID | None = None,
        jambas: bool | None = None,
    ) -> UUID: ...

    async def version_de_vano(self, *, version_id: UUID | None = None, clave: str | None = None, tipo: str | None = None) -> dict[str, Any] | None:
        """El tipo de vano del catálogo (P-01, V-02…) por id o por clave: `{id, clave, tipo, concepto_id, jambas}`; `None` si no existe."""
        ...

    async def concepto_existe(self, concepto_id: UUID) -> bool: ...

    async def vanos_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los vanos (no castillos) de los tramos de la obra que tienen concepto por pieza: `{vano_id, trazo_id, clave, piezas, concepto_id, concepto_clave, concepto_unidad, espacio_id,
        espacio_comparte_id, espacio_reparto_pct, nivel_id, etapa_id}`. Lo que alimenta las tomas por pieza."""
        ...

    async def fijar_tipo_del_vano(self, vano_id: UUID, version_id: UUID) -> None:
        """El vano pasa a ser de ese tipo: toma su clave, su tipo y sus medidas (ancho, alto, antepecho); su concepto y sus jambas propios se quitan para que siga al tipo."""
        ...

    async def datos_del_vano(self, vano_id: UUID) -> dict[str, Any] | None:
        """`{id, trazo_id, clave, tipo, ancho_m, posicion_m}` del vano; `None` si no existe o no es visible."""
        ...

    async def fijar_concepto_o_jambas_del_vano(self, vano_id: UUID, *, concepto: tuple[UUID | None] | None = None, jambas: tuple[bool | None] | None = None) -> None:
        """El concepto por pieza y las jambas PROPIAS del vano (`(None,)` vuelve a los de su tipo; `None` no toca)."""
        ...

    async def largo_del_eje(self, trazo_id: UUID) -> Decimal: ...

    async def quitar_instancias_de_plantilla(self, trazo_id: UUID, uids: list[str] | None = None) -> int: ...

    async def admite_vano(self, trazo_id: UUID) -> bool: ...

    async def trazo_del_vano(self, vano_id: UUID) -> UUID | None: ...

    async def vanos_del_plano(self, plano_id: UUID) -> list[dict[str, Any]]: ...

    async def obras_con_piezas_del_tipo(self, version_id: UUID) -> list[UUID]: ...

    async def trazos_con_vanos_del_tipo(self, version_id: UUID) -> list[UUID]:
        """Los tramos que tienen algún vano de este tipo de vano del catálogo (para recalcular sus castillos y sus tomas cuando el tipo cambia de concepto o de jambas)."""
        ...

    async def mover_vano(self, vano_id: UUID, posicion_m: Decimal) -> None: ...

    async def quitar_vano(self, vano_id: UUID) -> None: ...

    async def vanos_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]: ...

    async def muro_de_trazo(self, trazo_id: UUID) -> dict[str, Any]: ...

    async def altura_base_de_trazo(self, trazo_id: UUID) -> Decimal: ...

    async def fijar_plantilla_del_trazo(self, trazo_id: UUID, plantilla_id: UUID) -> None: ...

    async def versiones_de_la_plantilla(self, plantilla_id: UUID) -> list[dict[str, Any]]: ...

    async def fijar_nivel_piso_techo(self, trazo_id: UUID, nivel_id: UUID | None) -> None:
        """Deja en el muro el nivel (altura de piso a techo) que se eligió al trazar; `None` lo quita (0214)."""
        ...

    async def altura_base_con_origen(self, trazo_id: UUID) -> tuple[Decimal, str]: ...

    async def altura_de_la_conversion(self, trazo_id: UUID) -> Decimal | None: ...

    async def conversion_de_altura(self, trazo_id: UUID) -> dict[str, Any] | None:
        """La conversión vigente con que se mide el muro por altura (m² o m³): sus `tramos` lógicos, sus `partes` o su `alt`. `None` si no tiene."""
        ...

    async def revestimiento_de_trazo(self, trazo_id: UUID) -> dict[str, Any]: ...

    async def ligar_revestimiento(self, *, trazo_id: UUID, muro_id: UUID | None, cara: str | None) -> None: ...

    async def clasificacion_de_muro(self, trazo_id: UUID) -> dict[str, Any]: ...

    async def clasificar_muro(
        self,
        *,
        trazo_id: UUID,
        tipo: str | None,
        acabado: dict[str, Any] | None,
        material: str | None = None,
        ubicacion: str | None = None,
        plantilla_id: UUID | None = None,
    ) -> None: ...

    async def plantilla_de_muro(self, trazo_id: UUID) -> dict[str, Any] | None: ...

    async def fijar_ubicacion_de_muro(self, trazo_id: UUID, ubicacion: str) -> None: ...

    async def fijar_hoja(self, vano_id: UUID, *, bisagra: int, lado_hoja: int, apertura_grados: int) -> None: ...

    async def uniones_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]: ...

    async def candidatos_de_union(self, trazo_id: UUID, radio_m: Decimal) -> list[dict[str, Any]]: ...

    async def fijar_union(self, *, trazo_id: UUID, extremo: str, op: str, con_trazo_id: UUID, autor_id: UUID) -> None: ...

    async def quitar_union(self, *, trazo_id: UUID, extremo: str) -> None: ...

    async def fusionar(self, *, trazo_id: UUID, con_trazo_id: UUID, tolerancia_m: Decimal) -> str | None: ...

    async def fijar_muro(
        self,
        *,
        trazo_id: UUID,
        altura_m: Decimal | None,
        caras: int,
        cara: str | None,
        partes: list[dict[str, Any]] | None,
        factor: Decimal,
    ) -> int: ...

    async def crear_hueco(self, *, trazo_id: UUID, geometria_wkt: str, autor_id: UUID) -> UUID:
        """Un hueco es un trazo hijo (`hueco_de`) que resta del área del padre; sin enlaces."""
        ...

    async def motivo_de_geometria_invalida(self, geometria_wkt: str) -> str | None:
        """Por qué el WKT no sirve para medir (no es WKT, está vacío o es
        inválido —bordes que se cruzan—), o `None` si sirve. PostGIS acepta un
        polígono con bordes cruzados y mide 0: sin esta guarda el trazo sumaría
        cero en silencio."""
        ...

    async def obtener(self, trazo_id: UUID) -> dict[str, Any] | None:
        """El trazo (sin geometría) o `None` si no existe o RLS no lo deja ver."""
        ...

    async def crear_propuesta(
        self,
        *,
        plano_id: UUID,
        version_plano: int,
        geometria_wkt: str,
        autor_id: UUID,
        origen: str,
        actividad_id: UUID,
        medida: str,
        confianza: Decimal | None,
    ) -> UUID:
        """Un trazo propuesto por una herramienta automática: sin enlaces, no suma nada (0092)."""
        ...

    async def propuestas(self, plano_id: UUID, trazo_ids: list[UUID]) -> list[dict[str, Any]]:
        """Las propuestas pendientes de esos trazos."""
        ...

    async def aceptar_propuesta(self, trazo_id: UUID) -> None:
        """La propuesta deja de serlo (su enlace ya se creó)."""
        ...

    async def para_traer(self, trazo_id: UUID) -> dict[str, Any] | None:
        """El trazo con su geometría en WKT y lo que lo describe, para repetirlo en otra versión."""
        ...

    async def huecos_de(self, trazo_id: UUID) -> list[str]:
        """Los huecos de un trazo, cada uno como WKT."""
        ...

    async def trasladar(self, geometria_wkt: str, dx: Decimal, dy: Decimal) -> str:
        """El WKT corrido (dx, dy) unidades de plano."""
        ...

    async def aprobar(self, *, trazo_id: UUID, aprobador_id: UUID) -> bool:
        """Marca el trazo como aprobado **solo si aún no lo estaba**. `True` si
        esta llamada lo aprobó, `False` si ya tenía aprobación (que no se pisa:
        quién y cuándo aprobó primero es un hecho)."""
        ...

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Trazos de un plano con su geometría ya en **GeoJSON** (dict) y
        todos sus enlaces —vigentes y reemplazados— con `medida_valor`
        calculado (MODELO.md §1b, "Cómo viaja la geometría hacia el
        frontend"). GeoJSON se genera al leer; nunca se guarda."""
        ...


@runtime_checkable
class RepositorioEnlacesCuantificacion(Protocol):
    """`enlace_cuantificacion` (migración 0057): qué nodo alimenta cada
    trazo, con qué medida y qué factor, y si sigue vigente.
    """

    async def crear(
        self,
        *,
        trazo_id: UUID,
        actividad_id: UUID | None,
        prototipo_nodo_id: UUID | None,
        medida: str,
        factor: Decimal,
        vigente: bool = True,
        matriz_concepto_id: UUID | None = None,
        asignacion_id: UUID | None = None,
        conversion: dict[str, Any] | None = None,
    ) -> UUID: ...

    async def obtener(self, enlace_id: UUID) -> dict[str, Any] | None: ...

    async def altura_base_de_trazo(self, trazo_id: UUID) -> Decimal: ...

    async def calcular_conversion(self, trazo_id: UUID, conversion: dict[str, Any]) -> dict[str, Any]: ...

    async def unidad_del_concepto(self, enlace: dict[str, Any]) -> str | None: ...

    async def hermanos_del_mismo_tipo(self, enlace: dict[str, Any]) -> list[dict[str, Any]]: ...

    async def vigentes_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Los enlaces vigentes de un trazo, uno por uno."""
        ...

    async def nodos_vigentes_de_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Los nodos distintos a los que enlaza, vigentes, un trazo."""
        ...

    async def marcar_no_vigente(self, enlace_id: UUID) -> None:
        """`ReemplazarEnlace`: acción explícita y manual (MODELO.md §1b,
        "depende de que quien traza reemplace el enlace a mano, nunca de
        un emparejamiento automático por cercanía espacial"). El enlace
        queda como evidencia, nunca se borra."""
        ...

    async def enlaces_de_nodo(
        self,
        *,
        tipo_nodo: str,
        actividad_id: UUID | None,
        prototipo_nodo_id: UUID | None,
        matriz_concepto_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        """Todos los enlaces —vigentes y no vigentes— de un mismo nodo (con `matriz_concepto_id`,
        solo los de esa matriz interna de la actividad; sin él, solo los de la actividad entera), con
        su `medida_valor` ya calculado (`ST_Area`/`ST_Perimeter`/
        `ST_Length` sobre `trazo.geometria`, o `1` si `medida == 'conteo'`)
        y su `factor`, para que
        `domain.cuantificacion.reglas.cantidad_medida` sume los vigentes
        (§12.11: el cálculo con PostGIS y el filtro de vigencia están
        separados a propósito — esta consulta solo calcula, el dominio
        decide qué sumar)."""
        ...

    async def nodos_vigentes_de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los nodos distintos (`tipo_nodo`, `actividad_id`, `prototipo_nodo_id`)
        a los que enlazan, vigentes, los trazos de un plano: lo que hay que
        recalcular cuando cambia su escala (migración 0069)."""
        ...

    async def de_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Todos los enlaces de los planos de una obra, con la descripción y la
        cantidad base de su nodo (`actividad` o `prototipo_nodo`) y si el
        trazo quedó sobre una versión anterior del plano. Misma separación que
        `enlaces_de_nodo`: aquí solo se calcula, el dominio decide qué sumar."""
        ...


@runtime_checkable
class RepositorioNotasPlano(Protocol):
    """`nota_plano` (migración 0057): anotación sin cantidad."""

    async def crear(
        self,
        *,
        plano_id: UUID,
        version_plano: int,
        ubicacion_wkt: str,
        autor_id: UUID,
        texto: str,
        actividad_id: UUID | None,
        tipo: str = "nota",
        destino_wkt: str | None = None,
    ) -> UUID: ...

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]: ...


@runtime_checkable
class RepositorioMatrices(Protocol):
    """Las matrices internas de una actividad —un insumo de la receta que es otra matriz— y su
    cantidad medida en esa obra (migración 0085; cerebro D-583)."""

    async def fijar_cantidad(
        self, *, actividad_id: UUID, concepto_id: UUID, cantidad: Decimal | None, origen: str = "trazos"
    ) -> None:
        """Escribe la cantidad medida (derivada de los enlaces vigentes) de una matriz; `None`
        la deja sin medir."""
        ...

    async def aplicar_aportes(self, obra_id: UUID, aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> list[UUID]:
        """La escritura única (fase 0.4): aplica los aportes de elementos, zonas y espacios a las matrices de la obra (D-639) y devuelve las actividades a recalcular.
        `partidas_de_espacio` (0143) son las partidas del árbol que están dentro de un espacio: lo que cae en una se escribe solo en ella. Las reglas contra el doble
        conteo (R1 lo medido manda, R2 partida de espacio exclusiva, R3 enrutadas) son las de `domain.cuantificacion.aportes`."""
        ...

    async def planear_aportes(self, obra_id: UUID, aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> PlanDeEscritura:
        """El plan que `aplicar_aportes` ejecuta (qué se escribe y qué se queda fuera, con su motivo), sin escribir nada."""
        ...

    async def avisos_de_aportes(self, obra_id: UUID, aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> list[AvisoDeToma]:
        """Los aportes que `aplicar_aportes` no escribe por ser ambiguos (sin nivel, espacio ni partida y con varias actividades candidatas): la misma decisión, dicha como aviso."""
        ...

    async def de_si_misma(self, actividad_id: UUID) -> Decimal | None:
        """Lo que el concepto de la actividad toma de un elemento (D-639), o `None`."""
        ...

    async def tomas_propias(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Actividades de la obra cuyo concepto toma de un elemento: `{actividad_id, cantidad, descripcion, cant_base}`."""
        ...

    async def la_que_cuenta(self, actividad_id: UUID) -> dict[str, Any] | None:
        """La matriz que da la cantidad de la actividad (0118, D-636): `{concepto_id, cantidad}` o `None`."""
        ...

    async def fijar_la_que_cuenta(self, actividad_id: UUID, concepto_id: UUID | None) -> None: ...

    async def unidades(self, actividad_id: UUID, concepto_id: UUID) -> tuple[str | None, str | None]:
        """`(unidad de la matriz, unidad del concepto de la actividad)`."""
        ...

    async def arbol_de_actividad(self, actividad_id: UUID) -> dict[str, Any] | None:
        """`{actividad_id, concepto_clave, cant_base, precio_unitario, matrices: [...]}` con las
        matrices internas del concepto de la actividad, a cualquier profundidad, o `None` si no se
        ve. Cada matriz: `{concepto_id, padre_id, nivel, clave, descripcion, unidad, ruta,
        cantidad_unitaria, acumulada, precio_unitario, cantidad_medida}`."""
        ...


@runtime_checkable
class RepositorioMediciones(Protocol):
    """`medicion` y `medicion_asignacion` (migración 0088): la capa sombra del cuantificador."""

    async def crear(
        self, *, plano_id: UUID, nombre: str, tipo: str, parent_id: UUID | None, autor_id: UUID
    ) -> UUID: ...

    async def obtener(self, medicion_id: UUID) -> dict[str, Any] | None:
        """`{id, plano_id, parent_id, nombre, tipo}` o `None` si no existe o está fuera de alcance."""
        ...

    async def existe_hermana(
        self, *, plano_id: UUID, parent_id: UUID | None, nombre: str, excepto: UUID | None = None
    ) -> bool: ...

    async def renombrar(self, medicion_id: UUID, nombre: str) -> None: ...

    async def eliminar(self, medicion_id: UUID) -> None: ...

    async def dependencias(self, medicion_id: UUID) -> dict[str, int]:
        """`{hijas, asignaciones}`: lo que impide borrarla."""
        ...

    async def con_ancestros(self, medicion_id: UUID) -> list[UUID]:
        """Ella y las que la contienen, de la más cercana a la raíz."""
        ...

    async def con_descendientes(self, medicion_id: UUID) -> list[UUID]:
        """Ella y las que contiene, a cualquier profundidad."""
        ...

    async def info_de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """`{plano_id, geometria, tiene_forma, medicion_id}` del trazo (`geometria` = `ST_GeometryType`)."""
        ...

    async def poner_trazo(self, trazo_id: UUID, medicion_id: UUID | None) -> None: ...

    async def trazos_de(self, medicion_ids: list[UUID]) -> list[UUID]: ...

    async def asignaciones_de(self, medicion_ids: list[UUID]) -> list[dict[str, Any]]:
        """`{id, medicion_id, actividad_id, matriz_concepto_id, medida, factor}` de esas mediciones."""
        ...

    async def crear_asignacion(
        self,
        *,
        medicion_id: UUID,
        actividad_id: UUID,
        matriz_concepto_id: UUID | None,
        medida: str,
        factor: Decimal,
        autor_id: UUID,
        usa_peso: bool = False,
    ) -> UUID: ...

    async def obtener_asignacion(self, asignacion_id: UUID) -> dict[str, Any] | None: ...

    async def eliminar_asignacion(self, asignacion_id: UUID) -> None: ...

    async def poner_elemento(self, medicion_id: UUID, elemento_id: UUID | None) -> None: ...

    async def unidad_de_actividad(self, actividad_id: UUID) -> str | None:
        """La unidad (`kg`, `m2`…) del concepto de una actividad."""
        ...

    async def asignaciones_con_peso(self, elemento_id: UUID) -> list[dict[str, Any]]:
        """Las asignaciones que usan el peso de ese elemento, con la unidad de su concepto."""
        ...

    async def fijar_factor_asignacion(self, asignacion_id: UUID, factor: Decimal) -> None: ...

    async def enlaces_de_asignacion(self, asignacion_id: UUID) -> list[dict[str, Any]]:
        """Los enlaces vigentes que nacieron de esa asignación: `{id, trazo_id}`."""
        ...

    async def asignacion_equivalente(
        self,
        *,
        medicion_ids: list[UUID],
        actividad_id: UUID,
        matriz_concepto_id: UUID | None,
        medida: str,
    ) -> bool:
        """¿Alguna de esas mediciones ya alimenta ese mismo concepto con esa misma medida?"""
        ...

    async def enlace_vigente_equivalente(
        self,
        *,
        trazo_id: UUID,
        actividad_id: UUID,
        matriz_concepto_id: UUID | None,
        medida: str,
    ) -> bool: ...

    async def actividad_de_la_obra(self, actividad_id: UUID, plano_id: UUID) -> bool:
        """¿La actividad es de la misma obra que el plano?"""
        ...

    async def de_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las mediciones de un plano con sus asignaciones y lo que miden (ella y sus submediciones)."""
        ...


@runtime_checkable
class RepositorioElementos(Protocol):
    """`elemento` (migración 0089): un elemento de obra con peso (K1)."""

    async def crear(self, *, nombre: str, tipo: str, peso_kg: Decimal, autor_id: UUID) -> UUID: ...

    async def obtener(self, elemento_id: UUID) -> dict[str, Any] | None: ...

    async def listar(self) -> list[dict[str, Any]]:
        """Con cuántas mediciones lo usan: `n_mediciones`."""
        ...

    async def existe_nombre(self, nombre: str, excepto: UUID | None = None) -> bool: ...

    async def actualizar(self, elemento_id: UUID, *, nombre: str | None, peso_kg: Decimal | None) -> None: ...

    async def eliminar(self, elemento_id: UUID) -> None: ...

    async def uso(self, elemento_id: UUID) -> dict[str, int]:
        """`{mediciones, asignaciones_con_peso}`: lo que impide borrarlo."""
        ...
