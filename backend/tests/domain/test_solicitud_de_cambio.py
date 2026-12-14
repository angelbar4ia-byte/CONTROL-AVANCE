"""Solicitud de cambio: el SOV de obra con líneas tecleadas (D-557 a D-559, D-660).

Lo que estas pruebas fijan:

 1. **Solo el residente solicita; solo Control de obra y el Super intendente
    resuelven.** Quien pide no autoriza lo suyo.
 2. **Cada línea pide lo suyo según su tipo**, y todas llevan justificación.
 3. **No se inventan claves ni conceptos:** lo fuera de catálogo se pide con
    descripción y unidad, sin precio pactado.
 4. **Autorizar pide causa (una de las nueve), impacto y orden de cambio;
    rechazar pide el motivo** (el rastro).
 5. **Una solicitud de tipos mezclados se parte por tipo**, en el orden en que
    se aplican: primero lo que da de alta, al final la sustitución.
 6. **Autorización parcial (S2.5):** Control decide cada línea; rechazar una pide
    su nota; autorizar un trabajo fuera de catálogo pide el precio que fija
    Control; el estatus de la solicitud sale de sus líneas (autorizada, rechazada
    o parcial).

Módulo puro: sin BD, sin reloj (§12.11).
"""

from __future__ import annotations

from decimal import Decimal
from typing import ClassVar

import pytest

from obractrl.domain.obras.control_cambio import (
    ErrorDeControlDeCambio,
    TipoControlCambio,
)
from obractrl.domain.obras.solicitud_de_cambio import (
    DecisionDeLinea,
    EstatusSolicitudCambio,
    LineaDeSolicitud,
    SolicitudDeCambioDeObra,
    agrupar_por_tipo,
    estatus_de_la_solicitud,
    pide_precio_de_control,
    validar_decisiones,
    validar_resolucion,
    validar_resolucion_por_lineas,
)
from obractrl.domain.shared.diccionario import Rol

OBRA = "11111111-1111-1111-1111-111111111111"
ACT = "22222222-2222-2222-2222-222222222222"
ACT_VIEJA = "33333333-3333-3333-3333-333333333333"
CONCEPTO = "44444444-4444-4444-4444-444444444444"
UNIDAD = "55555555-5555-5555-5555-555555555555"


def _extra(**cambios: object) -> LineaDeSolicitud:
    datos: dict[str, object] = {
        "tipo": TipoControlCambio.EXTRA_CATALOGO,
        "cantidad": Decimal("130"),
        "justificacion": "Falta el eje 3",
        "actividad_id": ACT,
    }
    datos.update(cambios)
    return LineaDeSolicitud(**datos)  # type: ignore[arg-type]


def _crear(lineas: tuple[LineaDeSolicitud, ...], **cambios: object) -> SolicitudDeCambioDeObra:
    datos: dict[str, object] = {
        "obra_id": OBRA,
        "motivo": "El proyecto no traía el eje 3",
        "lineas": lineas,
        "rol": Rol.RESIDENTE,
    }
    datos.update(cambios)
    return SolicitudDeCambioDeObra.crear(**datos)  # type: ignore[arg-type]


