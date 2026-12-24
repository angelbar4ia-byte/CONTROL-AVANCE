"""Las capas de acabado (0224, A1e): el catálogo y su semilla, el ajuste a mano de las caras de un muro y las partidas elegidas cuando hay duda.

El catálogo y las partidas los escriben Costos y Control de obra; la cara de un muro, quien traza. Lo que cada capa mide lo decide
``domain.cuantificacion.capas_de_muro`` y entra a la obra por los aportes.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    GobiernoDeCuantificacionInvalido,
    MedicionNoEncontrada,
    TrazoNoEncontrado,
)
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.medir_capas import MedidorDeCapas, MuroMedido, Renglon
from obractrl.application.puertos.capas_de_muro import RepositorioCapasDeMuro
from obractrl.domain.cuantificacion.capas_de_acabado import (
    CARAS_DE_CAPA,
    LADOS_DE_MURO,
    ErrorDeCapa,
    ajuste_de_lado,
    normalizar_capa_del_catalogo,
    normalizar_capas_del_artefacto,
    normalizar_lista_de_capas,
)
from obractrl.domain.cuantificacion.capas_de_muro import caras_por_ubicacion
from obractrl.domain.cuantificacion.rastro import MotivoSinSumar
from obractrl.domain.cuantificacion.semilla_de_capas import semilla_de_capas
from obractrl.domain.shared.diccionario import Rol, TipoNodoCuantificacion

__all__ = [
    "CapaNoEncontrada",
    "CapasDelMuro",
    "GestionarCapasDeAcabado",
    "PartidasDeCapa",
    "completar_capas",
]

_ROLES_QUE_TOCAN_PROTOTIPO = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE)


class CapaNoEncontrada(MedicionNoEncontrada):
    """La capa no existe o está fuera de tu alcance."""


async def completar_capas(repo: RepositorioCapasDeMuro, capas: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Las capas tecleadas, completas: lo que falta se copia del catálogo y cada concepto se comprueba contra el de la organización."""
    if capas is None:
        return None
    catalogo, claves = await _catalogo_y_claves(repo, [c for cara in CARAS_DE_CAPA for c in capas.get(cara) or []])
    return normalizar_capas_del_artefacto(capas, catalogo=catalogo, claves=claves)


async def _catalogo_y_claves(repo: RepositorioCapasDeMuro, capas: list[Mapping[str, Any]]) -> tuple[dict[str, Any], dict[str, str]]:
    catalogo = {str(c["id"]): c for c in await repo.catalogo()}
    ids = [str(x.get("concepto_id")) for c in capas for x in c.get("conceptos") or []]
    ids += [str(x["concepto_id"]) for c in catalogo.values() for x in c["conceptos"]]
    return catalogo, {i: str(f["clave"]) for i, f in (await repo.conceptos_por_id(ids)).items()}


