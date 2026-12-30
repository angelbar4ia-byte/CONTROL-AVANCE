"""Explosión de un ensamble paramétrico (skill erp-parametrico §0, §4).

El caso que manda: una casa con dos recámaras iguales (un sub-ensamble
repetido) más un concepto suelto directo — para comprobar a la vez que la
cantidad se acumula por el camino (igual que un auxiliar de APU) y que la
explosión de contratación agrupa el destajo por sub-ensamble sin contarlo
dos veces.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

import pytest

from obractrl.domain.catalogos.apu import (
    CicloEnExplosion,
    ErrorDeAPU,
    ProfundidadExcedida,
)
from obractrl.domain.catalogos.ensamble import (
    MODOS_POR_DEFECTO,
    AccionResolucion,
    CohorteInsuficiente,
    EstadoRenglonGenerado,
    MotivoDescarte,
    ObservacionTasa,
    PartidaDePrototipo,
    PartidaExistente,
    RenglonEnsamble,
    ValorPartida,
    acciones_permitidas,
    agrupar_contratacion,
    calcular_tasa,
    explotar_ensamble,
    proponer_tasa,
    receta_por_concepto,
    reconciliar_generacion,
    validar_modos_aceptados,
)
from obractrl.domain.shared.diccionario import (
    ModoCantidad,
    OrigenCantidadEnsamble,
    TipoHijoEnsamble,
)
from obractrl.domain.shared.valores import Dinero, PrecioUnitario


def concepto(clave: str, cantidad: str, origen: OrigenCantidadEnsamble, orden: int = 0) -> RenglonEnsamble:
    return RenglonEnsamble(
        cantidad=Decimal(cantidad), origen=origen, clave_concepto=clave, orden=orden
    )


def sub_ensamble(clave: str, cantidad: str, orden: int = 0) -> RenglonEnsamble:
    return RenglonEnsamble(
        cantidad=Decimal(cantidad),
        origen=OrigenCantidadEnsamble.MANUAL,
        clave_sub_ensamble=clave,
        orden=orden,
    )


class TestRenglonEnsamble:
    def test_apunta_a_un_concepto_o_a_un_sub_ensamble_pero_no_a_ambos(self) -> None:
        with pytest.raises(ErrorDeAPU, match="nunca a los dos"):
            RenglonEnsamble(
                cantidad=Decimal(1),
                origen=OrigenCantidadEnsamble.MANUAL,
                clave_concepto="EST-1",
                clave_sub_ensamble="ENS-1",
            )

    def test_tiene_que_apuntar_a_algo(self) -> None:
        with pytest.raises(ErrorDeAPU, match="nunca a los dos"):
            RenglonEnsamble(cantidad=Decimal(1), origen=OrigenCantidadEnsamble.MANUAL)

    def test_tipo_hijo_y_referencia(self) -> None:
        renglon = concepto("EST-MURO", "4", OrigenCantidadEnsamble.MANUAL)
        assert renglon.tipo_hijo is TipoHijoEnsamble.CONCEPTO
        assert renglon.referencia == "EST-MURO"

        sub = sub_ensamble("RECAMARA-A", "2")
        assert sub.tipo_hijo is TipoHijoEnsamble.ENSAMBLE
        assert sub.referencia == "RECAMARA-A"


_PRECIOS: Mapping[str, PrecioUnitario] = {
    "EST-MURO": PrecioUnitario(total=Dinero("100.00"), destajo=Dinero("40.00")),
    "EST-PISO": PrecioUnitario(total=Dinero("50.00"), destajo=Dinero("0.00")),
    "EST-LOSA": PrecioUnitario(total=Dinero("200.00"), destajo=Dinero("80.00")),
}


class TestExplosionDeCosto:
    """CASA-A: 2 × RECAMARA-A (MURO×4 + PISO×1) + 1 × EST-LOSA suelto."""

    composicion: Mapping[str, Sequence[RenglonEnsamble]] = {
        "CASA-A": [
            sub_ensamble("RECAMARA-A", "2", orden=1),
            concepto("EST-LOSA", "1", OrigenCantidadEnsamble.HEREDADA_CONCEPTO, orden=2),
        ],
        "RECAMARA-A": [
            concepto("EST-MURO", "4", OrigenCantidadEnsamble.MANUAL, orden=1),
            concepto("EST-PISO", "1", OrigenCantidadEnsamble.HEREDADA_CONCEPTO, orden=2),
        ],
    }

    def test_el_costo_total_suma_el_sub_ensamble_y_el_concepto_suelto(self) -> None:
        # RECAMARA-A = 4×100 + 1×50 = 450 por unidad.
        # CASA-A = 2×450 + 1×200 = 1,100.
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        assert calculada.precio.total == Dinero("1100.00")

    def test_el_destajo_arrastra_el_del_sub_ensamble(self) -> None:
        # RECAMARA-A destajo = 4×40 + 1×0 = 160.
        # CASA-A destajo = 2×160 + 1×80 = 400.
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        assert calculada.precio.destajo == Dinero("400.00")

    def test_las_lineas_van_en_recorrido_padre_antes_que_hijos(self) -> None:
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        assert [(linea.nivel, linea.referencia) for linea in calculada.lineas] == [
            (1, "RECAMARA-A"),
            (2, "EST-MURO"),
            (2, "EST-PISO"),
            (1, "EST-LOSA"),
        ]

    def test_la_cantidad_del_nieto_se_acumula_por_el_camino(self) -> None:
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        muro = next(linea for linea in calculada.lineas if linea.referencia == "EST-MURO")
        # 4 por unidad de recámara × 2 recámaras por unidad de casa.
        assert muro.cantidad_unitaria == Decimal("4.000000")
        assert muro.cantidad == Decimal("8.000000")
        assert muro.ruta == ("CASA-A", "RECAMARA-A")
        assert muro.importe == Decimal("800.00")  # 8 × 100
        assert muro.importe_destajo == Decimal("320.00")  # 8 × 40

    def test_la_linea_del_sub_ensamble_trae_su_costo_explotado(self) -> None:
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        recamara = next(linea for linea in calculada.lineas if linea.referencia == "RECAMARA-A")
        assert recamara.tipo_hijo is TipoHijoEnsamble.ENSAMBLE
        assert recamara.costo_unitario == Decimal("450")
        assert recamara.destajo_unitario == Decimal("160")
        assert recamara.importe == Decimal("900.00")  # 2 × 450
        assert recamara.importe_destajo == Decimal("320.00")  # 2 × 160

    def test_un_concepto_sin_precio_vale_cero_sin_romper_la_explosion(self) -> None:
        """Un concepto hoja sin CPU vigente todavía no es un error — vale
        cero, igual que un concepto sin `Explosion` en APU."""
        calculada = explotar_ensamble(
            "CASA-A", composiciones=self.composicion, precios_concepto={}
        )
        assert calculada.precio.total == Dinero("0.00")

    def test_el_factor_escala_las_lineas_y_el_precio_por_igual(self) -> None:
        """`factor` (skill §6, migración 0062 ensamble_factor): 2 instancias
        de RECAMARA-A cuestan el doble y piden el doble de cada concepto,
        no solo el doble en las líneas."""
        sin_factor = explotar_ensamble(
            "RECAMARA-A", composiciones=self.composicion, precios_concepto=_PRECIOS
        )
        con_factor = explotar_ensamble(
            "RECAMARA-A",
            composiciones=self.composicion,
            precios_concepto=_PRECIOS,
            factor=Decimal(2),
        )
        assert con_factor.precio.total == Dinero(sin_factor.precio.total.monto * 2)
        assert con_factor.precio.destajo == Dinero(sin_factor.precio.destajo.monto * 2)

        muro = next(linea for linea in con_factor.lineas if linea.referencia == "EST-MURO")
        assert muro.cantidad == Decimal("8.000000")  # 4 por unidad × 2 instancias
        assert muro.costo_unitario == Decimal("100")  # el precio unitario no escala

    def test_un_sub_ensamble_repetido_en_dos_ramas_no_es_ciclo(self) -> None:
        composicion = {
            "CASA-B": [sub_ensamble("BANO-X", "1", orden=1), sub_ensamble("BANO-Y", "1", orden=2)],
            "BANO-X": [sub_ensamble("REGADERA", "1")],
            "BANO-Y": [sub_ensamble("REGADERA", "1")],
            "REGADERA": [concepto("EST-REG", "1", OrigenCantidadEnsamble.MANUAL)],
        }
        precios = {"EST-REG": PrecioUnitario(total=Dinero("10.00"), destajo=Dinero("0"))}
        calculada = explotar_ensamble("CASA-B", composiciones=composicion, precios_concepto=precios)
        assert calculada.precio.total == Dinero("20.00")


class TestCiclos:
    def test_el_ciclo_directo_falla_con_error_de_dominio(self) -> None:
        composicion = {"ENS-A": [sub_ensamble("ENS-A", "1")]}
        with pytest.raises(CicloEnExplosion):
            explotar_ensamble("ENS-A", composiciones=composicion)

    def test_el_ciclo_indirecto_tambien(self) -> None:
        composicion = {
            "ENS-A": [sub_ensamble("ENS-B", "1")],
            "ENS-B": [sub_ensamble("ENS-A", "1")],
        }
        with pytest.raises(CicloEnExplosion):
            explotar_ensamble("ENS-A", composiciones=composicion)

    def test_el_ciclo_profundo_no_cuelga(self) -> None:
        composicion = {f"ENS-{i}": [sub_ensamble(f"ENS-{i + 1}", "1")] for i in range(40)}
        composicion["ENS-39"] = [sub_ensamble("ENS-0", "1")]
        with pytest.raises(ProfundidadExcedida):
            explotar_ensamble("ENS-0", composiciones=composicion)


class TestAgruparContratacion:
    """CASA-A del fixture de arriba: 2 recámaras + losa suelta."""

    composicion = TestExplosionDeCosto.composicion

    def test_agrupa_el_destajo_por_sub_ensamble(self) -> None:
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        grupos = agrupar_contratacion(calculada.lineas)

        por_clave = {g.clave: g for g in grupos}
        assert set(por_clave) == {"RECAMARA-A", "CASA-A"}
        # El destajo de las dos recámanas (muro×8 a $40) cae bajo RECAMARA-A.
        assert por_clave["RECAMARA-A"].destajo_total == Decimal("320.00")
        # La losa, suelta en CASA-A, cae bajo CASA-A mismo (su ruta[-1]).
        assert por_clave["CASA-A"].destajo_total == Decimal("80.00")

    def test_el_sub_ensamble_no_se_cuenta_aparte_de_sus_propios_conceptos(self) -> None:
        """Si se sumara también la línea de RECAMARA-A (nivel 1, tipo
        ENSAMBLE) el destajo se contaría dos veces: una por la línea del
        sub-ensamble y otra por sus conceptos hoja."""
        calculada = explotar_ensamble("CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS)
        grupos = agrupar_contratacion(calculada.lineas)
        total = sum((g.destajo_total for g in grupos), Decimal(0))
        assert total == calculada.precio.destajo.monto == Decimal("400.00")

    def test_sin_destajo_no_hay_grupo(self) -> None:
        composicion = {
            "ENS-SOLO-MATERIAL": [concepto("EST-PISO", "1", OrigenCantidadEnsamble.MANUAL)],
        }
        calculada = explotar_ensamble(
            "ENS-SOLO-MATERIAL", composiciones=composicion, precios_concepto=_PRECIOS
        )
        assert agrupar_contratacion(calculada.lineas) == ()


class TestObservacionTasa:
    def test_el_divisor_no_puede_ser_cero_ni_negativo(self) -> None:
        with pytest.raises(ErrorDeAPU, match="no puede ser cero"):
            ObservacionTasa(prototipo_clave="CAS-1", numerador=Decimal(100), divisor=Decimal(0))
        with pytest.raises(ErrorDeAPU, match="no puede ser cero"):
            ObservacionTasa(prototipo_clave="CAS-1", numerador=Decimal(100), divisor=Decimal(-1))

    def test_la_razon_es_numerador_entre_divisor(self) -> None:
        obs = ObservacionTasa(prototipo_clave="CAS-1", numerador=Decimal(100), divisor=Decimal(4))
        assert obs.razon == Decimal(25)


class TestCalcularTasa:
    def test_exige_al_menos_dos_observaciones(self) -> None:
        with pytest.raises(CohorteInsuficiente):
            calcular_tasa([ObservacionTasa(prototipo_clave="CAS-1", numerador=Decimal(100), divisor=Decimal(1))])

    def test_reproduce_el_cv_real_de_cimentacion_contra_desplante(self) -> None:
        """cerebro CONOCIMIENTO.md §5.7 / skill erp-parametrico §5: los
        siete prototipos reales, cimentación medida contra el área de
        desplante de su propia losa (B-52/D-312) — "los siete caen en el
        mismo rango, CV 6.0%". Verificado con los $/m² de desplante que el
        skill reporta ya calculados para cada uno."""
        valores_reales = {
            "Zafiro 1.0": "1039",
            "Rubi": "1048",
            "Zafiro Plus": "1078",
            "Jade": "1053",
            "Diamante -": "1206",
            "Diamante +": "1201",
            "Oro": "1082",
        }
        observaciones = [
            ObservacionTasa(prototipo_clave=clave, numerador=Decimal(valor), divisor=Decimal(1))
            for clave, valor in valores_reales.items()
        ]
        resultado = calcular_tasa(observaciones)
        assert resultado.n == 7
        assert resultado.tasa == Decimal("1101.000000")
        # El skill redondea a un decimal ("CV 6.0%"); aquí se compara con
        # esa misma precisión para no exigir más de lo que la fuente trae.
        assert round(resultado.dispersion, 1) == Decimal("6.0")

    def test_la_dispersion_es_poblacional_no_de_muestra(self) -> None:
        """Mismo caso que arriba: con desviación de muestra (n-1) el CV
        saldría 6.52%, no 6.0% — la diferencia que decidió esta regla."""
        valores = ["1039", "1048", "1078", "1053", "1206", "1201", "1082"]
        observaciones = [
            ObservacionTasa(prototipo_clave=f"P{i}", numerador=Decimal(v), divisor=Decimal(1))
            for i, v in enumerate(valores)
        ]
        resultado = calcular_tasa(observaciones)
        assert resultado.dispersion != Decimal("6.5151")
        assert round(resultado.dispersion, 1) == Decimal("6.0")

    def test_dos_tasas_iguales_dan_dispersion_cero(self) -> None:
        observaciones = [
            ObservacionTasa(prototipo_clave="A", numerador=Decimal(100), divisor=Decimal(1)),
            ObservacionTasa(prototipo_clave="B", numerador=Decimal(100), divisor=Decimal(1)),
        ]
        resultado = calcular_tasa(observaciones)
        assert resultado.tasa == Decimal("100.000000")
        assert resultado.dispersion == Decimal("0.0000")

    def test_los_prototipos_vienen_ordenados_y_sin_depender_del_orden_de_entrada(self) -> None:
        a = ObservacionTasa(prototipo_clave="ZZZ", numerador=Decimal(10), divisor=Decimal(1))
        b = ObservacionTasa(prototipo_clave="AAA", numerador=Decimal(20), divisor=Decimal(1))
        assert calcular_tasa([a, b]).prototipos == ("AAA", "ZZZ")


class TestRecetaPorConcepto:
    """CASA-A del fixture de arriba: 2 recámaras (MURO×4, PISO×1) + losa suelta."""

    composicion = TestExplosionDeCosto.composicion

    def test_suma_la_cantidad_de_un_concepto_repetido_por_dos_caminos(self) -> None:
        calculada = explotar_ensamble(
            "CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS
        )
        receta = receta_por_concepto(calculada.lineas)

        assert receta["EST-MURO"] == ValorPartida(
            cantidad=Decimal("8"), precio_unitario=Decimal("100")
        )
        assert receta["EST-PISO"] == ValorPartida(
            cantidad=Decimal("2"), precio_unitario=Decimal("50")
        )
        assert receta["EST-LOSA"] == ValorPartida(
            cantidad=Decimal("1"), precio_unitario=Decimal("200")
        )

    def test_no_incluye_lineas_de_sub_ensamble(self) -> None:
        calculada = explotar_ensamble(
            "CASA-A", composiciones=self.composicion, precios_concepto=_PRECIOS
        )
        receta = receta_por_concepto(calculada.lineas)
        assert "RECAMARA-A" not in receta


class TestReconciliarGeneracion:
    def test_concepto_sin_partida_previa_es_nuevo(self) -> None:
        resultado = reconciliar_generacion(
            receta={"EST-MURO": ValorPartida(Decimal(8), Decimal(100))},
            existentes={},
        )
        assert [r.estado for r in resultado] == [EstadoRenglonGenerado.NUEVO]
        assert resultado[0].existente is None

    def test_partida_sin_tocar_desde_que_se_generó_se_actualiza(self) -> None:
        snapshot = ValorPartida(Decimal(8), Decimal(100))
        resultado = reconciliar_generacion(
            receta={"EST-MURO": ValorPartida(Decimal(10), Decimal(105))},
            existentes={
                "EST-MURO": PartidaExistente(actual=snapshot, snapshot=snapshot)
            },
        )
        assert [r.estado for r in resultado] == [EstadoRenglonGenerado.ACTUALIZADO]

    def test_partida_editada_a_mano_se_marca_desvinculada(self) -> None:
        snapshot = ValorPartida(Decimal(8), Decimal(100))
        editada = ValorPartida(Decimal(9), Decimal(100))  # el usuario cambió la cantidad
        resultado = reconciliar_generacion(
            receta={"EST-MURO": ValorPartida(Decimal(8), Decimal(100))},
            existentes={
                "EST-MURO": PartidaExistente(actual=editada, snapshot=snapshot)
            },
        )
        assert [r.estado for r in resultado] == [EstadoRenglonGenerado.DESVINCULADO]
        assert resultado[0].existente is not None
        assert resultado[0].existente.actual == editada

    def test_partida_capturada_sin_snapshot_es_conflicto_no_desvinculado(self) -> None:
        """Una partida que coincide en concepto pero nunca la generó ningún
        ensamble (capturada a mano) no es lo mismo que una editada después
        de generarse: no se sabe si es "la misma cosa"."""
        capturada = ValorPartida(Decimal(8), Decimal(100))
        resultado = reconciliar_generacion(
            receta={"EST-MURO": ValorPartida(Decimal(8), Decimal(100))},
            existentes={
                "EST-MURO": PartidaExistente(actual=capturada, snapshot=None)
            },
        )
        assert [r.estado for r in resultado] == [EstadoRenglonGenerado.CONFLICTO]

    def test_concepto_que_ya_no_esta_en_la_receta_sobra_y_no_se_borra_sola(self) -> None:
        snapshot = ValorPartida(Decimal(1), Decimal(200))
        resultado = reconciliar_generacion(
            receta={},
            existentes={
                "EST-LOSA": PartidaExistente(actual=snapshot, snapshot=snapshot)
            },
        )
        assert [r.estado for r in resultado] == [EstadoRenglonGenerado.SOBRA]
        assert resultado[0].receta is None

    def test_clasifica_varios_conceptos_a_la_vez_y_ordena_por_clave(self) -> None:
        snapshot_piso = ValorPartida(Decimal(2), Decimal(50))
        resultado = reconciliar_generacion(
            receta={
                "EST-MURO": ValorPartida(Decimal(8), Decimal(100)),  # nuevo
                "EST-PISO": ValorPartida(Decimal(2), Decimal(50)),  # actualizado
            },
            existentes={
                "EST-PISO": PartidaExistente(actual=snapshot_piso, snapshot=snapshot_piso),
                "EST-LOSA": PartidaExistente(  # sobra
                    actual=ValorPartida(Decimal(1), Decimal(200)),
                    snapshot=ValorPartida(Decimal(1), Decimal(200)),
                ),
            },
        )
        assert [(r.clave_concepto, r.estado) for r in resultado] == [
            ("EST-LOSA", EstadoRenglonGenerado.SOBRA),
            ("EST-MURO", EstadoRenglonGenerado.NUEVO),
            ("EST-PISO", EstadoRenglonGenerado.ACTUALIZADO),
        ]


class TestAccionesPermitidas:
    """Qué se le puede hacer a cada renglón que no se escribe solo.

    La asimetría es la regla: no existe una acción que saque algo del
    presupuesto. Lo más que se hace es dejarlo aparte o usar el ensamble."""

    def test_lo_que_se_escribe_solo_no_admite_ninguna_decision(self) -> None:
        assert acciones_permitidas(EstadoRenglonGenerado.NUEVO) == frozenset()
        assert acciones_permitidas(EstadoRenglonGenerado.ACTUALIZADO) == frozenset()

    def test_una_partida_editada_a_mano_solo_puede_volver_al_ensamble(self) -> None:
        """Dejarla aparte duplicaría el concepto: la regeneración lo crearía
        de nuevo como NUEVO. Conservar su valor es no decidir nada."""
        assert acciones_permitidas(EstadoRenglonGenerado.DESVINCULADO) == {
            AccionResolucion.USAR_ENSAMBLE
        }

    def test_una_partida_capturada_puede_ser_la_misma_cosa_o_otra(self) -> None:
        assert acciones_permitidas(EstadoRenglonGenerado.CONFLICTO) == {
            AccionResolucion.USAR_ENSAMBLE,
            AccionResolucion.DEJAR_APARTE,
        }

    def test_lo_que_ya_no_esta_en_la_receta_solo_se_puede_soltar(self) -> None:
        """No hay receta que usar. Y no hay "quitar": el residuo es lo que
        mide cobertura y nada sale del presupuesto sin que el usuario decida."""
        assert acciones_permitidas(EstadoRenglonGenerado.SOBRA) == {
            AccionResolucion.DEJAR_APARTE
        }

    def test_ningun_estado_ofrece_quitar_ni_borrar(self) -> None:
        todas = {a for e in EstadoRenglonGenerado for a in acciones_permitidas(e)}
        assert {a.value for a in todas} == {"usar_ensamble", "dejar_aparte"}


class TestModosQueSonEvidencia:
    def test_por_defecto_cuentan_las_medidas_y_las_cargadas(self) -> None:
        assert set(MODOS_POR_DEFECTO) == {ModoCantidad.MEDIDA, ModoCantidad.CARGADA}

    def test_se_normalizan_sin_repetir_y_en_orden_fijo(self) -> None:
        assert validar_modos_aceptados(["medida", "cargada", "medida"]) == (
            ModoCantidad.CARGADA,
            ModoCantidad.MEDIDA,
        )

    def test_la_capturada_se_acepta_si_se_pide(self) -> None:
        assert ModoCantidad.CAPTURADA in validar_modos_aceptados(["capturada", "medida"])

    @pytest.mark.parametrize("circular", ["heredada", "estimada"])
    def test_lo_circular_nunca_es_evidencia(self, circular: str) -> None:
        with pytest.raises(ErrorDeAPU, match="circular"):
            validar_modos_aceptados(["medida", circular])

    def test_sin_ninguno_no_hay_con_que_medir(self) -> None:
        with pytest.raises(ErrorDeAPU, match="al menos un origen"):
            validar_modos_aceptados([])

    def test_un_origen_desconocido_se_rechaza(self) -> None:
        with pytest.raises(ErrorDeAPU, match="no es un origen"):
            validar_modos_aceptados(["inventada"])


def partida(
    clave: str, cantidad: str, importe: str, modo: ModoCantidad | None = ModoCantidad.MEDIDA
) -> PartidaDePrototipo:
    return PartidaDePrototipo(
        concepto_clave=clave,
        cantidad=Decimal(cantidad),
        importe=Decimal(importe),
        modo_cantidad=modo,
    )


def prototipo_de_cimentacion(desplante: str, costo: str, modo: ModoCantidad | None = ModoCantidad.MEDIDA):
    return [
        partida("CIM-01", "1", costo, modo),
        partida("DESPLANTE", desplante, "0", modo),
    ]


class TestProponerTasa:
    def _proponer(self, prototipos, **kw):
        return proponer_tasa(
            prototipos, claves_del_ensamble={"CIM-01"}, clave_divisor="DESPLANTE", **kw
        )

    def test_reproduce_el_cv_de_los_siete_prototipos_desde_sus_presupuestos(self) -> None:
        """Mismos siete $/m² de desplante del skill (CV 6.0%), pero ahora
        saliendo de partidas reales: cada prototipo con su propio desplante y
        su propio costo, no del cociente ya hecho."""
        razones = {
            "Zafiro 1.0": ("1039", "170"),
            "Rubi": ("1048", "185"),
            "Zafiro Plus": ("1078", "190"),
            "Jade": ("1053", "160"),
            "Diamante -": ("1206", "140"),
            "Diamante +": ("1201", "145"),
            "Oro": ("1082", "200"),
        }
        prototipos = {
            clave: prototipo_de_cimentacion(desplante, str(Decimal(razon) * Decimal(desplante)))
            for clave, (razon, desplante) in razones.items()
        }
        propuesta = self._proponer(prototipos)
        assert propuesta.calculada is not None
        assert propuesta.calculada.n == 7
        assert propuesta.calculada.tasa == Decimal("1101.000000")
        assert round(propuesta.calculada.dispersion, 1) == Decimal("6.0")
        assert propuesta.descartadas == ()
        assert propuesta.cohorte_declarada == 7

    def test_cada_prototipo_se_normaliza_con_su_propio_divisor(self) -> None:
        propuesta = self._proponer(
            {
                "A": prototipo_de_cimentacion("100", "100000"),
                "B": prototipo_de_cimentacion("200", "200000"),
            }
        )
        assert propuesta.calculada is not None
        assert propuesta.calculada.tasa == Decimal("1000.000000")
        assert propuesta.calculada.dispersion == Decimal("0.0000")
        assert [u.razon for u in propuesta.usadas] == [Decimal(1000), Decimal(1000)]

    def test_un_prototipo_sin_presupuesto_se_descarta_y_dice_por_que(self) -> None:
        propuesta = self._proponer(
            {
                "A": prototipo_de_cimentacion("100", "100000"),
                "B": prototipo_de_cimentacion("100", "110000"),
                "C": None,
            }
        )
        assert [d.prototipo_clave for d in propuesta.descartadas] == ["C"]
        assert propuesta.descartadas[0].motivo is MotivoDescarte.SIN_PRESUPUESTO
        assert propuesta.calculada is not None and propuesta.calculada.n == 2

    @pytest.mark.parametrize("desplante", ["0", "-5"])
    def test_sin_divisor_util_no_entra(self, desplante: str) -> None:
        propuesta = self._proponer(
            {
                "A": prototipo_de_cimentacion("100", "100000"),
                "B": prototipo_de_cimentacion(desplante, "110000"),
            }
        )
        assert propuesta.descartadas[0].motivo is MotivoDescarte.SIN_DIVISOR

    def test_un_prototipo_que_no_trae_el_divisor_no_entra(self) -> None:
        propuesta = self._proponer({"A": [partida("CIM-01", "1", "100")]})
        assert propuesta.descartadas[0].motivo is MotivoDescarte.SIN_DIVISOR

    def test_si_le_falta_un_concepto_del_ensamble_no_entra(self) -> None:
        """Con un concepto de menos el costo sale a la baja, y la tasa con él."""
        propuesta = proponer_tasa(
            {
                "A": [
                    partida("CIM-01", "1", "100000"),
                    partida("CIM-02", "1", "20000"),
                    partida("DESPLANTE", "100", "0"),
                ],
                "B": [partida("CIM-01", "1", "100000"), partida("DESPLANTE", "100", "0")],
            },
            claves_del_ensamble={"CIM-01", "CIM-02"},
            clave_divisor="DESPLANTE",
        )
        assert [u.prototipo_clave for u in propuesta.usadas] == ["A"]
        assert propuesta.descartadas[0].motivo is MotivoDescarte.FALTAN_CONCEPTOS
        assert "CIM-02" in propuesta.descartadas[0].detalle

    def test_sumar_conceptos_del_ensamble_para_el_costo(self) -> None:
        propuesta = proponer_tasa(
            {
                "A": [
                    partida("CIM-01", "1", "60000"),
                    partida("CIM-02", "1", "40000"),
                    partida("DESPLANTE", "100", "0"),
                ],
                "B": [
                    partida("CIM-01", "1", "120000"),
                    partida("CIM-02", "1", "80000"),
                    partida("DESPLANTE", "200", "0"),
                ],
            },
            claves_del_ensamble={"CIM-01", "CIM-02"},
            clave_divisor="DESPLANTE",
        )
        assert [u.numerador for u in propuesta.usadas] == [Decimal(100000), Decimal(200000)]
        assert propuesta.calculada is not None
        assert propuesta.calculada.tasa == Decimal("1000.000000")

    def test_lo_capturado_no_es_evidencia_por_defecto(self) -> None:
        propuesta = self._proponer(
            {
                "A": prototipo_de_cimentacion("100", "100000"),
                "B": prototipo_de_cimentacion("100", "110000"),
                "C": prototipo_de_cimentacion("100", "90000", ModoCantidad.CAPTURADA),
            }
        )
        assert [u.prototipo_clave for u in propuesta.usadas] == ["A", "B"]
        descartada = propuesta.descartadas[0]
        assert descartada.motivo is MotivoDescarte.CANTIDAD_SIN_EVIDENCIA
        assert "capturada" in descartada.detalle

    def test_lo_capturado_entra_si_se_acepta_a_sabiendas(self) -> None:
        propuesta = self._proponer(
            {
                "A": prototipo_de_cimentacion("100", "100000"),
                "B": prototipo_de_cimentacion("100", "110000"),
                "C": prototipo_de_cimentacion("100", "90000", ModoCantidad.CAPTURADA),
            },
            modos_aceptados=["medida", "cargada", "capturada"],
        )
        assert propuesta.descartadas == ()
        assert propuesta.calculada is not None and propuesta.calculada.n == 3
        assert ModoCantidad.CAPTURADA in propuesta.modos_aceptados
        assert ModoCantidad.CAPTURADA in propuesta.usadas[2].modos

    @pytest.mark.parametrize("modo", [ModoCantidad.HEREDADA, ModoCantidad.ESTIMADA])
    def test_lo_circular_no_entra_aunque_se_pida(self, modo: ModoCantidad) -> None:
        with pytest.raises(ErrorDeAPU, match="circular"):
            self._proponer(
                {"A": prototipo_de_cimentacion("100", "100000", modo)},
                modos_aceptados=["medida", modo],
            )

    @pytest.mark.parametrize("modo", [ModoCantidad.HEREDADA, ModoCantidad.ESTIMADA])
    def test_una_cantidad_circular_en_un_prototipo_lo_deja_fuera(self, modo: ModoCantidad) -> None:
        propuesta = self._proponer(
            {
                "A": prototipo_de_cimentacion("100", "100000"),
                "B": prototipo_de_cimentacion("100", "110000"),
                "C": prototipo_de_cimentacion("100", "999999", modo),
            }
        )
        assert propuesta.descartadas[0].motivo is MotivoDescarte.CANTIDAD_SIN_EVIDENCIA

    def test_una_cantidad_de_origen_desconocido_no_es_evidencia(self) -> None:
        propuesta = self._proponer({"A": prototipo_de_cimentacion("100", "100000", None)})
        assert propuesta.descartadas[0].motivo is MotivoDescarte.CANTIDAD_SIN_EVIDENCIA
        assert "desconocido" in propuesta.descartadas[0].detalle

    def test_basta_con_que_una_cantidad_del_divisor_no_sea_evidencia(self) -> None:
        mezcla = [
            partida("CIM-01", "1", "100000", ModoCantidad.MEDIDA),
            partida("DESPLANTE", "100", "0", ModoCantidad.CAPTURADA),
        ]
        propuesta = self._proponer({"A": mezcla})
        assert propuesta.descartadas[0].motivo is MotivoDescarte.CANTIDAD_SIN_EVIDENCIA

    def test_con_un_solo_prototipo_no_hay_dispersion_que_medir(self) -> None:
        propuesta = self._proponer({"A": prototipo_de_cimentacion("100", "100000")})
        assert propuesta.calculada is None
        assert len(propuesta.usadas) == 1

    def test_una_cohorte_vacia_no_calcula_nada(self) -> None:
        propuesta = self._proponer({})
        assert propuesta.calculada is None
        assert propuesta.cohorte_declarada == 0

    def test_los_prototipos_salen_ordenados_por_clave(self) -> None:
        propuesta = self._proponer(
            {
                "ZZZ": prototipo_de_cimentacion("100", "100000"),
                "AAA": prototipo_de_cimentacion("100", "100000"),
                "MMM": None,
            }
        )
        assert [u.prototipo_clave for u in propuesta.usadas] == ["AAA", "ZZZ"]
        assert [d.prototipo_clave for d in propuesta.descartadas] == ["MMM"]
