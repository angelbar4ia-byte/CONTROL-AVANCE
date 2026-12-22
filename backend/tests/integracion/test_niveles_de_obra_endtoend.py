"""El nivel de obra (fase 1.1, migración 0157) por HTTP de punta a punta contra Postgres real.

El nivel del catálogo en una obra con sus cotas (piso, entrepiso, espesor de losa): cimentación = 0, plantas 1, 2, 3… y azotea = última + 1. Cada hoja de plano apunta
a su nivel y lo que se traza en ella lo hereda cuando no tiene otro. Un muro bajo losa toma la altura libre del nivel (entrepiso menos espesor); la barda y el
pretil, la del artefacto. Solo Control de obra escribe; los demás roles que ven la obra leen. Sin nivel, todo se comporta como hasta hoy.
"""

# ruff: noqa: F811  (la fixture `control` se redefine como en las demás pruebas)
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, autorizar_artefacto
from tests.integracion.test_elementos_parametricos_endtoend import _plano_con_trazos

API = "/api/v1"
MURO = "LINESTRING(0 0, 10 0)"


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


async def _catalogo(escenario: Escenario) -> dict[str, str]:
    """Cuatro niveles del catálogo de la organización: cimentación (0), PB (1), planta alta (2) y azotea (3)."""
    ids = {clave: str(uuid.uuid4()) for clave in ("cim", "pb", "pa", "az")}
    numeros = {"cim": 0, "pb": 1, "pa": 2, "az": 3}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            for clave, ident in ids.items():
                await c.execute(
                    text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, :k, :k, :orden, :n)"),
                    {"i": ident, "o": str(escenario.org_id), "k": f"NIV-{clave.upper()}", "orden": numeros[clave] + 1, "n": numeros[clave]},
                )
    finally:
        await motor.dispose()
    return ids


async def _poner(control: httpx.AsyncClient, escenario: Escenario, nivel: str, **cuerpo: Any) -> httpx.Response:
    return await control.put(f"{API}/obras/{escenario.obra_id}/niveles/{nivel}", json=cuerpo)


async def _niveles_de_la_obra(control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]) -> dict[str, str]:
    """La obra con cimentación, PB y planta alta de 3.00 m con losa de 0.15 y azotea: devuelve el id del nivel de obra por clave."""
    salida = {}
    for clave, cuerpo in (
        ("cim", {"tipo": "cimentacion", "cota_piso_m": "-1.2"}),
        ("pb", {"tipo": "planta", "cota_piso_m": "0", "altura_entrepiso_m": "3.00", "espesor_losa_m": "0.15"}),
        ("pa", {"tipo": "planta", "cota_piso_m": "3.00", "altura_entrepiso_m": "2.70", "espesor_losa_m": "0.12"}),
        ("az", {"tipo": "azotea", "cota_piso_m": "5.70"}),
    ):
        r = await _poner(control, escenario, catalogo[clave], **cuerpo)
        assert r.status_code == 200, r.text
        salida[clave] = r.json()["id"]
    return salida


async def _plano(control: httpx.AsyncClient, escenario: Escenario, nombre: str = "P") -> str:
    r = await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": "e2e/p.pdf"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _muro(control: httpx.AsyncClient, plano: str, **extra: Any) -> str:
    r = await control.post(
        f"{API}/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": MURO, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], **extra},
    )
    assert r.status_code == 201, r.text
    return r.json()["trazo_id"]


async def _altura(control: httpx.AsyncClient, trazo: str) -> Decimal:
    r = await control.get(f"{API}/trazos/{trazo}/muro")
    assert r.status_code == 200, r.text
    return Decimal(str(r.json()["altura_efectiva_m"]))


async def _plantilla(control: httpx.AsyncClient, altura: str | None, ubicacion: str = "interior") -> str:
    r = await control.post(
        f"{API}/muro-plantillas",
        json={"nombre": f"Base {uuid.uuid4().hex[:6]}", "tipo": "con_cadena", "material": "tabique_rojo", "ubicacion": ubicacion, "altura_m": altura},
    )
    assert r.status_code == 201, r.text
    await autorizar_artefacto(r.json()["id"])
    return r.json()["id"]


# ── Los niveles de la obra ──────────────────────────────────────────────────────────────────────────