class GestionarCapasDeAcabado:
    def __init__(self, *, repo: RepositorioCapasDeMuro, uow: Any) -> None:
        self._repo = repo
        self._uow = uow

    async def listar(self) -> list[dict[str, Any]]:
        return await self._repo.catalogo()

    async def _una(self, capa_id: UUID) -> dict[str, Any]:
        capa = next((c for c in await self._repo.catalogo() if str(c["id"]) == str(capa_id)), None)
        if capa is None:
            raise CapaNoEncontrada(f"La capa {capa_id} no existe o está fuera de tu alcance.")
        return capa

    async def _normalizar(self, entrada: Mapping[str, Any]) -> dict[str, Any]:
        ids = [str(c.get("concepto_id")) for c in entrada.get("conceptos") or []]
        claves = {i: str(f["clave"]) for i, f in (await self._repo.conceptos_por_id(ids)).items()}
        return normalizar_capa_del_catalogo(entrada, claves)

    async def crear(self, entrada: Mapping[str, Any], *, autor_id: UUID) -> dict[str, Any]:
        datos = await self._normalizar(entrada)
        async with self._uow:
            capa_id = await self._repo.crear_capa(datos, autor_id=autor_id)
            await self._uow.commit()
        return await self._una(capa_id)

    async def cambiar(self, capa_id: UUID, entrada: Mapping[str, Any]) -> dict[str, Any]:
        """Cambia (o desactiva) una capa del catálogo. Lo que los artefactos y los muros ya guardaron es una copia: no cambia."""
        datos = await self._normalizar(entrada)
        async with self._uow:
            if not await self._repo.cambiar_capa(capa_id, datos):
                raise CapaNoEncontrada(f"La capa {capa_id} no existe o está fuera de tu alcance.")
            await self._uow.commit()
        return await self._una(capa_id)

    async def ver_semilla(self) -> dict[str, Any]:
        """Qué capas de la semilla ya están, cuáles se pueden agregar y a cuáles les faltan conceptos en el catálogo. No escribe."""
        ya = {str(c["nombre"]).casefold() for c in await self._repo.catalogo()}
        semilla = semilla_de_capas()
        hay = await self._repo.conceptos_por_clave(sorted({x.clave for s in semilla for x in s.conceptos}))
        capas = []
        for s in semilla:
            faltan = sorted({x.clave for x in s.conceptos if x.clave.upper() not in hay})
            estado = "ya_esta" if s.nombre.casefold() in ya else "faltan_conceptos" if faltan else "por_agregar"
            capas.append(
                {
                    "nombre": s.nombre, "dibujo": s.dibujo, "sigue_bajo_azulejo": s.sigue_bajo_azulejo, "estado": estado, "faltan": faltan,
                    "conceptos": [{"cara": x.cara, "clave": x.clave, "desde_m": x.desde_m, "hasta_m": x.hasta_m} for x in s.conceptos],
                }
            )
        avisos = [
            f"«{c['nombre']}» no se agrega: faltan en el catálogo {', '.join(cast('list[str]', c['faltan']))}." for c in capas if c["estado"] == "faltan_conceptos"
        ]
        return {"capas": capas, "avisos": avisos}

    async def cargar_semilla(self, *, autor_id: UUID) -> dict[str, Any]:
        """Agrega las capas de la semilla que tienen todos sus conceptos. Idempotente: las que ya están (por nombre) no se tocan."""
        antes = await self.ver_semilla()
        por_agregar = [(n, c) for n, c in enumerate(antes["capas"]) if c["estado"] == "por_agregar"]
        hay = await self._repo.conceptos_por_clave([x["clave"] for _, c in por_agregar for x in c["conceptos"]])
        async with self._uow:
            for orden, c in por_agregar:
                datos = normalizar_capa_del_catalogo(
                    {
                        "nombre": c["nombre"], "dibujo": c["dibujo"], "sigue_bajo_azulejo": c["sigue_bajo_azulejo"], "orden": orden,
                        "conceptos": [{**x, "concepto_id": str(hay[x["clave"].upper()]["id"])} for x in c["conceptos"]],
                    },
                    {str(f["id"]): str(f["clave"]) for f in hay.values()},
                )
                await self._repo.crear_capa(datos, autor_id=autor_id)
            await self._uow.commit()
        return {**(await self.ver_semilla()), "agregadas": len(por_agregar)}


