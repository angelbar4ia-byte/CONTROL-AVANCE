"""Presupuesto y rendimientos contra Postgres real (§5.1, §7.3, §12.4).

Lo que solo se prueba aquí:

· Que `obra → prototipo → presupuesto vigente` resuelva, y que una obra URBA
  —sin prototipo— no lo tenga sin que eso sea un error.
· Que el comparativo incluya **las dos caras que faltan**: lo presupuestado y no
  ejecutado, y lo ejecutado sin presupuestar. Un `left join` habría escondido
  los extras, que son justo los que explican el sobrecosto.
· Que el resumen por obra respete el alcance del rol, porque arranca en `obra`.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.v1.presupuesto import (
    ElegirPresupuestoPeticion,
    UmbralPeticion,
    cambios_de_version,
    elegir_presupuesto_de_obra,
    fijar_umbral_de_desviacion,
    presupuesto_de_obras,
)
from obractrl.adapters.repos.arbol_de_obra_sql import RepositorioArbolDeObraSQL
from obractrl.adapters.repos.obras_sql import RepositorioObrasSQL
from obractrl.adapters.repos.presupuestos_sql import RepositorioPresupuestosSQL
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario


async def _sembrar_presupuesto(escenario: Escenario) -> dict[str, uuid.UUID]:
    """Un presupuesto con dos partidas y una actividad ejecutada.

    · `EXCAV` — presupuestado y ejecutado por encima.
    · `PINT`  — presupuestado y **sin ejecutar**.
    · un extra — ejecutado y **sin presupuestar**.
    """
    ids = {
        "presupuesto": uuid.uuid4(),
        "concepto_excav": uuid.uuid4(),
        "concepto_pint": uuid.uuid4(),
        "actividad_excav": uuid.uuid4(),
        "actividad_extra": uuid.uuid4(),
        "cuadrilla": uuid.uuid4(),
    }
    org = str(escenario.org_id)
    sufijo = uuid.uuid4().hex[:6]

    admin = create_async_engine(DATABASE_URL_ADMIN)
    async with admin.begin() as conn:
        for clave, concepto_id in (
            ("EXCAV", ids["concepto_excav"]),
            ("PINT", ids["concepto_pint"]),
        ):
            await conn.execute(
                text(
                    "insert into concepto (id, org_id, clave, descripcion, tipo) "
                    "values (:id, :org, :clave, :desc, 'concepto')"
                ),
                {
                    "id": str(concepto_id),
                    "org": org,
                    "clave": f"{clave}-{sufijo}",
                    "desc": f"Concepto {clave}",
                },
            )

        await conn.execute(
            text(
                "insert into presupuesto (id, org_id, prototipo_id, version, "
                "vigente, monto_total) "
                "values (:id, :org, :proto, 1, true, 150000)"
            ),
            {
                "id": str(ids["presupuesto"]),
                "org": org,
                "proto": str(escenario.prototipo_id),
            },
        )
        await conn.execute(
            text(
                "insert into partida_presupuesto (org_id, presupuesto_id, "
                "concepto_id, cantidad, precio_unitario, importe, orden) values "
                "(:org, :pre, :excav, 100, 1000, 100000, 1), "
                "(:org, :pre, :pint, 50, 1000, 50000, 2)"
            ),
            {
                "org": org,
                "pre": str(ids["presupuesto"]),
                "excav": str(ids["concepto_excav"]),
                "pint": str(ids["concepto_pint"]),
            },
        )

        await conn.execute(
            text(
                "insert into cuadrilla (id, org_id, clave, nombre, rendimiento) "
                "values (:id, :org, :clave, 'Cuadrilla A', 12)"
            ),
            {
                "id": str(ids["cuadrilla"]),
                "org": org,
                "clave": f"CUA-{sufijo}",
            },
        )

        # Ejecutado por encima de lo presupuestado.
        await conn.execute(
            text(
                "insert into actividad (id, org_id, obra_id, concepto_id, "
                "cuadrilla_id, descripcion, cant_base, cant_programada, "
                "modo_pago, precio_unitario) "
                "values (:id, :org, :obra, :concepto, :cuadrilla, 'Excavación', "
                "130, 130, 'concepto', 1000)"
            ),
            {
                "id": str(ids["actividad_excav"]),
                "org": org,
                "obra": str(escenario.obra_id),
                "concepto": str(ids["concepto_excav"]),
                "cuadrilla": str(ids["cuadrilla"]),
            },
        )
        # Un extra: ejecutado y sin presupuestar (§11.2).
        await conn.execute(
            text(
                "insert into actividad (id, org_id, obra_id, descripcion, "
                "cant_base, cant_programada, modo_pago, precio_unitario, "
                "extra, orden_cambio) "
                "values (:id, :org, :obra, 'Demoler muro', 10, 10, 'concepto', "
                "2000, true, 'OC-1')"
            ),
            {
                "id": str(ids["actividad_extra"]),
                "org": org,
                "obra": str(escenario.obra_id),
            },
        )
        # El avance entra por la bitácora, que es su única fuente (D6).
        for actividad, delta in (
            (ids["actividad_excav"], 130),
            (ids["actividad_extra"], 10),
        ):
            await conn.execute(
                text(
                    "insert into registro_avance (org_id, actividad_id, "
                    "delta_ejecutado, usuario_id) "
                    "values (:org, :act, :delta, :usr)"
                ),
                {
                    "org": org,
                    "act": str(actividad),
                    "delta": delta,
                    "usr": str(escenario.residente_id),
                },
            )
    await admin.dispose()
    return ids


async def _sql(consulta: str, **parametros: object) -> None:
    admin = create_async_engine(DATABASE_URL_ADMIN)
    async with admin.begin() as conn:
        await conn.execute(text(consulta), {k: str(v) for k, v in parametros.items()})
    await admin.dispose()


async def _obra_con_una_actividad(escenario: Escenario, *, ejecutada: int, base: int = 1000) -> dict[str, uuid.UUID]:
    """1000 unidades a $320 en el presupuesto; la actividad cobra $240 de destajo."""
    ids = {"concepto": uuid.uuid4(), "v1": uuid.uuid4(), "actividad": uuid.uuid4()}
    await _sql(
        "insert into concepto (id, org_id, clave, descripcion, tipo) values (:c, :o, :k, 'Muro', 'concepto')",
        c=ids["concepto"], o=escenario.org_id, k=f"MURO-{uuid.uuid4().hex[:6]}",
    )
    await _version(escenario, ids["v1"], 1, ids["concepto"], 320)
    await _sql(
        "insert into actividad (id, org_id, obra_id, concepto_id, descripcion, cant_base, cant_programada, "
        "precio_unitario, precio_destajo) values (:a, :o, :b, :c, 'Muro', cast(cast(:q as text) as numeric), "
        "cast(cast(:q as text) as numeric), 320, 240)",
        a=ids["actividad"], o=escenario.org_id, b=escenario.obra_id, c=ids["concepto"], q=base,
    )
    if ejecutada:
        await _sql(
            "insert into registro_avance (org_id, actividad_id, delta_ejecutado, usuario_id) "
            "values (:o, :a, cast(cast(:d as text) as numeric), :u)",
            o=escenario.org_id, a=ids["actividad"], d=ejecutada, u=escenario.residente_id,
        )
    return ids


async def _version(escenario: Escenario, id_: uuid.UUID, version: int, concepto: uuid.UUID, precio: int) -> None:
    await _sql("update presupuesto set vigente = false where prototipo_id = :p", p=escenario.prototipo_id)
    await _sql(
        "insert into presupuesto (id, org_id, prototipo_id, version, vigente, monto_total) "
        "values (:i, :o, :p, cast(cast(:v as text) as int), true, 1000 * cast(cast(:pu as text) as numeric))",
        i=id_, o=escenario.org_id, p=escenario.prototipo_id, v=version, pu=precio,
    )
    await _sql(
        "insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, cantidad, precio_unitario, importe) "
        "values (:o, :i, :c, 1000, cast(cast(:pu as text) as numeric), 1000 * cast(cast(:pu as text) as numeric))",
        o=escenario.org_id, i=id_, c=concepto, pu=precio,
    )


async def _obra(contexto: ContextoSesion, escenario: Escenario, umbral: Decimal | None = None) -> dict:
    async with sesion_con_rls(contexto) as sesion:
        filas = await presupuesto_de_obras(sesion, umbral=umbral)
    return next(f for f in filas if f["obra_id"] == escenario.obra_id)


class TestComparativoAlAvance:
    @pytest.mark.parametrize(
        ("ejecutada", "base", "al_avance", "clasificacion"),
        [
            (0, 1000, 0, "no_ejecutado"),
            (500, 1000, 160_000, "dentro_de_rango"),
            (1000, 1000, 320_000, "dentro_de_rango"),
            # Medida con 20 % más volumen del presupuestado: se nota desde la mitad.
            (600, 1200, 160_000, "sobre_costo"),
            (1200, 1200, 320_000, "sobre_costo"),
        ],
    )
    async def test_se_compara_con_lo_previsto_para_su_avance(
        self, escenario: Escenario, contexto_control: ContextoSesion,
        ejecutada: int, base: int, al_avance: int, clasificacion: str,
    ) -> None:
        await _obra_con_una_actividad(escenario, ejecutada=ejecutada, base=base)
        obra = await _obra(contexto_control, escenario)
        assert obra["monto_al_avance"] == Decimal(al_avance)
        assert obra["clasificacion"] == clasificacion
        # Aparte, el destajo: 1000 × $240, y lo que toca según el avance.
        assert obra["destajo_presupuestado"] == Decimal(240_000)
        assert obra["destajo_al_avance"] == Decimal(al_avance) * Decimal("0.75")

    async def test_el_umbral_es_el_de_la_organizacion(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        await _obra_con_una_actividad(escenario, ejecutada=1200, base=1200)
        async with sesion_con_rls(contexto_control) as sesion:
            fijado = await fijar_umbral_de_desviacion(UmbralPeticion(umbral_pct=Decimal(25)), sesion)
        assert fijado.umbral_pct == Decimal(25)
        assert (await _obra(contexto_control, escenario))["clasificacion"] == "dentro_de_rango"
        assert (await _obra(contexto_control, escenario, Decimal(5)))["clasificacion"] == "sobre_costo"

    async def test_sin_presupuesto_lo_dice(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        assert (await _obra(contexto_control, escenario))["tiene_presupuesto"] is False


class TestVersionDeReferencia:
    async def test_una_version_nueva_no_cambia_la_obra_que_ya_arranco(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        ids = await _obra_con_una_actividad(escenario, ejecutada=1000)
        async with sesion_con_rls(contexto_control) as sesion:
            await RepositorioObrasSQL(sesion).instanciar_programa(escenario.obra_id)
            await sesion.commit()
        v2 = uuid.uuid4()
        await _version(escenario, v2, 2, ids["concepto"], 640)

        obra = await _obra(contexto_control, escenario)
        assert obra["monto_presupuestado"] == Decimal(320_000)
        assert (obra["presupuesto_version"], obra["presupuesto_vigente"]) == (1, False)

        # Control de obra la pasa a la nueva, a mano.
        async with sesion_con_rls(contexto_control) as sesion:
            await elegir_presupuesto_de_obra(escenario.obra_id, ElegirPresupuestoPeticion(presupuesto_id=v2), sesion)
        obra = await _obra(contexto_control, escenario)
        assert obra["monto_presupuestado"] == Decimal(640_000)
        assert obra["presupuesto_vigente"] is True

        async with sesion_con_rls(contexto_control) as sesion:
            comparacion = await cambios_de_version(v2, sesion)
        assert comparacion["version_base"] == 1
        assert [c["tipo"] for c in comparacion["cambios"]] == ["precio"]

        # Y si toma árbol propio, se lleva la versión de la obra y no la vigente del prototipo.
        await _sql("update obra set presupuesto_id = :v where id = :o", v=ids["v1"], o=escenario.obra_id)
        async with sesion_con_rls(contexto_control) as sesion:
            clon, _ = await RepositorioArbolDeObraSQL(sesion).clonar(
                escenario.prototipo_id, f"CLON-{uuid.uuid4().hex[:6]}", obra_id=escenario.obra_id
            )
            copia = await RepositorioPresupuestosSQL(sesion).vigente_de_prototipo(clon)
        assert copia is not None
        assert copia["monto_total"] == Decimal(320_000)

    async def test_no_acepta_una_version_de_otro_prototipo(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        async with sesion_con_rls(contexto_control) as sesion:
            with pytest.raises(HTTPException) as error:
                await elegir_presupuesto_de_obra(
                    escenario.obra_id, ElegirPresupuestoPeticion(presupuesto_id=uuid.uuid4()), sesion
                )
        assert error.value.status_code == 409


class TestPresupuesto:
    async def test_la_obra_llega_a_su_presupuesto_por_el_prototipo(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        ids = await _sembrar_presupuesto(escenario)

        async with sesion_con_rls(contexto_control) as sesion:
            repo = RepositorioPresupuestosSQL(sesion)
            cabecera = await repo.presupuesto_de_obra(escenario.obra_id)
            partidas = await repo.partidas(ids["presupuesto"])

        assert cabecera is not None
        assert str(cabecera["id"]) == str(ids["presupuesto"])
        assert cabecera["monto_total"] == Decimal("150000.0000")
        assert len(partidas) == 2
        # Con la descripción de su concepto: sin ella, la pantalla mostraría
        # uuids.
        assert all(p["concepto_descripcion"] for p in partidas)

    async def test_vigente_de_prototipo_no_necesita_pasar_por_una_obra(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        """`GET /prototipos/{id}/presupuesto` (el árbol de Prototipos y
        Programas base, que no tienen una obra a mano) resuelve igual que
        `presupuesto_de_obra`, con `unidad_clave`/`precio_unitario`/
        `importe` por partida — las columnas que la pantalla necesita."""
        ids = await _sembrar_presupuesto(escenario)

        async with sesion_con_rls(contexto_control) as sesion:
            repo = RepositorioPresupuestosSQL(sesion)
            cabecera = await repo.vigente_de_prototipo(escenario.prototipo_id)
            assert cabecera is not None
            partidas = await repo.partidas(uuid.UUID(str(cabecera["id"])))

        assert str(cabecera["id"]) == str(ids["presupuesto"])
        excav = next(p for p in partidas if p["concepto_id"] == ids["concepto_excav"])
        assert excav["cantidad"] == Decimal("100")
        assert excav["precio_unitario"] == Decimal("1000")
        assert excav["importe"] == Decimal("100000")

    async def test_una_obra_sin_presupuesto_devuelve_nada_y_no_revienta(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        """El escenario no tiene presupuesto cargado: es el caso normal antes de
        la primera carga de Excel, no un error."""
        async with sesion_con_rls(contexto_control) as sesion:
            assert (
                await RepositorioPresupuestosSQL(sesion).presupuesto_de_obra(
                    escenario.obra_id
                )
                is None
            )

    async def test_el_historial_trae_las_versiones(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        await _sembrar_presupuesto(escenario)
        async with sesion_con_rls(contexto_control) as sesion:
            versiones = await RepositorioPresupuestosSQL(sesion).versiones_de_prototipo(
                escenario.prototipo_id
            )
        assert len(versiones) == 1
        assert versiones[0]["vigente"] is True


class TestRendimientoPorConcepto:
    async def test_incluye_las_dos_caras_que_faltan(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        """Un `left join` desde el presupuesto habría escondido el extra, que es
        justo el que explica el sobrecosto."""
        await _sembrar_presupuesto(escenario)

        async with sesion_con_rls(contexto_control) as sesion:
            filas = await RepositorioPresupuestosSQL(sesion).rendimiento_por_concepto(
                escenario.obra_id
            )

        por_clave = {
            (f["concepto_clave"] or "SIN_CONCEPTO").split("-")[0]: f for f in filas
        }

        # Presupuestado 100 000, ejecutado 130 000.
        excav = por_clave["EXCAV"]
        assert excav["importe_presupuestado"] == Decimal("100000.0000")
        assert excav["importe_ejecutado"] == Decimal("130000.0000")

        # Presupuestado y **sin ejecutar**: sigue en la lista.
        pint = por_clave["PINT"]
        assert pint["importe_presupuestado"] == Decimal("50000.0000")
        assert pint["cantidad_ejecutada"] == Decimal(0)

        # Ejecutado **sin presupuestar**: el extra.
        extra = por_clave["SIN_CONCEPTO"]
        assert extra["importe_presupuestado"] == Decimal(0)
        assert extra["importe_ejecutado"] == Decimal("20000.0000")
        assert extra["extra"] is True

    async def test_el_destajo_se_compara_al_precio_total(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        """El presupuesto va a precio total (§7.3): valuar lo ejecutado con el destajo, que es solo
        una porción, haría que toda obra pareciera un ahorro."""
        admin = create_async_engine(DATABASE_URL_ADMIN)
        actividad = uuid.uuid4()
        async with admin.begin() as conn:
            await conn.execute(
                text(
                    "insert into actividad (id, org_id, obra_id, descripcion, "
                    "cant_base, cant_programada, modo_pago, precio_unitario, "
                    "precio_destajo) "
                    "values (:id, :org, :obra, 'A destajo', 10, 10, 'destajo', "
                    "900, 500)"
                ),
                {
                    "id": str(actividad),
                    "org": str(escenario.org_id),
                    "obra": str(escenario.obra_id),
                },
            )
            await conn.execute(
                text(
                    "insert into registro_avance (org_id, actividad_id, "
                    "delta_ejecutado, usuario_id) values (:org, :act, 10, :usr)"
                ),
                {
                    "org": str(escenario.org_id),
                    "act": str(actividad),
                    "usr": str(escenario.residente_id),
                },
            )
        await admin.dispose()

        async with sesion_con_rls(contexto_control) as sesion:
            filas = await RepositorioPresupuestosSQL(sesion).rendimiento_por_concepto(
                escenario.obra_id
            )

        sin_concepto = next(f for f in filas if f["concepto_id"] is None)
        # 10 × 900 del precio total, no 10 × 500 del destajo.
        assert sin_concepto["importe_ejecutado"] == Decimal("9000.0000")


class TestRendimientoPorCuadrilla:
    async def test_suma_lo_que_produjo_cada_una(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        await _sembrar_presupuesto(escenario)

        async with sesion_con_rls(contexto_control) as sesion:
            filas = await RepositorioPresupuestosSQL(sesion).rendimiento_por_cuadrilla(
                escenario.obra_id
            )

        assert len(filas) == 1
        assert filas[0]["cantidad_ejecutada"] == Decimal("130.000000")
        assert filas[0]["rendimiento_esperado"] == Decimal("12.000000")
        # El extra no tiene cuadrilla: no debe inventarse una fila para él.
        assert filas[0]["actividades"] == 1
        # Sin unidad en común no hay jornada que comparar.
        assert filas[0]["dias_con_avance"] == 0

    async def test_el_rendimiento_es_por_jornada_y_en_su_unidad(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        """Dos días de avance en m² y uno en otra unidad: solo cuentan los dos primeros."""
        ids = await _sembrar_presupuesto(escenario)
        unidad = uuid.uuid4()
        await _sql(
            "insert into unidad (id, org_id, clave, nombre) values (:u, :o, 'm2-r', 'm²')",
            u=unidad, o=escenario.org_id,
        )
        await _sql("update cuadrilla set unidad_id = :u where id = :c", u=unidad, c=ids["cuadrilla"])
        await _sql("update concepto set unidad_id = :u where id = :c", u=unidad, c=ids["concepto_excav"])
        await _sql(
            "update actividad set cuadrilla_id = :c where id = :a", c=ids["cuadrilla"], a=ids["actividad_extra"]
        )
        await _sql("update actividad set cant_base = 200, cant_programada = 200 where id = :a", a=ids["actividad_excav"])
        await _sql(
            "insert into registro_avance (org_id, actividad_id, delta_ejecutado, usuario_id, fecha) "
            "values (:o, :a, 20, :u, current_date - 1)",
            o=escenario.org_id, a=ids["actividad_excav"], u=escenario.residente_id,
        )

        async with sesion_con_rls(contexto_control) as sesion:
            (fila,) = await RepositorioPresupuestosSQL(sesion).rendimiento_por_cuadrilla(escenario.obra_id)

        assert fila["dias_con_avance"] == 2
        assert fila["cantidad_en_su_unidad"] == Decimal(150)
        assert fila["unidad_clave"] == "m2-r"


class TestResumenPorObra:
    async def test_compara_obra_por_obra(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        await _sembrar_presupuesto(escenario)

        async with sesion_con_rls(contexto_control) as sesion:
            filas = await RepositorioPresupuestosSQL(sesion).resumen_por_obra()

        obra = next(f for f in filas if str(f["obra_id"]) == str(escenario.obra_id))
        assert obra["monto_presupuestado"] == Decimal("150000.0000")
        # 130 000 de excavación + 20 000 del extra.
        assert obra["monto_ejecutado"] == Decimal("150000.0000")
        assert obra["proyecto_clave"]
        # Solo la excavación avanzó (completa): lo previsto para ese avance son sus 100 000.
        assert obra["monto_al_avance"] == Decimal(100000)
        assert obra["tiene_presupuesto"] is True

    async def test_el_alcance_lo_impone_rls(
        self, escenario: Escenario, contexto_ajeno: ContextoSesion
    ) -> None:
        """Arranca en `obra`, que trae su política: no hay `where org_id` a mano
        en la consulta y no debería haberlo."""
        await _sembrar_presupuesto(escenario)

        async with sesion_con_rls(contexto_ajeno) as sesion:
            filas = await RepositorioPresupuestosSQL(sesion).resumen_por_obra()

        assert str(escenario.obra_id) not in {str(f["obra_id"]) for f in filas}

    async def test_el_filtro_por_proyecto_no_amplia_el_alcance(
        self, escenario: Escenario, contexto_control: ContextoSesion
    ) -> None:
        async with sesion_con_rls(contexto_control) as sesion:
            filas = await RepositorioPresupuestosSQL(sesion).resumen_por_obra(
                proyecto_id=uuid.uuid4()
            )
        assert filas == []