async def test_los_niveles_de_la_obra_con_sus_cotas_y_la_altura_libre(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    vacio = (await control.get(f"{API}/obras/{escenario.obra_id}/niveles")).json()
    assert vacio["niveles"] == [] and vacio["numero_de_azotea_sugerido"] is None
    await _niveles_de_la_obra(control, escenario, catalogo)
    r = (await control.get(f"{API}/obras/{escenario.obra_id}/niveles")).json()
    # Cimentación = 0, plantas 1 y 2, azotea = última planta + 1 = 3.
    assert [(n["clave"], n["numero_de_nivel"], n["tipo"]) for n in r["niveles"]] == [
        ("NIV-CIM", 0, "cimentacion"), ("NIV-PB", 1, "planta"), ("NIV-PA", 2, "planta"), ("NIV-AZ", 3, "azotea"),
    ]
    assert r["numero_de_azotea_sugerido"] == 3
    por_clave = {n["clave"]: n for n in r["niveles"]}
    assert Decimal(por_clave["NIV-PB"]["altura_libre_m"]) == Decimal("2.85") and Decimal(por_clave["NIV-PB"]["cota_piso_m"]) == 0
    assert Decimal(por_clave["NIV-PA"]["altura_libre_m"]) == Decimal("2.58")
    assert Decimal(por_clave["NIV-CIM"]["cota_piso_m"]) == Decimal("-1.2") and por_clave["NIV-CIM"]["altura_libre_m"] is None
    assert por_clave["NIV-PB"]["n_hojas"] == 0
    # Editar las cotas es el mismo PUT: un solo dato.
    r = await _poner(control, escenario, catalogo["pb"], tipo="planta", cota_piso_m="0", altura_entrepiso_m="3.20", espesor_losa_m="0.20")
    assert r.status_code == 200 and Decimal(r.json()["altura_libre_m"]) == Decimal("3.00")
    # Quitar una cota la deja sin capturar: sin espesor no hay altura libre.
    r = await _poner(control, escenario, catalogo["pb"], tipo="planta", altura_entrepiso_m="3.20")
    assert r.status_code == 200 and r.json()["altura_libre_m"] is None and r.json()["espesor_losa_m"] is None
    assert (await control.get(f"{API}/obras/{uuid.uuid4()}/niveles")).status_code == 404


async def test_lo_que_no_vale_se_rechaza(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    # La cimentación es el nivel 0: PB (1) no puede serlo; la azotea es la última planta + 1.
    assert (await _poner(control, escenario, catalogo["pb"], tipo="cimentacion")).status_code == 422
    assert (await _poner(control, escenario, catalogo["pb"], tipo="planta")).status_code == 200
    assert (await _poner(control, escenario, catalogo["pa"], tipo="planta")).status_code == 200
    assert (await _poner(control, escenario, catalogo["az"], tipo="azotea")).status_code == 200  # 3 > 2
    assert (await _poner(control, escenario, catalogo["cim"], tipo="planta")).status_code == 422  # el 0 no es planta
    assert (await _poner(control, escenario, catalogo["pb"], tipo="azotea")).status_code == 422  # la PB no puede ser la azotea
    # Una sola cimentación y una sola azotea por obra.
    otra = str(uuid.uuid4())
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, 'NIV-AZ2', 'Azotea 2', 9, 4)"),
                {"i": otra, "o": str(escenario.org_id)},
            )
    finally:
        await motor.dispose()
    r = await _poner(control, escenario, otra, tipo="azotea")
    assert r.status_code >= 400, r.text
    # Cotas fuera de rango o sin altura libre.
    assert (await _poner(control, escenario, catalogo["pb"], tipo="planta", altura_entrepiso_m="31")).status_code == 422
    assert (await _poner(control, escenario, catalogo["pb"], tipo="planta", espesor_losa_m="3.5")).status_code == 422
    assert (await _poner(control, escenario, catalogo["pb"], tipo="planta", cota_piso_m="101")).status_code == 422
    assert (await _poner(control, escenario, catalogo["pb"], tipo="planta", altura_entrepiso_m="0.5", espesor_losa_m="0.5")).status_code == 422
    assert (await _poner(control, escenario, catalogo["pb"], tipo="sotano")).status_code == 422
    # Un nivel que no existe.
    assert (await _poner(control, escenario, str(uuid.uuid4()), tipo="planta")).status_code == 404