class CapasDelMuro:
    """Las capas de cada lado de un muro y su ajuste a mano."""

    def __init__(self, *, repo: RepositorioCapasDeMuro, medidor: MedidorDeCapas, plantillas: Any, enlaces: Any, tomas: Any, uow: Any) -> None:
        self._repo = repo
        self._medidor = medidor
        self._plantillas = plantillas
        self._enlaces = enlaces
        self._tomas = tomas
        self._uow = uow

    async def _muro(self, trazo_id: UUID) -> dict[str, Any]:
        muro = await self._repo.muro(trazo_id)
        if muro is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not muro["es_linea"] or muro["es_revestimiento"]:
            raise ErrorDeCapa("Las capas de acabado van en un muro (una línea).")
        return muro

    async def _plantilla(self, muro: Mapping[str, Any]) -> dict[str, Any] | None:
        if muro["muro_plantilla_id"] is None:
            return None
        return cast("dict[str, Any] | None", await self._plantillas.obtener(muro["muro_plantilla_id"]))

    async def _medido(self, muro: Mapping[str, Any], trazo_id: UUID) -> MuroMedido | None:
        medidos = await self._medidor.muros(UUID(str(muro["obra_id"])), trazo_id)
        return medidos[0] if medidos else None

    async def ver(self, trazo_id: UUID) -> dict[str, Any]:
        muro = await self._muro(trazo_id)
        plantilla = await self._plantilla(muro)
        ajustes = muro["muro_capas"] or {}
        medido = await self._medido(muro, trazo_id) if plantilla else None
        lados = []
        for lado in LADOS_DE_MURO:
            ajuste = ajustes.get(lado) or {}
            m = medido.lados.get(lado) if medido else None
            propios = [r for r in medido.renglones if r.lado == lado] if medido else []
            capas = m.capas if m else list(ajuste.get("capas") or [])
            cara = m.cara if m else ajuste.get("cara")
            lados.append(
                {
                    "lado": lado, "cara": cara, "cara_elegida": ajuste.get("cara"), "capas_elegidas": m.capas_elegidas if m else ajuste.get("capas") is not None,
                    "capas": capas, "da_a": m.da_a if m else [], "renglones": await self._renglones(capas, cara, propios),
                }
            )
        if medido:
            avisos = medido.avisos
        else:
            avisos = ["El muro no tiene artefacto: elige uno para ponerle acabados."]
        return {
            "trazo_id": trazo_id, "plantilla_id": muro["muro_plantilla_id"], "plantilla": plantilla["nombre"] if plantilla else None,
            "lados": lados, "avisos": avisos,
        }

    async def _renglones(self, capas: list[Any], cara: str | None, medidos: list[Renglon]) -> list[dict[str, Any]]:
        """Lo que mide cada concepto en este lado y, de las capas del lado, los conceptos a cuya banda el muro no llega."""
        salida = [
            {
                "uid": r.uid, "nombre": r.nombre, "dibujo": r.dibujo, "cara": r.cara, "concepto_id": r.concepto_id, "clave": r.clave,
                "descripcion": r.descripcion, "unidad": r.unidad, "desde_m": r.desde_m, "hasta_m": r.hasta_m, "m2": r.m2,
                "partida_id": r.partida.id if r.partida else None, "partida": r.donde.nombre if r.donde else None, "cuenta": r.cuenta,
                "motivo": r.texto, "motivo_clave": r.motivo,
            }
            for r in medidos
        ]
        vistos = {(r.uid, str(r.concepto_id), r.desde_m) for r in medidos}
        fichas = await self._repo.conceptos_por_id([str(x["concepto_id"]) for c in capas for x in c["conceptos"]])
        salida += [
            {
                "uid": c["uid"], "nombre": c["nombre"], "dibujo": c["dibujo"], "cara": cara, "concepto_id": x["concepto_id"], "clave": x["clave"],
                "descripcion": (fichas.get(str(x["concepto_id"])) or {}).get("descripcion") or "",
                "unidad": (fichas.get(str(x["concepto_id"])) or {}).get("unidad"),
                "desde_m": x["desde_m"], "hasta_m": x["hasta_m"], "m2": Decimal(0), "partida_id": None, "partida": None, "cuenta": False,
                "motivo": "En este muro no hay m² en esa banda.",
            }
            for c in capas
            for x in c["conceptos"]
            if (c["uid"], str(x["concepto_id"]), Decimal(str(x["desde_m"]))) not in vistos
        ]
        return salida

    async def _exigir_gobierno(self, trazo_id: UUID, rol: Rol) -> None:
        nodos = await self._enlaces.nodos_vigentes_de_trazo(trazo_id)
        if any(n["tipo_nodo"] == TipoNodoCuantificacion.PROTOTIPO_NODO.value for n in nodos) and rol not in _ROLES_QUE_TOCAN_PROTOTIPO:
            permitidos = ", ".join(r.value for r in _ROLES_QUE_TOCAN_PROTOTIPO)
            raise GobiernoDeCuantificacionInvalido(
                f"Esta línea alimenta la cantidad de un prototipo_nodo: cambiarle un acabado la cambia, y eso exige {permitidos}; "
                f"el rol {rol.value!r} no puede."
            )

    async def _guardar(self, trazo_id: UUID, valor: dict[str, Any] | None) -> None:
        async with self._uow:
            await self._repo.fijar_muro_capas(trazo_id, valor)
            await self._tomas.del_trazo_si_aplica(trazo_id)
            await self._uow.commit()

    async def ajustar(self, trazo_id: UUID, *, lado: str, cambios: Mapping[str, Any], rol: Rol, detectada_en: datetime) -> dict[str, Any]:
        """Fija a mano la cara y/o las capas de un lado (``None`` en una de las dos: otra vez lo del artefacto). Manda hasta «Volver al
        artefacto», aunque el artefacto cambie."""
        muro = await self._muro(trazo_id)
        plantilla = await self._plantilla(muro)
        if plantilla is None:
            raise ErrorDeCapa("El muro no tiene artefacto: elige uno para ponerle acabados.")
        await self._exigir_gobierno(trazo_id, rol)
        cambios = dict(cambios)
        actual = muro["muro_capas"] or {}
        if cambios.get("capas") is not None:
            # La cara para la que se eligen: la fijada a mano o la que da la geometría en la base del lado (no la de la ubicación del artefacto).
            cara = cambios.get("cara", (actual.get(lado) or {}).get("cara"))
            if cara is None:
                medido = await self._medido(muro, trazo_id)
                cara = (medido.lados[lado].cara_de_la_geometria if medido and lado in medido.lados else None) or caras_por_ubicacion(
                    plantilla["ubicacion"], plantilla["partes"] or []
                ).get(lado, "interior")
            cambios["para"] = cara
            catalogo, claves = await _catalogo_y_claves(self._repo, list(cambios["capas"]))
            cambios["capas"] = normalizar_lista_de_capas(cambios["capas"], cara=cara, catalogo=catalogo, claves=claves)
        await self._guardar(trazo_id, ajuste_de_lado(actual, lado=lado, cambios=cambios))
        return await self.ver(trazo_id)

    async def restaurar(self, trazo_id: UUID, *, lado: str | None, rol: Rol, detectada_en: datetime) -> dict[str, Any]:
        """«Volver al artefacto»: quita el ajuste a mano de un lado o de los dos."""
        muro = await self._muro(trazo_id)
        await self._exigir_gobierno(trazo_id, rol)
        valor = None if lado is None else ajuste_de_lado(muro["muro_capas"], lado=lado, cambios={"cara": None, "capas": None})
        await self._guardar(trazo_id, valor)
        return await self.ver(trazo_id)


