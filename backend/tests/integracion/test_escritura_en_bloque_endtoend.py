"""La velocidad de trazar: un gesto no cuesta más por tener más partidas en la obra.

La escritura de los aportes lee de una vez lo que la obra ya tiene y escribe solo lo que cambia; agregar o cambiar una salida con su recorrido automático rehace la obra una sola vez.
Ninguna cantidad cambia por ello: aquí se fija lo que la escritura debe conservar.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from obractrl.adapters.repos import cuantificacion_sql
from obractrl.adapters.repos.cuantificacion_sql import RepositorioMatricesSQL
from obractrl.application.casos_uso.autotrazo_de_instalaciones import (
    ErrorDeOrigenDeInstalacion,
    TrazoAutomaticoDeRecorridos,
)
from obractrl.domain.cuantificacion.plan_de_escritura import (
    Escritura,
    PlanDeActividad,
    PlanDeEscritura,
)
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from tests.integracion.conftest import Escenario
from tests.integracion.test_autotrazo_de_instalaciones_endtoend import (
    SERVICIOS,
    _origen,
    _recorridos,
    _salida,
    _una,
    _zona_url,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    _muro_con_plantilla,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _armar,
    _sincronizar,
    _sql,
)
from tests.integracion.test_zapata_corrida_endtoend import _calibrar, _catalogo, _zona

API = "/api/v1"


# ───────────────────────────────────── lo que se cuenta ─────────────────────────────────────


@contextmanager
def _consultas() -> Iterator[list[str]]:
    """Las sentencias que la aplicación manda a la base mientras dura el bloque."""
    vistas: list[str] = []

    def anota(_conexion: Any, _cursor: Any, sentencia: str, *_: Any) -> None:
        vistas.append(" ".join(sentencia.split()).lower())

    event.listen(Engine, "before_cursor_execute", anota)
    try:
        yield vistas
    finally:
        event.remove(Engine, "before_cursor_execute", anota)


def _escrituras_de_matrices(sentencias: list[str]) -> list[str]:
    return [s for s in sentencias if any(v in s for v in ("insert into actividad_matriz", "delete from actividad_matriz", "update actividad_matriz"))]


@pytest.fixture
def sincronizaciones(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Las obras que se rehicieron, una por cada sincronización."""
    hechas: list[uuid.UUID] = []
    original = RepositorioMatricesSQL.aplicar_aportes

    async def cuenta(self: RepositorioMatricesSQL, obra_id: uuid.UUID, *a: Any, **k: Any) -> list[uuid.UUID]:
        hechas.append(obra_id)
        return await original(self, obra_id, *a, **k)

    monkeypatch.setattr(RepositorioMatricesSQL, "aplicar_aportes", cuenta)
    return hechas


async def _partida(escenario: Escenario, concepto: str, *, nivel: str | None = None, cuantas: int = 1) -> list[str]:
    """`cuantas` actividades de la obra con ese concepto."""
    filas = await _sql(
        "insert into actividad (org_id, obra_id, concepto_id, nivel_id, cant_base, cant_programada, precio_unitario) "
        "select cast(:o as uuid), cast(:ob as uuid), cast(:c as uuid), cast(:n as uuid), 100, 100, 10 from generate_series(1, :k) returning id",
        o=str(escenario.org_id), ob=str(escenario.obra_id), c=concepto, n=nivel, k=cuantas,
    )
    return [str(f["id"]) for f in filas]


async def _medidas(escenario: Escenario) -> dict[tuple[str, str], tuple[Decimal, str]]:
    """Lo escrito en la obra: `{(actividad, clave del concepto): (cantidad, origen)}`."""
    filas = await _sql(
        "select m.actividad_id, c.clave, m.cantidad_medida, m.origen from actividad_matriz m join concepto c on c.id = m.concepto_id where m.obra_id = :o",
        o=str(escenario.obra_id),
    )
    return {(str(f["actividad_id"]), f["clave"]): (f["cantidad_medida"], f["origen"]) for f in filas}


# ──────────────────────────────── más partidas, las mismas consultas ────────────────────────


