"""Resolver lo que Generación dejó pendiente, contra Postgres real (skill
`erp-parametrico` §6, regla 11: "nunca arrasar ni respetar en silencio").

Generación nunca escribe sola un DESVINCULADO, un CONFLICTO ni una SOBRA. Esto
prueba lo que se puede hacer **después**, cuando el usuario ya decidió:

  * `usar_ensamble` pone en la partida lo que pide la receta de hoy y avanza su
    snapshot — pero solo si la partida sigue valiendo lo que el usuario vio.
  * `dejar_aparte` suelta el nodo de la instancia y no toca su partida.
  * No existe una acción que saque algo del presupuesto.
  * Un lote se aplica entero o no se aplica nada.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.adapters.repos.conceptos_sql import RepositorioConceptosSQL
from obractrl.adapters.repos.ensambles_sql import RepositorioEnsamblesSQL
from obractrl.adapters.repos.generacion_ensamble_sql import (
    RepositorioGeneracionDePresupuestoSQL,
)
from obractrl.adapters.repos.prototipos_sql import RepositorioPrototiposSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.application.casos_uso.gestionar_ensamble import (
    ComandoExtraerEnsamble,
    ComandoGenerarDesdeEnsamble,
    ComandoResolverPendientes,
    DecisionDeRenglon,
    DecisionNoAplicable,
    EnsambleNoCoincideConInstancia,
    ExtraerEnsamble,
    GenerarDesdeEnsamble,
    InstanciaNoEncontrada,
    PartidaCambioDesdeQueSeVio,
    ResolverPendientesDeGeneracion,
)
from obractrl.domain.catalogos.apu import ErrorDeAPU
from obractrl.domain.catalogos.ensamble import (
    AccionResolucion,
    EstadoRenglonGenerado,
    RenglonEnsamble,
    ValorPartida,
)
from obractrl.domain.shared.diccionario import OrigenCantidadEnsamble
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

USAR = AccionResolucion.USAR_ENSAMBLE
APARTE = AccionResolucion.DEJAR_APARTE


async def _admin(sql: str, **params: object) -> list[tuple]:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            resultado = await conn.execute(text(sql), params)
            return list(resultado.all()) if resultado.returns_rows else []
    finally:
        await engine.dispose()


async def _crear_presupuesto(escenario: Escenario) -> uuid.UUID:
    presupuesto_id = uuid.uuid4()
    await _admin(
        "insert into presupuesto (id, org_id, prototipo_id, version, vigente, monto_total) "
        "values (:id, :org, :proto, 1, true, 0)",
        id=str(presupuesto_id),
        org=str(escenario.org_id),
        proto=str(escenario.prototipo_id),
    )
    return presupuesto_id


def _generar(sesion: AsyncSession) -> GenerarDesdeEnsamble:
    return GenerarDesdeEnsamble(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        generacion=RepositorioGeneracionDePresupuestoSQL(sesion),
        prototipos=RepositorioPrototiposSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def _resolver(sesion: AsyncSession) -> ResolverPendientesDeGeneracion:
    return ResolverPendientesDeGeneracion(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        generacion=RepositorioGeneracionDePresupuestoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


async def _concepto(sesion: AsyncSession, clave: str) -> uuid.UUID:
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
    return concepto_id


class Tres:
    """Una instancia con los tres pendientes a la vez: MURO desvinculado,
    LOSA en conflicto y PISO que sobra."""

    def __init__(self) -> None:
        self.presupuesto_id: uuid.UUID
        self.ensamble_id: uuid.UUID
        self.instancia_id: uuid.UUID
        self.conceptos: dict[str, uuid.UUID] = {}


async def _con_tres_pendientes(
    escenario: Escenario, contexto: ContextoSesion, *, padre: uuid.UUID | None = None
) -> Tres:
    """Receta inicial MURO×4 y PISO×2 (factor 1). Después: el usuario edita MURO
    (4 → 9), el ensamble gana LOSA (y ya hay una LOSA capturada a mano dentro de
    la instancia) y pierde PISO."""
    t = Tres()
    t.presupuesto_id = await _crear_presupuesto(escenario)
    async with sesion_con_rls(contexto) as sesion:
        for clave in ("MURO", "PISO", "LOSA"):
            t.conceptos[clave] = await _concepto(sesion, clave)
        creado = await ExtraerEnsamble(
            ensambles=RepositorioEnsamblesSQL(sesion),
            conceptos=RepositorioConceptosSQL(sesion),
            uow=UnidadDeTrabajoSQL(sesion),
        ).ejecutar(
            ComandoExtraerEnsamble(
                clave="RECAMARA-A",
                nombre="Recámara tipo A",
                renglones=[
                    RenglonEnsamble(
                        cantidad=Decimal(4),
                        origen=OrigenCantidadEnsamble.MANUAL,
                        clave_concepto="MURO",
                    ),
                    RenglonEnsamble(
                        cantidad=Decimal(2),
                        origen=OrigenCantidadEnsamble.MANUAL,
                        clave_concepto="PISO",
                    ),
                ],
                cohorte_prototipo_ids=[escenario.prototipo_id],
            )
        )
        t.ensamble_id = creado.id
        await sesion.commit()

    async with sesion_con_rls(contexto) as sesion:
        reporte = await _generar(sesion).ejecutar(
            ComandoGenerarDesdeEnsamble(
                presupuesto_id=t.presupuesto_id,
                prototipo_id=escenario.prototipo_id,
                ensamble_id=t.ensamble_id,
                factor=Decimal(1),
                nombre="Recámara 1",
                parent_id=padre,
            )
        )
        t.instancia_id = reporte.prototipo_nodo_id

    # MURO: el usuario lo edita a mano (4 → 9). Su snapshot se queda en 4.
    await _admin(
        "update partida_presupuesto set cantidad = 9, importe = 900 "
        "where presupuesto_id = :p and concepto_id = :c",
        p=str(t.presupuesto_id),
        c=str(t.conceptos["MURO"]),
    )
    # PISO: el ensamble ya no lo pide.
    await _admin(
        "delete from ensamble_renglon where ensamble_id = :e and concepto_id = :c",
        e=str(t.ensamble_id),
        c=str(t.conceptos["PISO"]),
    )
    # LOSA: el ensamble la pide ahora, y alguien ya la había capturado a mano.
    async with sesion_con_rls(contexto) as sesion:
        await RepositorioEnsamblesSQL(sesion).agregar_renglones(
            t.ensamble_id,
            [{"concepto_id": t.conceptos["LOSA"], "cantidad": 1, "origen": "manual", "orden": 3}],
        )
        await sesion.commit()
    nodo = uuid.uuid4()
    await _admin(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, "
        "concepto_id, cantidad, modo_cantidad) "
        "values (:n, :org, :proto, :padre, 'concepto', 'Losa', :c, 3, 'capturada')",
        n=str(nodo),
        org=str(escenario.org_id),
        proto=str(escenario.prototipo_id),
        padre=str(t.instancia_id),
        c=str(t.conceptos["LOSA"]),
    )
    await _admin(
        "insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, "
        "prototipo_nodo_id, cantidad, precio_unitario, importe) "
        "values (:org, :p, :c, :n, 3, 77, 231)",
        org=str(escenario.org_id),
        p=str(t.presupuesto_id),
        c=str(t.conceptos["LOSA"]),
        n=str(nodo),
    )
    return t


async def _reporte(contexto: ContextoSesion, escenario: Escenario, t: Tres):
    async with sesion_con_rls(contexto) as sesion:
        return await _generar(sesion).ejecutar(
            ComandoGenerarDesdeEnsamble(
                presupuesto_id=t.presupuesto_id,
                prototipo_id=escenario.prototipo_id,
                ensamble_id=t.ensamble_id,
                factor=Decimal(1),
                nombre="Recámara 1",
                prototipo_nodo_id=t.instancia_id,
            )
        )


async def _resolver_lote(
    contexto: ContextoSesion, t: Tres, *decisiones: DecisionDeRenglon
):
    async with sesion_con_rls(contexto) as sesion:
        return await _resolver(sesion).ejecutar(
            ComandoResolverPendientes(
                ensamble_id=t.ensamble_id,
                presupuesto_id=t.presupuesto_id,
                prototipo_nodo_id=t.instancia_id,
                decisiones=list(decisiones),
            )
        )


async def _partida(t: Tres, clave: str) -> dict:
    [fila] = await _admin(
        "select pp.cantidad, pp.precio_unitario, pp.cantidad_generada, n.parent_id, "
        "       n.cantidad, cast(n.modo_cantidad as text) "
        "  from partida_presupuesto pp "
        "  join concepto c on c.id = pp.concepto_id "
        "  join prototipo_nodo n on n.id = pp.prototipo_nodo_id "
        " where pp.presupuesto_id = :p and c.clave = :clave",
        p=str(t.presupuesto_id),
        clave=clave,
    )
    return {
        "cantidad": fila[0],
        "precio": fila[1],
        "snapshot": fila[2],
        "padre": fila[3],
        "nodo_cantidad": fila[4],
        "nodo_modo": fila[5],
    }


def _por_clave(reporte) -> dict[str, EstadoRenglonGenerado]:
    return {p.clave_concepto: p.estado for p in reporte.pendientes}


async def test_el_escenario_deja_los_tres_pendientes(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    assert _por_clave(await _reporte(contexto_control, escenario, t)) == {
        "MURO": EstadoRenglonGenerado.DESVINCULADO,
        "LOSA": EstadoRenglonGenerado.CONFLICTO,
        "PISO": EstadoRenglonGenerado.SOBRA,
    }


async def test_usar_el_ensamble_en_un_desvinculado_devuelve_la_receta_y_avanza_el_snapshot(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    resultado = await _resolver_lote(
        contexto_control,
        t,
        DecisionDeRenglon(
            "MURO", USAR, visto=ValorPartida(cantidad=Decimal(9), precio_unitario=Decimal(100))
        ),
    )

    assert [(a.clave_concepto, a.accion) for a in resultado.aplicadas] == [("MURO", USAR)]
    muro = await _partida(t, "MURO")
    assert muro["cantidad"] == Decimal("4.000000")
    assert muro["snapshot"] == Decimal("4.000000")
    # El nodo lleva la misma cantidad, y es una estimación (la compuso el ensamble).
    assert muro["nodo_cantidad"] == Decimal("4.000000")
    assert muro["nodo_modo"] == "estimada"
    # Y ahora, regenerar la encuentra al día: ya no es un pendiente.
    assert "MURO" not in _por_clave(await _reporte(contexto_control, escenario, t))


async def test_usar_el_ensamble_en_un_conflicto_vincula_la_partida_capturada(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    await _resolver_lote(
        contexto_control,
        t,
        DecisionDeRenglon(
            "LOSA", USAR, visto=ValorPartida(cantidad=Decimal(3), precio_unitario=Decimal(77))
        ),
    )

    losa = await _partida(t, "LOSA")
    assert (losa["cantidad"], losa["precio"], losa["snapshot"]) == (
        Decimal("1.000000"),
        Decimal("100.0000"),
        Decimal("1.000000"),
    )
    # Dejó de ser una partida capturada a mano: ahora es una generada, con snapshot.
    assert "LOSA" not in _por_clave(await _reporte(contexto_control, escenario, t))


async def test_dejar_aparte_un_conflicto_suelta_el_nodo_y_no_toca_la_partida(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    padre = uuid.uuid4()
    await _admin(
        "insert into prototipo_nodo (id, org_id, prototipo_id, tipo, nombre) "
        "values (:id, :org, :proto, 'nivel', 'Planta baja')",
        id=str(padre),
        org=str(escenario.org_id),
        proto=str(escenario.prototipo_id),
    )
    t = await _con_tres_pendientes(escenario, contexto_control, padre=padre)
    assert (await _partida(t, "LOSA"))["padre"] == t.instancia_id

    resultado = await _resolver_lote(contexto_control, t, DecisionDeRenglon("LOSA", APARTE))

    assert [(a.clave_concepto, a.accion) for a in resultado.aplicadas] == [("LOSA", APARTE)]
    losa = await _partida(t, "LOSA")
    # Cuelga ahora del padre de la instancia, con su partida exactamente como estaba.
    assert losa["padre"] == padre
    assert (losa["cantidad"], losa["precio"], losa["snapshot"]) == (
        Decimal("3.000000"),
        Decimal("77.0000"),
        None,
    )


async def test_dejar_aparte_una_sobra_conserva_la_partida(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    await _resolver_lote(contexto_control, t, DecisionDeRenglon("PISO", APARTE))

    piso = await _partida(t, "PISO")
    # Sigue en el presupuesto, tal cual; solo salió de la instancia (sin padre: raíz).
    assert piso["cantidad"] == Decimal("2.000000")
    assert piso["padre"] is None
    assert "PISO" not in _por_clave(await _reporte(contexto_control, escenario, t))


async def test_lo_no_decidido_sigue_pendiente_y_no_se_toca(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    """"Conservar" no es una acción: es no decidir. Lo que no se menciona queda
    exactamente como estaba y vuelve en `pendientes`."""
    t = await _con_tres_pendientes(escenario, contexto_control)

    resultado = await _resolver_lote(contexto_control, t, DecisionDeRenglon("PISO", APARTE))

    assert [p.clave_concepto for p in resultado.pendientes] == ["LOSA", "MURO"]
    assert (await _partida(t, "MURO"))["cantidad"] == Decimal("9.000000")
    assert (await _partida(t, "LOSA"))["cantidad"] == Decimal("3.000000")


async def test_no_hay_forma_de_quitar_una_partida(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    antes = await _admin(
        "select count(*) from partida_presupuesto where presupuesto_id = :p",
        p=str(t.presupuesto_id),
    )

    await _resolver_lote(
        contexto_control,
        t,
        DecisionDeRenglon("PISO", APARTE),
        DecisionDeRenglon("LOSA", APARTE),
    )

    despues = await _admin(
        "select count(*) from partida_presupuesto where presupuesto_id = :p",
        p=str(t.presupuesto_id),
    )
    assert antes == despues


@pytest.mark.parametrize(
    ("clave", "accion"),
    [
        ("PISO", USAR),  # ya no está en la receta: no hay nada que usar
        ("MURO", APARTE),  # dejarlo aparte duplicaría el concepto al regenerar
    ],
)
async def test_una_accion_que_el_renglon_no_admite_se_rechaza(
    escenario: Escenario, contexto_control: ContextoSesion, clave: str, accion: AccionResolucion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    visto = ValorPartida(cantidad=Decimal(9), precio_unitario=Decimal(100))

    with pytest.raises(DecisionNoAplicable) as error:
        await _resolver_lote(contexto_control, t, DecisionDeRenglon(clave, accion, visto=visto))

    assert error.value.clave_concepto == clave


async def test_un_concepto_sin_pendiente_no_admite_decision(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    with pytest.raises(DecisionNoAplicable) as error:
        await _resolver_lote(contexto_control, t, DecisionDeRenglon("NO-EXISTE", APARTE))

    assert error.value.estado is None


async def test_el_lote_es_todo_o_nada(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    """La primera decisión es válida; la segunda no. No se aplica ninguna."""
    t = await _con_tres_pendientes(escenario, contexto_control)

    with pytest.raises(DecisionNoAplicable):
        await _resolver_lote(
            contexto_control,
            t,
            DecisionDeRenglon("PISO", APARTE),
            DecisionDeRenglon("MURO", APARTE),
        )

    assert (await _partida(t, "PISO"))["padre"] == t.instancia_id
    assert _por_clave(await _reporte(contexto_control, escenario, t))["PISO"] is (
        EstadoRenglonGenerado.SOBRA
    )


async def test_si_la_partida_cambio_desde_que_se_vio_no_se_pisa(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    """El usuario vio MURO en 9 y decidió usar el ensamble; mientras tanto
    alguien lo dejó en 11. Escribir encima perdería una edición que nadie vio."""
    t = await _con_tres_pendientes(escenario, contexto_control)
    await _admin(
        "update partida_presupuesto set cantidad = 11, importe = 1100 "
        "where presupuesto_id = :p and concepto_id = :c",
        p=str(t.presupuesto_id),
        c=str(t.conceptos["MURO"]),
    )

    with pytest.raises(PartidaCambioDesdeQueSeVio) as error:
        await _resolver_lote(
            contexto_control,
            t,
            DecisionDeRenglon("PISO", APARTE),
            DecisionDeRenglon(
                "MURO",
                USAR,
                visto=ValorPartida(cantidad=Decimal(9), precio_unitario=Decimal(100)),
            ),
        )

    assert error.value.clave_concepto == "MURO"
    assert (await _partida(t, "MURO"))["cantidad"] == Decimal("11.000000")
    # Y la otra decisión del lote tampoco se aplicó.
    assert (await _partida(t, "PISO"))["padre"] == t.instancia_id


async def test_usar_el_ensamble_exige_lo_que_se_vio(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    with pytest.raises(ErrorDeAPU, match="lo que se vio"):
        await _resolver_lote(contexto_control, t, DecisionDeRenglon("MURO", USAR))


async def test_dos_decisiones_para_el_mismo_concepto_se_rechazan(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    with pytest.raises(ErrorDeAPU, match="más de una decisión"):
        await _resolver_lote(
            contexto_control,
            t,
            DecisionDeRenglon("PISO", APARTE),
            DecisionDeRenglon("PISO", APARTE),
        )


async def test_una_instancia_inexistente_se_rechaza(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    t.instancia_id = uuid.uuid4()

    with pytest.raises(InstanciaNoEncontrada):
        await _resolver_lote(contexto_control, t, DecisionDeRenglon("PISO", APARTE))


async def test_una_instancia_de_otro_ensamble_se_rechaza(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    async with sesion_con_rls(contexto_control) as sesion:
        otro = await ExtraerEnsamble(
            ensambles=RepositorioEnsamblesSQL(sesion),
            conceptos=RepositorioConceptosSQL(sesion),
            uow=UnidadDeTrabajoSQL(sesion),
        ).ejecutar(ComandoExtraerEnsamble(clave="OTRO", nombre="Otro", renglones=[]))
        await sesion.commit()
    t.ensamble_id = otro.id

    with pytest.raises(EnsambleNoCoincideConInstancia):
        await _resolver_lote(contexto_control, t, DecisionDeRenglon("PISO", APARTE))


# ------------------------------------------------------------------- HTTP


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    )


def _cuerpo(t: Tres, *decisiones: dict) -> dict:
    return {
        "presupuesto_id": str(t.presupuesto_id),
        "prototipo_nodo_id": str(t.instancia_id),
        "decisiones": list(decisiones),
    }


def _usar(clave: str, cantidad: str, precio: str) -> dict:
    return {
        "clave_concepto": clave,
        "accion": "usar_ensamble",
        "visto": {"cantidad": cantidad, "precio_unitario": precio},
    }


async def test_http_resolver_aplica_y_devuelve_lo_que_sigue_pendiente(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    async with _cliente(contexto_control) as control:
        respuesta = await control.post(
            f"/api/v1/ensambles/{t.ensamble_id}/resolver",
            json=_cuerpo(
                t, _usar("MURO", "9", "100"), {"clave_concepto": "PISO", "accion": "dejar_aparte"}
            ),
        )

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert sorted((a["clave_concepto"], a["accion"]) for a in cuerpo["aplicadas"]) == [
        ("MURO", "usar_ensamble"),
        ("PISO", "dejar_aparte"),
    ]
    assert [p["clave_concepto"] for p in cuerpo["pendientes"]] == ["LOSA"]
    assert cuerpo["pendientes"][0]["estado"] == "conflicto"


async def test_http_una_decision_que_ya_no_aplica_es_409_y_no_aplica_ninguna(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    async with _cliente(contexto_control) as control:
        respuesta = await control.post(
            f"/api/v1/ensambles/{t.ensamble_id}/resolver",
            json=_cuerpo(
                t,
                {"clave_concepto": "PISO", "accion": "dejar_aparte"},
                {"clave_concepto": "MURO", "accion": "dejar_aparte"},
            ),
        )

    assert respuesta.status_code == 409, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["type"].endswith("decision-no-aplicable")
    assert cuerpo["clave_concepto"] == "MURO"
    assert (await _partida(t, "PISO"))["padre"] == t.instancia_id


async def test_http_la_partida_que_cambio_es_409_con_su_propio_tipo(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    async with _cliente(contexto_control) as control:
        respuesta = await control.post(
            f"/api/v1/ensambles/{t.ensamble_id}/resolver",
            json=_cuerpo(t, _usar("MURO", "8", "100")),  # lo "visto" no es lo que hay (9)
        )

    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json()["type"].endswith("partida-cambio-desde-que-se-vio")
    assert (await _partida(t, "MURO"))["cantidad"] == Decimal("9.000000")


async def test_http_usar_el_ensamble_sin_lo_visto_es_422(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)

    async with _cliente(contexto_control) as control:
        respuesta = await control.post(
            f"/api/v1/ensambles/{t.ensamble_id}/resolver",
            json=_cuerpo(t, {"clave_concepto": "MURO", "accion": "usar_ensamble"}),
        )

    assert respuesta.status_code == 422


async def test_http_una_accion_inventada_o_un_lote_vacio_es_422(
    escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    url = f"/api/v1/ensambles/{t.ensamble_id}/resolver"

    async with _cliente(contexto_control) as control:
        # No existe una acción que saque algo del presupuesto.
        quitar = await control.post(
            url, json=_cuerpo(t, {"clave_concepto": "PISO", "accion": "quitar"})
        )
        vacio = await control.post(url, json=_cuerpo(t))

    assert quitar.status_code == 422
    assert vacio.status_code == 422
    assert (await _partida(t, "PISO"))["padre"] == t.instancia_id


async def test_http_solo_control_de_obra_resuelve(
    escenario: Escenario,
    contexto_control: ContextoSesion,
    contexto_super_intendente: ContextoSesion,
    contexto_residente: ContextoSesion,
) -> None:
    t = await _con_tres_pendientes(escenario, contexto_control)
    cuerpo = _cuerpo(t, {"clave_concepto": "PISO", "accion": "dejar_aparte"})

    for contexto in (contexto_super_intendente, contexto_residente):
        async with _cliente(contexto) as cliente:
            respuesta = await cliente.post(f"/api/v1/ensambles/{t.ensamble_id}/resolver", json=cuerpo)
        assert respuesta.status_code == 403, respuesta.text
