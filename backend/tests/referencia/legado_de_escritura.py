"""La escritura de cantidades ANTES de la fase 0.4, congelada para compararla con la nueva (`test_escritura_unica_viejo_vs_nuevo.py`).

Es una copia fiel del orquestador viejo (`SincronizarTomas.tomas_completas` + `de_la_obra`) y del sumidero viejo
(`RepositorioMatricesSQL.aplicar_tomas`), tal como estaban en `main` antes de la fase: tuplas ad hoc en lugar de `Aporte`, el ruteo repartido entre el orquestador y
el SQL, R1 consultado actividad por actividad. Las fuentes (losas, rellenos, castillos…) son las de hoy: solo se les devuelve a tuplas lo que ahora entregan como
`Aporte`. NO es código de producción: sirve de oráculo mientras la prueba de referencia exige que viejo y nuevo coincidan EXACTO. Se retira cuando una fase
cambia los números a propósito (fase 0.4, paso B).
"""

# ruff: noqa
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.adapters.repos.cuantificacion_sql import RepositorioMatricesSQL, _hay_columna
from obractrl.application.casos_uso.cuantificar import _recalcular_nodo
from obractrl.application.casos_uso.tomas_de_elemento import SincronizarTomas, filas_de_toma, totales_de_trazos
from obractrl.domain.shared.diccionario import TipoNodoCuantificacion
from sqlalchemy import text


def _sumar_tomas(a: tuple[Decimal, str] | None, b: tuple[Decimal, str] | None) -> tuple[Decimal, str] | None:
    if a is None:
        return b
    if b is None:
        return a
    return (a[0] + b[0], a[1]) if a[1] == b[1] else a


async def aplicar_tomas_viejo(
    self: RepositorioMatricesSQL,
    obra_id: UUID,
    tomas: dict[UUID, tuple[Decimal, str]],
    por_partida: dict[UUID, dict[UUID, tuple[Decimal, str]]] | None = None,
    enrutadas: dict[UUID, dict[UUID, tuple[Decimal, str]]] | None = None,
) -> list[UUID]:
    """Escribe, en cada matriz de la obra que un elemento alimenta, la cantidad que toma de él (D-639).

    `tomas`: concepto → (cantidad, unidad del concepto). Una matriz medida con trazos propios no se toca (lo medido
    manda). Las que venían de un elemento y ya no lo tienen se borran. Devuelve las actividades cuya cantidad sale de
    una de esas matrices (la que cuenta, D-636): hay que recalcularlas.

    `por_partida` (0143): lo que cae en la partida de un espacio (nodo del árbol → concepto → toma; una partida de espacio sin nada trae su
    dict vacío). La actividad de ESA partida recibe solo lo suyo y lo general de la obra no le llega; a las demás no les llega lo de ella: dos
    espacios con el mismo concepto no se cuentan el uno en el otro.

    `enrutadas` (F3, primer artefacto muro): nodo del árbol → concepto → toma, de lo que un muro con plantilla midió en ESA partida (su nivel y su etapa). Solo
    la actividad que cuelga de ese nodo la recibe, así el mismo concepto en otro nivel no la cuenta otra vez. Si ninguna actividad de la obra cuelga de ese
    nodo (obras armadas sin árbol de prototipo), la toma pasa a lo general, como siempre.
    """
    if not await _hay_columna(self._sesion, "actividad_matriz", "origen"):
        return []
    from obractrl.domain.cuantificacion.conversion import coincide_la_unidad

    actividades = (
        await self._sesion.execute(
            text("select id, prototipo_nodo_id from actividad where obra_id = :o and concepto_id is not null"), {"o": str(obra_id)}
        )
    ).all()
    a_recalcular: list[UUID] = []
    con_actividad = {UUID(str(n)) for _, n in actividades if n is not None}
    tomas = dict(tomas)
    propias_de_nodo: dict[UUID, dict[UUID, tuple[Decimal, str]]] = {}
    for nodo, cubo in (enrutadas or {}).items():
        if nodo in con_actividad:
            propias_de_nodo[nodo] = cubo
            continue
        for cid, (cantidad, unidad) in cubo.items():
            antes = tomas.get(cid)
            tomas[cid] = (cantidad + (antes[0] if antes and antes[1] == unidad else Decimal(0)), unidad)
    for actividad_id, nodo_id in actividades:
        propias = (por_partida or {}).get(UUID(str(nodo_id))) if nodo_id is not None else None
        enrutada = propias_de_nodo.get(UUID(str(nodo_id)), {}) if nodo_id is not None else {}
        # Una partida de espacio viene en `por_partida` (aunque no reciba nada): lo general de la obra no le toca, es de otras partidas.
        de_espacio = propias is not None
        propias = propias or {}

        def toma_de(
            cid: UUID, propias: dict[UUID, tuple[Decimal, str]] = propias, de_espacio: bool = de_espacio,
            enrutada: dict[UUID, tuple[Decimal, str]] = enrutada,
        ) -> tuple[Decimal, str] | None:
            general, de_la_partida = (None if de_espacio else tomas.get(cid)), propias.get(cid)
            de_la_partida = _sumar_tomas(de_la_partida, enrutada.get(cid))
            if de_la_partida is None:
                return general
            if general is None:
                return de_la_partida
            return (general[0] + de_la_partida[0], general[1]) if general[1] == de_la_partida[1] else general

        arbol = await self.arbol_de_actividad(UUID(str(actividad_id)))
        if arbol is None:
            continue
        con_trazos = {
            UUID(str(m))
            for m in (
                await self._sesion.execute(
                    text(
                        "select distinct matriz_concepto_id from enlace_cuantificacion "
                        "where actividad_id = :a and vigente and matriz_concepto_id is not null"
                    ),
                    {"a": str(actividad_id)},
                )
            ).scalars().all()
        }
        conservadas: list[str] = []
        for m in arbol["matrices"]:
            cid = UUID(str(m["concepto_id"]))
            toma = toma_de(cid)
            if toma is None or cid in con_trazos or not coincide_la_unidad(str(m["unidad"] or ""), toma[1]):
                continue
            await self.fijar_cantidad(actividad_id=UUID(str(actividad_id)), concepto_id=cid, cantidad=toma[0], origen="elemento")
            conservadas.append(str(cid))
        # El concepto de la actividad misma también puede tomar de un elemento (D-639): su cantidad se guarda con su
        # propio concepto como clave y solo vale mientras no tenga trazos directos (lo medido manda).
        propio = arbol.get("concepto_id")
        toma_propia = toma_de(UUID(str(propio))) if propio is not None else None
        if toma_propia is not None:
            directos = (
                await self._sesion.execute(
                    text(
                        "select exists (select 1 from enlace_cuantificacion where actividad_id = :a and vigente "
                        "and matriz_concepto_id is null)"
                    ),
                    {"a": str(actividad_id)},
                )
            ).scalar_one()
            _, del_concepto = await self.unidades(UUID(str(actividad_id)), UUID(str(propio)))
            if not directos and coincide_la_unidad(del_concepto or "", toma_propia[1]):
                await self.fijar_cantidad(
                    actividad_id=UUID(str(actividad_id)), concepto_id=UUID(str(propio)), cantidad=toma_propia[0], origen="elemento"
                )
                conservadas.append(str(propio))
        await self._sesion.execute(
            text(
                "delete from actividad_matriz where actividad_id = :a and origen = 'elemento' "
                "and not (concepto_id::text = any(cast(:k as text[])))"
            ),
            {"a": str(actividad_id), "k": conservadas},
        )
        if await self.la_que_cuenta(UUID(str(actividad_id))) is not None:
            a_recalcular.append(UUID(str(actividad_id)))
    return a_recalcular



