"""Ampliación de construcción: una extensión de la misma obra (S5 de la solicitud de cambio, D-660).

Lo que estas pruebas fijan:

 1. Una ampliación es **una etapa o un nivel nuevo** con nombre y m² estimados; una etapa cuelga de un nivel y un nivel
    nuevo no cuelga de nada.
 2. Es una línea más de la solicitud: **no abre control de cambio** (no se agrupa por tipo), no pide precio a Control y se
    valida al armar la solicitud.
 3. Las claves del nivel y la etapa nuevos **no las escribe nadie**: salen de la obra y un consecutivo.
 4. El precio por m² manda así: el pactado de la obra, el de la organización, el de lista (D-535).
 5. La cotización de referencia **solo existe si la causa es la petición nueva del cliente** y es m² por precio.
 6. Dar de alta un nivel es de Control de obra: el Super intendente no.

Módulo puro: sin BD, sin reloj (§12.11).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.obras.ampliacion_de_obra import (
    OrigenDelPrecioM2,
    TipoDeAmpliacion,
    clave_de_ampliacion,
    cotizacion_de_referencia,
    es_ampliacion,
    exigir_que_pueda_ampliar,
    precio_m2_vigente,
    prefijo_de_clave,
    validar_ampliacion,
    validar_precio_m2,
)
from obractrl.domain.obras.control_cambio import ErrorDeControlDeCambio, TipoControlCambio
from obractrl.domain.obras.solicitud_de_cambio import (
    LineaDeSolicitud,
    SolicitudDeCambioDeObra,
    agrupar_por_tipo,
    pide_precio_de_control,
    validar_decisiones,
)
from obractrl.domain.shared.diccionario import Rol

OBRA = "11111111-1111-1111-1111-111111111111"
NIVEL = "55555555-5555-5555-5555-555555555555"


def _linea(**cambios: object) -> LineaDeSolicitud:
    base: dict[str, object] = {
        "tipo": "ampliacion",
        "cantidad": Decimal("120"),
        "justificacion": "El cliente quiere una recámara más",
        "descripcion": "Planta alta",
        "ampliacion_tipo": "nivel",
    }
    base.update(cambios)
    return LineaDeSolicitud(**base)  # type: ignore[arg-type]


def _solicitud(*lineas: LineaDeSolicitud) -> SolicitudDeCambioDeObra:
    return SolicitudDeCambioDeObra.crear(obra_id=OBRA, motivo="Ampliación", lineas=lineas, rol=Rol.RESIDENTE)


class TestValidarAmpliacion:
    def test_un_nivel_nuevo_con_nombre_y_m2(self) -> None:
        pedida = validar_ampliacion(tipo="nivel", nombre="  Planta   alta ", m2_estimados=Decimal("120"), nivel_id=None)
        assert pedida.tipo is TipoDeAmpliacion.NIVEL
        assert pedida.nombre == "Planta alta"
        assert pedida.m2_estimados == 120
        assert pedida.nivel_id is None

    def test_una_etapa_cuelga_de_un_nivel(self) -> None:
        pedida = validar_ampliacion(tipo="etapa", nombre="Cimentación del cuarto", m2_estimados=Decimal("18.5"), nivel_id=NIVEL)
        assert pedida.tipo is TipoDeAmpliacion.ETAPA
        assert pedida.nivel_id == NIVEL

    @pytest.mark.parametrize(
        ("datos", "campo"),
        [
            ({"tipo": None}, "ampliacion_tipo"),
            ({"tipo": "obra"}, "ampliacion_tipo"),
            ({"nombre": "   "}, "descripcion"),
            ({"nombre": None}, "descripcion"),
            ({"nombre": "x" * 121}, "descripcion"),
            ({"m2_estimados": Decimal(0)}, "cantidad"),
            ({"m2_estimados": Decimal("-3")}, "cantidad"),
            ({"tipo": "etapa", "nivel_id": None}, "ampliacion_nivel_id"),
            ({"tipo": "nivel", "nivel_id": NIVEL}, "ampliacion_nivel_id"),
        ],
    )
    def test_lo_incompleto_no_vale(self, datos: dict, campo: str) -> None:
        base = {"tipo": "nivel", "nombre": "Planta alta", "m2_estimados": Decimal("120"), "nivel_id": None}
        base.update(datos)
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_ampliacion(**base)
        assert error.value.campo == campo


class TestEnLaSolicitud:
    def test_la_ampliacion_es_una_linea_valida_del_residente(self) -> None:
        solicitud = _solicitud(_linea())
        assert [str(ln.tipo) for ln in solicitud.lineas] == ["ampliacion"]

    def test_se_puede_pedir_junto_a_los_otros_tipos(self) -> None:
        extra = LineaDeSolicitud(
            tipo=TipoControlCambio.EXTRA_CATALOGO,
            cantidad=Decimal("130"),
            justificacion="Falta el eje 3",
            actividad_id="22222222-2222-2222-2222-222222222222",
        )
        assert len(_solicitud(_linea(), extra).lineas) == 2

    def test_se_valida_al_armar_la_solicitud(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _solicitud(_linea(ampliacion_tipo=None))
        assert error.value.campo == "ampliacion_tipo"
        with pytest.raises(ErrorDeControlDeCambio) as error:
            _solicitud(_linea(justificacion=""))
        assert error.value.campo == "justificacion"

    def test_no_se_agrupa_en_un_control_de_cambio(self) -> None:
        filas = [
            {"id": "a", "tipo": "ampliacion"},
            {"id": "b", "tipo": "extra_catalogo"},
        ]
        grupos = agrupar_por_tipo(filas)
        assert [tipo for tipo, _ in grupos] == [TipoControlCambio.EXTRA_CATALOGO]

    def test_una_ampliacion_no_pide_precio_a_control(self) -> None:
        assert pide_precio_de_control({"tipo": "ampliacion", "concepto_id": None}) is False

    def test_autorizarla_no_lleva_precio(self) -> None:
        decisiones = validar_decisiones([{"id": "a", "tipo": "ampliacion", "descripcion": "Planta alta"}], por_defecto=True)
        assert decisiones[0].autorizada is True
        assert decisiones[0].precio_unitario is None

    def test_rechazarla_pide_el_motivo_como_cualquier_linea(self) -> None:
        with pytest.raises(ErrorDeControlDeCambio) as error:
            validar_decisiones([{"id": "a", "tipo": "ampliacion", "descripcion": "Planta alta"}], por_defecto=False)
        assert error.value.campo == "nota"

    def test_es_ampliacion(self) -> None:
        assert es_ampliacion({"tipo": "ampliacion"}) is True
        assert es_ampliacion({"tipo": "extra_catalogo"}) is False
        assert es_ampliacion({}) is False


class TestClaves:
    def test_nadie_escribe_la_clave(self) -> None:
        assert clave_de_ampliacion("OBRA 01", TipoDeAmpliacion.NIVEL, 1) == "AMP-OBRA-01-N1"
        assert clave_de_ampliacion("F1", TipoDeAmpliacion.ETAPA, 12) == "AMP-F1-E12"

    def test_el_prefijo_separa_niveles_de_etapas(self) -> None:
        assert prefijo_de_clave("F1", TipoDeAmpliacion.NIVEL) == "AMP-F1-N"
        assert prefijo_de_clave("F1", TipoDeAmpliacion.ETAPA) == "AMP-F1-E"


class TestPrecioPorM2:
    def test_manda_el_pactado_de_la_obra(self) -> None:
        precio = precio_m2_vigente(pactado=Decimal("15000"), de_la_organizacion=Decimal("16000"))
        assert (precio.precio, precio.origen) == (Decimal("15000"), OrigenDelPrecioM2.PACTADO)

    def test_sin_pactado_manda_el_de_la_organizacion(self) -> None:
        precio = precio_m2_vigente(pactado=None, de_la_organizacion=Decimal("16000"))
        assert (precio.precio, precio.origen) == (Decimal("16000"), OrigenDelPrecioM2.ORGANIZACION)

    def test_sin_nada_manda_el_de_lista(self) -> None:
        precio = precio_m2_vigente(pactado=None, de_la_organizacion=None)
        assert (precio.precio, precio.origen) == (Decimal("17000"), OrigenDelPrecioM2.LISTA)

    def test_un_precio_en_cero_no_cuenta(self) -> None:
        assert precio_m2_vigente(pactado=Decimal(0), de_la_organizacion=Decimal(0)).origen is OrigenDelPrecioM2.LISTA

    def test_el_pactado_es_mayor_que_cero_y_va_a_centavos(self) -> None:
        assert validar_precio_m2(Decimal("15500.506")) == Decimal("15500.51")
        for malo in (None, Decimal(0), Decimal("-1")):
            with pytest.raises(ErrorDeControlDeCambio) as error:
                validar_precio_m2(malo)
            assert error.value.campo == "precio_m2"


class TestCotizacionDeReferencia:
    def test_con_la_peticion_del_cliente_son_m2_por_precio(self) -> None:
        assert cotizacion_de_referencia(
            causa="peticion_nueva_del_cliente", m2=Decimal("120"), precio_m2=Decimal("17000")
        ) == Decimal("2040000.00")

    def test_a_centavos(self) -> None:
        assert cotizacion_de_referencia(
            causa="peticion_nueva_del_cliente", m2=Decimal("10.333"), precio_m2=Decimal("17000.10")
        ) == Decimal("175662.03")

    @pytest.mark.parametrize(
        "causa",
        [None, "", "mejora_de_proyecto", "omision_de_proyecto", "contrato_cambiado_sin_propagar", "error_de_ejecucion"],
    )
    def test_con_otra_causa_o_sin_causa_no_hay_nada_que_cotizar(self, causa: str | None) -> None:
        assert cotizacion_de_referencia(causa=causa, m2=Decimal("120"), precio_m2=Decimal("17000")) is None


class TestQuienAmplia:
    def test_solo_control_de_obra_da_de_alta_un_nivel(self) -> None:
        exigir_que_pueda_ampliar(Rol.CONTROL_OBRA)
        for rol in (Rol.SUPER_INTENDENTE, Rol.RESIDENTE, Rol.SUPERVISOR, Rol.COSTOS):
            with pytest.raises(ErrorDeControlDeCambio) as error:
                exigir_que_pueda_ampliar(rol)
            assert error.value.campo == "rol"
