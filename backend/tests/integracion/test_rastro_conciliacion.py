"""**Conciliación del rastro**: en cada escenario de las cantidades de referencia, lo que el rastro dice que suma es lo que quedó escrito.

Corre los mismos escenarios de `test_cantidades_de_referencia` (arman la obra por HTTP) y, sobre cada uno:

1. el plan de escritura completo (todas las fuentes) = `actividad_matriz` de origen `elemento`, por (actividad, concepto), y cada escritura = la suma de sus aportes;
2. ningún aporte se pierde sin decirlo: cada uno está en una escritura o en una omisión;
3. lo que el endpoint atribuye a cada artefacto = la parte del plan que viene de sus muros, y su mampostería = lo que suman los enlaces de esos muros.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.casos_uso import _sincronizador_de_tomas
from obractrl.adapters.repos.cuantificacion_sql import RepositorioMatricesSQL
from obractrl.application.casos_uso.mamposteria_del_muro import CONCEPTOS_DE_MAMPOSTERIA
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from tests.integracion import test_cantidades_de_referencia as t
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_matriz_de_losa_endtoend import control  # noqa: F401
from tests.integracion.test_plantillas_de_prototipo_endtoend import arbol  # noqa: F401
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    presupuesto,  # noqa: F401
)

API = "/api/v1"
_SEIS = Decimal("0.000001")


def _q(v: Any) -> Decimal:
    return Decimal(str(v)).quantize(_SEIS)


async def _consulta(sql: str, **p: Any) -> list[Any]:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return list((await c.execute(text(sql), p)).mappings().all())
    finally:
        await motor.dispose()


async def conciliar(control: httpx.AsyncClient, escenario: Escenario, ctx: ContextoSesion) -> dict[str, Any]:
    async with sesion_con_rls(ctx) as sesion:
        tomas, matrices = _sincronizador_de_tomas(sesion), RepositorioMatricesSQL(sesion)
        aportes = await tomas.aportes_de_la_obra(escenario.obra_id, [])
        plan = await matrices.planear_aportes(escenario.obra_id, aportes, await tomas.partidas_de_espacio(escenario.obra_id))

    escrituras = {(e.actividad_id, e.concepto_id): e for p in plan.actividades for e in p.escrituras}
    filas = await _consulta(
        "select actividad_id, concepto_id, cantidad_medida from actividad_matriz where obra_id = :o and origen = 'elemento'", o=str(escenario.obra_id)
    )
    en_la_base = {(UUID(str(f["actividad_id"])), UUID(str(f["concepto_id"]))): _q(f["cantidad_medida"]) for f in filas}
    assert {k: _q(e.cantidad) for k, e in escrituras.items()} == en_la_base
    for e in escrituras.values():
        assert _q(sum((a.cantidad for a in e.aportes), Decimal(0))) == _q(e.cantidad), e
    contados = {id(a) for e in escrituras.values() for a in e.aportes} | {id(o.aporte) for o in plan.omitidos}
    assert [a for a in aportes if a.concepto_id is not None and a.unidad is not None and id(a) not in contados] == []

    r = await control.get(f"{API}/obras/{escenario.obra_id}/artefactos/rastro")
    assert r.status_code == 200, r.text
    rastro = r.json()

    # Lo de los muros con artefacto, según el plan…
    esperado: dict[tuple[str, str], Decimal] = {}
    for (actividad, concepto), e in escrituras.items():
        for a in e.aportes:
            if a.plantilla_id is not None:
                esperado[(str(actividad), str(concepto))] = esperado.get((str(actividad), str(concepto)), Decimal(0)) + a.cantidad
    esperado = {k: _q(v) for k, v in esperado.items()}
    # …más su mampostería, que la suman los enlaces.
    enlazada = await _consulta(
        "select e.actividad_id, a.concepto_id, sum(e.factor * (app.cantidad_conversion(e.trazo_id, e.conversion)->>'valor')::numeric) as cantidad "
        "from enlace_cuantificacion e join trazo t on t.id = e.trazo_id join actividad a on a.id = e.actividad_id join concepto c on c.id = a.concepto_id "
        "where a.obra_id = :o and e.vigente and e.matriz_concepto_id is null and t.muro_plantilla_id is not null and upper(c.clave) = any(:k) "
        "group by 1, 2",
        o=str(escenario.obra_id), k=sorted(CONCEPTOS_DE_MAMPOSTERIA),
    )
    for f in enlazada:
        llave = (str(f["actividad_id"]), str(f["concepto_id"]))
        esperado[llave] = _q(esperado.get(llave, Decimal(0)) + Decimal(str(f["cantidad"])))
    rastreado: dict[tuple[str, str], Decimal] = {}
    for a in rastro["artefactos"]:
        for c in a["conceptos"]:
            assert _q(c["cantidad"]) == _q(sum((Decimal(p["cantidad"]) for p in c["partidas"]), Decimal(0)))
            for p in c["partidas"]:
                llave = (p["actividad_id"], c["concepto_id"])
                rastreado[llave] = rastreado.get(llave, Decimal(0)) + Decimal(p["cantidad"])
    assert {k: _q(v) for k, v in rastreado.items()} == esperado
    return rastro


_SIN_MAS = [
    "test_trazo_simple_con_enlace_directo", "test_medicion_reutilizada_con_varias_asignaciones", "test_vanos_que_restan",
    "test_dos_niveles_con_la_misma_partida_general", "test_trazo_con_enlace_directo_y_elemento", "test_red_de_muros_por_nodos", "test_castillos_en_la_red",
    "test_carpinteria_y_cancelaria", "test_acabados_de_un_tipo_de_espacio_como_partidas",
]
_CON_ARBOL = [
    "test_muro_con_cadena_y_castillos_ubicados", "test_espacios_con_tomas_por_partida", "test_zona_de_losa_con_losa_y_relleno", "test_escalera",
    "test_cimentacion_losa_y_cimiento", "test_zapata_corrida", "test_muro_de_concreto", "test_instalacion_hidrosanitaria", "test_instalacion_de_gas",
    "test_instalacion_electrica", "test_zona_en_partida_general_con_dos_niveles",
]
_CON_PRESUPUESTO = ["test_muro_confinado_con_plantilla_y_vanos"]


def test_estan_todos_los_escenarios_de_referencia() -> None:
    nombres = _SIN_MAS + _CON_ARBOL + _CON_PRESUPUESTO
    assert len(nombres) == len(t.ESCENARIOS)
    assert {n for n in dir(t) if n.startswith("test_")} - {"test_el_archivo_de_referencia_trae_justo_los_escenarios_declarados"} == set(nombres)


@pytest.mark.parametrize("nombre", _SIN_MAS)
async def test_concilia(nombre: str, control: httpx.AsyncClient, escenario: Escenario, contexto_control: ContextoSesion) -> None:
    await getattr(t, nombre)(control, escenario)
    await conciliar(control, escenario, contexto_control)


@pytest.mark.parametrize("nombre", _CON_ARBOL)
async def test_concilia_con_arbol(
    nombre: str, control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str], contexto_control: ContextoSesion
) -> None:
    await getattr(t, nombre)(control, escenario, arbol)
    await conciliar(control, escenario, contexto_control)


@pytest.mark.parametrize("nombre", _CON_PRESUPUESTO)
async def test_concilia_con_presupuesto(
    nombre: str, control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], contexto_control: ContextoSesion
) -> None:
    await getattr(t, nombre)(control, escenario, presupuesto)
    rastro = await conciliar(control, escenario, contexto_control)
    # El ejemplo del confinado: la mampostería, el castillo y la cadena de los dos muros salen en el mismo artefacto.
    (artefacto,) = rastro["artefactos"]
    assert artefacto["muros_total"] == 2
    assert {c["clave"] for c in artefacto["conceptos"]} >= {"EST-02010", "EST-10010", "EST-02110", "EST-02310"}
