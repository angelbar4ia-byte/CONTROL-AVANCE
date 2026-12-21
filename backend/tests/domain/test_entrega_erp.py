"""Entrega al ERP externo (S6): el esquema, la fila, el hash y los roles, sin base de datos."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from obractrl.adapters.export.entrega_erp import a_csv, nombre_de_archivo
from obractrl.domain.obras.entrega_erp import (
    CAMPOS_DE_LINEAS,
    ESQUEMA_VERSION,
    HOJAS,
    ErrorDeEntregaAlErp,
    armar_fila,
    armar_fila_insumo,
    armar_fila_requisicion,
    diccionario_de,
    exigir_que_entregue,
    exigir_rango,
    folio_de_solicitud,
    hash_del_paquete,
    quien_paga_de_la_causa,
)
from obractrl.domain.shared.diccionario import Rol


def _registro(**cambios: object) -> dict:
    base = {
        "id": "id-linea", "solicitud_id": "id-solicitud", "folio": 7, "orden": 0,
        "tipo": "extra_catalogo", "cantidad": Decimal("130"), "cantidad_medida": None,
        "origen": "tecleada", "precio_unitario": Decimal(0), "precio_autorizado": None,
        "justificacion": "Falta el eje 3", "autorizado_en": datetime(2026, 12, 15, 18, 30, tzinfo=UTC),
        "estatus_solicitud": "autorizada", "motivo": "Cambios", "causa": "peticion_nueva_del_cliente",
        "impacto": "Sube", "orden_cambio": "OC-1",
        "solicitado_en": datetime(2026, 12, 14, 16, 0, tzinfo=UTC), "obra_clave": "FRESNO 01",
        "cant_base": Decimal("100"), "cantidad_techo_anterior": None,
        "solicitado_por_nombre": "Rita", "autorizado_por_nombre": "Carlos",
    }
    return {**base, **cambios}


def test_los_campos_del_esquema_son_unicos_y_los_que_arma_la_fila() -> None:
    nombres = [c.nombre for c in CAMPOS_DE_LINEAS]
    assert len(nombres) == len(set(nombres))
    assert list(armar_fila(_registro())) == nombres
    assert ESQUEMA_VERSION == "1.0"


def test_el_diccionario_describe_cada_campo() -> None:
    d = diccionario_de("lineas")
    assert [c["campo"] for c in d] == [c.nombre for c in CAMPOS_DE_LINEAS]
    assert all(c["descripcion"] and c["tipo"] for c in d)
    # Los campos con lista cerrada la declaran.
    assert "extra_catalogo" in next(c for c in d if c["campo"] == "tipo_linea")["valores"]
    assert "peticion_nueva_del_cliente" in next(c for c in d if c["campo"] == "causa")["valores"]


def test_mas_cantidad_parte_del_techo_anterior_o_de_la_base() -> None:
    sin_previa = armar_fila(_registro())
    assert (sin_previa["cantidad_anterior"], sin_previa["cantidad_delta"]) == ("100", "30")
    con_previa = armar_fila(_registro(cantidad=Decimal("150"), cantidad_techo_anterior=Decimal("130")))
    assert (con_previa["cantidad_anterior"], con_previa["cantidad_delta"]) == ("130", "20")
    # Una línea del plano sabe exactamente lo que agregó.
    plano = armar_fila(_registro(origen="plano", cantidad=Decimal("112.5"), cantidad_medida=Decimal("12.5")))
    assert (plano["cantidad_anterior"], plano["cantidad_delta"]) == ("100", "12.5")


def test_lo_nuevo_es_todo_delta() -> None:
    fila = armar_fila(_registro(tipo="alta_catalogo", cantidad=Decimal("25.500000")))
    assert (fila["cantidad_anterior"], fila["cantidad_autorizada"], fila["cantidad_delta"]) == ("0", "25.5", "25.5")


def test_el_precio_dice_de_donde_sale_y_el_importe_es_delta_por_precio() -> None:
    sin = armar_fila(_registro())
    assert (sin["precio_fuente"], sin["precio_unitario"], sin["importe"]) == ("sin_precio", "", "")
    estimado = armar_fila(_registro(precio_unitario=Decimal("10")))
    assert (estimado["precio_fuente"], estimado["importe"]) == ("estimado_del_residente", "300")
    control = armar_fila(_registro(precio_unitario=Decimal("10"), precio_autorizado=Decimal("12.5")))
    assert (control["precio_fuente"], control["precio_unitario"], control["importe"]) == (
        "autorizado_por_control", "12.5", "375",
    )


def test_fechas_en_utc_con_z_y_folio_con_ceros() -> None:
    fila = armar_fila(_registro())
    assert fila["autorizado_en"] == "2026-12-15T18:30:00Z"
    assert fila["folio_solicitud"] == "SC-000007" == folio_de_solicitud(7)
    assert fila["numero_linea"] == "1"


@pytest.mark.parametrize(
    ("causa", "paga"),
    [
        ("error_de_ejecucion", "contratista"),
        ("mejora_de_proyecto", "empresa"),  # D-559: la mejora la paga la empresa
        ("omision_de_proyecto", "empresa"),
        ("necesario_para_ejecutar", "empresa"),
        ("omision_de_presupuesto", "empresa"),
        ("peticion_nueva_del_cliente", "cliente"),
        ("contrato_cambiado_sin_propagar", "cliente"),
        ("falta_de_insumos", "no_aplica"),
        ("temporalidad_o_clima", "depende_de_dano"),
        (None, ""),
    ],
)
def test_quien_paga_sigue_d559(causa: str | None, paga: str) -> None:
    assert quien_paga_de_la_causa(causa) == paga


def test_el_hash_no_depende_del_formato_ni_de_la_hora_pero_si_del_contenido() -> None:
    filas = [armar_fila(_registro())]
    mismo = [armar_fila(_registro(autorizado_en=datetime(2026, 12, 15, 18, 30, 0, 999, tzinfo=UTC)))]
    assert hash_del_paquete({"lineas": filas}) == hash_del_paquete({"lineas": mismo})
    otro = [armar_fila(_registro(cantidad=Decimal("131")))]
    assert hash_del_paquete({"lineas": filas}) != hash_del_paquete({"lineas": otro})
    assert len(hash_del_paquete({})) == 64


def test_el_hash_cambia_si_cambia_cualquier_hoja_del_paquete() -> None:
    lineas = [armar_fila(_registro())]
    sin = hash_del_paquete({"lineas": lineas})
    con_insumo = hash_del_paquete({"lineas": lineas, "insumos_compras": [armar_fila_insumo(_insumo())]})
    con_req = hash_del_paquete({"lineas": lineas, "requisiciones": [armar_fila_requisicion(_requisicion())]})
    assert len({sin, con_insumo, con_req}) == 3


def _insumo(**cambios: object) -> dict:
    base = {
        "linea_id": "id-linea", "insumo_clave": "CEM-001", "descripcion": "Cemento", "tipo": "material",
        "unidad": "kg", "proveedor": "", "cantidad_adicional": Decimal("30"),
        "cantidad_por_unidad": Decimal("0.25"), "cantidad": Decimal("7.5"),
        "costo_unitario": Decimal("145.2"), "importe": Decimal("1089.00"),
        "orden": 1, "folio": 123, "orden_cambio": "OC-1", "obra_clave": "FRESNO 01",
    }
    return {**base, **cambios}


def _requisicion(**cambios: object) -> dict:
    base = {
        "folio_requisicion": 7, "proveedor": "Cemex", "estatus": "borrador", "orden_cambio": "OC-1",
        "folio": 123, "obra_clave": "FRESNO 01", "insumo_clave": "CEM-001", "descripcion": "Cemento",
        "unidad": "kg", "cantidad": Decimal("15"), "costo_unitario": Decimal("145.2"),
        "importe": Decimal("2178.00"),
    }
    return {**base, **cambios}


def test_las_hojas_de_compras_arman_sus_campos_y_los_folios() -> None:
    insumo = armar_fila_insumo(_insumo())
    assert list(insumo) == [c.nombre for c in HOJAS["insumos_compras"].campos]
    assert (insumo["folio_solicitud"], insumo["numero_linea"], insumo["cantidad"]) == ("SC-000123", "2", "7.5")
    req = armar_fila_requisicion(_requisicion())
    assert list(req) == [c.nombre for c in HOJAS["requisiciones"].campos]
    assert (req["folio_requisicion"], req["folio_solicitud"], req["importe"]) == ("REQ-0007", "SC-000123", "2178")


def test_el_delta_congelado_de_s4_manda_y_nunca_es_negativo() -> None:
    fila = armar_fila(_registro(cantidad_adicional=Decimal("18")))
    assert (fila["cantidad_anterior"], fila["cantidad_delta"]) == ("112", "18")
    # Una línea que baja el techo no entrega un delta negativo.
    baja = armar_fila(_registro(cantidad=Decimal("90"), cantidad_techo_anterior=Decimal("100")))
    assert baja["cantidad_delta"] == "0"


def test_entregan_control_costos_y_super_intendente() -> None:
    exigir_que_entregue(Rol.CONTROL_OBRA)
    exigir_que_entregue(Rol.COSTOS)
    exigir_que_entregue(Rol.SUPER_INTENDENTE)
    for rol in (Rol.RESIDENTE, Rol.SUPERVISOR):
        with pytest.raises(ErrorDeEntregaAlErp):
            exigir_que_entregue(rol)


def test_el_rango_de_fechas_no_puede_ir_al_reves() -> None:
    exigir_rango(date(2026, 1, 1), date(2026, 1, 1))
    exigir_rango(None, date(2026, 1, 1))
    with pytest.raises(ErrorDeEntregaAlErp):
        exigir_rango(date(2026, 2, 1), date(2026, 1, 1))


def test_el_csv_lleva_bom_coma_crlf_y_encabezados_fijos() -> None:
    contenido = a_csv("lineas", [armar_fila(_registro())])
    assert contenido.startswith("\ufeff".encode())
    texto = contenido.decode("utf-8")
    assert "\r\n" in texto
    filas = list(csv.reader(io.StringIO(texto.lstrip("\ufeff"))))
    assert filas[0] == [c.nombre for c in CAMPOS_DE_LINEAS]
    assert len(filas) == 2


def test_el_csv_no_deja_que_un_texto_se_ejecute_como_formula_pero_deja_los_numeros() -> None:
    fila = armar_fila(_registro(justificacion="=1+1"))
    fila["cantidad_delta"] = "-10"  # un número negativo no es una fórmula
    leido = next(csv.DictReader(io.StringIO(a_csv("lineas", [fila]).decode("utf-8-sig"))))
    assert leido["justificacion"] == "'=1+1"
    assert leido["cantidad_delta"] == "-10"


def test_el_diccionario_tambien_sale_como_csv_y_no_hay_hojas_sin_diccionario() -> None:
    texto = a_csv("diccionario", []).decode("utf-8-sig")
    filas = list(csv.reader(io.StringIO(texto)))
    assert filas[0] == ["hoja", "campo", "tipo", "obligatorio", "valores", "ejemplo", "descripcion"]
    assert len(filas) == 1 + sum(len(h.campos) for h in HOJAS.values())


def test_el_nombre_del_archivo_lleva_obra_numero_y_version() -> None:
    entrega = {"obra_clave": "FRESNO 01", "numero": 12, "esquema_version": "1.0"}
    assert nombre_de_archivo(entrega, "csv") == "entrega-erp-FRESNO-01-0012-v1.0-lineas.csv"
    assert nombre_de_archivo(entrega, "json") == "entrega-erp-FRESNO-01-0012-v1.0.json"
    assert nombre_de_archivo(entrega, "csv", "diccionario").endswith("-diccionario.csv")
