"""Las reglas de la solicitud capturada sobre el plano (fase S2): qué medida cabe, qué total se pide, qué avisa una parte autorizada."""

from __future__ import annotations

from decimal import Decimal
from typing import ClassVar

import pytest

from obractrl.domain.cuantificacion.solicitud_en_plano import (
    ObjetivoDeMarca,
    aviso_de_parte,
    cantidad_de_marca,
    diferencia_de_linea,
    resumir_diferencias,
    total_pedido,
    validar_marca,
    validar_para_enviar,
)
from obractrl.domain.obras.control_cambio import ErrorDeControlDeCambio, TipoControlCambio
from obractrl.domain.shared.diccionario import MedidaCuantificacion, Rol

D = Decimal


def _validar(**cambios: object) -> MedidaCuantificacion:
    datos: dict = {"rol": Rol.RESIDENTE, "unidad": "m2", "medida": "area", "factor": D(1), "escala_calibrada": True}
    datos.update(cambios)
    return validar_marca(**datos)


class TestValidarMarca:
    def test_un_area_cabe_en_m2(self) -> None:
        assert _validar() is MedidaCuantificacion.AREA

    def test_una_linea_sobre_m2_cabe_porque_el_factor_la_vuelve_area(self) -> None:
        assert _validar(medida="longitud", factor=D(3)) is MedidaCuantificacion.LONGITUD

    def test_un_conteo_no_cabe_en_m2(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _validar(medida="conteo")
        assert error.value.campo == "medida"

    def test_un_area_no_cabe_en_piezas(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio):
            _validar(unidad="pza", medida="area")

    def test_un_conteo_no_necesita_escala(self) -> None:
        assert _validar(unidad="pza", medida="conteo", escala_calibrada=False) is MedidaCuantificacion.CONTEO

    def test_sin_escala_no_se_mide_un_area(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _validar(escala_calibrada=False)
        assert error.value.campo == "escala"

    def test_una_unidad_que_no_se_reconoce_admite_cualquier_medida(self) -> None:
        assert _validar(unidad="rollo", medida="perimetro") is MedidaCuantificacion.PERIMETRO

    @pytest.mark.parametrize("rol", [Rol.CONTROL_OBRA, Rol.SUPERVISOR, Rol.SUPER_INTENDENTE, Rol.COSTOS])
    def test_solo_el_residente_marca(self, rol: Rol) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _validar(rol=rol)
        assert error.value.campo == "rol"

    @pytest.mark.parametrize("factor", [D(0), D(-1)])
    def test_el_factor_es_positivo(self, factor: Decimal) -> None:
        with pytest.raises(ErrorDeControlDeCambio):
            _validar(factor=factor)

    def test_una_medida_inventada_no_pasa(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio):
            _validar(medida="volumen")


def test_la_cantidad_de_una_marca_es_medida_por_factor_a_seis_decimales() -> None:
    assert cantidad_de_marca(D("12.3456789"), D(2)) == D("24.691358")
    assert cantidad_de_marca(D(40), D(1)) == D("40.000000")


class TestTotalPedido:
    def test_mas_cantidad_suma_lo_marcado_a_lo_autorizado(self) -> None:
        assert total_pedido(tipo=TipoControlCambio.EXTRA_CATALOGO, base_vigente=D(100), adicional=D(40)) == D(140)

    def test_con_techo_ya_subido_se_suma_sobre_el_techo(self) -> None:
        assert total_pedido(tipo=TipoControlCambio.EXTRA_CATALOGO, base_vigente=D(130), adicional=D(60)) == D(190)

    @pytest.mark.parametrize("tipo", [TipoControlCambio.ALTA_CATALOGO, TipoControlCambio.FUERA_CATALOGO])
    def test_trabajo_nuevo_es_lo_marcado(self, tipo: TipoControlCambio) -> None:
        assert total_pedido(tipo=tipo, base_vigente=None, adicional=D("9.5")) == D("9.5")


class TestObjetivo:
    def test_mas_cantidad_pide_actividad(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            ObjetivoDeMarca(TipoControlCambio.EXTRA_CATALOGO).validar()
        assert error.value.campo == "actividad_id"

    def test_alta_pide_concepto(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            ObjetivoDeMarca(TipoControlCambio.ALTA_CATALOGO).validar()
        assert error.value.campo == "concepto_id"

    def test_fuera_de_catalogo_pide_descripcion_y_unidad_y_nadie_inventa_clave(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            ObjetivoDeMarca(TipoControlCambio.FUERA_CATALOGO, unidad_id="u").validar()
        assert error.value.campo == "descripcion"
        with pytest.raises(ErrorDeControlDeCambio) as error:
            ObjetivoDeMarca(TipoControlCambio.FUERA_CATALOGO, descripcion="Registro").validar()
        assert error.value.campo == "unidad_id"

    def test_una_sustitucion_se_pide_tecleada(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            ObjetivoDeMarca(TipoControlCambio.SUSTITUCION, descripcion="x", unidad_id="u").validar()
        assert error.value.campo == "tipo"

    def test_la_descripcion_se_limpia(self) -> None:
        assert ObjetivoDeMarca(TipoControlCambio.FUERA_CATALOGO, descripcion="  Demoler   muro ", unidad_id="u").descripcion_limpia() == "Demoler muro"


class TestAvisoDeParte:
    @pytest.mark.parametrize("estado", ["cuantificando", "enviada_presupuesto", "por_validar", None, "inventado"])
    def test_una_parte_aun_en_revision_no_avisa(self, estado: str | None) -> None:
        assert aviso_de_parte("PB · Muros", estado) is None

    @pytest.mark.parametrize("estado", ["autorizada", "enviada_programa", "programada", "asignada"])
    def test_una_parte_autorizada_o_mas_adelante_avisa_que_la_solicitud_convive(self, estado: str) -> None:
        aviso = aviso_de_parte("PB · Muros", estado)
        assert aviso is not None and aviso.estado == estado and aviso.parte == "PB · Muros"
        assert "convive" in aviso.texto and "no la reabre" in aviso.texto


def test_la_diferencia_pone_proyecto_contra_proyecto_mas_solicitud_con_su_costo() -> None:
    r = diferencia_de_linea(
        linea_id="l", tipo=TipoControlCambio.EXTRA_CATALOGO, descripcion="Muro", unidad="m2", cant_base=D(100), cant_autorizada=D(130),
        agrega=D(60), precio_unitario=D("250.50"), aviso=aviso_de_parte("PB", "asignada"),
    )
    assert (r.proyecto, r.techo_vigente, r.agrega, r.con_solicitud) == (D(100), D(130), D(60), D(190))
    assert r.importe == D("15030.00") and r.nueva is False and r.aviso is not None


def test_lo_nuevo_no_tiene_proyecto_y_lo_suyo_es_todo_lo_marcado() -> None:
    r = diferencia_de_linea(
        linea_id="l", tipo=TipoControlCambio.FUERA_CATALOGO, descripcion="Registro", unidad="pza", cant_base=None, cant_autorizada=None,
        agrega=D(3), precio_unitario=D(0),
    )
    assert (r.proyecto, r.techo_vigente, r.con_solicitud, r.nueva) == (D(0), D(0), D(3), True)


def test_el_resumen_suma_importes_y_cuenta_avisos() -> None:
    a = diferencia_de_linea(linea_id="a", tipo=TipoControlCambio.EXTRA_CATALOGO, descripcion="A", unidad="m2", cant_base=D(10), cant_autorizada=None, agrega=D(2), precio_unitario=D(100), aviso=aviso_de_parte("P", "autorizada"))
    b = diferencia_de_linea(linea_id="b", tipo=TipoControlCambio.ALTA_CATALOGO, descripcion="B", unidad="m2", cant_base=None, cant_autorizada=None, agrega=D(5), precio_unitario=D(10))
    resumen = resumir_diferencias([a, b])
    assert resumen.importe == D("250.00") and resumen.n_con_aviso == 1


class TestValidarParaEnviar:
    LINEA: ClassVar[dict] = {"tipo": "extra_catalogo", "justificacion": "Falta el eje 3", "cantidad": D(140)}

    def test_un_borrador_completo_se_envia_con_el_motivo_limpio(self) -> None:
        assert validar_para_enviar(motivo="  Faltó   el eje 3 ", lineas=[self.LINEA]) == "Faltó el eje 3"

    def test_sin_motivo_no(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_para_enviar(motivo=" ", lineas=[self.LINEA])
        assert error.value.campo == "motivo"

    def test_sin_lineas_no(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_para_enviar(motivo="x", lineas=[])
        assert error.value.campo == "lineas"

    def test_cada_linea_lleva_su_justificacion(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_para_enviar(motivo="x", lineas=[{**self.LINEA, "justificacion": " "}])
        assert error.value.campo == "justificacion"

    def test_fuera_de_catalogo_pide_unidad(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_para_enviar(motivo="x", lineas=[{**self.LINEA, "tipo": "fuera_catalogo"}])
        assert error.value.campo == "unidad_id"
