"""El escenario «Nuevo»: se entra por el cuantificador y se crea la obra desde ahí (migración
0081; cerebro WORKFLOWS.md §8.9; D-571, D-574).

Por HTTP de punta a punta contra Postgres real:

 1. los catálogos base son los de 1 y de 2 plantas, formados de la estructura y los conceptos de
    un prototipo, **sin cantidades**;
 2. crear la obra y su catálogo es un solo acto (de un solo uso, con su número de plantas);
 3. en esa obra **lo medido es el siguiente presupuesto**, pero no lo mueve al medir: la parte se
    ACEPTA al enviarla a presupuesto, con su resumen de diferencias (fase 4.1); una parte asignada
    no se acepta (es control de cambio);
 4. en una obra con presupuesto de un prototipo compartido el cuantificador solo compara, y la
    primera aceptación que cambia algo le crea su árbol propio;
 5. solo Control crea la obra; otra organización no ve nada.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    )


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def prototipos_base(escenario: Escenario) -> AsyncIterator[dict[str, str]]:
    """Un prototipo de 1 planta y uno de 2, con estructura (etapa → concepto) y cantidades."""
    engine = create_async_engine(DATABASE_URL_ADMIN)
    org = str(escenario.org_id)
    ids: dict[str, str] = {}
    async with engine.begin() as conn:
        concepto = uuid.uuid4()
        await conn.execute(
            text("insert into concepto (id, org_id, clave, descripcion) values (:i, :o, 'CON-NU', 'Muro de block')"),
            {"i": str(concepto), "o": org},
        )
        await conn.execute(
            text(
                "insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente) "
                "values (:o, :c, 1, 100, 80, true)"
            ),
            {"o": org, "c": str(concepto)},
        )
        etapa = uuid.uuid4()
        await conn.execute(
            text(
                "insert into etapa_constructiva (id, org_id, clave, descripcion, orden) "
                "values (:i, :o, 'ECO-NU', 'Muros', 1)"
            ),
            {"i": str(etapa), "o": org},
        )
        for plantas, clave in ((1, "P1-NU"), (2, "P2-NU")):
            proto = uuid.uuid4()
            ids[f"p{plantas}"] = str(proto)
            await conn.execute(
                text(
                    "insert into prototipo (id, org_id, proyecto_id, clave, nombre, plantas) "
                    "values (:i, :o, :p, :c, :c, :n)"
                ),
                {"i": str(proto), "o": org, "p": str(escenario.proyecto_id), "c": clave, "n": plantas},
            )
            nodo_etapa = uuid.uuid4()
            await conn.execute(
                text(
                    "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, clave, etapa_id, orden) "
                    "values (:i, :o, :p, 'etapa', 'Muros', 'N-ETA', :e, 1)"
                ),
                {"i": str(nodo_etapa), "o": org, "p": str(proto), "e": str(etapa)},
            )
            await conn.execute(
                text(
                    "insert into prototipo_nodo (org_id, prototipo_id, parent_id, tipo, nombre, clave, "
                    "concepto_id, orden, cantidad, modo_cantidad) "
                    "values (:o, :p, :pa, 'concepto', 'Muro de block', 'CON-NU', :c, 1, 250, 'capturada')"
                ),
                {"o": org, "p": str(proto), "pa": str(nodo_etapa), "c": str(concepto)},
            )
    yield ids
    await engine.dispose()


async def _crear(control, escenario, clave="NUE-1", plantas=1):
    return await control.post(
        "/api/v1/obras/desde-catalogo-base",
        json={"cluster_id": str(escenario.cluster_id), "clave": clave, "plantas": plantas},
    )


async def test_los_catalogos_base_son_los_de_una_y_dos_plantas(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    r = await control.get("/api/v1/catalogos-base")
    assert r.status_code == 200, r.text
    por_plantas = {c["plantas"]: c for c in r.json()}
    assert set(por_plantas) == {1, 2}
    assert (por_plantas[1]["plazo_base_semanas"], por_plantas[2]["plazo_base_semanas"]) == (28, 30)
    assert por_plantas[1]["prototipo_clave"] == "P1-NU" and por_plantas[1]["disponible"] is True
    assert por_plantas[2]["prototipo_clave"] == "P2-NU" and por_plantas[2]["n_nodos"] == 2


async def test_crear_la_obra_forma_su_catalogo_sin_cantidades_y_de_un_solo_uso(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    r = await _crear(control, escenario, "NUE-A", plantas=2)
    assert r.status_code == 201, r.text
    nueva = r.json()
    assert (nueva["plantas"], nueva["plazo_base_semanas"], nueva["base_clave"], nueva["nodos"]) == (2, 30, "P2-NU", 2)

    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        proto = (
            await conn.execute(
                text("select plantas, de_una_obra, clave from prototipo where id = :i"),
                {"i": nueva["prototipo_id"]},
            )
        ).mappings().one()
        cantidades = (
            await conn.execute(
                text("select tipo::text, cantidad from prototipo_nodo where prototipo_id = :i order by tipo"),
                {"i": nueva["prototipo_id"]},
            )
        ).all()
        obra = (
            await conn.execute(
                text("select prototipo_id::text, plantas from obra where id = :i"), {"i": nueva["obra_id"]}
            )
        ).one()
        base = (
            await conn.execute(text("select cantidad from prototipo_nodo where prototipo_id = :i and tipo = 'concepto'"), {"i": prototipos_base["p2"]})
        ).scalar_one()
    await engine.dispose()
    assert (proto["plantas"], proto["de_una_obra"], proto["clave"]) == (2, True, "NUE-A")
    assert [float(c) for _, c in cantidades] == [0.0, 0.0]  # estructura y conceptos, sin cantidades
    assert obra == (nueva["prototipo_id"], 2)
    assert float(base) == 250.0  # el prototipo base no se tocó

    # Un catálogo de un solo uso no se ofrece como base de otra obra.
    r = await control.get("/api/v1/catalogos-base")
    assert {c["prototipo_clave"] for c in r.json()} == {"P1-NU", "P2-NU"}


async def test_lo_que_no_se_puede_formar_se_rechaza_con_su_motivo(
    escenario: Escenario, control: httpx.AsyncClient, prototipos_base: dict
) -> None:
    r = await control.post(
        "/api/v1/obras/desde-catalogo-base",
        json={"cluster_id": str(escenario.cluster_id), "clave": "NUE-X", "plantas": 3},
    )
    assert r.status_code == 422
    # Sin un prototipo de esa cantidad de plantas con estructura, no hay de dónde formar el catálogo.
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(text("delete from prototipo_nodo where prototipo_id = :i"), {"i": prototipos_base["p1"]})
    await engine.dispose()
    r = await _crear(control, escenario, "NUE-Y", plantas=1)
    assert r.status_code == 422 and "estructura" in r.text
    r = await control.post(
        "/api/v1/obras/desde-catalogo-base",
        json={"cluster_id": str(uuid.uuid4()), "clave": "NUE-Z", "plantas": 2},
    )
    assert r.status_code == 404


async def test_solo_control_crea_la_obra_y_otra_organizacion_no_ve_nada(
    escenario: Escenario,
    prototipos_base: dict,
    residente: httpx.AsyncClient,
    contexto_ajeno: ContextoSesion,
) -> None:
    assert (await _crear(residente, escenario, "NUE-R")).status_code == 403
    ajeno = ContextoSesion(org_id=contexto_ajeno.org_id, usuario_id=contexto_ajeno.usuario_id, rol="control_obra")
    async with _cliente(ajeno) as c:
        assert (await _crear(c, escenario, "NUE-O")).status_code == 404  # el cluster no es suyo
        assert all(not x["disponible"] for x in (await c.get("/api/v1/catalogos-base")).json())


async def _preparar_obra_nueva(control: httpx.AsyncClient, escenario: Escenario, clave: str) -> tuple[str, str, str]:
    nueva = (await _crear(control, escenario, clave, plantas=1)).json()
    obra_id = nueva["obra_id"]
    r = await control.post(f"/api/v1/obras/{obra_id}/generar", json={"modo_pago": "destajo"})
    assert r.status_code in (200, 201), r.text
    actividades = (await control.get(f"/api/v1/obras/{obra_id}/actividades")).json()
    assert len(actividades) == 1 and float(actividades[0]["cant_base"]) == 0.0
    clave_parte = (await control.get(f"/api/v1/obras/{obra_id}/partes")).json()["partes"][0]["clave"]
    return obra_id, actividades[0]["id"], clave_parte


async def _medir(control: httpx.AsyncClient, obra_id: str, actividad: str, cantidad: float) -> None:
    lado = cantidad**0.5
    plano = (await control.post(f"/api/v1/obras/{obra_id}/planos", json={"nombre": f"P{cantidad}", "archivo_url": "r2://p"})).json()
    r = await control.post(
        f"/api/v1/planos/{plano['id']}/trazos",
        json={
            "version_plano": 1,
            "geometria_wkt": f"POLYGON((0 0, {lado} 0, {lado} {lado}, 0 {lado}, 0 0))",
            "fuente": "pdf",
            "enlaces": [{"actividad_id": actividad, "medida": "area", "factor": "1"}],
        },
    )
    assert r.status_code == 201, r.text


async def _paso(control: httpx.AsyncClient, obra_id: str, accion: str, clave: str, **extra: object) -> httpx.Response:
    return await control.post(f"/api/v1/obras/{obra_id}/partes/transicion", json={"accion": accion, "claves": [clave], **extra})


async def _cant_base(control: httpx.AsyncClient, obra_id: str) -> float:
    return round(float((await control.get(f"/api/v1/obras/{obra_id}/actividades")).json()[0]["cant_base"]), 2)


async def _diferencias(control: httpx.AsyncClient, obra_id: str, clave: str) -> dict:
    [d] = (await control.get(f"/api/v1/obras/{obra_id}/partes/diferencias", params={"claves": [clave]})).json()
    return d


async def test_en_la_obra_nueva_lo_medido_no_mueve_el_presupuesto_hasta_aceptar_la_parte(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    obra_id, actividad, clave = await _preparar_obra_nueva(control, escenario, "NUE-M")

    await _medir(control, obra_id, actividad, 120.0)
    assert await _cant_base(control, obra_id) == 0.0  # medir NO mueve el presupuesto
    d = await _diferencias(control, obra_id, clave)
    assert (d["estado"], d["aceptable"], d["arbol_propio"], d["crearia_arbol_propio"]) == ("cuantificando", True, True, False)
    assert (d["n_suben"], d["n_bajan"]) == (1, 0)
    [linea] = d["lineas"]
    assert (float(linea["cant_antes"]), float(linea["cant_despues"]), linea["sentido"]) == (0.0, 120.0, "sube")

    # Aceptar es enviar la parte a presupuesto: lo medido pasa a ser la cantidad base y queda registrado.
    r = await _paso(control, obra_id, "enviar_a_presupuesto", clave, nota="Primera medición")
    assert r.status_code == 200, r.text
    [paso] = r.json()
    assert paso["aceptacion_id"] and paso["n_cambios"] == 1 and paso["arbol_propio_creado"] is False
    assert await _cant_base(control, obra_id) == 120.0
    assert (await _diferencias(control, obra_id, clave))["lineas"] == []  # ya no hay nada que aceptar

    # Medir más con la parte ya enviada no la devuelve ni mueve su presupuesto: queda por aceptar.
    for accion in ("autorizar", "validar"):
        assert (await _paso(control, obra_id, accion, clave)).status_code == 200
    await _medir(control, obra_id, actividad, 30.0)  # suma 30 a lo ya medido
    ver = (await control.get(f"/api/v1/obras/{obra_id}/partes")).json()["partes"][0]
    assert ver["estado"] == "autorizada"
    assert await _cant_base(control, obra_id) == 120.0
    d = await _diferencias(control, obra_id, clave)
    assert (d["aceptable"], float(d["lineas"][0]["cant_despues"])) == (False, 150.0) and "devuélvela" in d["motivo"]
    assert (await _paso(control, obra_id, "enviar_a_presupuesto", clave)).status_code == 409  # primero se devuelve

    assert (await _paso(control, obra_id, "devolver", clave, a="cuantificando")).status_code == 200
    assert (await _paso(control, obra_id, "enviar_a_presupuesto", clave)).status_code == 200
    assert await _cant_base(control, obra_id) == 150.0
    historial = (await control.get(f"/api/v1/obras/{obra_id}/partes/aceptaciones")).json()
    assert [(float(h["lineas"][0]["cant_antes"]), float(h["lineas"][0]["cant_despues"])) for h in historial] == [(120.0, 150.0), (0.0, 120.0)]
    assert historial[1]["nota"] == "Primera medición"

    # Asignada, la parte ya no se acepta: cambiarla es control de cambio.
    for accion in ("autorizar", "validar", "enviar_a_programa", "programar", "asignar"):
        assert (await _paso(control, obra_id, accion, clave)).status_code == 200
    await _medir(control, obra_id, actividad, 10.0)
    assert await _cant_base(control, obra_id) == 150.0
    d = await _diferencias(control, obra_id, clave)
    assert d["aceptable"] is False and "control de cambio" in d["motivo"]
    assert (await _paso(control, obra_id, "enviar_a_presupuesto", clave)).status_code == 409
    assert await _cant_base(control, obra_id) == 150.0


async def test_aceptar_una_parte_con_el_presupuesto_de_un_prototipo_compartido_crea_el_arbol_propio_en_la_primera_aceptacion(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    # Una obra «Nueva» ya nace con árbol propio: se vuelve a compartir el del prototipo base para ver el caso de «Comprobar».
    obra_id, actividad, clave = await _preparar_obra_nueva(control, escenario, "NUE-C")
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text("update obra set prototipo_id = :base where id = :o"), {"base": prototipos_base["p1"], "o": obra_id}
        )
        base = (await conn.execute(text("select clave from prototipo where id = :p"), {"p": prototipos_base["p1"]})).scalar_one()
    await engine.dispose()

    await _medir(control, obra_id, actividad, 60.0)
    assert await _cant_base(control, obra_id) == 0.0
    d = await _diferencias(control, obra_id, clave)
    assert (d["arbol_propio"], d["crearia_arbol_propio"], d["n_suben"]) == (False, True, 1)

    r = await _paso(control, obra_id, "enviar_a_presupuesto", clave)
    assert r.status_code == 200, r.text
    assert r.json()[0]["arbol_propio_creado"] is True
    assert await _cant_base(control, obra_id) == 60.0
    assert (await _diferencias(control, obra_id, clave))["arbol_propio"] is True
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        propio = (
            await conn.execute(
                text("select p.de_una_obra, p.id::text, o.prototipo_origen_id::text from obra o join prototipo p on p.id = o.prototipo_id where o.id = :o"),
                {"o": obra_id},
            )
        ).one()
        de = (await conn.execute(text("select arbol_clonado_de::text from parte_aceptacion where obra_id = :o"), {"o": obra_id})).scalar_one()
        intacto = (await conn.execute(text("select clave from prototipo where id = :p"), {"p": prototipos_base["p1"]})).scalar_one()
    await engine.dispose()
    assert propio[0] is True and propio[1] != str(prototipos_base["p1"])
    assert de == str(prototipos_base["p1"]) and intacto == base  # el prototipo compartido no se tocó


async def test_con_el_arbol_compartido_la_desviacion_con_umbral_al_medir_se_conserva(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    obra_id, actividad, clave = await _preparar_obra_nueva(control, escenario, "NUE-D")
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(text("update obra set prototipo_id = :base where id = :o"), {"base": prototipos_base["p1"], "o": obra_id})
        await conn.execute(
            text("update actividad set cant_base = 100, precio_unitario = 10 where id = :a"), {"a": actividad}
        )
    await engine.dispose()
    await _medir(control, obra_id, actividad, 200.0)
    desviaciones = (await control.get(f"/api/v1/obras/{obra_id}/desviaciones")).json()
    assert len(desviaciones) == 1  # el excedente sobre el umbral se propone igual que antes, además del resumen
    assert await _cant_base(control, obra_id) == 100.0
    d = await _diferencias(control, obra_id, clave)
    assert (float(d["importe_antes"]), float(d["importe_despues"]), float(d["delta_importe"])) == (1000.0, 2000.0, 1000.0)


async def test_medir_una_parte_programada_no_la_devuelve_pero_aceptar_lo_medido_si_deja_el_programa_por_revisar_y_avisa(
    escenario: Escenario,
    prototipos_base: dict,
    control: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from obractrl.application.puertos.notificaciones import Correo
    from obractrl.infrastructure.notificaciones.expo import ClienteExpoPush
    from obractrl.infrastructure.notificaciones.resend import ClienteResend

    enviados: list[Correo] = []

    async def capturar(self, correo):  # type: ignore[no-untyped-def]
        enviados.append(correo)
        return True

    async def sin_push(self, aviso) -> int:  # type: ignore[no-untyped-def]
        return 0

    monkeypatch.setattr(ClienteResend, "enviar", capturar)
    monkeypatch.setattr(ClienteExpoPush, "enviar", sin_push)

    nueva = (await _crear(control, escenario, "NUE-AV", plantas=1)).json()
    obra_id = nueva["obra_id"]
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:  # a quien lleva el programa se le avisa
        await conn.execute(
            text("update obra set residente_id = :r where id = :o"),
            {"r": str(escenario.residente_id), "o": obra_id},
        )
    await engine.dispose()
    await control.post(f"/api/v1/obras/{obra_id}/generar", json={"modo_pago": "destajo"})
    actividad = (await control.get(f"/api/v1/obras/{obra_id}/actividades")).json()[0]["id"]
    clave = (await control.get(f"/api/v1/obras/{obra_id}/partes")).json()["partes"][0]["clave"]

    await _medir(control, obra_id, actividad, 100.0)
    for accion in ("enviar_a_presupuesto", "autorizar", "validar", "enviar_a_programa", "programar"):
        assert (await _paso(control, obra_id, accion, clave)).status_code == 200
    enviados.clear()

    await _medir(control, obra_id, actividad, 25.0)  # suma otra medida: queda por aceptar, el presupuesto y el programa siguen igual
    ver = (await control.get(f"/api/v1/obras/{obra_id}/partes")).json()["partes"][0]
    assert (ver["estado"], ver["programa_por_revisar"]) == ("programada", False)
    assert not [c for c in enviados if c.etiquetas == {"tipo": "programa_por_revisar"}]

    # Para aceptarlo se devuelve la parte: ahí el programa queda por revisar y se avisa a quien lo lleva.
    assert (await _paso(control, obra_id, "devolver", clave, a="cuantificando")).status_code == 200
    ver = (await control.get(f"/api/v1/obras/{obra_id}/partes")).json()["partes"][0]
    assert (ver["estado"], ver["programa_por_revisar"]) == ("cuantificando", True)
    [aviso] = [c for c in enviados if c.etiquetas == {"tipo": "programa_por_revisar"}]
    assert aviso.para  # a quien lleva el programa, no a quien midió
    assert (await _paso(control, obra_id, "enviar_a_presupuesto", clave)).status_code == 200
    assert await _cant_base(control, obra_id) == 125.0


async def test_el_arbol_propio_se_clona_de_la_version_que_la_obra_tomo_y_no_del_prototipo_vivo(
    escenario: Escenario, prototipos_base: dict, control: httpx.AsyncClient
) -> None:
    """Fase 4.2 sobre la 4.1: una casa no hereda lo que el prototipo cambie después; al crearle su árbol propio sale de SU versión."""
    obra = str(uuid.uuid4())
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text("insert into obra (id, org_id, cluster_id, prototipo_id, clave) values (:i, :o, :c, :p, 'VER-1')"),
            {"i": obra, "o": str(escenario.org_id), "c": str(escenario.cluster_id), "p": prototipos_base["p1"]},
        )
        version = (await conn.execute(text("select prototipo_version_id::text from obra where id = :o"), {"o": obra})).scalar_one()
        assert version is not None
        # El prototipo vivo cambia después de que la casa tomó su versión.
        await conn.execute(text("update prototipo_nodo set cantidad = 999 where prototipo_id = :p and tipo = 'concepto'"), {"p": prototipos_base["p1"]})
    await engine.dispose()

    r = await control.post(f"/api/v1/obras/{obra}/arbol/propio")
    assert r.status_code in (200, 201), r.text
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        propio = (await conn.execute(text("select prototipo_id::text, prototipo_version_id::text from obra where id = :o"), {"o": obra})).one()
        cantidades = (
            await conn.execute(text("select cantidad from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'"), {"p": propio[0]})
        ).scalars().all()
        vivo = (
            await conn.execute(text("select cantidad from prototipo_nodo where prototipo_id = :p and tipo = 'concepto'"), {"p": prototipos_base["p1"]})
        ).scalars().all()
    await engine.dispose()
    assert [float(c) for c in cantidades] == [250.0]  # lo de la versión
    assert [float(c) for c in vivo] == [999.0]  # el vivo siguió su camino
    assert propio[1] == version  # la obra conserva de qué versión salió