async def test_un_gesto_hace_las_mismas_consultas_con_300_partidas_mas(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    plano, plantilla = await _armar(control, escenario, nombre="Confinado")
    plano_de_salidas, zona = await _zona(control, escenario)
    await _calibrar(control, plano_de_salidas)
    await _origen(control, plano_de_salidas, "hidraulica", "POINT(10 0)")
    pieza = (await control.post(f"{API}/elementos-parametricos", json={"clave": "EL-1", "nombre": "Pieza", "tipo": "castillo", "parametros": {"alto": 1.7}})).json()

    async def borrar_trazo(trazo: str) -> None:
        r = await control.delete(f"{API}/trazos/{trazo}")
        assert r.status_code in (200, 204), r.text

    async def muro() -> Callable[[], Awaitable[None]]:
        nuevo = await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
        return lambda: borrar_trazo(nuevo)

    async def poner_pieza() -> Callable[[], Awaitable[None]]:
        punto = (await control.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(3 8)", "enlaces": []})).json()["trazo_id"]
        r = await control.put(f"{API}/trazos/{punto}/elemento-parametrico", json={"elemento_id": pieza["id"]})
        assert r.status_code == 204, r.text
        return lambda: borrar_trazo(punto)

    async def salida() -> Callable[[], Awaitable[None]]:
        nueva = await _salida(control, "hidraulica", zona["id"], plano_de_salidas, "POINT(2 3)")
        assert nueva["autotrazo"]["recorridos"]

        async def quitar() -> None:
            assert (await control.delete(_una("hidraulica", nueva["id"]))).status_code == 204
            await borrar_trazo(nueva["trazo_id"])

        return quitar

    async def medir(gesto: Callable[[], Awaitable[Callable[[], Awaitable[None]]]]) -> int:
        with _consultas() as vistas:
            deshacer = await gesto()
        await deshacer()
        return len(vistas)

    gestos = {"muro": muro, "pieza": poner_pieza, "salida": salida}
    antes = {nombre: await medir(g) for nombre, g in gestos.items()}
    await _partida(escenario, await _catalogo(escenario, "OTRO-1", "m2"), cuantas=300)
    despues = {nombre: await medir(g) for nombre, g in gestos.items()}

    assert all(abs(despues[n] - antes[n]) <= 5 for n in gestos), f"antes {antes} · con 300 partidas más {despues}"


# ──────────────────────────────── una salida, una sincronización ────────────────────────────


async def _con_origen(control: httpx.AsyncClient, escenario: Escenario, servicio: str) -> tuple[str, str]:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    await _origen(control, plano, servicio, "POINT(10 0)")
    return plano, z["id"]


@pytest.mark.parametrize("servicio", list(SERVICIOS))
async def test_agregar_y_cambiar_una_salida_sincroniza_una_sola_vez(
    control: httpx.AsyncClient, escenario: Escenario, sincronizaciones: list[uuid.UUID], servicio: str
) -> None:
    plano, zona = await _con_origen(control, escenario, servicio)
    _, _, clave, cuerpo, recorridos = SERVICIOS[servicio]

    sincronizaciones.clear()
    salida = await _salida(control, servicio, zona, plano, "POINT(2 3)")
    assert len(salida["autotrazo"]["recorridos"]) == len(recorridos)
    assert sincronizaciones == [escenario.obra_id]

    sincronizaciones.clear()
    r = await control.put(_una(servicio, salida["id"]), json={"elemento_clave": clave, "trazo_id": salida["trazo_id"], **cuerpo})
    assert r.status_code == 200, r.text
    assert r.json()["autotrazo"]["recorridos"] == salida["autotrazo"]["recorridos"]
    assert sincronizaciones == [escenario.obra_id]


async def _partidas_de_la_salida(control: httpx.AsyncClient, escenario: Escenario, servicio: str, plano: str, zona: str) -> None:
    """Da de alta en el catálogo y en la obra los conceptos que la salida de prueba paga, para ver que la sincronización los escribe."""
    sonda = await control.post(
        _zona_url(servicio, zona), params={"autotrazar": "false"},
        json={"elemento_clave": SERVICIOS[servicio][2], "trazo_id": await _punto(control, plano, "POINT(6 6)"), **SERVICIOS[servicio][3]},
    )
    assert sonda.status_code == 201, sonda.text
    calculo = (await control.get(f"{_zona_url(servicio, zona)}/calculo")).json()
    nivel = str((await _sql("select n.nivel_id from plano p join nivel_de_obra n on n.id = p.nivel_de_obra_id where p.id = :p", p=plano))[0]["nivel_id"])
    for i in calculo["instalaciones"]:
        for c in i["calculo"]["conceptos"]:
            await _partida(escenario, await _catalogo(escenario, c["concepto"]["clave"], c["concepto"]["unidad"]), nivel=nivel)
    assert (await control.delete(_una(servicio, sonda.json()["id"]))).status_code == 204
    await _sincronizar(control, escenario)


async def _punto(control: httpx.AsyncClient, plano: str, wkt: str) -> str:
    r = await control.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []})
    assert r.status_code == 201, r.text
    return r.json()["trazo_id"]