class TestQuienSolicita:
    def test_el_residente_solicita(self) -> None:
        assert _crear((_extra(),)).obra_id == OBRA

    @pytest.mark.parametrize(
        "rol", [Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.SUPERVISOR]
    )
    def test_nadie_mas_solicita(self, rol: Rol) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((_extra(),), rol=rol)
        assert error.value.campo == "rol"

    def test_el_motivo_es_obligatorio_y_se_limpia(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((_extra(),), motivo="   ")
        assert error.value.campo == "motivo"
        assert _crear((_extra(),), motivo="  eje   3 ").motivo == "eje 3"

    def test_sin_lineas_no_pide_nada(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear(())
        assert error.value.campo == "lineas"


class TestCadaLineaPideLoSuyo:
    def test_toda_linea_lleva_justificacion(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((_extra(justificacion=" "),))
        assert error.value.campo == "justificacion"

    def test_la_cantidad_es_positiva(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((_extra(cantidad=Decimal(0)),))
        assert error.value.campo == "cantidad"

    def test_mas_cantidad_dice_de_que_actividad(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((_extra(actividad_id=None),))
        assert error.value.campo == "actividad_id"

    def test_traer_del_catalogo_pide_el_concepto(self) -> None:
        linea = LineaDeSolicitud(
            tipo=TipoControlCambio.ALTA_CATALOGO,
            cantidad=Decimal(5),
            justificacion="Faltaba",
        )
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((linea,))
        assert error.value.campo == "concepto_id"
        completa = LineaDeSolicitud(
            tipo=TipoControlCambio.ALTA_CATALOGO,
            cantidad=Decimal(5),
            justificacion="Faltaba",
            concepto_id=CONCEPTO,
        )
        assert _crear((completa,)).lineas[0].concepto_id == CONCEPTO

    def test_una_sustitucion_dice_a_quien_reemplaza(self) -> None:
        linea = LineaDeSolicitud(
            tipo=TipoControlCambio.SUSTITUCION,
            cantidad=Decimal(5),
            justificacion="Cambio de material",
            concepto_id=CONCEPTO,
        )
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((linea,))
        assert error.value.campo == "sustituye_a"

    def test_fuera_de_catalogo_se_pide_con_descripcion_y_unidad_sin_precio(self) -> None:
        sin_descripcion = LineaDeSolicitud(
            tipo=TipoControlCambio.FUERA_CATALOGO,
            cantidad=Decimal(3),
            justificacion="Apareció en obra",
            unidad_id=UNIDAD,
        )
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((sin_descripcion,))
        assert error.value.campo == "descripcion"

        sin_unidad = LineaDeSolicitud(
            tipo=TipoControlCambio.FUERA_CATALOGO,
            cantidad=Decimal(3),
            justificacion="Apareció en obra",
            descripcion="Demoler muro",
        )
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((sin_unidad,))
        assert error.value.campo == "unidad_id"

        # El precio no es requisito: lo da de alta Control, no se inventa aquí.
        completa = LineaDeSolicitud(
            tipo=TipoControlCambio.FUERA_CATALOGO,
            cantidad=Decimal(3),
            justificacion="Apareció en obra",
            descripcion="Demoler muro",
            unidad_id=UNIDAD,
        )
        assert _crear((completa,)).lineas[0].precio_unitario == 0

    def test_la_causa_propuesta_es_una_de_las_nueve(self) -> None:
        assert (
            str(_crear((_extra(),), causa_propuesta="omision_de_proyecto").causa_propuesta)
            == "omision_de_proyecto"
        )
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _crear((_extra(),), causa_propuesta="porque_si")
        assert error.value.campo == "causa_propuesta"
        assert _crear((_extra(),)).causa_propuesta is None


class TestResolucion:
    def _validar(self, **cambios: object):
        datos: dict[str, object] = {
            "rol": Rol.CONTROL_OBRA,
            "autorizada": True,
            "causa": "omision_de_proyecto",
            "impacto": "Sube $18,000 al costo; la paga la empresa",
            "orden_cambio": "OC-2026-014",
            "nota": None,
        }
        datos.update(cambios)
        return validar_resolucion(**datos)  # type: ignore[arg-type]

    def test_control_y_el_super_intendente_resuelven(self) -> None:
        assert self._validar().autorizada
        assert self._validar(rol=Rol.SUPER_INTENDENTE).autorizada

    @pytest.mark.parametrize("rol", [Rol.RESIDENTE, Rol.SUPERVISOR])
    def test_quien_pide_no_resuelve(self, rol: Rol) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            self._validar(rol=rol)
        assert error.value.campo == "rol"

    @pytest.mark.parametrize(
        ("campo", "valor"),
        [("causa", None), ("impacto", "  "), ("orden_cambio", "")],
    )
    def test_autorizar_pide_causa_impacto_y_orden(self, campo: str, valor: object) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            self._validar(**{campo: valor})
        assert error.value.campo == campo

    def test_la_causa_es_una_de_las_nueve(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            self._validar(causa="otra")
        assert error.value.campo == "causa"

    def test_rechazar_pide_el_motivo(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            self._validar(autorizada=False, nota=" ")
        assert error.value.campo == "nota"
        rechazo = self._validar(autorizada=False, causa=None, impacto=None, orden_cambio=None, nota="Ya estaba en el alcance")
        assert not rechazo.autorizada
        assert rechazo.nota == "Ya estaba en el alcance"


class TestAgruparPorTipo:
    def test_parte_por_tipo_en_el_orden_en_que_se_aplican(self) -> None:
        lineas = [
            {"tipo": "sustitucion", "n": 1},
            {"tipo": "extra_catalogo", "n": 2},
            {"tipo": "alta_catalogo", "n": 3},
            {"tipo": "extra_catalogo", "n": 4},
            {"tipo": "fuera_catalogo", "n": 5},
        ]
        grupos = agrupar_por_tipo(lineas)
        assert [tipo for tipo, _ in grupos] == [
            TipoControlCambio.ALTA_CATALOGO,
            TipoControlCambio.FUERA_CATALOGO,
            TipoControlCambio.EXTRA_CATALOGO,
            TipoControlCambio.SUSTITUCION,
        ]
        assert [ln["n"] for ln in dict(grupos)[TipoControlCambio.EXTRA_CATALOGO]] == [2, 4]

    def test_un_tipo_ausente_no_abre_nada(self) -> None:
        assert [t for t, _ in agrupar_por_tipo([{"tipo": "extra_catalogo"}])] == [
            TipoControlCambio.EXTRA_CATALOGO
        ]


def _fila(n: int, tipo: str, **extra: object) -> dict[str, object]:
    return {"id": f"L{n}", "tipo": tipo, "descripcion": f"línea {n}", **extra}


class TestAutorizacionParcial:
    LINEAS: ClassVar[list[dict[str, object]]] = [
        _fila(1, "extra_catalogo"),
        _fila(2, "fuera_catalogo"),
        _fila(3, "alta_catalogo", concepto_id=CONCEPTO),
    ]

    def test_sin_decisiones_toma_el_valor_por_defecto_como_en_s1(self) -> None:
        todo = validar_decisiones(
            [_fila(1, "extra_catalogo"), _fila(3, "alta_catalogo", concepto_id=CONCEPTO)],
            por_defecto=True,
        )
        assert [d.autorizada for d in todo] == [True, True]
        nada = validar_decisiones(self.LINEAS, por_defecto=False, nota_general="Ya estaba en el alcance")
        assert [d.autorizada for d in nada] == [False, False, False]
        assert {d.nota for d in nada} == {"Ya estaba en el alcance"}

    def test_rechazar_una_linea_pide_su_nota(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_decisiones(
                [_fila(1, "extra_catalogo")],
                por_defecto=True,
                decisiones=[DecisionDeLinea("L1", False, "  ")],
            )
        assert error.value.campo == "nota"

    def test_rechazar_todo_sin_ninguna_nota_no_pasa(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_decisiones(self.LINEAS, por_defecto=False)
        assert error.value.campo == "nota"

    def test_autorizar_lo_fuera_de_catalogo_pide_el_precio_de_control(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_decisiones(self.LINEAS, por_defecto=True)
        assert error.value.campo == "precio_unitario"
        with pytest.raises(ErrorDeControlDeCambio):
            validar_decisiones(
                self.LINEAS,
                por_defecto=True,
                decisiones=[DecisionDeLinea("L2", True, None, Decimal("0"))],
            )
        decididas = validar_decisiones(
            self.LINEAS,
            por_defecto=True,
            decisiones=[DecisionDeLinea("L2", True, None, Decimal("350.50"))],
        )
        assert decididas[1].precio_unitario == Decimal("350.50")

    def test_una_partida_del_catalogo_no_pide_precio_pero_lo_admite(self) -> None:
        assert not pide_precio_de_control(_fila(3, "alta_catalogo", concepto_id=CONCEPTO))
        assert not pide_precio_de_control(_fila(1, "extra_catalogo"))
        assert pide_precio_de_control(_fila(2, "fuera_catalogo"))
        # Una sustitución con concepto del catálogo ya trae su precio; sin concepto, no.
        assert not pide_precio_de_control(_fila(4, "sustitucion", concepto_id=CONCEPTO))
        assert pide_precio_de_control(_fila(5, "sustitucion", concepto_id=None))
        with pytest.raises(ErrorDeControlDeCambio):
            validar_decisiones(
                [_fila(3, "alta_catalogo", concepto_id=CONCEPTO)],
                por_defecto=True,
                decisiones=[DecisionDeLinea("L3", True, None, Decimal("-1"))],
            )

    def test_una_linea_ajena_o_repetida_no_pasa(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as ajena:
            validar_decisiones(self.LINEAS, por_defecto=True, decisiones=[DecisionDeLinea("X", False, "n")])
        assert ajena.value.campo == "lineas"
        with pytest.raises(ErrorDeControlDeCambio) as repetida:
            validar_decisiones(
                self.LINEAS,
                por_defecto=True,
                decisiones=[DecisionDeLinea("L1", False, "a"), DecisionDeLinea("L1", True)],
            )
        assert repetida.value.campo == "lineas"

    def test_el_estatus_sale_de_las_lineas(self) -> None:
        def d(*valores: bool) -> list[DecisionDeLinea]:
            return [DecisionDeLinea(f"L{i}", v, None if v else "no") for i, v in enumerate(valores)]

        assert estatus_de_la_solicitud(d(True, True)) is EstatusSolicitudCambio.AUTORIZADA
        assert estatus_de_la_solicitud(d(False, False)) is EstatusSolicitudCambio.RECHAZADA
        assert estatus_de_la_solicitud(d(True, False, True)) is EstatusSolicitudCambio.PARCIAL
        with pytest.raises(ErrorDeControlDeCambio):
            estatus_de_la_solicitud([])

    def test_el_encabezado_pide_causa_impacto_y_orden_si_algo_se_autoriza(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_resolucion_por_lineas(
                rol=Rol.CONTROL_OBRA, hay_autorizadas=True,
                causa=None, impacto="x", orden_cambio="OC", nota=None,
            )
        assert error.value.campo == "causa"
        ok = validar_resolucion_por_lineas(
            rol=Rol.CONTROL_OBRA, hay_autorizadas=True,
            causa="mejora_de_proyecto", impacto="x", orden_cambio="OC-1", nota=None,
        )
        assert ok.autorizada and ok.orden_cambio == "OC-1"

    def test_si_nada_se_autoriza_no_hace_falta_causa_ni_orden(self) -> None:
        ok = validar_resolucion_por_lineas(
            rol=Rol.SUPER_INTENDENTE, hay_autorizadas=False,
            causa=None, impacto=None, orden_cambio=None, nota=None,
        )
        assert not ok.autorizada

    def test_solo_control_y_super_intendente_resuelven(self) -> None:
        for rol in (Rol.RESIDENTE, Rol.SUPERVISOR):
            for hay in (True, False):
                with pytest.raises(ErrorDeControlDeCambio) as error:
                    validar_resolucion_por_lineas(
                        rol=rol, hay_autorizadas=hay,
                        causa="mejora_de_proyecto", impacto="x", orden_cambio="OC", nota="n",
                    )
                assert error.value.campo == "rol"