async def tomas_completas_viejo(self: SincronizarTomas, obra_id: UUID) -> tuple[Any, Any, Any]:
    elementos = {e["id"]: e for e in await self._elementos.listar_todos()}
    totales = totales_de_trazos(elementos, await self._elementos.trazos_de_la_obra(obra_id))
    suma: dict[UUID, tuple[Decimal, str]] = {}
    for f in filas_de_toma(elementos, totales, await self._elementos.de_todos_los_elementos()):
        cid = UUID(str(f["concepto_id"]))
        antes = suma.get(cid)
        cantidad = Decimal(str(f["cantidad"])) + (antes[0] if antes and antes[1] == f["unidad"] else Decimal(0))
        suma[cid] = (cantidad, f["unidad"])
    de_espacio = await self._partidas_de_espacio(obra_id)
    por_partida: dict[UUID, dict[UUID, tuple[Decimal, str]]] = {pid: {} for pid in de_espacio}
    enrutadas: dict[UUID, dict[UUID, tuple[Decimal, str]]] = {}
    de_muros = [*await self._tomas_de_castillos_colocados(obra_id), *await self._tomas_de_plantillas(obra_id)]
    for cid, cantidad, unidad, partida_id in [(a.concepto_id, a.cantidad, a.unidad, a.partida_id) for a in de_muros]:
        if partida_id is not None:
            destino = por_partida if partida_id in de_espacio else enrutadas
            cubo = destino.setdefault(partida_id, {})
            antes = cubo.get(cid)
            cubo[cid] = (cantidad + (antes[0] if antes and antes[1] == unidad else Decimal(0)), unidad)
            continue
        antes = suma.get(cid)
        suma[cid] = (cantidad + (antes[0] if antes and antes[1] == unidad else Decimal(0)), unidad)
    for fuente in (self._losas, self._rellenos, self._escaleras, self._cimientos, self._muros_de_concreto, self._zapatas_corridas, self._instalaciones, self._instalaciones_de_gas, self._instalaciones_electricas):
        if fuente is None:
            continue
        for a in await fuente.aportes_de_la_obra(obra_id):
            partida_id, cid, cantidad, unidad = a.partida_id, a.concepto_id, a.cantidad, a.unidad
            cubo = por_partida[partida_id] if partida_id in de_espacio else suma
            antes = cubo.get(cid)
            cubo[cid] = (cantidad + (antes[0] if antes and antes[1] == unidad else Decimal(0)), unidad)
    return suma, por_partida, enrutadas


async def de_la_obra_viejo(self: SincronizarTomas, obra_id: UUID) -> None:
    await self._actualizar_descuentos(obra_id)
    general, por_partida, enrutadas = await tomas_completas_viejo(self, obra_id)
    a_recalcular = await aplicar_tomas_viejo(self._matrices, obra_id, general, por_partida, enrutadas)
    for actividad_id in a_recalcular:
        await _recalcular_nodo(
            tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD, actividad_id=actividad_id, prototipo_nodo_id=None, enlaces=self._enlaces,
            actividades=self._actividades, prototipo_nodos=self._prototipo_nodos, desviaciones=self._desviaciones,
            detectada_en=datetime.now(UTC), matrices=self._matrices,
        )


