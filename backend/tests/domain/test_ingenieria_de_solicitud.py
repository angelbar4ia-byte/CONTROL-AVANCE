"""Ingeniería de la diferencia para compras: el delta, los insumos y la requisición (S4).

Puro: sin BD. Lo que pesa es que la cantidad sea la **adicional** —no el total— y que
la requisición consolide por insumo y agrupe por proveedor sin inventar nada.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.adapters.export.csv_ingenieria import insumos_a_csv, requisiciones_a_csv
from obractrl.domain.catalogos.apu import Componente, explotar
from obractrl.domain.obras.control_cambio import TipoControlCambio
from obractrl.domain.obras.ingenieria_de_solicitud import (
    InsumoDelCatalogo,
    LineaAutorizada,
    agrupar_requisiciones,
    calcular_insumos_de_linea,
    cantidad_adicional,
    folio_legible,
    motivo_sin_insumos,
    normalizar_proveedor,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion

D = Decimal


def _catalogo() -> dict[str, InsumoDelCatalogo]:
    def i(clave, tipo, costo, proveedor=None):
        return InsumoDelCatalogo(
            insumo_id=f"id-{clave}", clave=clave, descripcion=f"Desc {clave}", unidad="u",
            tipo=tipo, costo=D(costo), proveedor_sugerido=proveedor,
        )

    return {
        "CEM": i("CEM", "material", 200, " Cementos  del Norte "),
        "ARE": i("ARE", "material", 300),
        "OFI": i("OFI", "mano_obra", 500),
    }


def _explosion():
    composiciones = {
        "MURO": [
            Componente(CategoriaExplosion.MATERIAL, D("0.5"), clave_insumo="CEM", orden=0),
            Componente(CategoriaExplosion.MATERIAL, D("0.1"), clave_insumo="ARE", orden=1),
            Componente(CategoriaExplosion.MANO_OBRA, D("1"), clave_insumo="OFI", orden=2),
            Componente(CategoriaExplosion.AUXILIAR, D("2"), clave_concepto="AUX", orden=3),
        ],
        "AUX": [Componente(CategoriaExplosion.MATERIAL, D("0.1"), clave_insumo="CEM")],
    }
    costos = {"CEM": D(200), "ARE": D(300), "OFI": D(500)}
    return explotar("MURO", composiciones=composiciones, costos_insumo=costos)


def _linea(delta, clave="MURO", tipo=TipoControlCambio.EXTRA_CATALOGO, precio=None):
    return LineaAutorizada(
        linea_id="L1", tipo=tipo, cantidad_adicional=delta, concepto_clave=clave,
        descripcion="Muro", precio_autorizado=precio,
    )


class TestDelta:
    def test_mas_cantidad_es_el_total_menos_el_techo(self) -> None:
        assert cantidad_adicional(
            tipo=TipoControlCambio.EXTRA_CATALOGO, cantidad=D(130), techo_vigente=D(100)
        ) == D("30")

    def test_el_techo_manda_sobre_la_base_y_nunca_sale_negativo(self) -> None:
        assert cantidad_adicional(
            tipo=TipoControlCambio.EXTRA_CATALOGO, cantidad=D(120), techo_vigente=D(130)
        ) == D(0)

    @pytest.mark.parametrize(
        "tipo",
        [TipoControlCambio.ALTA_CATALOGO, TipoControlCambio.FUERA_CATALOGO, TipoControlCambio.SUSTITUCION],
    )
    def test_el_trabajo_nuevo_es_su_cantidad(self, tipo) -> None:
        assert cantidad_adicional(tipo=tipo, cantidad=D("12.5"), techo_vigente=D(999)) == D("12.5")


class TestInsumosDeLinea:
    def test_composicion_por_delta_con_el_auxiliar_anidado(self) -> None:
        insumos, motivo = calcular_insumos_de_linea(_linea(D(30)), _explosion(), _catalogo())
        assert motivo is None
        por_clave = {i.insumo_clave: i for i in insumos}
        assert por_clave["CEM"].cantidad_por_unidad == D("0.7")  # 0.5 + 2 × 0.1
        assert por_clave["CEM"].cantidad == D("21")
        assert por_clave["CEM"].importe == D("4200.00")
        assert por_clave["CEM"].proveedor == "Cementos del Norte"
        assert por_clave["ARE"].cantidad == D("3")
        assert por_clave["OFI"].tipo == "mano_obra"
        assert {i.cantidad_adicional for i in insumos} == {D(30)}

    def test_sin_concepto_es_fuera_de_catalogo_y_no_inventa_insumos(self) -> None:
        insumos, motivo = calcular_insumos_de_linea(
            _linea(D("12.5"), clave=None, precio=D("350.50")), None, _catalogo()
        )
        assert insumos == []
        assert motivo is not None and motivo.motivo == "fuera_de_catalogo"
        assert motivo.importe == D("4381.25")

    def test_concepto_sin_apu_es_sin_composicion(self) -> None:
        insumos, motivo = calcular_insumos_de_linea(_linea(D(5)), None, _catalogo())
        assert insumos == [] and motivo.motivo == "sin_composicion"

    def test_delta_cero_y_delta_perdido(self) -> None:
        assert calcular_insumos_de_linea(_linea(D(0)), _explosion(), _catalogo())[1].motivo == "sin_cantidad"
        assert calcular_insumos_de_linea(_linea(None), _explosion(), _catalogo())[1].motivo == "sin_delta"

    def test_motivo_de_lo_ya_guardado_coincide(self) -> None:
        assert motivo_sin_insumos(concepto_clave=None, cantidad_adicional=D(1), tiene_insumos=False) == "fuera_de_catalogo"
        assert motivo_sin_insumos(concepto_clave="X", cantidad_adicional=D(1), tiene_insumos=False) == "sin_composicion"
        assert motivo_sin_insumos(concepto_clave="X", cantidad_adicional=D(0), tiene_insumos=False) == "sin_cantidad"
        assert motivo_sin_insumos(concepto_clave="X", cantidad_adicional=None, tiene_insumos=False) == "sin_delta"
        assert motivo_sin_insumos(concepto_clave="X", cantidad_adicional=D(1), tiene_insumos=True) is None


class TestRequisicion:
    def test_solo_materiales_agrupados_por_proveedor_y_sin_proveedor_al_final(self) -> None:
        insumos, _ = calcular_insumos_de_linea(_linea(D(30)), _explosion(), _catalogo())
        grupos = agrupar_requisiciones(insumos)
        assert [g.proveedor for g in grupos] == ["Cementos del Norte", ""]
        assert [r.insumo_clave for r in grupos[0].renglones] == ["CEM"]
        assert [r.insumo_clave for r in grupos[1].renglones] == ["ARE"]  # la mano de obra no se pide

    def test_el_mismo_insumo_de_dos_lineas_se_suma(self) -> None:
        uno, _ = calcular_insumos_de_linea(_linea(D(30)), _explosion(), _catalogo())
        dos, _ = calcular_insumos_de_linea(_linea(D(10)), _explosion(), _catalogo())
        grupos = agrupar_requisiciones([*uno, *dos])
        cemento = grupos[0].renglones[0]
        assert cemento.cantidad == D("28")  # 21 + 7
        assert cemento.importe == D("5600.00")
        assert cemento.costo_unitario == D("200")

    def test_dos_escrituras_del_mismo_proveedor_son_un_grupo(self) -> None:
        a, _ = calcular_insumos_de_linea(_linea(D(1)), _explosion(), _catalogo())
        cat = _catalogo()
        cat["ARE"] = InsumoDelCatalogo("id-ARE", "ARE", "Arena", "u", "material", D(300), "CEMENTOS DEL NORTE")
        b, _ = calcular_insumos_de_linea(_linea(D(1)), _explosion(), cat)
        grupos = agrupar_requisiciones([i for i in a if i.insumo_clave == "CEM"] + b)
        assert len(grupos) == 1 and {r.insumo_clave for r in grupos[0].renglones} == {"CEM", "ARE"}

    def test_sin_materiales_no_hay_requisicion(self) -> None:
        assert agrupar_requisiciones([]) == []

    def test_helpers(self) -> None:
        assert folio_legible(7) == "REQ-0007"
        assert normalizar_proveedor("  Aceros   Ruiz ") == "Aceros Ruiz"
        assert normalizar_proveedor(None) == ""


class TestCsv:
    def test_un_texto_que_parece_formula_se_neutraliza(self) -> None:
        cuerpo = insumos_a_csv(
            obra="=OBRA", solicitud_id="s", orden_cambio="+1",
            insumos=[{
                "linea_id": "L1", "orden": 0, "insumo_clave": "CEM", "descripcion": "@x",
                "tipo": "material", "unidad": "kg", "proveedor": "", "cantidad_adicional": "30",
                "cantidad_por_unidad": "0.7", "cantidad": "21", "costo_unitario": "200", "importe": "4200",
            }],
        )
        assert cuerpo.startswith("\ufeffOBRA,SOLICITUD")
        assert "'=OBRA" in cuerpo and "'+1" in cuerpo and "'@x" in cuerpo

    def test_las_anuladas_no_salen(self) -> None:
        cuerpo = requisiciones_a_csv(
            obra="O", solicitud_id="s", orden_cambio=None,
            requisiciones=[
                {"estatus": "anulada", "folio": 1, "proveedor": "A", "renglones": []},
                {"estatus": "borrador", "folio": 2, "proveedor": "", "orden_cambio": "OC-1", "renglones": [
                    {"insumo_clave": "ARE", "descripcion": "Arena", "unidad": "m3", "cantidad": "3",
                     "costo_unitario": "300", "importe": "900"}]},
            ],
        )
        lineas = cuerpo.strip().splitlines()
        assert len(lineas) == 2
        assert "REQ-0002" in lineas[1] and "SIN PROVEEDOR" in lineas[1] and "OC-1" in lineas[1]