class PartidasDeCapa:
    """La partida elegida a mano cuando un concepto de una capa cabe en varias: una vez por obra."""

    def __init__(self, *, repo: RepositorioCapasDeMuro, medidor: MedidorDeCapas, parametrico: Any, tomas: Any, uow: Any) -> None:
        self._repo = repo
        self._medidor = medidor
        self._parametrico = parametrico
        self._tomas = tomas
        self._uow = uow

    async def _exigir_obra(self, obra_id: UUID) -> None:
        if not await self._repo.obra_existe(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")

    async def ver(self, obra_id: UUID) -> dict[str, Any]:
        await self._exigir_obra(obra_id)
        # Una elección hacia un nodo sin actividad cuenta como no hecha.
        con_actividad = await self._nodos_con_actividad(obra_id)
        elegidas = [e for e in await self._repo.partidas_elegidas(obra_id) if str(e["nodo_id"]) in con_actividad]
        return {"obra_id": obra_id, "elegidas": elegidas, "por_elegir": await self._por_elegir(obra_id)}

    async def _nodos_con_actividad(self, obra_id: UUID) -> set[str]:
        return {str(a["prototipo_nodo_id"]) for a in await self._repo.actividades_de_la_obra(obra_id) if a["prototipo_nodo_id"] is not None}

    async def _por_elegir(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los conceptos que caben en varias partidas, por planta (la fachada aparte), con sus m² y cuántos muros los esperan."""
        renglones: list[Renglon] = []
        await self._medidor.aportes_de_la_obra(obra_id, renglones=renglones)
        plantas = await self._repo.plantas(obra_id)
        grupos: dict[tuple[str, str | None, bool], list[Renglon]] = {}
        for r in renglones:
            if r.motivo is MotivoSinSumar.ELIGE_SU_PARTIDA:
                fachada = r.cara == "fachada"
                grupos.setdefault((str(r.concepto_id), None if fachada else r.planta_id, fachada), []).append(r)
        salida = []
        for (_, planta_id, fachada), lista in sorted(grupos.items(), key=lambda g: (g[1][0].clave, g[0][2], str(g[0][1]))):
            planta = plantas.get(planta_id or "") or {}
            opciones = {str(o.id): o for r in lista for o in r.opciones}
            salida.append(
                {
                    "concepto_id": lista[0].concepto_id, "clave": lista[0].clave, "descripcion": lista[0].descripcion, "planta_id": planta_id,
                    "planta": planta.get("descripcion"), "fachada": fachada, "m2": sum((r.m2 for r in lista), Decimal(0)),
                    "muros": len({r.trazo_id for r in lista}),
                    "opciones": [
                        {"nodo_id": o.id, "nombre": o.nombre, "ruta": list(reversed(o.ruta_nombres[1:]))}
                        for o in sorted(opciones.values(), key=lambda o: (o.ruta_nombres[::-1], str(o.id)))
                    ],
                }
            )
        return salida

    async def elegir(
        self, obra_id: UUID, *, concepto_id: UUID, planta_id: UUID | None, fachada: bool, nodo_id: UUID | None, autor_id: UUID
    ) -> dict[str, Any]:
        """Elige (o quita, con ``nodo_id`` nulo) la partida de un concepto en una planta o en la fachada, y rehace las cantidades."""
        await self._exigir_obra(obra_id)
        if fachada and planta_id is not None:
            raise ErrorDeCapa("La fachada no tiene planta.")
        if nodo_id is not None:
            partidas = await self._parametrico.partidas(obra_id)
            if not any(str(p["id"]) == str(nodo_id) and str(p["concepto_id"]) == str(concepto_id) for p in partidas):
                raise ErrorDeCapa("Esa partida no es de ese concepto en el presupuesto de la obra.")
            if str(nodo_id) not in await self._nodos_con_actividad(obra_id):
                raise ErrorDeCapa("Esa partida todavía no existe en la obra: su nodo del árbol no tiene actividad.")
        async with self._uow:
            await self._repo.elegir_partida(
                obra_id, concepto_id=concepto_id, planta_id=planta_id, fachada=fachada, nodo_id=nodo_id, autor_id=autor_id
            )
            await self._tomas.de_la_obra(obra_id)
            await self._uow.commit()
        return await self.ver(obra_id)
