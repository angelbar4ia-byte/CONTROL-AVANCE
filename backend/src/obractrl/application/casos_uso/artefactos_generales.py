"""El artefacto general (A2): su ficha con versiones, armarlo desde una rama del presupuesto, ponerlo en el plano y decir cuánto cuesta y dónde cae.

Las reglas de quién edita, quién valida, quién fija la clave y qué versión se traza son las del artefacto de muro (D-661). Las cantidades no se escriben aquí:
salen de los aportes (`aportes_de_artefactos`) con la sincronización de siempre (D-659).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.aportes_de_artefactos import (
    destino_del_elemento,
    elementos_del_artefacto,
    fijado_de_la_linea,
    largo_del_tramo,
    por_linea,
)
from obractrl.application.casos_uso.cuantificar import (
    GobiernoDeCuantificacionInvalido,
    MedicionNoEncontrada,
    PlanoNoEncontrado,
    PlanoSinEscala,
    TrazoNoEncontrado,
)
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.lugares_de_obra import LugaresDeLaObra
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.artefacto_general import (
    CARAS,
    DONDE_ARRANCA,
    POR_LARGO,
    SU_NIVEL,
    ElementoDeArtefacto,
    ErrorDeArtefactoGeneral,
    HechosDelConcepto,
    Medida,
    RenglonDeArtefacto,
    cantidades_del_colocado,
    exigir_elementos,
    exigir_forma,
    exigir_que_edita,
    exigir_que_el_tipo_lleve_artefacto,
    exigir_que_valida,
    limpiar_opciones,
    limpiar_tipos,
    nombre_del_elemento,
    revisar,
    tipo_del_colocado,
    tipo_si_lo_tiene,
    va_en_el_colocado,
)
from obractrl.domain.cuantificacion.costo_de_artefacto import (
    PartidaConPrecio,
    RenglonACostear,
    costear,
    elegir_precio,
)
from obractrl.domain.cuantificacion.dejar_de_contar import (
    nombre_de_la_instalacion,
)
from obractrl.domain.cuantificacion.donde_se_paran_las_salidas import (
    CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE,
)
from obractrl.domain.cuantificacion.lineas_principales import (
    CandidatoDeLinea,
    elegir_la_que_cubre,
    opciones_por_largo,
)
from obractrl.domain.cuantificacion.muro_plantilla import (
    autorizacion_del_artefacto,
    esta_autorizado,
    exigir_que_se_pueda_trazar,
    validar_que_fija_la_clave,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    Destino,
    Lugar,
    grado_de_la_variante,
)
from obractrl.domain.shared.diccionario import Rol, TipoNodoCuantificacion

__all__ = ["ArtefactoNoEncontrado", "ColocarArtefactos", "GestionarArtefactos", "TrazoYaCuenta"]

_GEOMETRIA_DE_LA_FORMA = {"punto": "ST_Point", "linea": "ST_LineString", "area": "ST_Polygon"}
_COMO_SE_TRAZA = {"punto": "con un punto", "linea": "con una línea", "area": "con un área", "vano": "sobre una puerta o ventana"}
_QUE_ES_LO_DIBUJADO = {"ST_Point": "Este punto", "ST_LineString": "Esta línea", "ST_Polygon": "Esta área"}
MAXIMO_DE_UNA_VEZ = 200
_CENT = Decimal("0.01")
_SEIS = Decimal("0.000001")

_MILIMETRO = Decimal("0.001")
_MUESTRAS: dict[str, tuple[Medida, Decimal, str]] = {
    "punto": (Medida(), Decimal(1), "por pieza"),
    "linea": (Medida(largo_m=Decimal(10)), Decimal(10), "por metro (con una línea de 10 m)"),
    "area": (Medida(area_m2=Decimal(16), perimetro_m=Decimal(16)), Decimal(16), "por m² (con un área de 4 × 4 m)"),
    "vano": (Medida(ancho_m=Decimal("0.9"), alto_m=Decimal("2.1"), llega_al_piso=True), Decimal(1), "por puerta o ventana (de 0.90 × 2.10 m)"),
}
"""Con qué medida se cuesta cada forma, y entre cuánto se divide para decir el costo por unidad."""

_PUERTA_INTERIOR = (_MUESTRAS["vano"][0], frozenset({"interior"}), "puerta interior de 0.90 × 2.10 m")
# Un vano de fachada lleva las dos: su lado de afuera y el de adentro.
_VENTANA_DE_FACHADA = (Medida(ancho_m=Decimal("1.2"), alto_m=Decimal("1.2")), frozenset(CARAS), "ventana de fachada de 1.20 × 1.20 m")
"""Lo que se cuesta de un artefacto de puerta o ventana que distingue caras."""


def _muestras_de(forma: str, elementos: Sequence[ElementoDeArtefacto]) -> list[tuple[Medida, frozenset[str] | None, Decimal, str]]:
    """``(medida, a qué caras da, entre cuánto, qué es)``: una por forma, salvo el vano que distingue caras, que se cuesta de dos maneras."""
    if forma == "vano" and any(e.cara for e in elementos):
        return [(m, caras, Decimal(1), por) for m, caras, por in (_PUERTA_INTERIOR, _VENTANA_DE_FACHADA)]
    medida, unidades, por = _MUESTRAS[forma]
    return [(medida, None, unidades, por)]


def _candidatos(
    lugares: LugaresDeLaObra | None, lugar: Lugar, e: ElementoDeArtefacto, memoria: dict[Any, Any]
) -> tuple[list[CandidatoDeLinea], dict[UUID, tuple[Any, Any]]]:
    """Cada equivalente de una línea con su grado y su destino, visto desde un solo lugar (una hoja, o la obra sin lugar al costear)."""
    candidatos, destinos = [], {}
    for c in e.conceptos:
        grado = 1
        if lugares is not None:
            _, destino, sin = destino_del_elemento(lugares, lugar, (c,), arranca=e.lugar == DONDE_ARRANCA, memoria=memoria)
            grado, destinos[c.concepto_id] = grado_de_la_variante(destino), (destino, sin)
        candidatos.append(CandidatoDeLinea(c.concepto_id, c.cubre_m or Decimal(0), grado))
    return candidatos, destinos


_RECORRIDO_DE_AGUA = "un recorrido de agua o drenaje"
"""Como lo dice el repositorio al preguntar qué es un trazo."""


class ArtefactoNoEncontrado(MedicionNoEncontrada):
    """El artefacto no existe o está fuera de tu alcance."""


class TrazoYaCuenta(Exception):
    """El trazo ya es otra cosa o ya cuenta en una partida: con un artefacto se contaría dos veces (409)."""


def _texto_corto(valor: Any) -> str | None:
    return " ".join(str(valor or "").split()) or None


def _clave(valor: Any) -> str | None:
    clave = str(valor or "").strip() or None
    if clave is not None and (len(clave) > 40 or any(c.isspace() for c in clave)):
        raise ErrorDeArtefactoGeneral("La clave va sin espacios y es de 40 letras como máximo.")
    return clave


def _comparable(datos: Mapping[str, Any]) -> tuple[Any, ...]:
    """Lo que cambia cantidades o la ficha (la clave, la unidad y la familia son de catálogo: no crean versión)."""

    def numero(v: Any) -> Decimal | None:
        return None if v is None else Decimal(str(v)).normalize()

    elementos = tuple(
        (
            e["uid"], e["nombre"], e.get("servicio"), e["regla"], numero(e["cantidad"]), numero(e.get("cada_m")), bool(e.get("con_extremos")), e.get("lados"),
            e.get("lugar") or SU_NIVEL, bool(e.get("va", True)), tuple(e["tipos"]) if e.get("tipos") is not None else None,
            tuple((str(c["concepto_id"]), c.get("etiqueta"), numero(c.get("cubre_m"))) for c in e["conceptos"]),
            bool(e.get("recibe_recorridos")), e.get("cara"),
        )
        for e in datos["elementos"]
    )
    return (datos["nombre"], datos["forma"], datos.get("rama"), datos.get("simbolo"), tuple((t["clave"], t["nombre"]) for t in datos["tipos"]), elementos)


def _ruta(destino: Destino) -> str | None:
    if destino.partida is not None:
        return " › ".join(reversed(destino.partida.ruta_nombres[1:])) or destino.partida.nombre
    return destino.actividad.nombre if destino.actividad is not None else None


class GestionarArtefactos:
    def __init__(
        self, *, artefactos: Any, uow: UnidadDeTrabajo, catalogos: Any, parametrico: Any, precios: Any, tomas: Any | None = None
    ) -> None:
        self._repo = artefactos
        self._uow = uow
        self._catalogos = catalogos
        self._parametrico = parametrico
        # Los precios se leen con la misma consulta que el costo del artefacto de muro.
        self._precios = precios
        self._tomas = tomas

    # -- Lectura ------------------------------------------------------------------------------------------------------------------------------------

    async def _fichas(self, filas: Sequence[Mapping[str, Any]], versiones: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        elementos = await self._repo.elementos_de([f["id"] for f in filas])
        por_raiz: dict[Any, list[Mapping[str, Any]]] = {}
        for v in versiones:
            por_raiz.setdefault(v["raiz_id"], []).append(v)
        return [
            {**f, "elementos": elementos.get(str(f["id"]), []), "autorizacion": autorizacion_del_artefacto(por_raiz.get(f["raiz_id"], [f]))} for f in filas
        ]

    async def listar(self) -> list[dict[str, Any]]:
        return await self._fichas(await self._repo.listar(), await self._repo.todas_las_versiones())

    async def _existente(self, artefacto_id: UUID) -> dict[str, Any]:
        fila = await self._repo.obtener(artefacto_id)
        if fila is None:
            raise ArtefactoNoEncontrado(f"El artefacto {artefacto_id} no existe o está fuera de tu alcance.")
        return dict(fila)

    async def obtener(self, artefacto_id: UUID) -> dict[str, Any]:
        fila = await self._existente(artefacto_id)
        return (await self._fichas([fila], await self._repo.versiones(fila["raiz_id"])))[0]

    async def versiones(self, artefacto_id: UUID) -> list[dict[str, Any]]:
        todas = await self._repo.versiones((await self._existente(artefacto_id))["raiz_id"])
        return await self._fichas(todas, todas)

    # -- El artefacto de los tipos de vano (A3) -------------------------------------------------------------------------------------------------

    async def raiz_para_tipo_de_vano(self, artefacto_id: UUID, tipo_de_vano: str) -> UUID:
        """La raíz del artefacto que se le quiere poner a un tipo de vano: de la organización y de puerta o ventana."""
        exigir_que_el_tipo_lleve_artefacto(tipo_de_vano)
        fila = await self._existente(artefacto_id)
        if str(fila["forma"]) != "vano":
            raise ErrorDeArtefactoGeneral(f"«{fila['nombre']}» no es de puerta o ventana: un tipo de vano solo lleva esos.")
        return UUID(str(fila["raiz_id"]))

    async def para_los_tipos_de_vano(self, raices: Sequence[Any]) -> dict[str, dict[str, Any]]:
        """``raíz → lo que un tipo de vano dice de su artefacto``: cómo se llama, con qué versión se coloca y, si no se puede, por qué."""
        pedidas = {str(r) for r in raices if r}
        if not pedidas:
            return {}
        por_raiz: dict[str, list[dict[str, Any]]] = {}
        for v in await self._repo.todas_las_versiones():
            if str(v["raiz_id"]) in pedidas:
                por_raiz.setdefault(str(v["raiz_id"]), []).append(v)
        estados = {r: autorizacion_del_artefacto(v) for r, v in por_raiz.items()}
        cuales = {r: estados[r]["se_traza_con_id"] or next(x["id"] for x in v if x["vigente"]) for r, v in por_raiz.items()}
        fichas = {str(a["id"]): a for a in await self._repo.por_ids(list(cuales.values()))}
        salida = {}
        for raiz, cual in cuales.items():
            ficha, estado = fichas[str(cual)], estados[raiz]
            listo = estado["se_traza_con_id"] is not None
            salida[raiz] = {
                "artefacto_id": ficha["id"], "raiz_id": UUID(raiz), "nombre": ficha["nombre"], "tipos": ficha["tipos"], "puede_trazarse": listo,
                "se_traza_con_id": estado["se_traza_con_id"], "motivo": None if listo else estado["aviso"],
            }
        return salida

    # -- Alta y edición -----------------------------------------------------------------------------------------------------------------------------

    async def _normalizar(self, entrada: Mapping[str, Any], autor_id: UUID) -> dict[str, Any]:
        nombre = _texto_corto(entrada.get("nombre")) or ""
        if not 1 <= len(nombre) <= 80:
            raise ErrorDeArtefactoGeneral("Ponle un nombre de 80 letras como máximo.")
        forma = exigir_forma(str(entrada.get("forma") or ""))
        tipos = limpiar_tipos(entrada.get("tipos") or [])
        pedidos = list(entrada.get("elementos") or [])
        fichas = await self._repo.conceptos(sorted({str(c["concepto_id"]) for e in pedidos for c in e.get("conceptos") or []}))
        elementos: list[dict[str, Any]] = []
        for e in pedidos:
            conceptos = []
            for c in e.get("conceptos") or []:
                ficha = fichas.get(str(c["concepto_id"]))
                if ficha is None or ficha["tipo"] != "concepto":
                    raise ErrorDeArtefactoGeneral("Ese concepto no está en el catálogo de tu organización.")
                conceptos.append({**ficha, "concepto_id": ficha["id"], "etiqueta": _texto_corto(c.get("etiqueta")), "cubre_m": c.get("cubre_m")})
            elementos.append(
                {
                    "uid": str(e.get("uid") or uuid.uuid4().hex[:12]),
                    "nombre": _texto_corto(e.get("nombre")) or (nombre_del_elemento(None, conceptos[0]["descripcion"]) if conceptos else ""),
                    "servicio": e.get("servicio"), "regla": str(e.get("regla") or ""), "cantidad": e.get("cantidad"), "cada_m": e.get("cada_m"),
                    "con_extremos": bool(e.get("con_extremos")), "lados": e.get("lados"), "cara": e.get("cara"), "lugar": e.get("lugar") or SU_NIVEL,
                    "va": e.get("va") is not False, "tipos": list(e["tipos"]) if e.get("tipos") is not None else None, "conceptos": conceptos,
                    "recibe_recorridos": bool(e.get("recibe_recorridos")),
                }
            )
        exigir_elementos(forma, elementos_del_artefacto(elementos), tipos)
        rama, simbolo = _texto_corto(entrada.get("rama")), _texto_corto(entrada.get("simbolo"))
        if (rama and len(rama) > 160) or (simbolo and len(simbolo) > 6):
            raise ErrorDeArtefactoGeneral("El símbolo es de 6 letras como máximo y la rama de 160.")
        return {
            "nombre": nombre, "forma": forma, "rama": rama, "simbolo": simbolo, "tipos": tipos, "elementos": elementos,
            "clave": _clave(entrada.get("clave")), "clave_propuesta": _clave(entrada.get("clave_propuesta")),
            "unidad_id": await self._catalogos.resolver_unidad(unidad_id=entrada.get("unidad_id"), texto=entrada.get("unidad"), autor_id=autor_id),
            "familia_id": await self._catalogos.resolver_familia(familia_id=entrada.get("familia_id"), texto=entrada.get("familia"), autor_id=autor_id),
        }

    async def crear(self, entrada: Mapping[str, Any], *, autor_id: UUID, rol: str) -> dict[str, Any]:
        exigir_que_edita(rol)
        nuevo = uuid.uuid4()
        async with self._uow:
            datos = await self._normalizar(entrada, autor_id)
            if datos["clave"] is not None:
                validar_que_fija_la_clave(rol)
            await self._repo.crear(artefacto_id=nuevo, raiz_id=nuevo, version=1, datos=datos, autor_id=autor_id, rol=rol)
            await self._uow.commit()
        return await self.obtener(nuevo)

    async def actualizar(self, artefacto_id: UUID, entrada: Mapping[str, Any], *, autor_id: UUID, rol: str) -> dict[str, Any]:
        """Por validar se edita en el lugar; validado, nace la versión siguiente (por validar) y lo ya puesto conserva la anterior."""
        exigir_que_edita(rol)
        actual = await self.obtener(artefacto_id)
        if not actual["vigente"]:
            raise ErrorDeArtefactoGeneral(f"La versión {actual['version']} de «{actual['nombre']}» ya no es la vigente: edita la vigente.")
        # Lo que la entrada no menciona se conserva.
        heredado = {c: actual.get(c) for c in ("nombre", "forma", "rama", "simbolo", "tipos", "elementos", "clave", "clave_propuesta")}
        for campo in ("unidad", "familia"):
            if campo not in entrada and f"{campo}_id" not in entrada:
                heredado[f"{campo}_id"] = actual.get(f"{campo}_id")
        version_nueva, resultado = False, artefacto_id
        async with self._uow:
            datos = await self._normalizar({**heredado, **entrada}, autor_id)
            if datos["clave"] != actual.get("clave"):
                validar_que_fija_la_clave(rol)
            if _comparable(actual) == _comparable(datos):
                await self._repo.fijar_catalogo(
                    artefacto_id, clave=datos["clave"], clave_propuesta=datos["clave_propuesta"], unidad_id=datos["unidad_id"], familia_id=datos["familia_id"]
                )
            else:
                if datos["forma"] != actual["forma"] and await self._repo.colocados_de_la_raiz(actual["raiz_id"]):
                    raise ErrorDeArtefactoGeneral("Ya está puesto en planos: su forma no cambia. Arma otro artefacto.")
                if actual["validacion"] == "validada":
                    version_nueva, resultado = True, uuid.uuid4()
                    await self._repo.retirar(artefacto_id)
                    await self._repo.crear(
                        artefacto_id=resultado, raiz_id=actual["raiz_id"], version=int(actual["version"]) + 1, datos=datos, autor_id=autor_id, rol=rol
                    )
                else:
                    await self._repo.reemplazar(artefacto_id, datos, autor_id=autor_id, rol=rol)
                    if self._tomas is not None:
                        for obra_id in await self._repo.obras_con_el_artefacto(artefacto_id):
                            await self._tomas.de_la_obra(obra_id)
            await self._uow.commit()
        return {**(await self.obtener(resultado)), "version_nueva": version_nueva}

    async def eliminar(self, artefacto_id: UUID, *, rol: str) -> None:
        exigir_que_edita(rol)
        a = await self._existente(artefacto_id)
        if await self._repo.colocados_de_la_raiz(a["raiz_id"]):
            raise ErrorDeArtefactoGeneral(f"«{a['nombre']}» está puesto en planos: no se borra.")
        async with self._uow:
            await self._repo.eliminar_raiz(a["raiz_id"])
            await self._uow.commit()

    # -- Validación ---------------------------------------------------------------------------------------------------------------------------------

    async def _informe(self, ficha: Mapping[str, Any]) -> dict[str, Any]:
        elementos = elementos_del_artefacto(ficha["elementos"])
        filas = await self._repo.hechos_de_conceptos(sorted({str(c.concepto_id) for e in elementos for c in e.conceptos}))
        hechos = {
            UUID(str(f["id"])): HechosDelConcepto(
                con_precio=bool(f["con_precio"]), en_solicitud=bool(f["en_solicitud"]), en_algun_presupuesto=bool(f["en_algun_presupuesto"])
            )
            for f in filas
        }
        bloqueos, avisos = revisar(str(ficha["forma"]), elementos, hechos)
        bloqueos += [f"{c.clave} no tiene unidad en el catálogo." for e in elementos for c in e.conceptos if not c.unidad]
        return {"artefacto_id": ficha["id"], "validacion": ficha["validacion"], "bloqueos": list(dict.fromkeys(bloqueos)), "avisos": avisos}

    async def revisar(self, artefacto_id: UUID) -> dict[str, Any]:
        return await self._informe(await self.obtener(artefacto_id))

    async def revisar_varios(self, ids: Sequence[UUID]) -> list[dict[str, Any]]:
        """Lo que hay que ver de cada uno antes de validarlos juntos, con la clave que se propone."""
        salida = []
        for artefacto_id in dict.fromkeys(ids):
            ficha = await self.obtener(artefacto_id)
            salida.append(
                {**(await self._informe(ficha)), "nombre": ficha["nombre"], "clave": ficha["clave"], "clave_propuesta": ficha["clave_propuesta"]}
            )
        return salida

    async def validar_varios(
        self, pedidos: Sequence[Mapping[str, Any]], *, usuario_id: UUID, rol: str, aceptar_avisos: bool
    ) -> list[dict[str, Any]]:
        """Valida los elegidos y les fija su clave, todos en una transacción: si a uno le falta algo o su clave se repite, no se valida ninguno."""
        exigir_que_valida(rol)
        claves = {p["id"]: _clave(p.get("clave")) for p in pedidos}
        fichas = [await self.obtener(i) for i in claves]
        if not fichas:
            raise ErrorDeArtefactoGeneral("Elige cuáles validar.")
        duenos = {str(f["clave"]).casefold(): (str(f["nombre"]), str(f["raiz_id"])) for f in await self._repo.claves_en_uso()}
        problemas: list[str] = []
        pedidas: dict[str, str] = {}
        informes = []
        for ficha in fichas:
            nombre, clave = str(ficha["nombre"]), claves[ficha["id"]] or ficha["clave"]
            claves[ficha["id"]] = clave
            if not ficha["vigente"]:
                problemas.append(f"«{nombre}»: solo se valida la versión vigente.")
            if clave is None:
                problemas.append(f"Falta la clave de «{nombre}».")
            else:
                otro = duenos.get(str(clave).casefold())
                if str(clave).casefold() in pedidas:
                    problemas.append(f"La clave «{clave}» está en «{pedidas[str(clave).casefold()]}» y en «{nombre}».")
                elif otro is not None and otro[1] != str(ficha["raiz_id"]):
                    problemas.append(f"La clave «{clave}» de «{nombre}» ya es de «{otro[0]}».")
                pedidas.setdefault(str(clave).casefold(), nombre)
            informe = await self._informe(ficha)
            problemas.extend(f"«{nombre}»: {b}" for b in informe["bloqueos"])
            if informe["avisos"] and not aceptar_avisos:
                problemas.append(f"«{nombre}» tiene avisos por revisar: " + " ".join(informe["avisos"]))
            informes.append(informe)
        if problemas:
            raise ErrorDeArtefactoGeneral("No se validó ninguno. " + " ".join(problemas))
        async with self._uow:
            for ficha in fichas:
                validada = ficha["validacion"] == "validada"
                if validada and ficha["clave"]:
                    continue
                # A uno ya validado que aún no tiene clave se le pone: sin ella no se puede usar en el plano.
                await self._repo.fijar_catalogo(
                    ficha["id"], clave=claves[ficha["id"]], clave_propuesta=ficha["clave_propuesta"], unidad_id=ficha["unidad_id"],
                    familia_id=ficha["familia_id"],
                )
                if not validada:
                    await self._repo.validar(ficha["id"], usuario_id=usuario_id)
            await self._uow.commit()
        return [{**i, "validacion": "validada"} for i in informes]

    async def validar(self, artefacto_id: UUID, *, usuario_id: UUID, rol: str, aceptar_avisos: bool) -> dict[str, Any]:
        exigir_que_valida(rol)
        ficha = await self.obtener(artefacto_id)
        if not ficha["vigente"]:
            raise ErrorDeArtefactoGeneral("Solo se valida la versión vigente.")
        informe = await self._informe(ficha)
        if informe["bloqueos"]:
            raise ErrorDeArtefactoGeneral("No se puede validar: " + " ".join(informe["bloqueos"]))
        if informe["avisos"] and not aceptar_avisos:
            raise ErrorDeArtefactoGeneral("Hay avisos por revisar: acéptalos para validar. " + " ".join(informe["avisos"]))
        if ficha["validacion"] != "validada":
            async with self._uow:
                await self._repo.validar(artefacto_id, usuario_id=usuario_id)
                await self._uow.commit()
        return {**informe, "validacion": "validada"}

    # -- Desde una rama del presupuesto ---------------------------------------------------------------------------------------------------------------

    async def _exigir_obra(self, obra_id: UUID) -> None:
        if not await self._repo.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")

    async def _ramas(self, obra_id: UUID) -> list[dict[str, Any]]:
        await self._exigir_obra(obra_id)
        ramas: dict[UUID, dict[str, Any]] = {}
        for f in await self._repo.ramas(obra_id):
            ramas.setdefault(f["id"], {"rama_id": f["id"], "nombre": f["nombre"], "padre": f["parent_id"], "filas": []})["filas"].append(f)
        for r in ramas.values():
            ruta, padre = [r["nombre"]], r["padre"]
            while padre in ramas:
                ruta.append(ramas[padre]["nombre"])
                padre = ramas[padre]["padre"]
            r["ruta"] = list(reversed(ruta))
        return sorted(ramas.values(), key=lambda r: r["ruta"])

    async def ramas_para_artefacto(self, obra_id: UUID, *, con_importes: bool) -> list[dict[str, Any]]:
        """Las ramas de la obra que alcanzan para un artefacto: de 2 a 25 conceptos con actividad."""
        return [
            {
                "rama_id": r["rama_id"], "nombre": r["nombre"], "ruta": r["ruta"], "conceptos": len(r["filas"]),
                "importe": sum((Decimal(str(f["importe"] or 0)) for f in r["filas"]), Decimal(0)).quantize(_CENT) if con_importes else None,
            }
            for r in await self._ramas(obra_id)
            if 2 <= len(r["filas"]) <= 25
        ]

    async def desde_rama(self, obra_id: UUID, rama_id: UUID, *, nombre: str | None, autor_id: UUID, rol: str) -> dict[str, Any]:
        """El borrador: un elemento «por pieza» por concepto, con la cantidad del presupuesto. Nace por validar y sin clave."""
        exigir_que_edita(rol)
        rama = next((r for r in await self._ramas(obra_id) if r["rama_id"] == rama_id and 2 <= len(r["filas"]) <= 25), None)
        if rama is None:
            raise ErrorDeArtefactoGeneral("Esa rama no está en la obra o no tiene entre 2 y 25 conceptos.")
        elementos = [
            {
                "nombre": nombre_del_elemento(f.get("partida"), f["descripcion"]), "regla": "por_pieza", "cantidad": Decimal(str(f["cantidad"])).quantize(Decimal("0.0001")),
                "lugar": DONDE_ARRANCA if f["clave"] in CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE else SU_NIVEL,
                "conceptos": [{"concepto_id": f["concepto_id"]}],
            }
            for f in rama["filas"]
            if Decimal(str(f["cantidad"] or 0)) >= Decimal("0.0001")
        ]
        base = (_texto_corto(nombre) or str(rama["nombre"]))[:74]
        usados = {str(a["nombre"]).casefold() for a in await self._repo.listar()}
        propuesto, n = base, 2
        while not nombre and propuesto.casefold() in usados:
            propuesto, n = f"{base} ({n})", n + 1
        return await self.crear({"nombre": propuesto, "forma": "punto", "rama": rama["nombre"], "elementos": elementos}, autor_id=autor_id, rol=rol)

    # -- Cuánto cuesta y dónde cae ------------------------------------------------------------------------------------------------------------------

    async def costos(self, obra_id: UUID | None) -> list[dict[str, Any]]:
        """El costo por unidad de cada artefacto vigente y, con obra, la partida donde cae cada elemento. Una sola lectura para todos."""
        if obra_id is not None:
            await self._exigir_obra(obra_id)
        artefactos = await self._repo.listar()
        guardados = await self._repo.elementos_de([a["id"] for a in artefactos])
        lugares = await LugaresDeLaObra.de(self._parametrico, obra_id) if obra_id is not None else None
        memoria: dict[tuple[UUID, Lugar, bool], Any] = {}
        preparados = []
        claves: set[str] = set()
        for a in artefactos:
            elementos = elementos_del_artefacto(guardados.get(str(a["id"]), []))
            muestras = _muestras_de(str(a["forma"]), elementos)
            medida, _, unidades, por = muestras[0]
            tipo = a["tipos"][0]["clave"] if a["tipos"] else None
            # En la tabla salen todos, también los que no vienen puestos o son de otro tipo: esos no entran al total.
            todos = [replace(e, va=True, tipos=None) for e in elementos]
            renglones, _ = cantidades_del_colocado(str(a["forma"]), todos, medida, tipo)
            # Lo que se cuenta por línea no se reparte por metro: se cuesta la que cubriría la línea de muestra.
            de_linea = {e.uid: e for e in todos if e.regla == POR_LARGO}
            solo_linea = bool(de_linea) and len(de_linea) == len(todos)
            # Cada elemento se mide con la muestra de su cara: la del lado de fachada, con la ventana.
            cara_de = {e.uid: e.cara for e in todos}
            otras = {
                i: {r.uid: r for r in cantidades_del_colocado(str(a["forma"]), todos, m[0], tipo)[0]} for i, m in enumerate(muestras) if i
            }
            if otras:
                renglones = [otras[1][r.uid] if cara_de.get(r.uid) == "fachada" else r for r in renglones]
            for e in de_linea.values():
                candidatos, _ = _candidatos(lugares, Lugar(rama=a["rama"]), e, memoria)
                eleccion = elegir_la_que_cubre(candidatos, medida.largo_m or Decimal(0))
                concepto = next(c for c in e.conceptos if c.concepto_id == eleccion.concepto_id)
                renglones.append(RenglonDeArtefacto(e.uid, e.nombre, (concepto,), e.cantidad, e.lugar, None))
                if solo_linea:
                    unidades, por = Decimal(1), f"por línea de hasta {eleccion.cubre_m.normalize():f} m"
            incluidos = {e.uid for e in elementos if e.va and (e.tipos is None or tipo in e.tipos)}
            filas = []
            for r in renglones:
                concepto, destino, sin = r.conceptos[0], None, None
                if lugares is not None:
                    concepto, destino, sin = destino_del_elemento(
                        lugares, Lugar(rama=a["rama"], cara=cara_de.get(r.uid)), r.conceptos, arranca=r.lugar == DONDE_ARRANCA, memoria=memoria
                    )
                claves.add(concepto.clave.upper())
                filas.append((r, concepto, destino, sin, r.uid in incluidos, r.uid in de_linea))
            # Las otras cuentas: por cada tipo, cada muestra, con lo que viene puesto y aplica a sus caras.
            cuentas = []
            if len(muestras) > 1:
                precio_de = {f[0].uid: f[1] for f in filas}
                for t in a["tipos"] or [{"clave": None}]:
                    for m, caras, divisor, que_es in muestras:
                        suyos, _ = cantidades_del_colocado(str(a["forma"]), elementos, m, t["clave"], caras=caras)
                        cuentas.append((t["clave"], que_es, divisor, [(r, precio_de[r.uid]) for r in suyos]))
            preparados.append((a, unidades, por, solo_linea, filas, cuentas))
        fichas: dict[str, dict[str, Any]] = {}
        partidas: dict[str, list[PartidaConPrecio]] = {}
        # Lo que el presupuesto de la obra trae en cada partida, para decir si lo del artefacto es lo mismo.
        presupuestado: dict[tuple[str, str], Decimal] = {}
        for f in await self._precios.precios_de_conceptos(obra_id, sorted(claves)):
            if f["hay_partida"] and f["presupuestado"] is not None:
                llave = (f["clave"], str(f["nodo_id"]))
                presupuestado[llave] = presupuestado.get(llave, Decimal(0)) + Decimal(str(f["presupuestado"]))
            fichas[f["clave"]] = f
            if f["hay_partida"]:
                partidas.setdefault(f["clave"], []).append(PartidaConPrecio(f["precio_de_obra"], f["numero_de_nivel"], f["nodo_id"]))
        salida = []
        for a, unidades, por, solo_linea, filas, cuentas in preparados:
            avisos: list[str] = []
            a_costear: list[RenglonACostear] = []
            detalle = []
            precios = {}
            for r, concepto, destino, sin, va, una_por_linea in filas:
                # Junto a lo que va por metro, la línea no entra a la suma: se dice.
                aparte = una_por_linea and not solo_linea
                divisor = Decimal(1) if una_por_linea else unidades
                clave = concepto.clave.upper()
                nodo = destino.partida.id if destino is not None and destino.partida is not None else None
                precio, origen, aviso = elegir_precio(
                    partidas.get(clave, []), (fichas.get(clave) or {}).get("precio_de_catalogo"), clave=concepto.clave, nivel=None, nodo_id=nodo
                )
                if aviso and va:
                    avisos.append(aviso)
                precios[r.uid] = (precio, origen)
                if va and aparte:
                    avisos.append(f"«{r.nombre}» ({concepto.clave}) se cuenta por línea, no por metro: no entra a este costo.")
                elif va:
                    a_costear.append(RenglonACostear(concepto.clave, r.nombre, concepto.descripcion, concepto.unidad, r.cantidad, precio, origen))
                detalle.append(
                    {
                        "uid": r.uid, "nombre": r.nombre, "concepto_id": concepto.concepto_id, "clave": concepto.clave,
                        "descripcion": concepto.descripcion, "unidad": concepto.unidad, "va": va,
                        "cantidad": (r.cantidad / divisor).quantize(_SEIS), "por_linea": una_por_linea, "precio": precio, "origen_precio": origen,
                        "importe": None if precio is None else (r.cantidad * Decimal(str(precio)) / divisor).quantize(_CENT, ROUND_HALF_UP),
                        "partida": _ruta(destino) if destino is not None and destino.cuenta else None,
                        "texto": sin.texto if sin is not None else None,
                        "partida_id": nodo if destino is not None and destino.cuenta else None,
                        "presupuestado": (
                            p.quantize(_CENT, ROUND_HALF_UP) if destino is not None and destino.cuenta and (p := presupuestado.get((clave, str(nodo)))) is not None else None
                        ),
                    }
                )
            costo = costear(a_costear, unidades)
            costeadas = []
            for tipo, que_es, divisor, pares in cuentas:
                c_ = costear(
                    [RenglonACostear(c.clave, r.nombre, c.descripcion, c.unidad, r.cantidad, *precios[r.uid]) for r, c in pares], divisor
                )
                costeadas.append(
                    {"tipo": tipo, "por": que_es, "costo": c_.costo_m2, "completo": c_.completo, "sin_precio": list(c_.sin_precio)}
                )
            if costeadas:
                # El costo del artefacto es el de su primer tipo en la primera muestra (la puerta interior).
                principal = costeadas[0]
                por, total, completo, faltan = principal["por"], principal["costo"], principal["completo"], principal["sin_precio"]
            else:
                total, completo, faltan = costo.costo_m2, costo.completo, list(costo.sin_precio)
            salida.append(
                {
                    "artefacto_id": a["id"], "por": por, "costo": total, "completo": completo, "muestras": costeadas,
                    "sin_precio": faltan, "avisos": list(dict.fromkeys(avisos)), "elementos": detalle,
                }
            )
        return salida

    async def alcance(self, artefacto_id: UUID, plano_id: UUID, tipo: str | None = None) -> dict[str, Any]:
        """Qué conceptos cuenta en esa hoja y en qué partida. No escribe nada."""
        a = await self.obtener(artefacto_id)
        plano = await self._repo.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        lugares = await LugaresDeLaObra.de(self._parametrico, UUID(str(plano["obra_id"])))
        lugar = replace(lugares.de_hoja(plano["planta_id"]), rama=a["rama"])
        conceptos = []
        tramos: list[dict[str, Any]] | None = None
        for e in elementos_del_artefacto(a["elementos"]):
            linea = None
            if e.regla == POR_LARGO:
                if tramos is None:
                    tramos = await self._tramos_en(a, plano, tipo_del_colocado(a["tipos"], tipo))
                suyos = [m for c in tramos if va_en_el_colocado(e, c["tipo"], c["opciones"]) and (m := largo_del_tramo(c)) is not None]
                largo = sum(suyos, Decimal(0))
                candidatos, destinos = _candidatos(lugares, lugar, e, {})
                fijado = fijado_de_la_linea(tramos, e)
                elegida = elegir_la_que_cubre(candidatos, largo, fijado).concepto_id
                claves = {c.concepto_id: c.clave for c in e.conceptos}
                concepto, destino, sin = next(c for c in e.conceptos if c.concepto_id == elegida), *destinos[elegida]
                linea = {
                    "largo_m": float(largo.quantize(_MILIMETRO, ROUND_HALF_UP)), "tramos": len(suyos),
                    "opciones": [{"clave": claves[c.concepto_id], "cubre_m": float(c.cubre_m)} for c in opciones_por_largo(candidatos, fijado)],
                }
            else:
                concepto, destino, sin = destino_del_elemento(lugares, replace(lugar, cara=e.cara), e.conceptos, arranca=e.lugar == DONDE_ARRANCA)
            conceptos.append(
                {
                    "uid": e.uid, "nombre": e.nombre, "concepto_id": concepto.concepto_id, "clave": concepto.clave, "descripcion": concepto.descripcion,
                    "unidad": concepto.unidad, "cuenta": destino.cuenta, "partida": _ruta(destino) if destino.cuenta else None,
                    "texto": sin.texto if sin is not None else None, "linea": linea,
                }
            )
        return {"artefacto_id": artefacto_id, "plano_id": plano_id, "conceptos": conceptos}

    async def _tramos_en(self, artefacto: Mapping[str, Any], plano: Mapping[str, Any], tipo: str | None) -> list[dict[str, Any]]:
        """Los tramos que ya tiene la línea de ese artefacto en la planta de esa hoja."""
        planta = str(plano["planta_id"] or plano["id"])
        _, lineas = por_linea(await self._repo.medidos(UUID(str(plano["obra_id"]))))
        return lineas.get((str(artefacto["raiz_id"]), tipo, planta), [])


class ColocarArtefactos:
    """Poner, cambiar y quitar artefactos en el plano. Cada gesto es una transacción con **una sola** sincronización al final."""

    def __init__(
        self, *, artefactos: Any, uow: UnidadDeTrabajo, tomas: Any, dejar_de_contar: Any, muebles: Any, autotrazo: Any,
    ) -> None:
        self._repo = artefactos
        self._uow = uow
        self._tomas = tomas
        self._dejar = dejar_de_contar
        # Los recorridos que salen con lo puesto en un punto (I1).
        self._muebles = muebles
        # Poner, cambiar o quitar una línea principal rehace los recorridos que llegan a ella (I2).
        self._autotrazo = autotrazo

    async def _rehacer_lineas(self, ids: Sequence[Any], *, autor_id: UUID, antes: set[tuple[UUID, str]] | None = None) -> None:
        await self._autotrazo.rehacer_lineas((antes or set()) | await self._autotrazo.lineas_tocadas(colocados=ids), autor_id=autor_id)

    async def _ficha(self, artefacto_id: UUID, *, restaurar: bool = False) -> tuple[dict[str, Any], list[ElementoDeArtefacto]]:
        """El artefacto que se quiere poner: solo se traza lo autorizado (D-661), y se revisa antes de escribir nada.

        Con ``restaurar`` (deshacer un borrado) entra también una versión anterior, siempre que ella misma esté validada y con clave."""
        fila = await self._repo.obtener(artefacto_id)
        if fila is None:
            raise ArtefactoNoEncontrado(f"El artefacto {artefacto_id} no existe o está fuera de tu alcance.")
        if not (restaurar and esta_autorizado(fila)):
            exigir_que_se_pueda_trazar(artefacto_id, await self._repo.versiones(fila["raiz_id"]))
        return fila, elementos_del_artefacto((await self._repo.elementos_de([artefacto_id])).get(str(artefacto_id), []))

    async def _exigir_espacios(self, obra_id: Any, espacios: Sequence[Any]) -> None:
        if espacios and not await self._repo.espacio_de_la_obra(obra_id, espacios):
            raise ErrorDeArtefactoGeneral("Ese espacio no es de esta obra.")

    async def colocar(
        self, plano_id: UUID, artefacto_id: UUID | None, *, version_plano: int, fuente: str, instancias: Sequence[Mapping[str, Any]], autor_id: UUID,
        restaurar: bool = False,
    ) -> list[dict[str, Any]]:
        """Los trazos, su artefacto, sus recorridos y una sola sincronización, en la misma transacción: entran todos o ninguno. Cada instancia puede traer su
        propio ``artefacto_id`` (un juego); sin él, lleva el de la petición."""
        if not 1 <= len(instancias) <= MAXIMO_DE_UNA_VEZ:
            raise ErrorDeArtefactoGeneral(f"Se colocan de 1 a {MAXIMO_DE_UNA_VEZ} a la vez.")
        plano = await self._repo.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        pedidos = [i.get("artefacto_id") or artefacto_id for i in instancias]
        if any(p is None for p in pedidos):
            raise ErrorDeArtefactoGeneral("Di qué artefacto se coloca.")
        fichas = {p: await self._ficha(p, restaurar=restaurar) for p in dict.fromkeys(p for p in pedidos if p is not None)}
        for ficha, _ in fichas.values():
            forma = str(ficha["forma"])
            if forma == "vano":
                raise ErrorDeArtefactoGeneral("Este artefacto va sobre una puerta o ventana que ya esté puesta.")
            if forma != "punto" and plano["escala"] is None:
                raise PlanoSinEscala("Este plano no tiene escala calibrada: calibra la escala antes de trazar.")
        revisadas = await self._repo.motivos_de_las_geometrias([i["geometria_wkt"] for i in instancias])
        for n, ((tipo, motivo), pedido) in enumerate(zip(revisadas, pedidos, strict=True), start=1):
            forma = str(fichas[pedido][0]["forma"])
            cual = f"Instancia {n}: " if len(instancias) > 1 else ""
            if motivo is not None:
                raise ErrorDeArtefactoGeneral(f"{cual}El trazo no se puede medir. {motivo}")
            if tipo != _GEOMETRIA_DE_LA_FORMA[forma]:
                raise ErrorDeArtefactoGeneral(f"{cual}Este artefacto se traza {_COMO_SE_TRAZA[forma]}.")
        datos = [
            {
                "artefacto_id": p, "tipo": tipo_del_colocado(fichas[p][0]["tipos"], i.get("tipo")),
                "opciones": limpiar_opciones(i.get("opciones"), fichas[p][1]), "espacio_id": i.get("espacio_id"), "giro_grados": i.get("giro_grados"),
                "subida_m": None if i.get("subida_m") is None else str(i["subida_m"]),
            }
            for i, p in zip(instancias, pedidos, strict=True)
        ]
        obra_id = plano["obra_id"]
        await self._exigir_espacios(obra_id, [d["espacio_id"] for d in datos if d["espacio_id"]])
        async with self._uow:
            trazos = [uuid.uuid4() for _ in instancias]
            await self._repo.crear_trazos(
                plano_id, [(t, i["geometria_wkt"]) for t, i in zip(trazos, instancias, strict=True)], version_plano=version_plano, fuente=fuente,
                autor_id=autor_id,
            )
            sin_espacio = [t for t, d in zip(trazos, datos, strict=True) if not d["espacio_id"]]
            en = await self._repo.espacios_de(sin_espacio) if sin_espacio else {}
            filas = [
                {**d, "id": uuid.uuid4(), "trazo_id": t, "espacio_id": d["espacio_id"] or en.get(str(t))} for t, d in zip(trazos, datos, strict=True)
            ]
            await self._repo.colocar(obra_id, filas, autor_id=autor_id)
            await self._elegir_en_la_linea([f["id"] for f in filas])
            trazado = await self._muebles.sincronizar([f["id"] for f in filas], autor_id=autor_id)
            await self._rehacer_lineas([f["id"] for f in filas], autor_id=autor_id)
            await self._tomas.de_la_obra(UUID(str(obra_id)))
            await self._uow.commit()
        return await self._como_quedaron([f["id"] for f in filas], trazado)

    async def _elegir_en_la_linea(self, ids: Sequence[Any], *, mandan: bool = False) -> None:
        """El concepto fijado a mano es de toda la línea. Con ``mandan``, lo de estos (lo que la persona acaba de cambiar) pasa a todos sus tramos; sin él,
        estos acaban de entrar y toman lo que ya tenía su línea. Lo demás de cada tramo (qué elementos lleva) es suyo."""
        tramos = await self._repo.tramos_de_sus_lineas(ids)
        if not tramos:
            return
        guardados = await self._repo.elementos_de(sorted({str(t["artefacto_id"]) for t in tramos}))
        dados = {str(i) for i in ids}
        lineas: dict[tuple[str, str | None, str], list[dict[str, Any]]] = {}
        for t in tramos:
            lineas.setdefault((str(t["raiz_id"]), t["tipo"], str(t["planta"])), []).append(t)
        cambiados: list[tuple[Any, dict[str, Any]]] = []
        for suyos in lineas.values():
            nueva = max(suyos, key=lambda t: int(t["version"]))["artefacto_id"]
            los_dados = [t for t in suyos if str(t["id"]) in dados]
            manda = los_dados if mandan else [t for t in suyos if str(t["id"]) not in dados] or los_dados
            for e in elementos_del_artefacto(guardados.get(str(nueva), [])):
                if e.regla != POR_LARGO:
                    continue
                fijado = fijado_de_la_linea(manda, e)
                for t in suyos:
                    antes = dict((t["opciones"] or {}).get(e.uid, {}))
                    despues = {k: v for k, v in antes.items() if k != "concepto_id"}
                    if fijado is not None:
                        despues["concepto_id"] = str(fijado)
                    if despues == antes:
                        continue
                    opciones = {k: v for k, v in (t["opciones"] or {}).items() if k != e.uid}
                    t["opciones"] = {**opciones, e.uid: despues} if despues else opciones
                    cambiados.append((t["id"], t["opciones"]))
        await self._repo.cambiar_opciones(cambiados)

    async def _como_quedaron(self, ids: Sequence[Any], trazado: Mapping[str, Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
        """En el orden en que se pidieron, cada uno con lo que pasó con sus recorridos."""
        por_id = {str(c["id"]): c for c in await self._con_su_artefacto(await self._repo.colocados(ids=ids))}
        salida = [por_id[str(i)] for i in ids]
        for c in salida:
            aviso = (trazado or {}).get(str(c["id"]), {}).get("aviso")
            if trazado is not None:
                # La eléctrica se arma por hoja, después de los recorridos de cada mueble.
                del_armado, c["circuito"] = self._autotrazo.lo_armado(c["id"])
                aviso = " ".join(t for t in (aviso, del_armado) if t) or None
            c["aviso_de_recorrido"] = aviso
        return salida

    async def _con_su_artefacto(self, colocados: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not colocados:
            return []
        fichas = {a["id"]: a for a in await self._repo.por_ids(sorted({str(c["artefacto_id"]) for c in colocados}))}
        versiones: dict[Any, list[dict[str, Any]]] = {}
        for v in await self._repo.todas_las_versiones():
            versiones.setdefault(v["raiz_id"], []).append(v)
        de_vanos: dict[str, dict[str, Any]] = {}
        en_vanos: dict[str, list[Any]] = {}
        for c in colocados:
            if c["vano_id"] is not None:
                en_vanos.setdefault(str(c["obra_id"]), []).append(c["id"])
        for obra, ids in en_vanos.items():
            de_vanos.update(await self._tomas.lo_de_sus_vanos(UUID(obra), ids))
        recorridos = await self._muebles.de_colocados([c["id"] for c in colocados])
        lineas = await self._lineas(colocados)
        salida = []
        for c in colocados:
            ficha = fichas[c["artefacto_id"]]
            con = autorizacion_del_artefacto(versiones[c["raiz_id"]])["se_traza_con_version"]
            salida.append(
                {
                    **c, "nombre": ficha["nombre"], "forma": ficha["forma"], "simbolo": ficha["simbolo"],
                    "version_para_actualizar": con if con and con > c["version"] else None,
                    "ya_contados": de_vanos.get(str(c["id"]), {}).get("ya_contados", {}),
                    "caras": de_vanos.get(str(c["id"]), {}).get("caras"), "medidas": de_vanos.get(str(c["id"]), {}).get("medidas", []),
                    "cara_izquierda": de_vanos.get(str(c["id"]), {}).get("cara_izquierda"),
                    "cara_derecha": de_vanos.get(str(c["id"]), {}).get("cara_derecha"),
                    "recorridos": recorridos.get(str(c["id"]), []), "aviso_de_recorrido": None, "lineas": lineas.get(str(c["id"]), []),
                }
            )
        return salida

    async def _lineas(self, colocados: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        """Lo de las líneas, leído solo si alguno de los colocados es tramo de una."""
        guardados = await self._repo.elementos_de(sorted({str(c["artefacto_id"]) for c in colocados}))
        con_linea = {i for i, suyos in guardados.items() if any(e["regla"] == POR_LARGO for e in suyos)}
        por_obra: dict[str, list[Any]] = {}
        for c in colocados:
            if str(c["artefacto_id"]) in con_linea:
                por_obra.setdefault(str(c["obra_id"]), []).append(c["id"])
        lineas: dict[str, list[dict[str, Any]]] = {}
        for obra, ids in por_obra.items():
            lineas.update(await self._tomas.lineas_de_los_colocados(UUID(obra), ids))
        return lineas

    async def del_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        if await self._repo.plano(plano_id) is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        return await self._con_su_artefacto(await self._repo.colocados(plano_id=plano_id))

    async def _escribir(self, puesto: Mapping[str, Any] | None, *, obra_id: Any, cosa: dict[str, Any], datos: dict[str, Any], autor_id: UUID) -> Any:
        """Pone o cambia el artefacto de una cosa que ya está dibujada (dentro de la transacción)."""
        if puesto is None:
            nuevo = uuid.uuid4()
            await self._repo.colocar(obra_id, [{**cosa, **datos, "id": nuevo}], autor_id=autor_id)
            return nuevo
        await self._repo.cambiar_colocado(puesto["id"], **datos)
        return puesto["id"]

    async def poner_en_trazo(
        self, trazo_id: UUID, artefacto_id: UUID, *, tipo: str | None, espacio_id: UUID | None, opciones: Mapping[str, Any] | None, reemplazar: bool,
        autor_id: UUID, rol: str, restaurar: bool = False, giro_grados: Any = None, subida_m: Any = None,
    ) -> dict[str, Any]:
        trazo = await self._repo.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        ficha, elementos = await self._ficha(artefacto_id, restaurar=restaurar)
        forma = str(ficha["forma"])
        este = _QUE_ES_LO_DIBUJADO.get(str(trazo["geometria"]), "Este trazo")
        ya_es = trazo["que_es"]
        if trazo["salida_clave"]:
            nombre = nombre_de_la_instalacion(trazo["salida_clave"], trazo["salida_aparato"])
            ya_es = f"una {nombre[:1].lower()}{nombre[1:]}"
        # Una línea principal puede ocupar el lugar de un recorrido ya dibujado: el trazo deja de ser recorrido, nunca cuentan los dos (I2).
        era_recorrido = ya_es == _RECORRIDO_DE_AGUA and any(e.regla == POR_LARGO for e in elementos)
        if era_recorrido and reemplazar:
            if rol != Rol.CONTROL_OBRA.value:
                raise GobiernoDeCuantificacionInvalido("Solo Control de obra convierte un recorrido ya dibujado en una línea principal.")
        elif ya_es:
            raise TrazoYaCuenta(f"{este} ya es {ya_es}: con un artefacto se contaría dos veces.")
        if trazo["geometria"] != _GEOMETRIA_DE_LA_FORMA.get(forma):
            raise ErrorDeArtefactoGeneral(f"Este artefacto se traza {_COMO_SE_TRAZA[forma]}.")
        if forma != "punto" and trazo["escala"] is None:
            raise PlanoSinEscala("Este plano no tiene escala calibrada: calibra la escala antes de medir.")
        enlaces = await self._repo.enlaces_del_trazo(trazo_id)
        del_prototipo = next((e for e in enlaces if e["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value), None)
        if del_prototipo is not None:
            raise TrazoYaCuenta(f"{este} ya da la cantidad del prototipo en «{del_prototipo['partida']}»: quítalo de ahí antes.")
        if enlaces and not reemplazar:
            raise TrazoYaCuenta(f"{este} ya cuenta en «{enlaces[0]['partida'] or 'una partida'}». Para ponerle el artefacto hay que quitarlo de ahí.")
        datos = {
            "artefacto_id": artefacto_id, "tipo": tipo_del_colocado(ficha["tipos"], tipo), "opciones": limpiar_opciones(opciones, elementos),
            "espacio_id": espacio_id,
        }
        if espacio_id:
            await self._exigir_espacios(trazo["obra_id"], [espacio_id])
        puesto = await self._repo.colocado_en(trazo_id=trazo_id)
        if giro_grados is not None:
            datos["giro_grados"] = giro_grados
        if subida_m is not None:
            datos["subida_m"] = str(subida_m)
        antes = await self._autotrazo.lineas_tocadas(trazos=[trazo_id])
        async with self._uow:
            if era_recorrido:
                await self._repo.quitar_recorrido_de_agua(trazo_id)
            if enlaces:
                await self._dejar.del_trazo(trazo_id)
            if not espacio_id:
                datos["espacio_id"] = (await self._repo.espacios_de([trazo_id])).get(str(trazo_id))
            colocado_id = await self._escribir(puesto, obra_id=trazo["obra_id"], cosa={"trazo_id": trazo_id}, datos=datos, autor_id=autor_id)
            await self._elegir_en_la_linea([colocado_id])
            trazado = await self._muebles.sincronizar([colocado_id], autor_id=autor_id)
            await self._rehacer_lineas([colocado_id], autor_id=autor_id, antes=antes)
            await self._tomas.de_la_obra(UUID(str(trazo["obra_id"])))
            await self._uow.commit()
        return (await self._como_quedaron([colocado_id], trazado))[0]

    async def al_colocar_un_vano(self, vano_id: UUID, pedido: Mapping[str, Any] | None, *, autor_id: UUID) -> tuple[str | None, str | None]:
        """Pone el artefacto a una puerta o ventana que se acaba de colocar, **dentro de la transacción de quien la coloca** y sin sincronizar (lo hace él).
        Sin ``pedido`` va el de su tipo en la versión que se esté trazando. ``(cómo se llama lo puesto, por qué no se puso)``."""
        vano = await self._repo.tipo_del_vano(vano_id)
        if vano is None:
            return None, None
        pedido = pedido or {}
        artefacto_id = pedido.get("artefacto_id")
        if artefacto_id is None:
            raiz = vano["artefacto_raiz_id"]
            if raiz is None:
                return None, None
            versiones = await self._repo.versiones(raiz)
            autorizada = autorizacion_del_artefacto(versiones)
            artefacto_id = autorizada["se_traza_con_id"]
            if artefacto_id is None:
                vigente = next(v for v in versiones if v["vigente"])
                nombre = str(vigente["nombre"])
                return None, f"«{nombre}» todavía no se puede usar: Control de obra lo valida y le pone clave. Se colocó sin él."
        ficha, elementos = await self._ficha(artefacto_id, restaurar=bool(pedido.get("restaurar")))
        if str(ficha["forma"]) != "vano":
            raise ErrorDeArtefactoGeneral(f"Este artefacto se traza {_COMO_SE_TRAZA[str(ficha['forma'])]}.")
        espacio_id = pedido.get("espacio_id")
        if espacio_id:
            await self._exigir_espacios(vano["obra_id"], [espacio_id])
        datos = {
            "artefacto_id": artefacto_id, "tipo": tipo_del_colocado(ficha["tipos"], pedido.get("tipo")),
            "opciones": limpiar_opciones(pedido.get("opciones"), elementos), "espacio_id": espacio_id,
        }
        await self._repo.colocar(vano["obra_id"], [{**datos, "vano_id": vano_id, "id": uuid.uuid4()}], autor_id=autor_id)
        return str(ficha["nombre"]), None

    async def _los_que_faltan(self, obra_id: UUID, vano_ids: Sequence[Any] | None) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], int]:
        """``(los vanos sin artefacto con la versión que se les pondría, cuántos esperan a que se valide la suya)``."""
        if not await self._repo.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")
        vanos = await self._repo.vanos_sin_artefacto(obra_id, vano_ids)
        fichas: dict[str, dict[str, Any] | None] = {}
        for raiz in {str(v["artefacto_raiz_id"]) for v in vanos}:
            destino = autorizacion_del_artefacto(await self._repo.versiones(UUID(raiz)))["se_traza_con_id"]
            fichas[raiz] = await self._repo.obtener(destino) if destino is not None else None
        listos = [(v, f) for v in vanos if (f := fichas[str(v["artefacto_raiz_id"])]) is not None]
        return listos, len(vanos) - len(listos)

    async def vanos_sin_artefacto(self, obra_id: UUID) -> dict[str, Any]:
        listos, sin_validar = await self._los_que_faltan(obra_id, None)
        return {"vanos": [{"vano_id": v["id"], "clave": v["clave"], "artefacto": f["nombre"]} for v, f in listos], "sin_validar": sin_validar}

    async def poner_en_los_que_ya_estan(
        self, obra_id: UUID, vano_ids: Sequence[UUID] | None, *, tipo: str | None = None, autor_id: UUID
    ) -> dict[str, Any]:
        """El artefacto de su tipo a las puertas y ventanas que no llevan ninguno, en una transacción y con una sola sincronización."""
        listos, sin_validar = await self._los_que_faltan(obra_id, vano_ids)
        if listos:
            filas = [
                {"id": uuid.uuid4(), "vano_id": v["id"], "artefacto_id": f["id"], "tipo": tipo_si_lo_tiene(f["tipos"], tipo), "opciones": {}, "espacio_id": None}
                for v, f in listos
            ]
            async with self._uow:
                await self._repo.colocar(obra_id, filas, autor_id=autor_id)
                await self._tomas.de_la_obra(obra_id)
                await self._uow.commit()
        return {"vanos": [{"vano_id": v["id"], "clave": v["clave"], "artefacto": f["nombre"]} for v, f in listos], "sin_validar": sin_validar}

    async def quitar_de_vanos(self, obra_id: UUID, vano_ids: Sequence[UUID]) -> dict[str, Any]:
        """Deshace «ponerlo en los que ya están»: quita el artefacto de esas puertas y ventanas."""
        puestos = await self._repo.colocados_en_vanos(obra_id, vano_ids)
        if puestos:
            async with self._uow:
                for p in puestos:
                    await self._repo.quitar(p["id"])
                await self._tomas.de_la_obra(obra_id)
                await self._uow.commit()
        return {"quitados": len(puestos)}

    async def poner_en_vano(
        self, vano_id: UUID, artefacto_id: UUID, *, tipo: str | None, espacio_id: UUID | None, opciones: Mapping[str, Any] | None, autor_id: UUID,
        restaurar: bool = False,
    ) -> dict[str, Any]:
        vano = await self._repo.vano(vano_id)
        if vano is None:
            raise TrazoNoEncontrado(f"La puerta o ventana {vano_id} no existe o no está en tu alcance.")
        ficha, elementos = await self._ficha(artefacto_id, restaurar=restaurar)
        if str(ficha["forma"]) != "vano":
            raise ErrorDeArtefactoGeneral(f"Este artefacto se traza {_COMO_SE_TRAZA[str(ficha['forma'])]}.")
        datos = {
            "artefacto_id": artefacto_id, "tipo": tipo_del_colocado(ficha["tipos"], tipo), "opciones": limpiar_opciones(opciones, elementos),
            "espacio_id": espacio_id,
        }
        if espacio_id:
            await self._exigir_espacios(vano["obra_id"], [espacio_id])
        puesto = await self._repo.colocado_en(vano_id=vano_id)
        async with self._uow:
            colocado_id = await self._escribir(puesto, obra_id=vano["obra_id"], cosa={"vano_id": vano_id}, datos=datos, autor_id=autor_id)
            await self._tomas.de_la_obra(UUID(str(vano["obra_id"])))
            await self._uow.commit()
        return (await self._como_quedaron([colocado_id]))[0]

    async def quitar(self, *, autor_id: UUID, trazo_id: UUID | None = None, vano_id: UUID | None = None) -> None:
        """Quita el artefacto; lo dibujado se queda."""
        puesto = await self._repo.colocado_en(trazo_id=trazo_id, vano_id=vano_id)
        if puesto is None:
            raise ArtefactoNoEncontrado("Ahí no hay ningún artefacto.")
        antes = await self._autotrazo.lineas_tocadas(colocados=[puesto["id"]])
        async with self._uow:
            await self._muebles.retirar([puesto["id"]])
            await self._repo.quitar(puesto["id"])
            await self._autotrazo.rehacer_lineas(antes, autor_id=autor_id)
            await self._tomas.de_la_obra(UUID(str(puesto["obra_id"])))
            await self._uow.commit()

    async def cambiar(self, colocado_id: UUID, cambios: Mapping[str, Any], *, autor_id: UUID) -> dict[str, Any]:
        """Tipo, espacio y elementos de uno. Lo que no viene en ``cambios`` se conserva; las opciones se reemplazan completas."""
        puesto = await self._repo.colocado_en(colocado_id=colocado_id)
        ficha = await self._repo.obtener(puesto["artefacto_id"]) if puesto is not None else None
        if puesto is None or ficha is None:
            raise ArtefactoNoEncontrado("Ese artefacto ya no está puesto o no está en tu alcance.")
        if set(cambios) == {"giro_grados"}:
            # Solo el símbolo: ni cantidades ni recorridos cambian, así que no se rehace la obra.
            async with self._uow:
                await self._repo.cambiar_colocado(
                    colocado_id, artefacto_id=puesto["artefacto_id"], tipo=puesto["tipo"], espacio_id=puesto["espacio_id"], opciones=puesto["opciones"],
                    giro_grados=cambios["giro_grados"],
                )
                await self._uow.commit()
            return (await self._como_quedaron([colocado_id]))[0]
        elementos = elementos_del_artefacto((await self._repo.elementos_de([ficha["id"]])).get(str(ficha["id"]), []))
        espacio = cambios.get("espacio_id", puesto["espacio_id"])
        if "espacio_id" in cambios and espacio:
            await self._exigir_espacios(puesto["obra_id"], [espacio])
        antes = await self._autotrazo.lineas_tocadas(colocados=[colocado_id])
        async with self._uow:
            await self._repo.cambiar_colocado(
                colocado_id, artefacto_id=puesto["artefacto_id"], tipo=tipo_del_colocado(ficha["tipos"], cambios.get("tipo") or puesto["tipo"]),
                espacio_id=espacio,
                opciones=limpiar_opciones(cambios["opciones"], elementos) if cambios.get("opciones") is not None else puesto["opciones"],
                giro_grados=cambios.get("giro_grados"), subida_m=cambios.get("subida_m"),
            )
            await self._elegir_en_la_linea([colocado_id], mandan=cambios.get("opciones") is not None)
            trazado = await self._muebles.sincronizar([colocado_id], autor_id=autor_id)
            await self._rehacer_lineas([colocado_id], autor_id=autor_id, antes=antes)
            await self._tomas.de_la_obra(UUID(str(puesto["obra_id"])))
            await self._uow.commit()
        return (await self._como_quedaron([colocado_id], trazado))[0]

    async def actualizar_version(self, obra_id: UUID, raiz_id: UUID, *, autor_id: UUID) -> dict[str, Any]:
        """Pasa lo puesto con versiones viejas a la autorizada y dice cuántos. Lo que la persona cambió en cada uno se conserva si el elemento sigue."""
        versiones = await self._repo.versiones(raiz_id)
        if not versiones:
            raise ArtefactoNoEncontrado("El artefacto no existe o está fuera de tu alcance.")
        destino = autorizacion_del_artefacto(versiones)["se_traza_con_id"]
        if destino is None:
            raise ErrorDeArtefactoGeneral("Todavía no hay una versión validada y con clave.")
        ficha, elementos = await self._ficha(destino)
        por_uid = {e.uid: e for e in elementos}
        claves_de_tipo = {t["clave"] for t in ficha["tipos"]}
        viejos = await self._repo.colocados_de_versiones_viejas(obra_id, raiz_id, destino)
        if viejos:
            antes = await self._autotrazo.lineas_tocadas(colocados=[c["id"] for c in viejos])
            async with self._uow:
                for c in viejos:
                    opciones = {}
                    for uid, cambios in (c["opciones"] or {}).items():
                        elemento = por_uid.get(uid)
                        if elemento is None:
                            continue
                        validos = {str(x.concepto_id) for x in elemento.conceptos}
                        opciones[uid] = {k: v for k, v in cambios.items() if k != "concepto_id" or v in validos}
                    tipo = c["tipo"] if c["tipo"] in claves_de_tipo else None
                    await self._repo.cambiar_colocado(
                        c["id"], artefacto_id=destino, tipo=tipo_del_colocado(ficha["tipos"], tipo), espacio_id=c["espacio_id"],
                        opciones=limpiar_opciones(opciones, elementos),
                    )
                await self._elegir_en_la_linea([c["id"] for c in viejos])
                await self._muebles.sincronizar([c["id"] for c in viejos], autor_id=autor_id)
                await self._rehacer_lineas([c["id"] for c in viejos], autor_id=autor_id, antes=antes)
                await self._tomas.de_la_obra(obra_id)
                await self._uow.commit()
        return {"actualizados": len(viejos), "version": next(v["version"] for v in versiones if str(v["id"]) == str(destino))}
