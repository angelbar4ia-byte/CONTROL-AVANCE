"""Escenario 5: prototipo nuevo o versión nueva a partir de lo medido en una obra (fase 4.3 del reordenamiento del Cuantificador, D-659 §3; migración 0187).

1. **Crear** (`CrearDisenoDePrototipo`): una obra de diseño parte de un prototipo. Su árbol propio es la copia de la VERSIÓN vigente (la que la obra tomó) con todas las cantidades
   marcadas «heredadas»; se generan sus partidas y de ahí se mide como en cualquier obra. Lo medido sustituye lo heredado cuando cada parte se acepta al enviarla a presupuesto
   (fase 4.1), con la cantidad heredada guardada para ver la diferencia. El original no cambia: la obra trabaja sobre su copia.
2. **Ver** (`ConsultarDisenoDePrototipo`): a dónde va, cuántas partes faltan por autorizar, qué se sustituyó, qué sube y baja, y lo que NO cuenta por ambiguo (las tomas ambiguas
   avisan, no se escriben).
3. **Publicar** (`PublicarDisenoDePrototipo`): **solo cuando todas las partes están autorizadas** por Control de obra. La cantidad de cada partida es la aceptada
   (`aportes.cantidades_a_publicar`, única regla de qué cantidad se publica; `aportes.partidas_aceptadas`, qué partidas pasan a un prototipo NUEVO: solo lo aceptado, migración 0195); la base copia árbol, presupuesto base, espacios y cotas al prototipo destino y publica su versión
   (`app.diseno_publicar`). Una versión nueva deja intactas las anteriores y a las casas que las tomaron.

Solo Control de obra crea y publica; todos los roles que ven la obra leen.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.arbol_de_obra import ArbolDeObra
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.gestionar_partes import PrototipoNoEncontrado
from obractrl.application.casos_uso.preparar_obra_nueva import PrepararObraNueva
from obractrl.application.puertos.diseno_de_prototipo import RepositorioDisenoDePrototipo
from obractrl.application.puertos.partes import RepositorioPartes
from obractrl.application.puertos.repositorios import (
    RepositorioClusters,
    RepositorioObras,
    UnidadDeTrabajo,
)
from obractrl.domain.cuantificacion.aportes import (
    cantidades_a_publicar,
    partidas_aceptadas,
)
from obractrl.domain.cuantificacion.diseno_de_prototipo import (
    ErrorDeDiseno,
    exigir_que_disena,
    partes_sin_autorizar,
    resumen_de_sustitucion,
    validar_destino,
)
from obractrl.domain.cuantificacion.versiones_de_prototipo import limpiar_nota
from obractrl.domain.obras.reglas import Obra
from obractrl.domain.partes.estado import ErrorDeParte, EstadoDeParte
from obractrl.domain.partes.parte import ActividadParaParte, agrupar_en_partes

__all__ = ["ComandoCrearDiseno", "ConsultarDisenoDePrototipo", "CrearDisenoDePrototipo", "PublicarDisenoDePrototipo"]


@dataclass(frozen=True, slots=True)
class ComandoCrearDiseno:
    cluster_id: UUID
    clave: str
    prototipo_id: UUID
    destino: str
    clave_nuevo: str | None = None
    nombre_nuevo: str | None = None
    residente_id: UUID | None = None


class CrearDisenoDePrototipo:
    """`POST /obras/diseno-de-prototipo` (Control de obra): la obra de diseño del escenario 5."""

    def __init__(
        self,
        *,
        obras: RepositorioObras,
        clusters: RepositorioClusters,
        diseno: RepositorioDisenoDePrototipo,
        arbol: ArbolDeObra,
        preparar: PrepararObraNueva,
        uow: UnidadDeTrabajo,
    ) -> None:
        self._obras = obras
        self._clusters = clusters
        self._diseno = diseno
        self._arbol = arbol
        self._preparar = preparar
        self._uow = uow

    async def ejecutar(self, cmd: ComandoCrearDiseno, *, rol: str, usuario_id: UUID) -> dict[str, Any]:
        exigir_que_disena(rol)
        destino, clave_nuevo, nombre_nuevo = validar_destino(cmd.destino, cmd.clave_nuevo, cmd.nombre_nuevo)
        cluster = await self._clusters.obtener(cmd.cluster_id)
        if cluster is None:
            raise ObraNoEncontrada(f"Cluster {cmd.cluster_id} no encontrado en tu alcance.")
        base = await self._diseno.prototipo(cmd.prototipo_id)
        if base is None:
            raise PrototipoNoEncontrado(f"El prototipo {cmd.prototipo_id} no existe o está fuera de tu alcance.")
        if base["de_una_obra"]:
            raise ErrorDeDiseno("Ese árbol es de una sola obra: elige un prototipo del catálogo como punto de partida.")
        if destino == "nuevo" and clave_nuevo is not None and await self._diseno.clave_de_prototipo_en_uso(clave_nuevo):
            raise ErrorDeDiseno(f"Ya existe un prototipo con la clave «{clave_nuevo}»: elige otra.")
        # Se validan los datos como en el alta normal, antes de escribir nada.
        obra = Obra.crear(
            cluster_id=str(cmd.cluster_id),
            clave=cmd.clave,
            prototipo_id=str(cmd.prototipo_id),
            residente_id=str(cmd.residente_id) if cmd.residente_id else None,
        )
        async with self._uow:
            obra_id = await self._obras.crear(
                {
                    "cluster_id": obra.cluster_id,
                    "clave": str(obra.clave),
                    "prototipo_id": obra.prototipo_id,
                    "residente_id": obra.residente_id,
                    "fecha_inicio": obra.fecha_inicio,
                    "fecha_fin": obra.fecha_fin,
                    "m2": obra.m2,
                    "es_urba": obra.es_urba,
                }
            )
            # La obra tomó la versión vigente del prototipo; su árbol propio sale de ella y todas sus cantidades pasan a «heredadas».
            copia, mapa = await self._arbol.clonar_para_diseno(obra_id)
            heredadas = await self._diseno.marcar_heredadas(copia["prototipo_id"])
            diseno_id = await self._diseno.registrar(
                obra_id,
                prototipo_origen_id=copia["origen_id"],
                version_origen_id=copia["version_id"],
                destino=destino,
                clave_nuevo=clave_nuevo,
                nombre_nuevo=nombre_nuevo,
                autor_id=usuario_id,
                nodos=mapa,
            )
            await self._uow.commit()
        generada = await self._preparar.generar_partidas(obra_id)
        return {
            "obra_id": obra_id,
            "diseno_id": diseno_id,
            "prototipo_id": copia["prototipo_id"],
            "prototipo_origen_id": copia["origen_id"],
            "destino": destino,
            "partidas_heredadas": heredadas,
            "actividades_generadas": generada["actividades_generadas"],
            "motivo_sin_generar": generada["motivo_sin_generar"],
        }


async def _partes_de_la_obra(partes: RepositorioPartes, obra_id: UUID) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """Las partes de la obra (clave y nombre) y el estado guardado de cada una; la misma agrupación que ve la pantalla de partes."""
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
        for f in await partes.actividades_de_obra(obra_id)
    ]
    return [(p.clave, p.nombre) for p in agrupar_en_partes(actividades)], await partes.estados_de_obra(obra_id)


class ConsultarDisenoDePrototipo:
    """`GET /obras/{id}/diseno`: cómo va el diseño. Una obra que no es de diseño responde `es_diseno = false`."""

    def __init__(self, *, diseno: RepositorioDisenoDePrototipo, partes: RepositorioPartes, tomas: Any | None = None) -> None:
        self._diseno = diseno
        self._partes = partes
        self._tomas = tomas

    async def ejecutar(self, obra_id: UUID) -> dict[str, Any]:
        d = await self._diseno.diseno(obra_id)
        if d is None:
            return {"obra_id": obra_id, "es_diseno": False}
        renglones = await self._diseno.renglones(obra_id)
        partes, estados = await _partes_de_la_obra(self._partes, obra_id)
        pendientes = partes_sin_autorizar(estados, [c for c, _ in partes])
        resumen = resumen_de_sustitucion([{**r, "cant_heredada": r["cant_heredada"] if r["cant_heredada"] is not None else r["cant_base"]} for r in renglones])
        diferencias = [
            {
                "actividad_id": r["id"],
                "concepto_clave": r["concepto_clave"],
                "descripcion": r["descripcion"],
                "heredada": r["cant_heredada"],
                "aceptada": r["cant_base"],
            }
            for r in renglones
            if r["modo_cantidad"] == "medida" and r["cant_heredada"] is not None and Decimal(str(r["cant_heredada"])) != Decimal(str(r["cant_base"]))
        ]
        avisos = [a.mensaje for a in await self._tomas.avisos_de_la_obra(obra_id)] if self._tomas is not None else []
        publicado = d["estado"] == "publicado"
        if publicado:
            motivo = "Este diseño ya se publicó."
        elif not partes:
            motivo = "La obra no tiene partes: genera sus partidas para poder publicar."
        elif pendientes:
            motivo = f"Faltan {len(pendientes)} de {len(partes)} partes por autorizar."
        else:
            motivo = None
        return {
            "obra_id": obra_id,
            "es_diseno": True,
            "destino": d["destino"],
            "clave_nuevo": d["clave_nuevo"],
            "nombre_nuevo": d["nombre_nuevo"],
            "estado": d["estado"],
            "origen_prototipo_id": d["prototipo_origen_id"],
            "origen_clave": d["origen_clave"],
            "origen_nombre": d["origen_nombre"],
            "origen_version": d["origen_version"],
            "publicado_prototipo_id": d["prototipo_publicado_id"],
            "publicado_clave": d["publicado_clave"],
            "publicado_nombre": d["publicado_nombre"],
            "publicado_version_id": d["version_publicada_id"],
            "publicado_version": d["publicado_version"],
            "publicado_en": d["publicado_en"],
            "partes": [
                {
                    "clave": c,
                    "nombre": n,
                    "estado": estados.get(c, EstadoDeParte.CUANTIFICANDO.value),
                    "autorizada": c not in pendientes,
                }
                for c, n in partes
            ],
            "partes_sin_autorizar": len(pendientes),
            "sustitucion": asdict(resumen),
            "diferencias": diferencias,
            "avisos": avisos,
            "puede_publicar": not publicado and bool(partes) and not pendientes,
            "motivo": motivo,
        }


class PublicarDisenoDePrototipo:
    """`POST /obras/{id}/diseno/publicar` (Control de obra): solo cuando todas las partes están autorizadas."""

    def __init__(self, *, diseno: RepositorioDisenoDePrototipo, partes: RepositorioPartes, uow: UnidadDeTrabajo) -> None:
        self._diseno = diseno
        self._partes = partes
        self._uow = uow

    async def ejecutar(self, obra_id: UUID, *, rol: str, nota: str | None) -> dict[str, Any]:
        exigir_que_disena(rol)
        limpia = limpiar_nota(nota)
        d = await self._diseno.diseno(obra_id)
        if d is None:
            raise ObraNoEncontrada(f"La obra {obra_id} no es un diseño de prototipo o está fuera de tu alcance.")
        if d["estado"] == "publicado":
            raise ErrorDeDiseno("Este diseño ya se publicó.")
        partes, estados = await _partes_de_la_obra(self._partes, obra_id)
        if not partes:
            raise ErrorDeDiseno("La obra no tiene partes: genera sus partidas antes de publicar.")
        pendientes = partes_sin_autorizar(estados, [c for c, _ in partes])
        if pendientes:
            nombres = dict(partes)
            raise ErrorDeParte(
                f"El prototipo se publica cuando todas sus partes están autorizadas: faltan {len(pendientes)} de {len(partes)} ("
                + ", ".join(nombres[c] for c in pendientes[:5])
                + ("…" if len(pendientes) > 5 else "")
                + ")."
            )
        renglones = await self._diseno.renglones(obra_id)
        aceptadas = partidas_aceptadas(renglones)
        cantidades = [
            {"nodo": str(nodo), "cantidad": str(cantidad), "modo": modo, "aceptada": nodo in aceptadas}
            for nodo, (cantidad, modo) in cantidades_a_publicar(renglones).items()
        ]
        async with self._uow:
            publicado = await self._diseno.publicar(obra_id, limpia, cantidades)
            await self._uow.commit()
        return publicado
