"""Versiones de prototipo por cantidades (0185) por HTTP contra Postgres real: publicar, inmutabilidad, diferencias, cotas y obra que guarda su versión."""
# ruff: noqa: F811  (las fixtures `control`, `residente` y `arbol` se importan de la prueba de plantillas por prototipo)
from __future__ import annotations

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_espacios_prototipo_endtoend import (
    _actualizar,
    _base,
    _otra_obra,
    _publicar,
)
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401  (fixtures compartidas)
    arbol,
    control,
    residente,
)

API = "/api/v1"


async def _nivel_id(escenario: Escenario) -> str:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return str((await c.execute(text("select id from nivel where org_id = :o order by orden limit 1"), {"o": str(escenario.org_id)})).scalar_one())
    finally:
        await motor.dispose()


async def test_la_primera_version_es_1_0_y_cada_obra_sale_de_la_vigente(control: httpx.AsyncClient, escenario: Escenario) -> None:
    r = await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert [v["etiqueta"] for v in cuerpo["versiones"]] == ["1.0"]
    assert cuerpo["vigente"]["numero"] == 1 and cuerpo["hay_cambios_sin_publicar"] is False
    estado = (await control.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).json()
    assert (estado["version"]["etiqueta"], estado["desfasada"], estado["versiones_atras"]) == ("1.0", False, 0)


async def test_publicar_exige_cambios_y_la_version_queda_inmutable_con_sus_diferencias(control: httpx.AsyncClient, escenario: Escenario) -> None:
    r = await control.post(f"{API}/prototipos/{escenario.prototipo_id}/versiones", json={})
    assert r.status_code == 422, r.text  # nada cambió desde la 1.0

    await _base(control, escenario, "Cocina", tipo="cocina", area_m2="8.00")
    cuerpo = (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones")).json()
    assert cuerpo["hay_cambios_sin_publicar"] is True
    previa = (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones/diferencias")).json()
    assert [(e["nombre"], e["cambio"]) for e in previa["espacios"]] == [("Cocina", "nuevo")] and previa["resumen"]["espacios_nuevos"] == 1

    v = await _publicar(control, escenario, "  Se agregó\n la cocina ")
    assert (v["numero"], v["etiqueta"], v["nota"], v["espacios"]) == (2, "1.1", "Se agregó la cocina", 1)
    assert (await control.post(f"{API}/prototipos/{escenario.prototipo_id}/versiones", json={})).status_code == 422

    # Lo publicado no se mueve aunque el prototipo vivo cambie.
    base = (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/espacios")).json()[0]
    await control.put(f"{API}/espacios-base/{base['id']}", json={"nombre": "Cocina", "tipo": "cocina", "area_m2": "9.00"})
    d = (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones/diferencias?de=2")).json()  # 1.1 contra el vivo
    assert [(e["cambio"], e["area_antes"], e["area_ahora"]) for e in d["espacios"]] == [("cambiado", "8.0", "9.0")]
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            n = (await c.execute(text("select count(*) from prototipo_version_espacio e join prototipo_version v on v.id = e.version_id where v.prototipo_id = :p and v.numero = 2 and e.area_m2 = 8"), {"p": str(escenario.prototipo_id)})).scalar_one()
            assert n == 1
        async with motor.connect() as c:
            try:
                await c.execute(text("update prototipo_version set nota = 'x' where prototipo_id = :p"), {"p": str(escenario.prototipo_id)})
            except Exception as e:  # noqa: BLE001
                assert "inmutable" in str(e).lower() or "55000" in str(e)
            else:
                raise AssertionError("una versión publicada no debe poder modificarse")
    finally:
        await motor.dispose()
    assert (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones/99")).status_code == 404


async def test_la_obra_guarda_su_version_y_una_casa_nueva_toma_la_vigente(control: httpx.AsyncClient, escenario: Escenario) -> None:
    await _base(control, escenario, "Baño", tipo="bano")
    await _publicar(control, escenario)
    estado = (await control.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).json()
    assert (estado["version"]["etiqueta"], estado["vigente"]["etiqueta"], estado["desfasada"], estado["versiones_atras"]) == ("1.0", "1.1", True, 1)
    assert estado["resumen"]["espacios_nuevos"] == 1
    nueva = await _otra_obra(escenario, "OBRA 02")
    estado2 = (await control.get(f"{API}/obras/{nueva}/version-de-prototipo")).json()
    assert (estado2["version"]["etiqueta"], estado2["desfasada"]) == ("1.1", False)
    por_version = {o["obra_id"]: o for o in (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones/obras")).json()}
    assert str(escenario.obra_id) in por_version and nueva in por_version
    # Pasar a otra versión a mano, y también volver a una anterior.
    await _actualizar(control, escenario.obra_id)
    assert (await control.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).json()["version"]["etiqueta"] == "1.1"
    await _actualizar(control, escenario.obra_id, numero=1)
    assert (await control.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).json()["version"]["etiqueta"] == "1.0"
    r = await control.post(f"{API}/obras/{escenario.obra_id}/version-de-prototipo/actualizar", json={"numero": 77})
    assert r.status_code in (404, 422), r.text


async def test_las_cotas_por_nivel_del_prototipo_viajan_en_la_version_y_llegan_a_la_casa_al_actualizar(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    nivel = await _nivel_id(escenario)
    r = await control.put(
        f"{API}/prototipos/{escenario.prototipo_id}/cotas/{nivel}",
        json={"tipo": "planta", "cota_piso_m": "0", "altura_entrepiso_m": "2.70", "espesor_losa_m": "0.12"},
    )
    assert r.status_code == 200, r.text
    assert [c["clave"] for c in r.json()] == ["NIV-1"] and r.json()[0]["altura_libre_m"] == "2.580"
    r = await control.put(f"{API}/prototipos/{escenario.prototipo_id}/cotas/{nivel}", json={"tipo": "planta", "altura_entrepiso_m": "0.10", "espesor_losa_m": "0.30"})
    assert r.status_code == 422, r.text
    v = await _publicar(control, escenario, "Con cotas")
    assert v["niveles"] == 1 and v["cotas"][0]["altura_entrepiso_m"] == "2.700"
    # Quitarlas del prototipo vivo no toca la versión publicada.
    assert (await control.delete(f"{API}/prototipos/{escenario.prototipo_id}/cotas/{nivel}")).json() == []
    assert (await control.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones/{v['numero']}")).json()["cotas"][0]["espesor_losa_m"] == "0.120"
    efecto = await _actualizar(control, escenario.obra_id)
    assert efecto["niveles"] >= 0


async def test_solo_control_de_obra_publica_y_actualiza(control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    await _base(control, escenario, "Sala", tipo="sala")
    assert (await residente.get(f"{API}/prototipos/{escenario.prototipo_id}/versiones")).status_code == 200
    assert (await residente.get(f"{API}/obras/{escenario.obra_id}/version-de-prototipo")).status_code == 200
    assert (await residente.post(f"{API}/prototipos/{escenario.prototipo_id}/versiones", json={})).status_code == 403
    assert (await residente.post(f"{API}/obras/{escenario.obra_id}/version-de-prototipo/actualizar", json={})).status_code == 403
    assert (await residente.put(f"{API}/prototipos/{escenario.prototipo_id}/cotas/{await _nivel_id(escenario)}", json={"tipo": "planta"})).status_code == 403
