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
from obractrl.application.casos_uso.lugares_de_obra import LugaresDeLaObra
from obractrl.application.casos_uso.medir_capas import MedidorDeCapas, MuroMedido, Renglon
from obractrl.application.lecturas_recordadas import recordando_lecturas
from obractrl.application.puertos.capas_de_muro import RepositorioCapasDeMuro
from obractrl.domain.cuantificacion.acabados_de_espacio import es_m2
from obractrl.domain.cuantificacion.aportes import Aporte, FuenteDeAporte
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
from obractrl.domain.cuantificacion.partidas_de_obra import (
    MotivoSinPartida,
    opciones_distinguibles,
)
from obractrl.domain.cuantificacion.plan_de_escritura import MotivoDeEscritura
from obractrl.domain.cuantificacion.rastro import MotivoSinSumar, cuantas, lista_de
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
    """La partida elegida a mano cuando un concepto (de una capa, o de lo que se cuenta en el plano) cabe en varias: una vez por obra."""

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
        """Los conceptos que caben en varias partidas, por planta (la fachada aparte): lo que esperan las capas de los muros y, igual, las puertas, piezas,
        acabados y zonas en duda (A1f). Es la misma cuenta con que se escriben las cantidades."""
        renglones: list[Renglon] = []
        aportes = await self._tomas.aportes_de_la_obra(obra_id, capas=renglones)
        plantas = await self._repo.plantas(obra_id)
        de_capas: dict[tuple[str, str | None, bool], list[Renglon]] = {}
        for r in renglones:
            if r.motivo is MotivoSinSumar.ELIGE_SU_PARTIDA:
                fachada = r.cara == "fachada"
                de_capas.setdefault((str(r.concepto_id), None if fachada else r.planta_id, fachada), []).append(r)
        de_cosas: dict[tuple[str, str | None, bool], list[Aporte]] = {}
        for a in aportes:
            sin = a.sin_partida
            if a.fuente is not FuenteDeAporte.CAPA and sin is not None and sin.motivo is MotivoSinPartida.ELIGE and a.cantidad > 0:
                de_cosas.setdefault((str(a.concepto_id), sin.planta_id, sin.fachada), []).append(a)
        llaves = sorted({*de_capas, *de_cosas}, key=str)
        fichas = await self._repo.conceptos_por_id([llave[0] for llave in llaves]) if llaves else {}
        salida = []
        for llave in llaves:
            concepto_id, planta_id, fachada = llave
            muros, cosas = de_capas.get(llave, []), de_cosas.get(llave, [])
            ficha = fichas.get(concepto_id) or {}
            planta = plantas.get(planta_id or "") or {}
            opciones = {o.id: o for r in muros for o in r.opciones}
            opciones.update({o.id: o for a in cosas if a.sin_partida is not None for o in a.sin_partida.opciones})
            m2 = sum((r.m2 for r in muros), Decimal(0)) + sum((a.cantidad for a in cosas if es_m2(a.unidad)), Decimal(0))
            unidad = "m²" if muros else cosas[0].unidad
            partes = [cuantas(len({r.trazo_id for r in muros}), "muro")] if muros else []
            partes += [cuantas(len({x for a in cosas if a.cosa == c for x in a.cosas}), c) for c in sorted({str(a.cosa) for a in cosas})]
            salida.append(
                {
                    "concepto_id": UUID(concepto_id), "clave": str(ficha.get("clave") or ""), "descripcion": str(ficha.get("descripcion") or ""),
                    "planta_id": planta_id, "planta": planta.get("descripcion"), "fachada": fachada, "m2": m2.quantize(Decimal("0.001")),
                    "muros": len({r.trazo_id for r in muros}), "que": ", ".join(partes), "unidad": unidad,
                    "cantidad": (sum((r.m2 for r in muros), Decimal(0)) + sum((a.cantidad for a in cosas if a.unidad == unidad or (muros and es_m2(a.unidad))), Decimal(0))).quantize(Decimal("0.001")),
                    "opciones": [
                        {"nodo_id": o.id, "nombre": nombre, "ruta": ruta} for o, ruta, nombre in opciones_distinguibles(list(opciones.values()))
                    ],
                }
            )
        salida.sort(key=lambda x: (x["clave"], x["fachada"], str(x["planta_id"])))
        return salida

    async def donde_cuenta(self, obra_id: UUID, cosa_id: UUID) -> dict[str, Any]:
        """En qué partida cuenta cada concepto de una cosa del plano (una pieza, una puerta, un espacio), o por qué no. Sale de la misma cuenta con que se escriben
        las cantidades; no dice cuánto, porque lo de varias cosas iguales se suma junto."""
        await self._exigir_obra(obra_id)
        with recordando_lecturas(self._parametrico):
            aportes = [a for a in await self._tomas.aportes_de_una_cosa(obra_id, cosa_id) if cosa_id in a.cosas and a.cantidad > 0]
            obra = (await LugaresDeLaObra.de(self._parametrico, obra_id, cosa=cosa_id)).obra
            # Un concepto sin partida propia puede ser matriz de otra: se dice lo mismo que «Sin sumar».
            de_matriz = [a for a in aportes if a.sin_partida is not None and not a.sin_partida.retenido]
            plan = await self._tomas.plan_de_una_cosa(obra_id, de_matriz) if de_matriz else None
        partidas = {p.id: p for p in obra.partidas}
        sueltas = {a.id: a for a in obra.sin_nodo}
        fichas = await self._repo.conceptos_por_id([str(a.concepto_id) for a in aportes]) if aportes else {}
        renglones: dict[tuple[Any, ...], dict[str, Any]] = {}
        for a in aportes:
            sin = a.sin_partida
            partida = partidas.get(a.partida_id) if a.partida_id is not None else None
            suelta = sueltas.get(a.actividad_id) if a.actividad_id is not None else None
            if sin is None and partida is None and suelta is None:
                continue  # no tiene destino propio (una matriz interna, o la actividad general de su concepto)
            ficha = fichas.get(str(a.concepto_id)) or {}
            donde, texto = None, sin.texto if sin is not None else None
            if plan is not None and sin is not None and not sin.retenido:
                fuera = next((o for o in plan.omitidos if o.aporte.concepto_id == a.concepto_id), None)
                if fuera is None:  # entra en la matriz de una actividad
                    suya = next(
                        (e.actividad_id for p in plan.actividades for e in p.escrituras if e.concepto_id == a.concepto_id), None
                    )
                    nodo = obra.actividades.get(suya, (None, None))[1] if suya is not None else None
                    de_quien = partidas[nodo].nombre if nodo in partidas else sueltas[suya].nombre if suya in sueltas else None
                    donde = f"la matriz de {de_quien}" if de_quien else "la matriz de otra actividad"
                    sin = None
                    texto = None
                elif fuera.motivo is MotivoDeEscritura.VARIAS_PARTIDAS:
                    texto = f"Puede contar en {lista_de(sorted(fuera.candidatas))}: no se escribe en ninguna."
            if sin is None and donde is None:
                donde = " › ".join(reversed(partida.ruta_nombres)) if partida is not None else (suelta.nombre if suelta is not None else None)
            renglones[(str(a.concepto_id), donde, sin)] = {
                "fachada": sin.fachada if sin is not None else False,
                "concepto_id": a.concepto_id, "clave": str(ficha.get("clave") or a.concepto_clave or ""), "descripcion": str(ficha.get("descripcion") or ""),
                "cuenta": sin is None, "partida": donde, "texto": texto,
                "planta_id": sin.planta_id if sin is not None else None,
                "opciones": [
                    {"nodo_id": o.id, "nombre": nombre, "ruta": ruta}
                    for o, ruta, nombre in opciones_distinguibles(list(sin.opciones) if sin is not None and sin.motivo is MotivoSinPartida.ELIGE else [])
                ],
            }
        return {"renglones": sorted(renglones.values(), key=lambda r: (r["clave"], str(r["partida"])))}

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