def _romper_el_recorrido(monkeypatch: pytest.MonkeyPatch, como: str) -> None:
    """El recorrido falla después de haber escrito: con un error de la obra, con uno de la base o al sincronizar con él."""
    if como == "al_sincronizar":
        aplicar = RepositorioMatricesSQL.aplicar_aportes

        async def falla_con_recorrido(self: RepositorioMatricesSQL, obra_id: uuid.UUID, *a: Any, **k: Any) -> list[uuid.UUID]:
            hay = (
                await self._sesion.execute(
                    text("select count(*) from trazo t join origen_de_instalacion o on o.plano_id = t.plano_id where st_geometrytype(t.geometria) = 'ST_LineString'")
                )
            ).scalar_one()
            if hay:
                raise ErrorDeOrigenDeInstalacion("falla a propósito")
            return await aplicar(self, obra_id, *a, **k)

        monkeypatch.setattr(RepositorioMatricesSQL, "aplicar_aportes", falla_con_recorrido)
        return

    trazar = TrazoAutomaticoDeRecorridos._trazar_de_la_salida

    async def falla(self: TrazoAutomaticoDeRecorridos, s: dict[str, Any], **k: Any) -> dict[str, Any]:
        assert (await trazar(self, s, **k))["recorridos"]
        if como == "de_la_base":
            await self._origenes._sesion.execute(text("select 1 / 0"))  # type: ignore[union-attr]
        raise ErrorDeOrigenDeInstalacion("falla a propósito")

    monkeypatch.setattr(TrazoAutomaticoDeRecorridos, "_trazar_de_la_salida", falla)


