"""El programa de la obra va por frentes y en el orden de su árbol (§7.4, §7.5, §8.3).

Las actividades de una obra se generan todas en la misma transacción, así que comparten
`created_at` y su `id` es al azar: ordenarlas por esas dos columnas las revolvía. Y el
frente que la gente captura es el de la **etapa** (0045), no el de la actividad. Aquí se
arma ese caso —todas con la misma fecha de alta y con los `id` al revés de su lugar— y se
comprueba por HTTP que:

 1. la lista del programa sale en el orden del árbol, el mismo de la vista de árbol, con
    lo que no nació de él al final de su etapa;
 2. dos ramas con el mismo número de orden no se mezclan entre sí;
 3. el frente es el de la actividad y, si no tiene, el de su etapa: al remapear la etapa
    cambia solo, e instanciar el programa no lo congela;
 4. quitarle a una actividad su frente la regresa al de su etapa;
 5. programar una etapa completa acomoda sus conceptos en ese mismo orden;
 6. cada actividad dice su nivel y su etapa, y el catálogo dice qué frentes ya no se usan;
 7. contratar un frente asigna las actividades de sus etapas: sus fechas ya no se mueven solas;
 8. el encabezado de cada frente dice cuándo empieza y termina, cuánto lleva y quién lo hace, y
    todos los roles leen lo mismo, en el encabezado y en sus renglones.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.adapters.repos.actividades_sql import RepositorioActividadesSQL
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

ARBOL = {
    ("CIMENTACIÓN", "Estructura CIM"): ("Cimbra de zapatas", "Acero de zapatas", "Concreto de zapatas"),
    ("CIMENTACIÓN", "Hidráulica CIM"): ("Tubería enterrada", "Prueba de presión"),
    ("PLANTA BAJA", "Estructura PB"): ("Muro de block", "Castillos"),
    ("PLANTA BAJA", "Hidráulica PB"): ("Salidas de agua",),
}
EN_ORDEN = [concepto for conceptos in ARBOL.values() for concepto in conceptos]


@dataclass
class Obra:
    """La obra armada: qué id le tocó a cada cosa, por su nombre."""

    id: uuid.UUID
    actividades: dict[str, uuid.UUID] = field(default_factory=dict)
    nodos: dict[str, uuid.UUID] = field(default_factory=dict)
    etapas: dict[str, uuid.UUID] = field(default_factory=dict)
    frentes: dict[str, uuid.UUID] = field(default_factory=dict)


async def _sql(*sentencias: tuple[str, dict]) -> None:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        for sentencia, params in sentencias:
            await conn.execute(text(sentencia), {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in params.items()})
    await engine.dispose()


@pytest.fixture
async def obra(escenario: Escenario) -> Obra:
    """El árbol de arriba con sus actividades, dadas de alta juntas y con los `id` al revés."""
    armada, org, sentencias = Obra(id=escenario.obra_id), escenario.org_id, []
    for orden, clave in enumerate(("EST", "HID"), start=1):
        armada.frentes[clave] = uuid.uuid4()
        sentencias.append(
            (
                "insert into frente (id, org_id, clave, nombre, orden) values (:id, :org, :clave, :clave, :orden)",
                {"id": armada.frentes[clave], "org": org, "clave": clave, "orden": orden},
            )
        )
    niveles: dict[str, uuid.UUID] = {}
    for lugar, ((nivel, etapa), conceptos) in enumerate(ARBOL.items(), start=1):
        if nivel not in niveles:
            niveles[nivel] = uuid.uuid4()
            armada.nodos[nivel] = uuid.uuid4()
            sentencias += [
                (
                    "insert into nivel (id, org_id, clave, descripcion, orden) values (:id, :org, :nombre, :nombre, :orden)",
                    {"id": niveles[nivel], "org": org, "nombre": nivel, "orden": len(niveles)},
                ),
                (
                    "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, nivel_id, orden) "
                    "values (:id, :org, :proto, 'nivel', :nombre, :nivel, :orden)",
                    {
                        "id": armada.nodos[nivel], "org": org, "proto": escenario.prototipo_id, "nombre": nivel,
                        "nivel": niveles[nivel], "orden": len(niveles),
                    },
                ),
            ]
        armada.etapas[etapa], armada.nodos[etapa] = uuid.uuid4(), uuid.uuid4()
        sentencias += [
            (
                "insert into etapa_constructiva (id, org_id, nivel_id, clave, descripcion, frente_id) "
                "values (:id, :org, :nivel, :nombre, :nombre, :frente)",
                {
                    "id": armada.etapas[etapa], "org": org, "nivel": niveles[nivel], "nombre": etapa,
                    "frente": armada.frentes["EST" if etapa.startswith("Estructura") else "HID"],
                },
            ),
            (
                "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, etapa_id, orden) "
                "values (:id, :org, :proto, :padre, 'etapa', :nombre, :etapa, :orden)",
                {
                    "id": armada.nodos[etapa], "org": org, "proto": escenario.prototipo_id, "padre": armada.nodos[nivel],
                    "nombre": etapa, "etapa": armada.etapas[etapa], "orden": lugar,
                },
            ),
        ]
        for orden, concepto in enumerate(conceptos, start=1):
            concepto_id, armada.nodos[concepto] = uuid.uuid4(), uuid.uuid4()
            # Al revés de su lugar en el árbol: quien ordene por `id` las saca exactamente volteadas.
            armada.actividades[concepto] = uuid.UUID(int=(len(EN_ORDEN) - EN_ORDEN.index(concepto)) << 64 | uuid.uuid4().int >> 64)
            sentencias += [
                (
                    "insert into concepto (id, org_id, clave, descripcion, tipo) values (:id, :org, :clave, :nombre, 'concepto')",
                    {"id": concepto_id, "org": org, "clave": f"C-{concepto}", "nombre": concepto},
                ),
                (
                    "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, concepto_id, orden) "
                    "values (:id, :org, :proto, :padre, 'concepto', :nombre, :concepto, :orden)",
                    {
                        "id": armada.nodos[concepto], "org": org, "proto": escenario.prototipo_id, "padre": armada.nodos[etapa],
                        "nombre": concepto, "concepto": concepto_id, "orden": orden,
                    },
                ),
                (
                    "insert into actividad (id, org_id, obra_id, prototipo_nodo_id, concepto_id, nivel_id, etapa_id, descripcion, "
                    "cant_base, cant_programada, precio_unitario) "
                    "values (:id, :org, :obra, :nodo, :concepto, :nivel, :etapa, :nombre, 10, 10, 100)",
                    {
                        "id": armada.actividades[concepto], "org": org, "obra": escenario.obra_id, "nodo": armada.nodos[concepto],
                        "concepto": concepto_id, "nivel": niveles[nivel], "etapa": armada.etapas[etapa], "nombre": concepto,
                    },
                ),
            ]
    # La actividad del escenario no nació del árbol ni tiene etapa.
    sentencias.append(("update actividad set descripcion = 'Suelta' where id = :id", {"id": escenario.actividad_id}))
    await _sql(*sentencias)
    return armada


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto_control
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as cliente:
        yield cliente


async def _leer(cliente: httpx.AsyncClient, obra: Obra, ruta: str) -> list[dict]:
    r = await cliente.get(f"/api/v1/obras/{obra.id}/{ruta}")
    assert r.status_code == 200, r.text
    return r.json()["nodos" if ruta.endswith("arbol") else "actividades"]


async def _nombres(cliente: httpx.AsyncClient, obra: Obra, ruta: str) -> list[str]:
    return [a["descripcion"] for a in await _leer(cliente, obra, ruta)]


async def _frentes(cliente: httpx.AsyncClient, obra: Obra, ruta: str = "programa") -> dict[str, str | None]:
    """La clave del frente de cada actividad, como lo da esa lectura."""
    claves = {str(id_): clave for clave, id_ in obra.frentes.items()}
    return {a["descripcion"]: claves.get(a["frente_id"]) for a in await _leer(cliente, obra, ruta)}


async def _poner_frente(cliente: httpx.AsyncClient, obra: Obra, actividad: str, frente_id: uuid.UUID | None) -> None:
    r = await cliente.patch(
        f"/api/v1/actividades/{obra.actividades[actividad]}/programacion",
        json={"frente_id": str(frente_id) if frente_id else None},
    )
    assert r.status_code == 200, r.text


# --- 1 y 2. El orden del árbol ---------------------------------------------------


@pytest.mark.parametrize("ruta", ["ruta-critica", "programa"])
async def test_el_programa_sale_en_el_orden_del_arbol(obra: Obra, control: httpx.AsyncClient, ruta: str) -> None:
    assert await _nombres(control, obra, ruta) == [*EN_ORDEN, "Suelta"]


async def test_la_lista_y_la_vista_de_arbol_llevan_el_mismo_orden(obra: Obra, control: httpx.AsyncClient) -> None:
    hojas = [n["nombre"] for n in await _leer(control, obra, "programa/arbol") if n["tipo"] == "concepto"]
    assert hojas == EN_ORDEN


async def test_lo_que_no_nacio_del_arbol_va_al_final_de_su_etapa(
    escenario: Escenario, obra: Obra, control: httpx.AsyncClient
) -> None:
    await _sql(
        (
            "insert into actividad (org_id, obra_id, nivel_id, etapa_id, descripcion, cant_base, cant_programada, extra, orden_cambio) "
            "select org_id, obra_id, nivel_id, etapa_id, 'Zapata adicional', 1, 1, true, 'OC-1' from actividad where id = :id",
            {"id": obra.actividades["Cimbra de zapatas"]},
        )
    )
    esperado = [*EN_ORDEN, "Suelta"]
    esperado.insert(esperado.index("Concreto de zapatas") + 1, "Zapata adicional")
    assert await _nombres(control, obra, "programa") == esperado


async def test_dos_ramas_con_el_mismo_orden_no_se_mezclan(obra: Obra, control: httpx.AsyncClient) -> None:
    """Un ensamble agrega todo con orden 0 y a mano se puede repetir un número: cada rama
    sigue entera, y las empatadas van por nombre en las dos vistas."""
    await _sql(("update prototipo_nodo set orden = 0 where id = any(cast(:ids as uuid[]))",
                {"ids": [str(obra.nodos[n]) for n in ("CIMENTACIÓN", "PLANTA BAJA", "Estructura CIM", "Hidráulica CIM")]}))
    assert await _nombres(control, obra, "programa") == [*EN_ORDEN, "Suelta"]
    arbol = [n["nombre"] for n in await _leer(control, obra, "programa/arbol")]
    assert arbol[:8] == [
        "CIMENTACIÓN", "Estructura CIM", "Cimbra de zapatas", "Acero de zapatas", "Concreto de zapatas",
        "Hidráulica CIM", "Tubería enterrada", "Prueba de presión",
    ]


# --- 3 y 4. El frente: el suyo y, si no tiene, el de su etapa ------------------------


@pytest.mark.parametrize("ruta", ["ruta-critica", "programa"])
async def test_el_frente_es_el_de_su_etapa(obra: Obra, control: httpx.AsyncClient, ruta: str) -> None:
    frentes = await _frentes(control, obra, ruta)
    assert frentes == {
        concepto: "EST" if etapa.startswith("Estructura") else "HID"
        for (_, etapa), conceptos in ARBOL.items()
        for concepto in conceptos
    } | {"Suelta": None}


async def test_al_mover_la_etapa_de_frente_sus_actividades_van_con_ella(
    escenario: Escenario, obra: Obra, control: httpx.AsyncClient
) -> None:
    # Instanciar reescribe la programación de cada actividad: el frente de la etapa no debe quedarse pegado en ella.
    items = [{"prototipo_nodo_id": str(obra.nodos[concepto]), "duracion_dias": "2"} for concepto in EN_ORDEN]
    r = await control.post("/api/v1/programas-base", json={"prototipo_id": str(escenario.prototipo_id), "items": items})
    assert r.status_code == 201, r.text
    r = await control.post(f"/api/v1/obras/{obra.id}/programa", json={})
    assert r.status_code == 201, r.text
    r = await control.put(
        f"/api/v1/frentes/{obra.frentes['EST']}/etapas",
        json={"etapa_ids": [str(obra.etapas[e]) for e in ("Estructura CIM", "Estructura PB", "Hidráulica PB")]},
    )
    assert r.status_code == 204, r.text
    frentes = await _frentes(control, obra)
    assert frentes["Salidas de agua"] == "EST"
    assert frentes["Tubería enterrada"] == "HID"


async def test_el_frente_propio_manda_y_al_quitarlo_vuelve_al_de_su_etapa(
    obra: Obra, control: httpx.AsyncClient
) -> None:
    await _poner_frente(control, obra, "Castillos", obra.frentes["HID"])
    fila = next(a for a in await _leer(control, obra, "programa") if a["descripcion"] == "Castillos")
    assert (fila["frente_id"], fila["frente_de_etapa_id"]) == (str(obra.frentes["HID"]), str(obra.frentes["EST"]))
    assert (await _frentes(control, obra, "ruta-critica"))["Castillos"] == "HID"

    await _poner_frente(control, obra, "Castillos", None)
    assert (await _frentes(control, obra))["Castillos"] == "EST"


async def test_editar_otra_cosa_no_le_quita_su_frente(obra: Obra, control: httpx.AsyncClient) -> None:
    await _poner_frente(control, obra, "Castillos", obra.frentes["HID"])
    r = await control.patch(
        f"/api/v1/actividades/{obra.actividades['Castillos']}/programacion", json={"duracion_dias": "4"}
    )
    assert r.status_code == 200, r.text
    assert (await _frentes(control, obra))["Castillos"] == "HID"


# --- 5. Programar una etapa completa ------------------------------------------------


async def test_programar_una_etapa_acomoda_sus_conceptos_en_su_orden(obra: Obra, control: httpx.AsyncClient) -> None:
    r = await control.post(
        f"/api/v1/obras/{obra.id}/programa/nodos/{obra.nodos['Estructura CIM']}",
        json={"duracion_dias": "9", "fecha_inicio": "2026-03-02"},
    )
    assert r.status_code == 200, r.text
    inicios = {a["descripcion"]: a["fecha_inicio"] for a in await _leer(control, obra, "programa")}
    etapa = ARBOL[("CIMENTACIÓN", "Estructura CIM")]
    assert [inicios[c] for c in etapa] == ["2026-03-02", "2026-03-05", "2026-03-08"]


# --- 6. Lo que la pantalla necesita para nombrar cada grupo --------------------------


@pytest.mark.parametrize("ruta", ["ruta-critica", "programa"])
async def test_cada_actividad_dice_su_nivel_y_su_etapa(obra: Obra, control: httpx.AsyncClient, ruta: str) -> None:
    """Un frente repite el mismo concepto en cada planta: sin esto se leerían iguales."""
    lugares = {
        a["descripcion"]: (a["nivel_descripcion"], a["etapa_descripcion"]) for a in await _leer(control, obra, ruta)
    }
    assert lugares == {
        concepto: lugar for lugar, conceptos in ARBOL.items() for concepto in conceptos
    } | {"Suelta": (None, None)}


async def test_el_catalogo_dice_que_frentes_estan_dados_de_baja(obra: Obra, control: httpx.AsyncClient) -> None:
    r = await control.patch(f"/api/v1/frentes/{obra.frentes['HID']}", json={"estatus": "inactivo"})
    assert r.status_code == 204, r.text
    todos = (await control.get("/api/v1/frentes", params={"incluir_inactivos": True})).json()
    assert {f["clave"]: f["estatus"] for f in todos} == {"EST": "activo", "HID": "inactivo"}
    # Sin pedirlos no vienen, y sus actividades siguen en él.
    assert [f["clave"] for f in (await control.get("/api/v1/frentes")).json()] == ["EST"]
    assert (await _frentes(control, obra))["Salidas de agua"] == "HID"


# --- 7. El contratista del frente ----------------------------------------------------


async def _contratar_estructura(escenario: Escenario, obra: Obra, control: httpx.AsyncClient) -> None:
    """El frente EST con contratista en esta obra, por el camino real: la planeación."""
    contratista = uuid.uuid4()
    await _sql(
        (
            "insert into contratista (id, org_id, clave, razon_social) values (:id, :org, 'CONT-F', 'Estructuras del Norte')",
            {"id": contratista, "org": escenario.org_id},
        )
    )
    r = await control.put(
        f"/api/v1/obras/{obra.id}/planeacion/frentes/{obra.frentes['EST']}", json={"contratista_id": str(contratista)}
    )
    assert r.status_code == 204, r.text


@pytest.fixture
async def estructura_contratada(escenario: Escenario, obra: Obra, control: httpx.AsyncClient) -> None:
    await _contratar_estructura(escenario, obra, control)


@asynccontextmanager
async def _como(contexto: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as cliente:
        yield cliente


async def _mover(cliente: httpx.AsyncClient, obra: Obra, actividad: str) -> int:
    r = await cliente.patch(
        f"/api/v1/actividades/{obra.actividades[actividad]}/programacion",
        json={"fecha_inicio": "2026-03-02", "fecha_termino": "2026-03-04"},
    )
    return r.status_code


@pytest.mark.usefixtures("estructura_contratada")
async def test_contratar_el_frente_asigna_lo_de_sus_etapas(obra: Obra, control: httpx.AsyncClient) -> None:
    assert await _mover(control, obra, "Castillos") == 409
    assert await _mover(control, obra, "Salidas de agua") == 200
    # Una etapa completa tampoco es un atajo.
    ventana = {"duracion_dias": "9", "fecha_inicio": "2026-03-02"}
    for etapa, codigo in (("Estructura CIM", 409), ("Hidráulica CIM", 200)):
        r = await control.post(f"/api/v1/obras/{obra.id}/programa/nodos/{obra.nodos[etapa]}", json=ventana)
        assert r.status_code == codigo, r.text


@pytest.mark.usefixtures("estructura_contratada")
async def test_su_reprogramacion_dice_con_quien_se_contrato(
    obra: Obra, control: httpx.AsyncClient, contexto_supervisor: ContextoSesion
) -> None:
    async with _como(contexto_supervisor) as supervisor:
        r = await supervisor.post(
            f"/api/v1/actividades/{obra.actividades['Castillos']}/reprogramaciones",
            json={"fecha_inicio": "2026-03-09", "fecha_termino": "2026-03-12", "motivo": "Falta acero"},
        )
    assert r.status_code == 201, r.text
    lista = (await control.get(f"/api/v1/obras/{obra.id}/reprogramaciones")).json()
    assert [(x["actividad"], x["contratista"]) for x in lista] == [("Castillos", "Estructuras del Norte")]


@pytest.mark.usefixtures("estructura_contratada")
async def test_quien_trae_frente_propio_va_con_el_contratista_de_ese(
    obra: Obra, control: httpx.AsyncClient, contexto_control: ContextoSesion
) -> None:
    await _poner_frente(control, obra, "Castillos", obra.frentes["HID"])
    await _poner_frente(control, obra, "Salidas de agua", obra.frentes["EST"])
    assert await _mover(control, obra, "Castillos") == 200
    assert await _mover(control, obra, "Salidas de agua") == 409

    # Y su trabajo se cuenta en ese frente al calcular sus cuadrillas.
    async with sesion_con_rls(contexto_control) as sesion:
        filas = await RepositorioActividadesSQL(sesion).actividades_para_insumos(obra_id=obra.id)
    frentes = {f["descripcion"]: f["frente_id"] for f in filas}
    assert frentes["Castillos"] == obra.frentes["HID"]
    assert frentes["Salidas de agua"] == frentes["Muro de block"] == obra.frentes["EST"]


# --- 8. El encabezado de cada frente -------------------------------------------------


@pytest.fixture
async def obra_en_marcha(escenario: Escenario, obra: Obra, control: httpx.AsyncClient) -> Obra:
    """Arrancó en marzo; la cimentación se programó de una vez para abril y la cimbra ya está."""
    await _sql(
        ("update obra set fecha_inicio = '2031-03-03' where id = :id", {"id": obra.id}),
        (
            "update actividad set cant_ejecutada = cant_base where id = :id",
            {"id": obra.actividades["Cimbra de zapatas"]},
        ),
        ("update actividad set precio_unitario = 700 where id = :id", {"id": obra.actividades["Muro de block"]}),
    )
    r = await control.post(
        f"/api/v1/obras/{obra.id}/programa/nodos/{obra.nodos['Estructura CIM']}",
        json={"duracion_dias": "15", "fecha_inicio": "2031-04-01"},
    )
    assert r.status_code == 200, r.text
    return obra


async def _ruta(cliente: httpx.AsyncClient, obra: Obra) -> dict:
    r = await cliente.get(f"/api/v1/obras/{obra.id}/ruta-critica")
    assert r.status_code == 200, r.text
    return r.json()


async def test_el_encabezado_dice_fechas_avance_y_contratista(
    obra_en_marcha: Obra, escenario: Escenario, control: httpx.AsyncClient
) -> None:
    obra = obra_en_marcha
    nombres = {str(id_): clave for clave, id_ in obra.frentes.items()}

    async def leer() -> dict[str | None, tuple]:
        return {
            nombres.get(f["frente_id"]): (
                f["n_actividades"], f["fecha_inicio"], f["fecha_termino"], f["avance_pct"], f["contratistas"]
            )
            for f in (await _ruta(control, obra))["frentes"]
        }

    # EST empieza con el muro, que sigue donde lo pone el motor, y termina con la cimentación, que
    # se capturó. La cimbra es 1,000 de 11,000: en promedio simple serían 20 %.
    est = (5, "2031-03-03", "2031-04-16", "9.09")
    assert await leer() == {
        "EST": (*est, []),
        "HID": (3, "2031-03-03", "2031-03-04", "0.00", []),
        None: (1, "2031-03-03", "2031-03-04", "0.00", []),
    }

    await _contratar_estructura(escenario, obra, control)
    encabezados = await leer()
    assert encabezados["EST"] == (*est, ["Estructuras del Norte"])
    assert encabezados["HID"][-1] == []


@pytest.mark.usefixtures("estructura_contratada")
@pytest.mark.parametrize("rol", ["residente", "supervisor", "super_intendente"])
async def test_todos_los_roles_leen_las_mismas_fechas(
    rol: str, obra: Obra, escenario: Escenario, control: httpx.AsyncClient, request: pytest.FixtureRequest
) -> None:
    """El residente y el super intendente solo leen la ruta crítica: ahí también van las capturadas."""
    await _sql(
        (
            "update actividad set fecha_inicio = '2031-04-01', fecha_termino = '2031-04-06' where id = :id",
            {"id": obra.actividades["Castillos"]},
        ),
        ("update obra set fecha_inicio = '2031-03-03' where id = :id", {"id": obra.id}),
    )
    de_control = await _ruta(control, obra)
    async with _como(request.getfixturevalue(f"contexto_{rol}")) as cliente:
        suya = await _ruta(cliente, obra)

    assert suya["frentes"] == de_control["frentes"]
    fechas = {a["descripcion"]: (a["fecha_inicio"], a["fecha_termino"]) for a in suya["actividades"]}
    assert fechas["Castillos"] == ("2031-04-01", "2031-04-06")
    assert fechas["Muro de block"] == (None, None)
