"""Cohorte comprobada y tasa con dispersión, por HTTP contra Postgres real
(skill `erp-parametrico` §5.7, reglas 8, 9 y 12; errores nº 8 y nº 10).

Lo que se prueba y no en `tests/domain/test_ensamble.py`: que la cohorte
declarada se hace cumplir al generar, que la tasa se mide sobre el presupuesto
**vigente** de cada prototipo con **su** divisor, y que lo publicado lleva su
dispersión y su evidencia —o no se publica—.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.adapters.repos.conceptos_sql import RepositorioConceptosSQL
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

CIM = "CIM-01"
DESPLANTE = "DESPLANTE"


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    )


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as cliente:
        yield cliente


async def _admin(sql: str, **params: object) -> list[tuple]:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            resultado = await conn.execute(text(sql), params)
            return list(resultado.all()) if resultado.returns_rows else []
    finally:
        await engine.dispose()


async def _concepto(contexto: ContextoSesion, clave: str) -> uuid.UUID:
    async with sesion_con_rls(contexto) as sesion:
        conceptos = RepositorioConceptosSQL(sesion)
        concepto_id = await conceptos.crear(
            {"tipo": "concepto", "clave": clave, "descripcion": f"Concepto {clave}"}
        )
        await conceptos.publicar_version_cpu(
            concepto_id,
            version=1,
            precio_unitario=Decimal("100.00"),
            precio_destajo=Decimal("40.00"),
            variante=None,
            retirar=[],
        )
        await sesion.commit()
    return concepto_id


async def _prototipo(escenario: Escenario, clave: str) -> uuid.UUID:
    prototipo_id = uuid.uuid4()
    await _admin(
        "insert into prototipo (id, org_id, proyecto_id, clave, nombre) "
        "values (:id, :org, :proyecto, :clave, :clave)",
        id=str(prototipo_id),
        org=str(escenario.org_id),
        proyecto=str(escenario.proyecto_id),
        clave=clave,
    )
    return prototipo_id


async def _presupuesto(
    escenario: Escenario,
    prototipo_id: uuid.UUID,
    partidas: dict[uuid.UUID, tuple[str, str, str | None]],
    *,
    vigente: bool = True,
) -> uuid.UUID:
    """Un presupuesto del prototipo. `partidas`: concepto_id → (cantidad,
    precio_unitario, modo_cantidad). Sin modo, la partida no cuelga de ningún
    nodo: es de origen desconocido."""
    presupuesto_id = uuid.uuid4()
    await _admin(
        "insert into presupuesto (id, org_id, prototipo_id, version, vigente, monto_total) "
        "values (:id, :org, :proto, 1, :vigente, 0)",
        id=str(presupuesto_id),
        org=str(escenario.org_id),
        proto=str(prototipo_id),
        vigente=vigente,
    )
    for concepto_id, (cantidad, precio, modo) in partidas.items():
        nodo_id = None
        if modo is not None:
            nodo_id = uuid.uuid4()
            await _admin(
                "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre, "
                "concepto_id, cantidad, modo_cantidad) "
                "values (:n, :org, :proto, 'concepto', 'Nodo', :c, :q, :m)",
                n=str(nodo_id),
                org=str(escenario.org_id),
                proto=str(prototipo_id),
                c=str(concepto_id),
                q=cantidad,
                m=modo,
            )
        await _admin(
            "insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, "
            "prototipo_nodo_id, cantidad, precio_unitario, importe) "
            "values (:org, :p, :c, :n, :q, :pu, :importe)",
            org=str(escenario.org_id),
            p=str(presupuesto_id),
            c=str(concepto_id),
            n=str(nodo_id) if nodo_id else None,
            q=Decimal(cantidad),
            pu=Decimal(precio),
            importe=Decimal(cantidad) * Decimal(precio),
        )
    return presupuesto_id


class Mundo:
    """Un ensamble CIMENTACION (CIM-01, divisor DESPLANTE) y tres prototipos
    con su presupuesto: CAS-1 y CAS-2 medidos, CAS-3 capturado."""

    cim: uuid.UUID
    desplante: uuid.UUID
    ensamble_id: str
    prototipos: dict[str, uuid.UUID]


async def _mundo(
    escenario: Escenario, contexto: ContextoSesion, control: httpx.AsyncClient
) -> Mundo:
    m = Mundo()
    m.cim = await _concepto(contexto, CIM)
    m.desplante = await _concepto(contexto, DESPLANTE)
    m.prototipos = {"CAS-1": escenario.prototipo_id}
    m.prototipos["CAS-2"] = await _prototipo(escenario, "CAS-2")
    m.prototipos["CAS-3"] = await _prototipo(escenario, "CAS-3")

    # costo CIM-01 / desplante: CAS-1 = 1000/10 = 100, CAS-2 = 1100/10 = 110
    await _presupuesto(
        escenario,
        m.prototipos["CAS-1"],
        {m.cim: ("10", "100", "medida"), m.desplante: ("10", "0", "medida")},
    )
    await _presupuesto(
        escenario,
        m.prototipos["CAS-2"],
        {m.cim: ("10", "110", "cargada"), m.desplante: ("10", "0", "medida")},
    )
    # CAS-3 tiene el costo más lejano (150) y es una cantidad capturada a mano.
    await _presupuesto(
        escenario,
        m.prototipos["CAS-3"],
        {m.cim: ("10", "150", "capturada"), m.desplante: ("10", "0", "medida")},
    )

    creado = await control.post(
        "/api/v1/ensambles",
        json={
            "clave": "CIMENTACION",
            "nombre": "Cimentación",
            "renglones": [
                {"cantidad": "1", "origen": "heredada_concepto", "clave_concepto": CIM}
            ],
            "divisor_concepto_clave": DESPLANTE,
            "divisor_nombre": "Desplante (m²)",
        },
    )
    assert creado.status_code == 201, creado.text
    m.ensamble_id = creado.json()["id"]
    return m


async def _declarar(control: httpx.AsyncClient, m: Mundo, *claves: str) -> httpx.Response:
    return await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/cohorte",
        json={"prototipo_ids": [str(m.prototipos[c]) for c in claves]},
    )


async def _propuesta(
    control: httpx.AsyncClient, m: Mundo, *modos: str
) -> httpx.Response:
    return await control.get(
        f"/api/v1/ensambles/{m.ensamble_id}/tasa/propuesta",
        params={"modos": list(modos)} if modos else None,
    )


# ---------------------------------------------------------------- cohorte


async def test_declarar_y_retirar_de_la_cohorte(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)

    declarada = await _declarar(control, m, "CAS-1", "CAS-2")
    assert declarada.status_code == 200, declarada.text
    assert sorted(i["prototipo_clave"] for i in declarada.json()) == ["CAS-1", "CAS-2"]

    # Idempotente: volver a declarar no duplica ni falla.
    otra_vez = await _declarar(control, m, "CAS-2")
    assert sorted(i["prototipo_clave"] for i in otra_vez.json()) == ["CAS-1", "CAS-2"]

    retirada = await control.delete(
        f"/api/v1/ensambles/{m.ensamble_id}/cohorte/{m.prototipos['CAS-1']}"
    )
    assert retirada.status_code == 200, retirada.text
    assert [i["prototipo_clave"] for i in retirada.json()] == ["CAS-2"]

    # Idempotente también al retirar a quien ya no está.
    de_nuevo = await control.delete(
        f"/api/v1/ensambles/{m.ensamble_id}/cohorte/{m.prototipos['CAS-1']}"
    )
    assert de_nuevo.status_code == 200
    assert [i["prototipo_clave"] for i in de_nuevo.json()] == ["CAS-2"]


async def test_declarar_un_prototipo_inexistente_no_deja_la_cohorte_a_medias(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)

    respuesta = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/cohorte",
        json={"prototipo_ids": [str(m.prototipos["CAS-1"]), str(uuid.uuid4())]},
    )

    assert respuesta.status_code == 404
    assert (await control.get(f"/api/v1/ensambles/{m.ensamble_id}/cohorte")).json() == []


async def test_declarar_en_un_ensamble_inexistente_es_404(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    respuesta = await control.post(
        f"/api/v1/ensambles/{uuid.uuid4()}/cohorte",
        json={"prototipo_ids": [str(m.prototipos["CAS-1"])]},
    )
    assert respuesta.status_code == 404


async def test_la_cohorte_vacia_no_se_acepta(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    respuesta = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/cohorte", json={"prototipo_ids": []}
    )
    assert respuesta.status_code == 422


def _cuerpo_generar(m: Mundo, presupuesto_id: uuid.UUID, clave: str, **extra: object) -> dict:
    return {
        "presupuesto_id": str(presupuesto_id),
        "prototipo_id": str(m.prototipos[clave]),
        "factor": "10",
        "nombre": "Cimentación",
        **extra,
    }


async def _presupuesto_vigente(clave: str, m: Mundo) -> uuid.UUID:
    [(presupuesto_id,)] = await _admin(
        "select id from presupuesto where prototipo_id = :p and vigente",
        p=str(m.prototipos[clave]),
    )
    return presupuesto_id


async def test_generar_fuera_de_la_cohorte_es_409_con_las_dos_salidas(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1")
    presupuesto = await _presupuesto_vigente("CAS-2", m)

    respuesta = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/generar", json=_cuerpo_generar(m, presupuesto, "CAS-2")
    )

    assert respuesta.status_code == 409, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["type"].endswith("fuera-de-la-cohorte")
    assert (cuerpo["ensamble_clave"], cuerpo["prototipo_clave"]) == ("CIMENTACION", "CAS-2")
    assert cuerpo["prototipo_id"] == str(m.prototipos["CAS-2"])
    # El mensaje nombra las dos salidas: declararlo, o confirmar a propósito.
    assert "decláralo" in cuerpo["detail"] and "confírmalo" in cuerpo["detail"]
    # Y no escribió nada.
    assert (await control.get(f"/api/v1/ensambles/{m.ensamble_id}/instancias")).json() == []


async def test_generar_fuera_de_la_cohorte_confirmandolo_marca_la_instancia(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1")
    presupuesto = await _presupuesto_vigente("CAS-2", m)

    respuesta = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/generar",
        json=_cuerpo_generar(m, presupuesto, "CAS-2", fuera_de_cohorte=True),
    )

    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["fuera_de_cohorte"] is True
    [instancia] = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}/instancias")).json()
    assert instancia["prototipo_clave"] == "CAS-2"
    assert instancia["fuera_de_cohorte"] is True


async def test_dentro_de_la_cohorte_no_pide_confirmacion(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1")
    presupuesto = await _presupuesto_vigente("CAS-1", m)

    respuesta = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/generar", json=_cuerpo_generar(m, presupuesto, "CAS-1")
    )

    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["fuera_de_cohorte"] is False
    [instancia] = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}/instancias")).json()
    assert instancia["fuera_de_cohorte"] is False


async def test_retirar_de_la_cohorte_marca_la_instancia_ya_generada_sin_tocarla(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1")
    presupuesto = await _presupuesto_vigente("CAS-1", m)
    await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/generar", json=_cuerpo_generar(m, presupuesto, "CAS-1")
    )
    partidas_antes = await _admin(
        "select count(*) from partida_presupuesto where presupuesto_id = :p", p=str(presupuesto)
    )

    await control.delete(f"/api/v1/ensambles/{m.ensamble_id}/cohorte/{m.prototipos['CAS-1']}")

    [instancia] = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}/instancias")).json()
    assert instancia["fuera_de_cohorte"] is True
    assert partidas_antes == await _admin(
        "select count(*) from partida_presupuesto where presupuesto_id = :p", p=str(presupuesto)
    )


async def test_regenerar_tambien_exige_la_cohorte(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1")
    presupuesto = await _presupuesto_vigente("CAS-1", m)
    primera = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/generar", json=_cuerpo_generar(m, presupuesto, "CAS-1")
    )
    await control.delete(f"/api/v1/ensambles/{m.ensamble_id}/cohorte/{m.prototipos['CAS-1']}")

    de_nuevo = await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/generar",
        json=_cuerpo_generar(
            m, presupuesto, "CAS-1", prototipo_nodo_id=primera.json()["prototipo_nodo_id"]
        ),
    )

    assert de_nuevo.status_code == 409
    assert de_nuevo.json()["type"].endswith("fuera-de-la-cohorte")


async def test_solo_control_de_obra_declara_la_cohorte(
    escenario: Escenario,
    contexto_control: ContextoSesion,
    contexto_super_intendente: ContextoSesion,
    control: httpx.AsyncClient,
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    async with _cliente(contexto_super_intendente) as lector:
        assert (
            await lector.post(
                f"/api/v1/ensambles/{m.ensamble_id}/cohorte",
                json={"prototipo_ids": [str(m.prototipos["CAS-1"])]},
            )
        ).status_code == 403
        assert (
            await lector.delete(
                f"/api/v1/ensambles/{m.ensamble_id}/cohorte/{m.prototipos['CAS-1']}"
            )
        ).status_code == 403


# ------------------------------------------------------------------- tasa


async def test_la_propuesta_mide_sobre_los_prototipos_con_evidencia_y_no_escribe(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2", "CAS-3")

    respuesta = await _propuesta(control, m)

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    # Por defecto cuentan medida y cargada: CAS-3 (capturada) queda fuera, dicho.
    assert cuerpo["modos_aceptados"] == ["cargada", "medida"]
    assert cuerpo["cohorte_declarada"] == 3
    assert [u["prototipo_clave"] for u in cuerpo["usadas"]] == ["CAS-1", "CAS-2"]
    assert [Decimal(u["razon"]) for u in cuerpo["usadas"]] == [Decimal(100), Decimal(110)]
    [descartada] = cuerpo["descartadas"]
    assert (descartada["prototipo_clave"], descartada["motivo"]) == (
        "CAS-3",
        "cantidad_sin_evidencia",
    )
    calculada = cuerpo["calculada"]
    assert Decimal(calculada["tasa"]) == Decimal(105)
    assert calculada["n"] == 2
    # CV poblacional de {100, 110}: 5 / 105 ≈ 4.76 %.
    assert round(Decimal(calculada["dispersion"]), 2) == Decimal("4.76")

    # Proponer no publica nada.
    ensamble = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()
    assert ensamble["tasa"] is None and ensamble["tasa_n"] is None


async def test_capturada_solo_cuenta_si_se_acepta_a_sabiendas(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2", "CAS-3")

    cuerpo = (await _propuesta(control, m, "medida", "cargada", "capturada")).json()

    assert [u["prototipo_clave"] for u in cuerpo["usadas"]] == ["CAS-1", "CAS-2", "CAS-3"]
    assert cuerpo["descartadas"] == []
    assert cuerpo["calculada"]["n"] == 3
    # Con la capturada la dispersión sube: el dato más lejano ya cuenta.
    assert Decimal(cuerpo["calculada"]["dispersion"]) > Decimal("4.76")


@pytest.mark.parametrize("modo", ["heredada", "estimada"])
async def test_heredada_y_estimada_nunca_son_evidencia(
    escenario: Escenario,
    contexto_control: ContextoSesion,
    control: httpx.AsyncClient,
    modo: str,
) -> None:
    """Una cantidad que sale del mismo ensamble no puede validar al ensamble:
    la tasa se confirmaría a sí misma."""
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2")

    respuesta = await _propuesta(control, m, "medida", modo)

    assert respuesta.status_code == 422, respuesta.text
    assert "circular" in respuesta.text


async def test_un_origen_inexistente_se_rechaza(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    assert (await _propuesta(control, m, "inventada")).status_code == 422


async def test_publicar_guarda_tasa_dispersion_n_y_evidencia_juntas(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2", "CAS-3")

    publicada = await control.post(f"/api/v1/ensambles/{m.ensamble_id}/tasa", json={})

    assert publicada.status_code == 200, publicada.text
    assert Decimal(publicada.json()["calculada"]["tasa"]) == Decimal(105)
    ensamble = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()
    assert Decimal(ensamble["tasa"]) == Decimal(105)
    assert round(Decimal(ensamble["dispersion"]), 2) == Decimal("4.76")
    assert ensamble["tasa_n"] == 2
    assert ensamble["tasa_modos"] == ["cargada", "medida"]
    assert ensamble["tasa_prototipos"] == ["CAS-1", "CAS-2"]
    assert ensamble["tasa_calculada_en"] is not None
    assert ensamble["tasa_desactualizada"] is False

    # La evidencia completa quedó en la base, con lo descartado y por qué.
    [(evidencia,)] = await _admin(
        "select tasa_evidencia from ensamble where id = :id", id=m.ensamble_id
    )
    if isinstance(evidencia, str):
        evidencia = json.loads(evidencia)
    assert sorted(evidencia["cohorte"]) == ["CAS-1", "CAS-2", "CAS-3"]
    assert [d["prototipo"] for d in evidencia["descartadas"]] == ["CAS-3"]
    assert len(evidencia["observaciones"]) == 2


async def test_publicar_con_capturada_deja_escrito_que_se_acepto(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2", "CAS-3")

    await control.post(
        f"/api/v1/ensambles/{m.ensamble_id}/tasa",
        json={"modos_aceptados": ["medida", "cargada", "capturada"]},
    )

    ensamble = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()
    assert ensamble["tasa_modos"] == ["capturada", "cargada", "medida"]
    assert ensamble["tasa_n"] == 3


async def test_con_menos_de_dos_prototipos_no_se_publica(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    """Con un solo prototipo la dispersión no es 0 %: es indefinida (regla 9)."""
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-3")  # CAS-3 es capturada: queda fuera

    respuesta = await control.post(f"/api/v1/ensambles/{m.ensamble_id}/tasa", json={})

    assert respuesta.status_code == 409, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["type"].endswith("tasa-no-publicable")
    assert (cuerpo["usables"], cuerpo["descartadas"], cuerpo["declarados"]) == (1, 1, 2)
    ensamble = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()
    assert ensamble["tasa"] is None


async def test_la_propuesta_con_un_solo_prototipo_no_inventa_una_tasa(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1")

    cuerpo = (await _propuesta(control, m)).json()

    assert cuerpo["calculada"] is None
    assert [u["prototipo_clave"] for u in cuerpo["usadas"]] == ["CAS-1"]


async def test_un_prototipo_sin_presupuesto_vigente_se_descarta_diciendolo(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    sin = await _prototipo(escenario, "CAS-4")
    m.prototipos["CAS-4"] = sin
    # Tiene un presupuesto, pero no es el vigente: no cuenta.
    await _presupuesto(
        escenario, sin, {m.cim: ("10", "100", "medida"), m.desplante: ("10", "0", "medida")},
        vigente=False,
    )
    await _declarar(control, m, "CAS-1", "CAS-2", "CAS-4")

    cuerpo = (await _propuesta(control, m)).json()

    [descartada] = cuerpo["descartadas"]
    assert (descartada["prototipo_clave"], descartada["motivo"]) == (
        "CAS-4",
        "sin_presupuesto",
    )
    assert cuerpo["calculada"]["n"] == 2


async def test_sin_divisor_declarado_es_409(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    await _concepto(contexto_control, CIM)
    creado = await control.post(
        "/api/v1/ensambles",
        json={
            "clave": "SIN-DIVISOR",
            "nombre": "Sin divisor",
            "renglones": [{"cantidad": "1", "origen": "manual", "clave_concepto": CIM}],
        },
    )
    ensamble_id = creado.json()["id"]

    propuesta = await control.get(f"/api/v1/ensambles/{ensamble_id}/tasa/propuesta")
    publicar = await control.post(f"/api/v1/ensambles/{ensamble_id}/tasa", json={})

    assert propuesta.status_code == 409 and publicar.status_code == 409
    assert propuesta.json()["type"].endswith("ensamble-sin-divisor")


async def test_la_tasa_queda_desactualizada_si_cambia_la_cohorte(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2")
    await control.post(f"/api/v1/ensambles/{m.ensamble_id}/tasa", json={})
    assert (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()[
        "tasa_desactualizada"
    ] is False

    await _declarar(control, m, "CAS-3")

    ensamble = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()
    assert ensamble["tasa_desactualizada"] is True
    # Y la tasa publicada sigue siendo la que era: avisar no la reescribe.
    assert Decimal(ensamble["tasa"]) == Decimal(105)


async def test_sin_tasa_publicada_no_hay_desactualizada(
    escenario: Escenario, contexto_control: ContextoSesion, control: httpx.AsyncClient
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    ensamble = (await control.get(f"/api/v1/ensambles/{m.ensamble_id}")).json()
    assert ensamble["tasa_desactualizada"] is None
    assert ensamble["tasa_modos"] == [] and ensamble["tasa_prototipos"] == []


async def test_el_super_intendente_ve_la_propuesta_pero_no_publica(
    escenario: Escenario,
    contexto_control: ContextoSesion,
    contexto_super_intendente: ContextoSesion,
    control: httpx.AsyncClient,
) -> None:
    m = await _mundo(escenario, contexto_control, control)
    await _declarar(control, m, "CAS-1", "CAS-2")
    async with _cliente(contexto_super_intendente) as lector:
        assert (
            await lector.get(f"/api/v1/ensambles/{m.ensamble_id}/tasa/propuesta")
        ).status_code == 200
        assert (
            await lector.post(f"/api/v1/ensambles/{m.ensamble_id}/tasa", json={})
        ).status_code == 403
