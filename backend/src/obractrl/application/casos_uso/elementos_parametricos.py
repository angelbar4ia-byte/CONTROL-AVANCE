"""Elementos paramétricos del catálogo (D-602, D-604): alta, cambio, baja y la receta de cada uno.

Quién los define (Control de obra y Costos) lo decide la API. La receta no se guarda: se calcula al leer con
`domain.cuantificacion.elementos_parametricos`, así un cambio de constantes llega a todos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import MedicionNoEncontrada
from obractrl.application.casos_uso.tomas_de_elemento import (
    filas_de_toma,
    totales_de_trazos,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.autorizacion_de_elementos import (
    diferencias,
    estado_de_alta,
    requiere_autorizacion_el_cambio,
    siguiente_version,
)
from obractrl.domain.cuantificacion.clasificacion_de_elementos import (
    ElementoDuplicado,
    firma_de_elemento,
    validar_clasificacion,
    validar_posicion,
)
from obractrl.domain.cuantificacion.elementos_parametricos import (
    GEOMETRIA_DEL_TIPO,
    MATERIALES_DE_UN_ELEMENTO,
    ErrorDeElementoParametrico,
    normalizar_parametros,
    receta,
    toma_por_unidad,
)
from obractrl.domain.cuantificacion.materiales_de_elemento import (
    claves_de_materiales,
    normalizar_materiales,
    validar_materiales,
)
from obractrl.domain.cuantificacion.versiones_de_concepto import (
    decidir_version,
    fotografia_del_elemento,
    huella_de_parametros,
)

__all__ = ["ComandoCrearElementoParametrico", "ElementoParametricoNoEncontrado", "GestionarElementosParametricos", "ResultadoDelCambio"]


_NOMBRE_DE_GEOMETRIA = {"punto": "un punto", "linea": "una línea", "area": "un área"}


class ElementoParametricoNoEncontrado(MedicionNoEncontrada):
    """El elemento no existe o está fuera de tu alcance."""


@dataclass(frozen=True, slots=True)
class ComandoCrearElementoParametrico:
    clave: str
    nombre: str
    tipo: str
    parametros: dict[str, Any]
    autor_id: UUID
    categoria: str | None = None
    subcategoria: str | None = None
    materiales: dict[str, Any] | None = None
    rol: str | None = None
    """El rol de quien lo crea: el elemento de Control de obra nace autorizado (versión 1); el de Costos, pendiente. Sin rol (uso
    interno) nace autorizado."""


@dataclass(frozen=True, slots=True)
class ResultadoDelCambio:
    """Lo que pasó con un cambio: se aplicó (Control de obra) o quedó como propuesta pendiente (Costos sobre un elemento autorizado)."""

    aplicado: bool
    elemento_id: UUID
    revision_id: UUID | None = None
    version: int | None = None
    resumen: str = ""


def _texto(valor: str, que: str, maximo: int) -> str:
    limpio = " ".join(valor.split())
    if not limpio:
        raise ErrorDeElementoParametrico(f"El elemento necesita {que}.")
    if len(limpio) > maximo:
        raise ErrorDeElementoParametrico(f"{que.capitalize()} no puede pasar de {maximo} caracteres.")
    return limpio


def _con_receta(fila: dict[str, Any]) -> dict[str, Any]:
    parametros = normalizar_parametros(fila["tipo"], dict(fila["parametros"] or {}))
    return {**fila, "parametros": parametros, "receta": receta(fila["tipo"], parametros)}


class GestionarElementosParametricos:
    def __init__(
        self,
        *,
        elementos: Any,
        uow: UnidadDeTrabajo,
        sincronizador: Any | None = None,
        insumos: Any | None = None,
        versiones: Any | None = None,
        versiones_de_concepto: Any | None = None,
    ) -> None:
        self._elementos = elementos
        # Las versiones del concepto (`version_concepto`, 0096/0205): cada cambio de parámetros del elemento crea una por cada concepto que toma de él.
        self._versiones_de_concepto = versiones_de_concepto
        # El historial de propuestas y versiones (0130); sin él, el elemento no lleva versiones por autorización.
        self._versiones = versiones
        self._uow = uow
        # La base de insumos: con ella se comprueba que los materiales que elige el elemento existen y son de sus familias.
        self._insumos = insumos
        # Lo que un concepto toma de un elemento escribe la cantidad medida de su matriz (D-639).
        self._sincronizador = sincronizador

    async def _sincronizar_obras_con(self, elemento_id: UUID | None) -> None:
        if self._sincronizador is not None:
            await self._sincronizador.de_las_obras_con(elemento_id)

    async def sincronizar_obra(self, obra_id: UUID) -> None:
        """Rehace las cantidades que las matrices de la obra toman de los elementos colocados."""
        if self._sincronizador is None:
            return
        async with self._uow:
            await self._sincronizador.de_la_obra(obra_id)
            await self._uow.commit()

    async def listar(self) -> list[dict[str, Any]]:
        return [_con_receta(f) for f in await self._elementos.listar()]

    async def _materiales_validos(self, tipo: str, materiales: dict[str, Any] | None) -> dict[str, Any]:
        """Normaliza los materiales y comprueba cada insumo elegido contra la base: existe, es un material y es de una de las
        familias de su parte y de su tipo de elemento (M-25)."""
        limpios = normalizar_materiales(materiales)
        if not limpios:
            return limpios
        if self._insumos is None:
            raise ErrorDeElementoParametrico("No se pueden elegir materiales: falta la base de insumos.")
        claves = [c for _, c in claves_de_materiales(limpios)]
        encontrados = await self._insumos.por_claves(claves)
        validar_materiales(tipo, limpios, {c: (encontrados[c.upper()][1] if c.upper() in encontrados else None) for c in claves})
        return limpios

    async def _sin_duplicado(self, firma: str, *, salvo: UUID | None = None) -> None:
        """M-29: un elemento igual a otro no se guarda; se usa el existente."""
        igual = await self._elementos.buscar_duplicado(firma, salvo=salvo)
        if igual is not None:
            raise ElementoDuplicado(igual["clave"], igual["id"])

    async def crear(self, cmd: ComandoCrearElementoParametrico) -> UUID:
        clave = _texto(cmd.clave, "una clave", 20).upper()
        nombre = _texto(cmd.nombre, "un nombre", 80)
        parametros = normalizar_parametros(cmd.tipo, cmd.parametros)
        categoria, subcategoria = validar_clasificacion(cmd.tipo, cmd.categoria, cmd.subcategoria)
        materiales = await self._materiales_validos(cmd.tipo, cmd.materiales)
        if await self._elementos.clave_en_uso(clave):
            raise ErrorDeElementoParametrico(f"Ya existe un elemento con la clave {clave}.")
        firma = firma_de_elemento(categoria, subcategoria, cmd.tipo, parametros, materiales)
        await self._sin_duplicado(firma)
        estado = estado_de_alta(cmd.rol) if cmd.rol is not None else "autorizado"
        async with self._uow:
            nuevo: UUID = await self._elementos.crear(
                clave=clave, nombre=nombre, tipo=cmd.tipo, parametros=parametros, autor_id=cmd.autor_id,
                categoria=categoria, subcategoria=subcategoria, firma=firma, materiales=materiales, estado_autorizacion=estado,
            )
            if self._versiones is not None and cmd.rol is not None and estado == "autorizado":
                # Control de obra no pide autorización: el alta queda como su versión 1.
                await self._registrar_version(nuevo, f"Alta del elemento {clave}", cmd.autor_id, cmd.rol, version=1)
            await self._uow.commit()
        return nuevo

    async def _registrar_version(
        self, elemento_id: UUID, resumen: str, usuario_id: UUID, rol: str, *, version: int | None = None, detalle: dict[str, Any] | None = None
    ) -> int:
        """Guarda como versión autorizada un cambio que Control de obra hace (o el alta de su elemento)."""
        raiz = await self._versiones.raiz_de(elemento_id)
        numero = version if version is not None else siguiente_version(await self._versiones.autorizadas(raiz, None))
        await self._versiones.registrar(
            elemento_id=elemento_id, raiz_id=raiz, fila_id=None, clase="elemento", estado="autorizada", version=numero,
            resumen=resumen, detalle=detalle or {}, propuso_id=usuario_id, propuso_rol=rol, decidio_id=usuario_id, decidio_rol=rol,
        )
        return numero

    async def validar_posicion(self, elemento_id: UUID, posicion: str) -> None:
        """La posición en que el muro coloca el elemento debe ser una de las que permite su subcategoría (M-32)."""
        elemento = await self._elemento(elemento_id)
        validar_posicion(elemento["categoria"], elemento["subcategoria"], posicion)

    async def actualizar(
        self,
        elemento_id: UUID,
        *,
        clave: str | None,
        nombre: str | None,
        parametros: dict[str, Any] | None,
        autor_id: UUID | None = None,
        categoria: str | None = None,
        subcategoria: str | None = None,
        materiales: dict[str, Any] | None = None,
        rol: str | None = None,
        validar_solamente: bool = False,
        confirmar: bool = True,
    ) -> UUID:
        """Cambia un elemento. `materiales`, si viene, **reemplaza** los que tenía (`{}` los quita); sin él se conservan. Devuelve el id de la versión vigente (otro, si hubo que crear una versión nueva).

        Con `rol` (Control de obra) el cambio de un elemento autorizado queda guardado como su versión siguiente. Con
        `validar_solamente` comprueba todo lo que comprobaría al guardar y no escribe nada (así se valida una propuesta). Con `confirmar=False` no cierra la transacción: quien llama
        la cierra junto con lo suyo (autorizar una propuesta guarda el cambio y su versión de una sola vez)."""
        actual = await self._elementos.obtener(elemento_id)
        if actual is None:
            raise ElementoParametricoNoEncontrado(f"El elemento {elemento_id} no existe o está fuera de tu alcance.")
        nueva_clave = _texto(clave, "una clave", 20).upper() if clave is not None else actual["clave"]
        nuevo_nombre = _texto(nombre, "un nombre", 80) if nombre is not None else actual["nombre"]
        # Los parámetros que no vienen se conservan: se cambia un número sin repetir todo el armado.
        nuevos = normalizar_parametros(actual["tipo"], {**(actual["parametros"] or {}), **(parametros or {})})
        if await self._elementos.clave_en_uso(nueva_clave, salvo=elemento_id):
            raise ErrorDeElementoParametrico(f"Ya existe un elemento con la clave {nueva_clave}.")
        cambia_la_receta = nuevos != normalizar_parametros(actual["tipo"], dict(actual["parametros"] or {}))
        # Cambiar la categoría sin la subcategoría pasa a la primera de la nueva; la subcategoría sola cambia dentro de la actual.
        nueva_categoria, nueva_subcategoria = validar_clasificacion(
            actual["tipo"],
            categoria if categoria is not None else actual["categoria"],
            subcategoria if subcategoria is not None else (actual["subcategoria"] if categoria is None else None),
        )
        cambia_la_clasificacion = (nueva_categoria, nueva_subcategoria) != (actual["categoria"], actual["subcategoria"])
        anteriores = dict(actual.get("materiales") or {})
        nuevos_materiales = anteriores if materiales is None else await self._materiales_validos(actual["tipo"], materiales)
        cambian_los_materiales = nuevos_materiales != anteriores
        firma = actual.get("firma")
        if cambia_la_receta or cambia_la_clasificacion or cambian_los_materiales:
            # M-29: el elemento cambiado no puede quedar igual a otro. La subcategoría y los materiales forman parte de la identidad (M-32).
            firma = firma_de_elemento(nueva_categoria, nueva_subcategoria, actual["tipo"], nuevos, nuevos_materiales)
            await self._sin_duplicado(firma, salvo=elemento_id)
        if validar_solamente:
            return elemento_id
        # Control de obra no pide autorización: lo que cambia en un elemento autorizado queda como su versión siguiente.
        resumen = "; ".join(
            diferencias(
                {k: actual.get(k) for k in ("clave", "nombre", "categoria", "subcategoria", "parametros", "materiales")},
                {
                    "clave": nueva_clave, "nombre": nuevo_nombre, "categoria": nueva_categoria,
                    "subcategoria": nueva_subcategoria, "parametros": nuevos, "materiales": nuevos_materiales,
                },
            )
        )
        con_version = (
            self._versiones is not None and rol is not None and autor_id is not None and bool(resumen)
            and actual.get("estado_autorizacion", "autorizado") == "autorizado"
        )
        if cambia_la_receta and await self._elementos.obras_congeladas_con(elemento_id):
            # D-639: las obras asignadas conservan la versión con que midieron; el resto pasa a la nueva.
            async with self._uow:
                if autor_id is None:
                    raise ErrorDeElementoParametrico("Falta quién cambia el elemento.")
                nueva = await self._elementos.crear_version(
                    elemento_id, clave=nueva_clave, nombre=nuevo_nombre, parametros=nuevos, autor_id=autor_id,
                    categoria=nueva_categoria, subcategoria=nueva_subcategoria, firma=str(firma),
                    materiales=nuevos_materiales,
                )
                await self._sincronizar_obras_con(nueva)
                await self._sincronizar_obras_con(elemento_id)
                await self._versionar_conceptos(nueva, actual, nuevos, nuevos_materiales)
                if con_version:
                    await self._registrar_version(nueva, resumen, autor_id, str(rol))  # type: ignore[arg-type]
                if confirmar:
                    await self._uow.commit()
            return nueva
        async with self._uow:
            await self._elementos.actualizar(
                elemento_id, clave=nueva_clave, nombre=nuevo_nombre, parametros=nuevos,
                categoria=nueva_categoria, subcategoria=nueva_subcategoria, firma=firma,
                materiales=nuevos_materiales,
            )
            await self._sincronizar_obras_con(elemento_id)
            await self._versionar_conceptos(elemento_id, actual, nuevos, nuevos_materiales)
            if con_version:
                await self._registrar_version(elemento_id, resumen, autor_id, str(rol))  # type: ignore[arg-type]
            if confirmar:
                await self._uow.commit()
        return elemento_id

    async def _versionar_conceptos(
        self, elemento_id: UUID, actual: dict[str, Any], parametros: dict[str, Any], materiales: dict[str, Any]
    ) -> None:
        """Cada cambio de parámetros (o de materiales) del elemento crea una versión nueva de cada concepto que toma de él (0205). Dentro de la
        transacción del cambio: o quedan el cambio y sus versiones, o ninguno. La versión hereda el PU de la anterior; no se inventa precio."""
        if self._versiones_de_concepto is None:
            return
        antes = fotografia_del_elemento(
            actual["tipo"], normalizar_parametros(actual["tipo"], dict(actual["parametros"] or {})), dict(actual.get("materiales") or {})
        )
        despues = fotografia_del_elemento(actual["tipo"], parametros, materiales)
        if huella_de_parametros(antes["tipo"], antes["parametros"], antes["materiales"]) == huella_de_parametros(
            despues["tipo"], despues["parametros"], despues["materiales"]
        ):
            return
        for concepto in await self._elementos.conceptos_de(elemento_id):
            concepto_id = UUID(str(concepto["concepto_id"]))
            existentes = await self._versiones_de_concepto.listar(concepto_id)
            decision = decidir_version(
                existentes, antes=antes, despues=despues, pu_inicial=await self._versiones_de_concepto.pu_del_cpu_vigente(concepto_id)
            )
            if decision.completar is not None:
                await self._versiones_de_concepto.anotar_parametros(
                    decision.completar["id"], elemento_id=elemento_id, huella=decision.completar["huella"],
                    parametros=decision.completar["parametros"], motivo=decision.completar["motivo"],
                )
            # El elemento tiene un solo juego de parámetros a la vez: el cambio anterior que siguiera sin precio ya no se construye.
            await self._versiones_de_concepto.retirar_sin_precio(concepto_id, elemento_id=elemento_id)
            for v in decision.nuevas:
                await self._versiones_de_concepto.crear(
                    {
                        "estado": v["estado"], "concepto_id": concepto_id, "version": v["version"], "huella": v["huella"], "pu": v["pu"],
                        "elemento_id": elemento_id, "parametros": v["parametros"], "motivo": v["motivo"],
                    }
                )

    async def versiones_del_concepto(self, concepto_id: UUID) -> list[dict[str, Any]]:
        """Las versiones de un concepto, de la primera a la última, con el elemento y los parámetros que las originaron (sin precios: el Cuantificador mide, no cotiza)."""
        if self._versiones_de_concepto is None:
            return []
        return [
            {k: v for k, v in f.items() if k not in {"pu", "huella", "concepto_id", "id"}}
            for f in await self._versiones_de_concepto.listar(concepto_id)
            if f["huella"] is not None  # las que solo cambiaron el precio no son de un parámetro: están en el catálogo global
        ]

    async def cambiar(
        self,
        elemento_id: UUID,
        *,
        usuario_id: UUID,
        rol: str,
        clave: str | None = None,
        nombre: str | None = None,
        parametros: dict[str, Any] | None = None,
        categoria: str | None = None,
        subcategoria: str | None = None,
        materiales: dict[str, Any] | None = None,
    ) -> ResultadoDelCambio:
        """El cambio de un elemento según quién lo hace. Control de obra lo aplica y queda como su versión siguiente; Costos, sobre
        un elemento ya autorizado, lo **propone**: se valida igual, pero no se aplica hasta que Control de obra lo autorice."""
        actual = await self._elemento(elemento_id)
        if self._versiones is None or not requiere_autorizacion_el_cambio(rol, actual.get("estado_autorizacion", "autorizado")):
            nuevo = await self.actualizar(
                elemento_id, clave=clave, nombre=nombre, parametros=parametros, autor_id=usuario_id, categoria=categoria,
                subcategoria=subcategoria, materiales=materiales, rol=rol,
            )
            version = None
            if self._versiones is not None:
                autorizadas = await self._versiones.autorizadas(await self._versiones.raiz_de(nuevo), None)
                version = max(autorizadas, default=None)
            return ResultadoDelCambio(aplicado=True, elemento_id=nuevo, version=version)
        # Costos propone: comprueba lo mismo que comprobaría al guardar y deja el cambio pendiente.
        await self.actualizar(
            elemento_id, clave=clave, nombre=nombre, parametros=parametros, autor_id=usuario_id, categoria=categoria,
            subcategoria=subcategoria, materiales=materiales, validar_solamente=True,
        )
        propuesto = {
            k: v
            for k, v in {
                "clave": clave, "nombre": nombre, "parametros": parametros, "categoria": categoria, "subcategoria": subcategoria,
                "materiales": materiales,
            }.items()
            if v is not None
        }
        resumen = "; ".join(diferencias({k: actual.get(k) for k in propuesto}, propuesto)) or "Sin cambios"
        raiz = await self._versiones.raiz_de(elemento_id)
        async with self._uow:
            revision = await self._versiones.registrar(
                elemento_id=elemento_id, raiz_id=raiz, fila_id=None, clase="elemento", estado="pendiente", version=None,
                resumen=resumen, detalle={"cambio": propuesto}, propuso_id=usuario_id, propuso_rol=rol,
            )
            await self._uow.commit()
        return ResultadoDelCambio(aplicado=False, elemento_id=elemento_id, revision_id=revision, resumen=resumen)

    async def eliminar(self, elemento_id: UUID) -> None:
        if await self._elementos.obtener(elemento_id) is None:
            raise ElementoParametricoNoEncontrado(f"El elemento {elemento_id} no existe o está fuera de tu alcance.")
        async with self._uow:
            obras = await self._elementos.obras_con_el_elemento(elemento_id)
            await self._elementos.eliminar(elemento_id)
            if self._sincronizador is not None:
                for obra_id in obras:
                    await self._sincronizador.de_la_obra(obra_id)
            await self._uow.commit()

    async def poner_en_trazo(
        self,
        trazo_id: UUID,
        elemento_id: UUID | None,
        lados: int | None,
        *,
        actividad_guia_id: UUID | None = None,
        concepto_guia_id: UUID | None = None,
    ) -> None:
        """Marca un trazo como un elemento (o le quita la marca). Un punto es una pieza, una línea son metros, un área son m².

        Manera 3 (por elemento, 0205): con `concepto_guia_id` el trazo queda además ligado al concepto (o matriz) con que se eligió trazar, que tiene que ser uno de
        los que toman del elemento; y con `actividad_guia_id`, a la partida del presupuesto (de la misma obra), cuyo nivel decide dónde cuenta lo que toma el elemento.
        Ninguna escribe cantidad: las escribe el aporte del dominio, como siempre."""
        geometria = await self._elementos.tipo_de_geometria(trazo_id)
        if geometria is None:
            raise ElementoParametricoNoEncontrado(f"El trazo {trazo_id} no existe o está fuera de tu alcance.")
        if elemento_id is None:
            lados = None
        else:
            elemento = await self._elementos.obtener(elemento_id)
            if elemento is None:
                raise ElementoParametricoNoEncontrado(f"El elemento {elemento_id} no existe o está fuera de tu alcance.")
            esperada = GEOMETRIA_DEL_TIPO[elemento["tipo"]]
            if geometria != esperada:
                raise ErrorDeElementoParametrico(
                    f"{elemento['clave']} se coloca con {_NOMBRE_DE_GEOMETRIA[esperada]}; este trazo es {_NOMBRE_DE_GEOMETRIA[geometria]}."
                )
            if lados is not None:
                disponibles = sorted(int(k) for k in receta(elemento["tipo"], elemento["parametros"] or {})["cimbra_m2"])
                if lados not in disponibles:
                    raise ErrorDeElementoParametrico(f"{elemento['clave']} lleva cimbra de {disponibles} lados, no de {lados}.")
            if concepto_guia_id is not None and not await self._elementos.concepto_es_del_elemento(elemento_id, concepto_guia_id):
                raise ErrorDeElementoParametrico(
                    f"Ese concepto no toma nada de {elemento['clave']}: se traza con un concepto del elemento "
                    "(relacionar un concepto nuevo a un elemento es otra cosa)."
                )
            if actividad_guia_id is not None and not await self._elementos.actividad_de_la_obra_del_trazo(trazo_id, actividad_guia_id):
                raise ErrorDeElementoParametrico("La partida elegida no es de la obra de este plano.")
        async with self._uow:
            await self._elementos.poner_en_trazo(
                trazo_id, elemento_id, lados, actividad_guia_id=actividad_guia_id, concepto_guia_id=concepto_guia_id
            )
            obra_id = await self._elementos.obra_del_trazo(trazo_id)
            if self._sincronizador is not None and obra_id is not None:
                # Una sola fuente por trazo (H3): el elemento manda, así que el enlace directo del trazo deja de sumar (o vuelve a sumar al quitar la marca).
                await self._sincronizador.recalcular_enlaces_del_trazo(trazo_id)
                await self._sincronizador.de_la_obra(obra_id)
            await self._uow.commit()

    async def _elemento(self, elemento_id: UUID) -> dict[str, Any]:
        e = await self._elementos.obtener(elemento_id)
        if e is None:
            raise ElementoParametricoNoEncontrado(f"El elemento {elemento_id} no existe o está fuera de tu alcance.")
        return e

    @staticmethod
    def _toma_de(fila: dict[str, Any], elemento: dict[str, Any]) -> dict[str, Any]:
        toma = {m: bool(v) for m, v in dict(fila["toma"] or {}).items() if m in MATERIALES_DE_UN_ELEMENTO}
        return {
            "concepto_id": fila["concepto_id"],
            "clave": fila["clave"],
            "descripcion": fila["descripcion"],
            "toma": toma,
            **toma_por_unidad(elemento["tipo"], dict(elemento["parametros"] or {}), fila["unidad"], toma),
        }

    async def conceptos(self, elemento_id: UUID) -> list[dict[str, Any]]:
        """Los conceptos que toman una parte de la receta de este elemento, con lo que toman por unidad del concepto."""
        elemento = await self._elemento(elemento_id)
        return [self._toma_de(f, elemento) for f in await self._elementos.conceptos_de(elemento_id)]

    async def fijar_concepto(
        self, elemento_id: UUID, concepto_id: UUID, *, unidad: str, toma: dict[str, bool], autor_id: UUID
    ) -> None:
        elemento = await self._elemento(elemento_id)
        if not await self._elementos.concepto_existe(concepto_id):
            raise ElementoParametricoNoEncontrado(f"El concepto {concepto_id} no existe o está fuera de tu alcance.")
        limpia = {m: True for m in MATERIALES_DE_UN_ELEMENTO if toma.get(m)}
        if not limpia:
            raise ErrorDeElementoParametrico("El concepto debe tomar al menos un material del elemento.")
        # Valida la unidad y la cimbra contra la receta antes de guardar.
        toma_por_unidad(elemento["tipo"], dict(elemento["parametros"] or {}), unidad, limpia)
        async with self._uow:
            await self._elementos.fijar_concepto(
                elemento_id=elemento_id, concepto_id=concepto_id, unidad=unidad, toma=limpia, autor_id=autor_id
            )
            await self._sincronizar_obras_con(elemento_id)
            await self._uow.commit()

    async def quitar_concepto(self, elemento_id: UUID, concepto_id: UUID) -> None:
        await self._elemento(elemento_id)
        async with self._uow:
            await self._elementos.quitar_concepto(elemento_id=elemento_id, concepto_id=concepto_id)
            await self._sincronizar_obras_con(elemento_id)
            await self._uow.commit()

    async def conceptos_del_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Lo que cada concepto toma, en total, de los elementos colocados en el plano: su cantidad en la unidad del
        concepto y los materiales que toma (D-630)."""
        elementos = {e["id"]: e for e in await self._elementos.listar_todos()}
        totales = {t["elemento_id"]: t for t in (await self.totales_del_plano(plano_id))["totales"]}
        filas = filas_de_toma(elementos, totales, await self._elementos.de_todos_los_elementos())
        # Lo que no cuenta por ambiguo (sin nivel ni espacio y con varias actividades) sale del dominio como aviso con sus actividades candidatas.
        obra_id = await self._elementos.obra_del_plano(plano_id)
        avisos = {(a.origen_id, a.concepto_id): a for a in await self._sincronizador.avisos_de_la_obra(obra_id)} if self._sincronizador and obra_id else {}
        for f in filas:
            a = avisos.get((UUID(str(f["elemento_id"])), UUID(str(f["concepto_id"]))))
            f["aviso"] = a.mensaje if a else None
            f["actividades_candidatas"] = [{"actividad_id": c.actividad_id, "etiqueta": c.etiqueta} for c in a.candidatas] if a else []
        return filas

    async def totales_del_plano(self, plano_id: UUID) -> dict[str, Any]:
        """Lo que llevan en total los elementos colocados en un plano: la receta de una muestra × lo que aporta cada trazo."""
        elementos = {e["id"]: e for e in await self._elementos.listar_todos()}
        trazos = await self._elementos.trazos_del_plano(plano_id)
        por_elemento = totales_de_trazos(elementos, trazos)
        return {
            "totales": sorted(por_elemento.values(), key=lambda x: x["clave"]),
            "trazos": [
                {
                    "trazo_id": t["id"], "elemento_id": t["elemento_parametrico_id"], "lados_cimbra": t["lados_cimbra"],
                    "actividad_guia_id": t.get("actividad_guia_id"), "concepto_guia_id": t.get("concepto_guia_id"),
                }
                for t in trazos
            ],
        }