@pytest.mark.parametrize("como", ["de_la_obra", "de_la_base", "al_sincronizar"])
async def test_si_el_recorrido_falla_la_salida_queda_guardada_y_sincronizada(
    control: httpx.AsyncClient, escenario: Escenario, monkeypatch: pytest.MonkeyPatch, como: str
) -> None:
    plano, zona = await _con_origen(control, escenario, "hidraulica")
    await _partidas_de_la_salida(control, escenario, "hidraulica", plano, zona)
    assert await _medidas(escenario) == {}
    _romper_el_recorrido(monkeypatch, como)

    punto = await _punto(control, plano, "POINT(2 3)")
    r = await control.post(_zona_url("hidraulica", zona), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"})

    assert r.status_code == (500 if como == "de_la_base" else 422), r.text
    if como != "de_la_base":
        assert r.json()["detail"] == "falla a propósito"
    [salida] = (await control.get(_zona_url("hidraulica", zona))).json()
    assert salida["trazo_id"] == punto and await _recorridos(control, "hidraulica", zona) == []
    escrito = await _medidas(escenario)
    assert escrito and {origen for _, origen in escrito.values()} == {"elemento"}

    # Cambiarla falla igual: el cambio queda guardado y sincronizado.
    r = await control.put(_una("hidraulica", salida["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "lavamanos"})
    assert r.status_code == (500 if como == "de_la_base" else 422), r.text
    [salida] = (await control.get(_zona_url("hidraulica", zona))).json()
    assert salida["aparato"] == "lavamanos" and await _recorridos(control, "hidraulica", zona) == []
    despues = await _medidas(escenario)
    assert despues != escrito
    await _sincronizar(control, escenario)
    assert await _medidas(escenario) == despues  # ya estaba sincronizada


# ─────────────────────────────── escribir solo lo que cambia ────────────────────────────────


async def test_sincronizar_dos_veces_seguidas_no_vuelve_a_escribir(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    plano, plantilla = await _armar(control, escenario, nombre="Confinado")
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])
    await _sincronizar(control, escenario)
    antes = await _sql("select id, cantidad_medida, origen, actualizada_en from actividad_matriz where obra_id = :o order by id", o=str(escenario.obra_id))
    assert antes

    with _consultas() as vistas:
        await _sincronizar(control, escenario)

    assert _escrituras_de_matrices(vistas) == []
    assert await _sql("select id, cantidad_medida, origen, actualizada_en from actividad_matriz where obra_id = :o order by id", o=str(escenario.obra_id)) == antes


# ──────────────────────────────── lo que hay que conservar ──────────────────────────────────


class _Obra:
    """Cuatro actividades y tres matrices para ejecutar un plan escrito a mano (qué se escribe lo decide el dominio: aquí solo se prueba cómo se ejecuta)."""

    def __init__(self, escenario: Escenario, contexto: ContextoSesion, monkeypatch: pytest.MonkeyPatch) -> None:
        self.escenario, self.contexto, self.monkeypatch = escenario, contexto, monkeypatch
        self.c: dict[str, str] = {}
        self.a: list[uuid.UUID] = []

    async def armar(self) -> _Obra:
        for clave in ("M-1", "M-2", "M-3"):
            self.c[clave] = await _catalogo(self.escenario, clave, "m2")
        self.a = sorted(uuid.UUID(x) for x in await _partida(self.escenario, self.c["M-1"], cuantas=4))
        return self

    def id(self, clave: str) -> uuid.UUID:
        return uuid.UUID(self.c[clave])

    async def fila(self, actividad: int, clave: str, cantidad: str, origen: str) -> None:
        await _sql(
            "insert into actividad_matriz (org_id, obra_id, actividad_id, concepto_id, cantidad_medida, origen) values (:o, :ob, :a, :c, :q, :origen)",
            o=str(self.escenario.org_id), ob=str(self.escenario.obra_id), a=str(self.a[actividad]), c=self.c[clave], q=Decimal(cantidad), origen=origen,
        )

    async def cuenta(self, actividad: int, clave: str) -> None:
        await _sql("update actividad set matriz_cuenta_id = :c where id = :a", c=self.c[clave], a=str(self.a[actividad]))

    async def medidas(self) -> dict[tuple[int, str], tuple[Decimal, str]]:
        return {(self.a.index(uuid.UUID(a)), clave): v for (a, clave), v in (await _medidas(self.escenario)).items()}

    def _plan(self, escrituras: dict[int, list[tuple[str, str | None]]]) -> PlanDeEscritura:
        return PlanDeEscritura(
            tuple(
                PlanDeActividad(
                    self.a[i],
                    tuple(Escritura(self.a[i], self.id(clave), None if q is None else Decimal(q), "m2", False, ()) for clave, q in suyas),  # type: ignore[arg-type]
                )
                for i, suyas in escrituras.items()
            ),
            (),
        )

    async def aplicar(self, escrituras: dict[int, list[tuple[str, str | None]]]) -> tuple[list[uuid.UUID], list[str]]:
        """Ejecuta el plan `{actividad: [(concepto, cantidad)]}` con el rol de la aplicación. Devuelve `(a recalcular, sentencias)`."""
        plan = self._plan(escrituras)

        async def planear(*_: Any) -> PlanDeEscritura:
            return plan

        self.monkeypatch.setattr(RepositorioMatricesSQL, "planear_aportes", planear)
        async with sesion_con_rls(self.contexto) as sesion:
            with _consultas() as vistas:
                a_recalcular = await RepositorioMatricesSQL(sesion).aplicar_aportes(self.escenario.obra_id, [], set())
            await sesion.commit()
        return a_recalcular, vistas


@pytest.fixture
async def obra(escenario: Escenario, contexto_control: ContextoSesion, monkeypatch: pytest.MonkeyPatch) -> _Obra:
    return await _Obra(escenario, contexto_control, monkeypatch).armar()


async def test_una_escritura_sin_cantidad_borra_la_fila_venga_de_donde_venga(obra: _Obra) -> None:
    await obra.fila(0, "M-1", "5", "trazos")
    await obra.fila(1, "M-1", "5", "elemento")
    await obra.aplicar({0: [("M-1", None)], 1: [("M-1", None)], 2: [("M-1", None)]})
    assert await obra.medidas() == {}


async def test_lo_que_el_plan_escribe_pasa_a_elemento_aunque_la_cantidad_sea_la_misma(obra: _Obra) -> None:
    await obra.fila(0, "M-1", "5", "trazos")
    await obra.aplicar({0: [("M-1", "5")]})
    assert await obra.medidas() == {(0, "M-1"): (Decimal("5"), "elemento")}


async def test_se_borra_lo_de_elemento_que_el_plan_no_conserva_y_nada_mas(obra: _Obra) -> None:
    await obra.fila(0, "M-1", "5", "elemento")
    await obra.fila(0, "M-2", "6", "trazos")
    await obra.fila(0, "M-3", "7", "elemento")
    await obra.fila(1, "M-1", "8", "elemento")  # su actividad no recibe nada: se le borra
    await obra.fila(3, "M-1", "9", "elemento")  # actividad fuera del plan: no se toca
    await obra.aplicar({0: [("M-3", "70")], 1: []})
    assert await obra.medidas() == {
        (0, "M-2"): (Decimal("6"), "trazos"),
        (0, "M-3"): (Decimal("70"), "elemento"),
        (3, "M-1"): (Decimal("9"), "elemento"),
    }


async def test_devuelve_las_actividades_con_matriz_que_cuenta_en_el_orden_del_plan(obra: _Obra) -> None:
    for i in (0, 2, 3):
        await obra.cuenta(i, "M-2")
    await obra.fila(0, "M-2", "1", "elemento")
    plan = {3: [], 1: [("M-1", "1")], 0: [("M-2", "1")], 2: []}
    a_recalcular, _ = await obra.aplicar(plan)
    assert a_recalcular == [obra.a[3], obra.a[0], obra.a[2]]
    a_recalcular, vistas = await obra.aplicar(plan)  # aunque nada cambie
    assert a_recalcular == [obra.a[3], obra.a[0], obra.a[2]] and _escrituras_de_matrices(vistas) == []


async def test_mas_decimales_que_la_columna_no_es_una_diferencia(obra: _Obra) -> None:
    await obra.fila(0, "M-1", "1.000000", "elemento")
    await obra.fila(1, "M-1", "2.000001", "elemento")
    plan = {0: [("M-1", "1.0000004999")], 1: [("M-1", "2.0000005")]}
    _, vistas = await obra.aplicar(plan)
    assert _escrituras_de_matrices(vistas) == []
    _, vistas = await obra.aplicar({0: [("M-1", "1.0000005")], 1: [("M-1", "2.000001")]})
    assert len(_escrituras_de_matrices(vistas)) == 1
    assert await obra.medidas() == {(0, "M-1"): (Decimal("1.000001"), "elemento"), (1, "M-1"): (Decimal("2.000001"), "elemento")}


async def test_todo_lo_que_cambia_va_en_una_sentencia_por_verbo(obra: _Obra) -> None:
    await obra.fila(0, "M-3", "7", "elemento")
    await obra.fila(1, "M-3", "7", "elemento")
    _, vistas = await obra.aplicar({0: [("M-1", "1"), ("M-2", "2")], 1: [("M-1", "3")], 2: [("M-1", "4")]})
    assert sorted(s.split(" actividad_matriz")[0] for s in _escrituras_de_matrices(vistas)) == ["delete from", "insert into"]
    assert await obra.medidas() == {
        (0, "M-1"): (Decimal("1"), "elemento"), (0, "M-2"): (Decimal("2"), "elemento"),
        (1, "M-1"): (Decimal("3"), "elemento"), (2, "M-1"): (Decimal("4"), "elemento"),
    }


async def test_sin_la_columna_origen_no_se_escribe_nada(obra: _Obra, monkeypatch: pytest.MonkeyPatch) -> None:
    await obra.fila(0, "M-1", "5", "elemento")
    await obra.cuenta(0, "M-1")
    hay = cuantificacion_sql._hay_columna

    async def sin_origen(sesion: Any, tabla: str, columna: str) -> bool:
        return False if (tabla, columna) == ("actividad_matriz", "origen") else await hay(sesion, tabla, columna)

    monkeypatch.setattr(cuantificacion_sql, "_hay_columna", sin_origen)
    a_recalcular, vistas = await obra.aplicar({0: [("M-1", "9")]})
    assert a_recalcular == [] and _escrituras_de_matrices(vistas) == []
    assert await obra.medidas() == {(0, "M-1"): (Decimal("5"), "elemento")}