async def test_solo_control_de_obra_escribe_y_otra_organizacion_no_ve(
    escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient, ajeno: httpx.AsyncClient
) -> None:
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    assert (await residente.put(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo['pb']}", json={"tipo": "planta"})).status_code == 403
    assert (await residente.delete(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo['pb']}")).status_code == 403
    plano = await _plano(control, escenario)
    assert (await residente.put(f"{API}/planos/{plano}/nivel", json={"nivel_de_obra_id": niveles["pb"]})).status_code == 403
    # Quien ve la obra, lee.
    assert len((await residente.get(f"{API}/obras/{escenario.obra_id}/niveles")).json()["niveles"]) == 4
    # Otra organización no ve la obra ni sus niveles ni escribe a su nombre.
    assert (await ajeno.get(f"{API}/obras/{escenario.obra_id}/niveles")).status_code in (403, 404)
    assert (await ajeno.put(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo['pb']}", json={"tipo": "planta"})).status_code in (403, 404)


# ── La hoja de plano apunta a su nivel ──────────────────────────────────────────────────────────────


async def test_la_hoja_apunta_a_su_nivel_y_quitar_el_nivel_la_deja_sin_nivel(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    arquitectonica, estructural = await _plano(control, escenario, "Arq"), await _plano(control, escenario, "Est")

    def hojas() -> Any:
        return control.get(f"{API}/obras/{escenario.obra_id}/planos")

    assert all(p["nivel_de_obra_id"] is None for p in (await hojas()).json())
    # Un nivel tiene varias hojas (arquitectónica y estructural): las cotas son del nivel, no de la hoja.
    for plano in (arquitectonica, estructural):
        r = await control.put(f"{API}/planos/{plano}/nivel", json={"nivel_de_obra_id": niveles["pb"]})
        assert r.status_code == 200 and r.json() == {"plano_id": plano, "nivel_de_obra_id": niveles["pb"]}, r.text
    assert {p["nivel_de_obra_id"] for p in (await hojas()).json()} == {niveles["pb"]}
    pb = next(n for n in (await control.get(f"{API}/obras/{escenario.obra_id}/niveles")).json()["niveles"] if n["clave"] == "NIV-PB")
    assert pb["n_hojas"] == 2
    # Cambiarla de nivel y dejarla sin nivel.
    assert (await control.put(f"{API}/planos/{estructural}/nivel", json={"nivel_de_obra_id": niveles["pa"]})).status_code == 200
    assert (await control.put(f"{API}/planos/{estructural}/nivel", json={"nivel_de_obra_id": None})).json()["nivel_de_obra_id"] is None
    # Un nivel que no es de la obra del plano, o que no existe, no vale.
    assert (await control.put(f"{API}/planos/{arquitectonica}/nivel", json={"nivel_de_obra_id": str(uuid.uuid4())})).status_code == 404
    assert (await control.put(f"{API}/planos/{uuid.uuid4()}/nivel", json={"nivel_de_obra_id": niveles["pb"]})).status_code == 404
    # Quitar el nivel de la obra suelta la hoja: no se borra.
    assert (await control.delete(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo['pb']}")).status_code == 204
    assert [p["nivel_de_obra_id"] for p in (await hojas()).json() if p["id"] == arquitectonica] == [None]
    assert (await control.delete(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo['pb']}")).status_code == 404


async def test_una_hoja_no_puede_apuntar_a_un_nivel_de_otra_obra_ni_en_la_base(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """La llave compuesta (nivel de obra, obra) lo impide aunque la API faltara."""
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    plano = await _plano(control, escenario)
    otra_obra = uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("insert into obra (id, org_id, cluster_id, clave, residente_id, es_urba, prototipo_id) select :i, org_id, cluster_id, 'OTRA', residente_id, es_urba, prototipo_id from obra where id = :o"),
                {"i": str(otra_obra), "o": str(escenario.obra_id)},
            )
        with pytest.raises(Exception, match="plano_nivel_de_obra_fkey"):
            async with motor.begin() as c:
                await c.execute(text("update plano set obra_id = :ob, nivel_de_obra_id = :n where id = :p"), {"ob": str(otra_obra), "n": niveles["pb"], "p": plano})
    finally:
        await motor.dispose()


# ── La regla de altura ──────────────────────────────────────────────────────────────────────────────


async def test_un_muro_bajo_losa_toma_la_altura_libre_del_nivel_de_su_hoja(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    hoja_pb, hoja_pa, sin_nivel = await _plano(control, escenario, "PB"), await _plano(control, escenario, "PA"), await _plano(control, escenario, "Sin")
    for plano, nivel in ((hoja_pb, niveles["pb"]), (hoja_pa, niveles["pa"])):
        assert (await control.put(f"{API}/planos/{plano}/nivel", json={"nivel_de_obra_id": nivel})).status_code == 200
    assert await _altura(control, await _muro(control, sin_nivel)) == Decimal("3")  # sin nivel: la herramienta, como hasta hoy
    assert await _altura(control, await _muro(control, hoja_pb)) == Decimal("2.85")  # 3.00 - 0.15
    assert await _altura(control, await _muro(control, hoja_pa)) == Decimal("2.58")  # 2.70 - 0.12


async def test_el_nivel_manda_sobre_el_artefacto_bajo_losa_y_barda_y_pretil_toman_el_del_artefacto(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    hoja = await _plano(control, escenario)
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": niveles["pb"]})).status_code == 200
    interior = await _plantilla(control, "2.8", "interior")
    barda, pretil = await _plantilla(control, "2.2", "barda"), await _plantilla(control, "0.9", "pretil")
    for plantilla, esperada in ((interior, "2.85"), (barda, "2.2"), (pretil, "0.9")):
        muro = await _muro(control, hoja)
        elegido = await control.put(f"{API}/trazos/{muro}/muro/plantilla", json={"plantilla_id": plantilla})
        assert elegido.status_code == 200, elegido.text
        assert await _altura(control, muro) == Decimal(esperada), plantilla
    # Un muro de barda sin altura en el artefacto cae en la herramienta (3.00 m), nunca en el nivel.
    sin_altura = await _plantilla(control, None, "barda")
    muro = await _muro(control, hoja)
    await control.put(f"{API}/trazos/{muro}/muro/plantilla", json={"plantilla_id": sin_altura})
    assert await _altura(control, muro) == Decimal("3")
    # La altura explícita del trazo manda sobre todo.
    muro = await _muro(control, hoja)
    await control.put(f"{API}/trazos/{muro}/muro", json={"altura_m": "2.4", "caras": 2})
    assert await _altura(control, muro) == Decimal("2.4")


async def test_la_azotea_y_la_cimentacion_no_dan_altura_a_un_muro_y_sin_espesor_el_nivel_no_la_da(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    for clave in ("az", "cim"):
        hoja = await _plano(control, escenario, clave)
        assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": niveles[clave]})).status_code == 200
        assert await _altura(control, await _muro(control, hoja)) == Decimal("3")
    # Una planta con entrepiso pero sin espesor de losa: no se inventa un espesor.
    assert (await _poner(control, escenario, catalogo["pb"], tipo="planta", altura_entrepiso_m="3.00")).status_code == 200
    hoja = await _plano(control, escenario, "PB")
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": niveles["pb"]})).status_code == 200
    assert await _altura(control, await _muro(control, hoja)) == Decimal("3")


async def test_el_nivel_fijado_al_muro_pisa_al_de_la_hoja_y_lo_guardado_conserva_su_altura(escenario: Escenario, control: httpx.AsyncClient) -> None:
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    hoja = await _plano(control, escenario)
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": niveles["pb"]})).status_code == 200
    muro = await _muro(control, hoja)
    assert await _altura(control, muro) == Decimal("2.85")
    # Fijar el nivel del muro a otro (planta alta): gana sobre el de la hoja.
    ruta = f"{API}/trazos/{muro}/muro"
    assert (await control.put(f"{ruta}/contexto", json={"nivel_id": catalogo["pa"]})).status_code == 200
    assert await _altura(control, muro) == Decimal("2.58")
    # Q1: un muro fijado conserva su altura aunque cambien las cotas del nivel.
    assert (await control.put(ruta, json={"caras": 2})).status_code == 200
    assert Decimal((await control.get(ruta)).json()["altura_m"]) == Decimal("2.58")
    assert (await _poner(control, escenario, catalogo["pa"], tipo="planta", altura_entrepiso_m="4.20", espesor_losa_m="0.12")).status_code == 200
    assert await _altura(control, muro) == Decimal("2.58")
    nuevo = await _muro(control, hoja)
    assert (await control.put(f"{API}/trazos/{nuevo}/muro/contexto", json={"nivel_id": catalogo["pa"]})).status_code == 200
    assert await _altura(control, nuevo) == Decimal("4.08")  # lo que nace después sí toma las cotas nuevas


async def test_el_muro_nace_con_la_altura_del_nivel_en_su_conversion(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """La conversión nueva de un muro que mide por altura nace con la libre del nivel; sin nivel, con la de la herramienta (3.00 m)."""
    catalogo = await _catalogo(escenario)
    niveles = await _niveles_de_la_obra(control, escenario, catalogo)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    unidad, concepto = uuid.uuid4(), uuid.uuid4()
    try:
        async with motor.begin() as c:
            await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'm2', 'Metro cuadrado')"), {"i": str(unidad), "o": str(escenario.org_id)})
            await c.execute(text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, 'NIV-1', 'Aplanado', :u)"), {"i": str(concepto), "o": str(escenario.org_id), "u": str(unidad)})
            await c.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": str(concepto), "id": str(escenario.actividad_id)},
            )
    finally:
        await motor.dispose()
    con_nivel, sin_nivel = await _plano(control, escenario, "Con"), await _plano(control, escenario, "Sin")
    assert (await control.put(f"{API}/planos/{con_nivel}/nivel", json={"nivel_de_obra_id": niveles["pb"]})).status_code == 200
    altos = {}
    for nombre, plano in (("con", con_nivel), ("sin", sin_nivel)):
        r = await control.post(
            f"{API}/planos/{plano}/trazos",
            json={
                "version_plano": 1, "fuente": "pdf", "geometria_wkt": MURO, "grosor_m": "0.15", "alineacion": "centro",
                "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "area", "mide": "eje"}}],
            },
        )
        assert r.status_code == 201, r.text
        (feature,) = (await control.get(f"{API}/planos/{plano}/trazos")).json()["features"]
        (enlace,) = feature["properties"]["enlaces"]
        info = (await control.get(f"{API}/enlaces/{enlace['enlace_id']}/conversion")).json()
        altos[nombre] = Decimal(str(info["conversion"]["alt"]))
    assert altos == {"con": Decimal("2.85"), "sin": Decimal("3")}


# ── Lo trazado en la hoja hereda su nivel (menos tomas ambiguas) ────────────────────────────────────


async def test_lo_trazado_en_una_hoja_con_nivel_hereda_ese_nivel_y_deja_de_ser_ambiguo(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """El caso de la fase 0.4 (un castillo sin nivel cuyo concepto está en DOS niveles no se escribe en ninguno y avisa): con la hoja en su nivel, el castillo cae
    en la actividad de ese nivel, sin que nadie le fije el nivel a mano. El aviso de ambigüedad sigue existiendo para lo que no tiene hoja con nivel."""
    from tests.referencia import cantidades as ref

    org, obra = str(escenario.org_id), str(escenario.obra_id)
    unidad, madre, hab, n1, n2 = (str(uuid.uuid4()) for _ in range(5))
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'pza', 'Pieza')"), {"i": unidad, "o": org})
            await c.execute(text("insert into concepto (id, org_id, clave, descripcion) values (:i, :o, 'MAD-K9', 'Castillos')"), {"i": madre, "o": org})
            await c.execute(text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, 'HAB-K9', 'Habilitado K-9', :u)"), {"i": hab, "o": org, "u": unidad})
            await c.execute(
                text("insert into explosion (org_id, concepto_id, tipo_hijo, concepto_hijo_id, categoria, cantidad) values (:o, :p, 'concepto', :h, 'matriz', 1)"),
                {"o": org, "p": madre, "h": hab},
            )
            for ident, numero in ((n1, 1), (n2, 2)):
                await c.execute(
                    text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, :k, :k, :n, :n)"),
                    {"i": ident, "o": org, "k": f"NIV-{numero}", "n": numero},
                )
                await c.execute(
                    text(
                        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, cant_base, cant_programada, precio_unitario) "
                        "values (gen_random_uuid(), :o, :ob, :c, :n, 10, 10, 100)"
                    ),
                    {"o": org, "ob": obra, "c": madre, "n": ident},
                )
    finally:
        await motor.dispose()
    k9 = (await control.post(f"{API}/elementos-parametricos", json={"clave": "K-9", "nombre": "Castillo K-9", "tipo": "castillo"})).json()["id"]
    assert (await control.put(f"{API}/elementos-parametricos/{k9}/conceptos/{hab}", json={"unidad": "pza", "toma": {"acero": True}})).status_code == 204
    plano, trazos = await _plano_con_trazos(control, escenario)
    for t in (trazos["punto"], trazos["punto2"]):
        assert (await control.put(f"{API}/trazos/{t}/elemento-parametrico", json={"elemento_id": k9})).status_code == 204

    def piezas(observado: dict[str, Any]) -> dict[str, Any]:
        cantidades = {etiqueta.split(" | ")[1]: a["matrices"].get("HAB-K9", {}).get("cantidad") for etiqueta, a in observado["actividades"].items()}
        return {nivel: int(Decimal(cantidad)) if cantidad is not None else None for nivel, cantidad in cantidades.items()}

    async def avisos() -> dict[str, Any]:
        return {f["clave"]: f["aviso"] for f in (await control.get(f"{API}/planos/{plano}/elementos-parametricos/conceptos")).json()}

    # Sin nivel en la hoja: ambiguo, no se escribe en ninguna actividad y se avisa.
    assert set(piezas(await ref.observar(control, escenario)).values()) == {None}
    assert (await avisos())["HAB-K9"] is not None
    # La hoja en el nivel 1: los dos castillos caen en la actividad del nivel 1 y el aviso desaparece.
    nivel_de_obra = (await _poner(control, escenario, n1, tipo="planta", cota_piso_m="0", altura_entrepiso_m="3", espesor_losa_m="0.15")).json()["id"]
    assert (await control.put(f"{API}/planos/{plano}/nivel", json={"nivel_de_obra_id": nivel_de_obra})).status_code == 200
    assert piezas(await ref.observar(control, escenario)) == {"NIV-1": 2, "NIV-2": None}
    assert (await avisos())["HAB-K9"] is None
    # Un nivel fijado al trazo manda sobre el de la hoja: el segundo castillo se va al nivel 2.
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text("update trazo set muro_nivel_id = :n where id = :t"), {"n": n2, "t": trazos["punto2"]})
    finally:
        await motor.dispose()
    assert (await control.post(f"{API}/obras/{escenario.obra_id}/tomas/sincronizar")).status_code in (200, 204)
    assert piezas(await ref.observar(control, escenario)) == {"NIV-1": 1, "NIV-2": 1}
    # Quitar el nivel de la obra suelta la hoja y las tomas se rehacen: el castillo que seguía a la hoja vuelve a ser ambiguo.
    assert (await control.delete(f"{API}/obras/{escenario.obra_id}/niveles/{n1}")).status_code == 204
    assert piezas(await ref.observar(control, escenario)) == {"NIV-1": None, "NIV-2": 1}
    assert (await avisos())["HAB-K9"] is not None


async def test_la_azotea_se_recorre_sola_al_agregar_o_quitar_una_planta(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """La azotea es EXACTAMENTE la última planta + 1 y no se captura: el sistema la asigna y la recorre (fase 1.2)."""
    catalogo = await _catalogo(escenario)  # cim 0, pb 1, pa 2, az 3
    await _niveles_de_la_obra(control, escenario, catalogo)

    async def numeros() -> dict[str, int]:
        r = (await control.get(f"{API}/obras/{escenario.obra_id}/niveles")).json()
        return {n["clave"]: n["numero_de_nivel"] for n in r["niveles"]}

    assert (await numeros())["NIV-AZ"] == 3
    # Agregar una planta (3) recorre la azotea a 4.
    ids = {}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            ids["p3"] = str(uuid.uuid4())
            await c.execute(
                text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, 'NIV-P3', 'P3', 4, 3)"),
                {"i": ids["p3"], "o": str(escenario.org_id)},
            )
    finally:
        await motor.dispose()
    assert (await _poner(control, escenario, ids["p3"], tipo="planta")).status_code == 200
    n = await numeros()
    assert n["NIV-P3"] == 3 and n["NIV-AZ"] == 4
    # Quitar esa planta baja la azotea otra vez a 3.
    assert (await control.delete(f"{API}/obras/{escenario.obra_id}/niveles/{ids['p3']}")).status_code in (200, 204)
    assert (await numeros())["NIV-AZ"] == 3
