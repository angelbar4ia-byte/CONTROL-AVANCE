"""Escribir en el Excel de un cliente sin tocar lo demás. Los archivos van escritos a mano, como los hacen distintos programas."""

from __future__ import annotations

import io
import re
import zipfile
from decimal import Decimal
from typing import Any

import openpyxl
import pytest

from obractrl.adapters.excel.lector import ErrorDeArchivo
from obractrl.adapters.excel.relleno import ExcelParaLlenar
from obractrl.domain.presupuesto.excel_del_cliente import Celda

_HOJA = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PAQ = "http://schemas.openxmlformats.org/package/2006"
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
# 0: general · 1: número entero · 2: moneda con centavos, en negritas · 3: pesos sin centavos
_ESTILOS = f"""{_XML}<styleSheet xmlns="{_HOJA}"><numFmts count="1"><numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0"/></numFmts>
<fonts count="2"><font/><font><b/></font></fonts><fills count="1"><fill><patternFill/></fill></fills><borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0"/></cellStyleXfs><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="1" applyAlignment="1"><alignment horizontal="right"/></xf>
<xf numFmtId="7" fontId="1"/><xf numFmtId="164"/></cellXfs></styleSheet>"""


def _paquete(hoja: str | bytes, *, resumen: str = "", libro: str = "", partes: dict[str, str | bytes] | None = None, enlace: str = "") -> bytes:
    """Un libro con la hoja «Catálogo» y, si se pide, «Resumen». `partes`: lo demás que lleve dentro. `enlace`: otra relación del libro."""
    hojas = {"xl/worksheets/sheet1.xml": hoja} | ({"xl/worksheets/sheet2.xml": resumen} if resumen else {})
    nombres = '<sheet name="Catálogo" sheetId="1" r:id="rId1"/>' + ('<sheet name="Resumen" sheetId="2" r:id="rId2"/>' if resumen else "")
    relaciones = "".join(f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="{"/" if i == 1 else ""}{n if i == 1 else n[3:]}"/>' for i, n in enumerate(hojas, 1))
    todo: dict[str, str | bytes] = {
        "[Content_Types].xml": f"""{_XML}<Types xmlns="{_PAQ}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>"""
        + "".join(f'<Override PartName="/{n}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for n in hojas)
        + '<Override PartName="/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/>'
        + "".join(f'<Override PartName="/{n}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>' for n in partes or {} if "Strings" in n) +
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": f'{_XML}<Relationships xmlns="{_PAQ}/relationships"><Relationship Id="a" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{_XML}<workbook xmlns="{_HOJA}" xmlns:r="{_REL}"><sheets>{nombres}</sheets>{libro}</workbook>',
        "xl/_rels/workbook.xml.rels": f'{_XML}<Relationships xmlns="{_PAQ}/relationships">{relaciones}<Relationship Id="e" Type="{_REL}/styles" Target="styles.xml"/>'
        f'<Relationship Id="c" Type="{_REL}/calcChain" Target="calcChain.xml"/>{enlace}</Relationships>',
        **hojas, "xl/styles.xml": _ESTILOS, "xl/calcChain.xml": f'{_XML}<calcChain xmlns="{_HOJA}"><c r="F2" i="1"/></calcChain>',
        **(partes or {}),
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in todo.items():
            z.writestr(nombre, datos)
    return salida.getvalue()


def _hoja(filas: str, *, antes: str = "", despues: str = "") -> str:
    return f'{_XML}<worksheet xmlns="{_HOJA}">{antes}<sheetData>{filas}</sheetData>{despues}</worksheet>'


def _partes(contenido: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        assert z.testzip() is None
        return {n: z.read(n) for n in z.namelist()}


def _dinero(lugar: str, valor: str, **mas: Any) -> Celda:
    c = openpyxl.utils.cell.coordinate_from_string(lugar)
    return Celda(c[1], openpyxl.utils.column_index_from_string(c[0]) - 1, Decimal(valor), es_dinero=True, **mas)


def _leer(contenido: bytes, hoja: str = "Catálogo", *, formulas: bool = False) -> Any:
    return openpyxl.load_workbook(io.BytesIO(contenido), data_only=not formulas)[hoja]


_RENGLON = '<row r="2" spans="1:6" ht="30"><c r="A2" t="inlineStr"><is><t>Muro &amp; más</t></is></c><c r="D2" s="1"><v>10</v></c><c r="E2"/><c r="F2" s="2"><f>D2*E2</f><v>0</v></c></row>'


def test_solo_cambia_lo_que_se_escribe_y_lo_que_depende_de_ello() -> None:
    antes = _hoja(_RENGLON + '<row r="3"><c r="F3" s="2"><f>SUM(F2)</f><v>0</v></c><c r="H3"><v>9</v></c></row>', antes='<dimension ref="A2:H3"/>', despues='<drawing r:id="d" xmlns:r="x"/>')
    resumen = _hoja('<row r="1"><c r="A1"><f>Catálogo!F3*2</f></c><c r="B1"><f>1+1</f><v>2</v></c></row>')
    original = _paquete(antes, resumen=resumen, libro='<calcPr calcId="191029" calcMode="manual"/>', partes={"xl/media/logo.png": b"\x89PNG", "xl/vbaProject.bin": b"macros"})
    x = ExcelParaLlenar(original, "Catálogo")
    assert (x.formulas, x.combinadas) == ({(2, 5), (3, 5)}, [])
    lleno = x.llenar([_dinero("E2", "1234.50")])
    a, b = _partes(original), _partes(lleno)
    assert {n for n in a if a[n] != b[n]} == {"xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/workbook.xml", "xl/styles.xml"} and list(a) == list(b)
    assert b["xl/worksheets/sheet1.xml"].decode() == (
        antes.replace('<c r="E2"/>', '<c r="E2" s="4"><v>1234.5</v></c>').replace("<f>D2*E2</f><v>0</v>", "<f>D2*E2</f><v>12345</v>")
        .replace("<f>SUM(F2)</f><v>0</v>", "<f>SUM(F2)</f><v>12345</v>")
    )
    assert (_leer(lleno, "Resumen")["A1"].value, _leer(lleno, "Resumen")["B1"].value) == (24690, 2)
    # Lo que no se supo calcular aquí lo calcula Excel al abrirlo, aunque el libro esté en cálculo manual.
    assert b'<calcPr calcId="191029" calcMode="manual" fullCalcOnLoad="1"/>' in b["xl/workbook.xml"]


@pytest.mark.parametrize(("estilo", "queda"), [("", "#,##0.00"), (' s="1"', "#,##0.00"), (' s="2"', '"$"#,##0.00'), (' s="3"', '"$"#,##0.00')])
def test_un_precio_se_ve_con_centavos_y_lo_demas_del_formato_se_queda(estilo: str, queda: str) -> None:
    lleno = ExcelParaLlenar(_paquete(_hoja(f'<row r="1"><c r="E1"{estilo}/></row>')), "Catálogo").llenar([_dinero("E1", "7")])
    celda = _leer(lleno)["E1"]
    assert (celda.value, celda.number_format.split("_")[0], celda.font.b or False, celda.alignment.horizontal) == (7, queda, estilo == ' s="2"', "right" if estilo == ' s="1"' else None)
    assert len(re.findall(b"<xf ", _partes(lleno)["xl/styles.xml"])) == (5 if estilo == ' s="2"' else 6)


def test_un_texto_se_escribe_tal_cual() -> None:
    lleno = ExcelParaLlenar(_paquete(_hoja('<row r="1"><c r="B1" s="3" t="str"><v>antes</v></c></row>')), "Catálogo").llenar([Celda(1, 1, "UN PESO <& 00/100>"), Celda(1, 0, Decimal(3))])
    assert [c.value for c in _leer(lleno)[1]] == [3, "UN PESO <& 00/100>"] and _leer(lleno)["B1"].number_format == '"$"#,##0'


def test_si_se_escribe_sobre_la_formula_que_otras_copian_las_otras_la_conservan() -> None:
    filas = (
        '<row r="1"><c r="D1"><v>2</v></c><c r="E1"><f t="shared" ref="E1:E4" si="0">D1*$H$1</f><v>6</v></c><c r="H1"><v>3</v></c></row>'
        '<row r="2"><c r="D2"><v>4</v></c><c r="E2"><f t="shared" si="0"/><v>12</v></c></row>'
        '<row r="3"><c r="D3"><v>5</v></c><c r="E3"><f t="shared" si="0"/><v>15</v></c><c r="F3" t="str"><f>IF(E3=100,"sí","no")</f><v>no</v></c></row>'
        '<row r="4"><c r="E4"><f t="shared" si="0"/><v>0</v></c></row>'
    )
    original = _paquete(_hoja(filas))
    lleno = ExcelParaLlenar(original, "Catálogo").llenar([_dinero("E1", "10"), _dinero("E3", "100")])
    assert [c.value for c in _leer(lleno, formulas=True)["E"]] == [10, "=D2*$H$1", 100, "=D4*$H$1"]
    assert [c.value for c in _leer(lleno)["E"]] == [10, 12, 100, 0] and _leer(lleno)["F3"].value == "sí"
    # La lista del orden de cálculo todavía nombraba a E1: con ella, Excel da el archivo por dañado.
    partes = _partes(lleno)
    assert "xl/calcChain.xml" in _partes(original) and "xl/calcChain.xml" not in partes
    assert b"calcChain" not in partes["[Content_Types].xml"] + partes["xl/_rels/workbook.xml.rels"]
    assert b"<calcPr" in partes["xl/workbook.xml"]


def test_agrega_columnas_aunque_las_que_sobraban_esten_ocultas() -> None:
    filas = '<row r="1" spans="1:4"><c r="D1" s="2" t="inlineStr"><is><t>Cantidad</t></is></c></row><row r="2" spans="1:4"><c r="D2" s="1"><v>2</v></c></row><row r="3"/>'
    original = _paquete(_hoja(filas, antes='<dimension ref="A1:D3"/><cols><col min="1" max="4" width="9"/><col min="5" max="16384" width="0" hidden="1" customWidth="1"/></cols>'))
    nuevas = [Celda(1, 4, "Precio", 3), Celda(1, 5, "Con letra", 3), _dinero("E2", "3", modelo=3), Celda(2, 5, "TRES", 0), Celda(3, 4, None, 3)]
    lleno = ExcelParaLlenar(original, "Catálogo").llenar(nuevas)
    hoja = _partes(lleno)["xl/worksheets/sheet1.xml"].decode()
    assert re.findall("<col .*?/>", hoja) == [
        '<col min="1" max="4" width="9"/>', '<col min="5" max="5" width="16" customWidth="1"/>', '<col min="6" max="6" width="48" customWidth="1"/>',
        '<col width="0" hidden="1" customWidth="1" min="7" max="16384"/>',
    ]
    assert 'ref="A1:F3"' in hoja and "spans" not in hoja
    p = _leer(lleno)
    assert ([c.value for c in p[1]][3:], [c.value for c in p[2]][3:]) == (["Cantidad", "Precio", "Con letra"], [2, 3, "TRES"])
    assert (p["E1"].font.b, p["E2"].number_format, p["E2"].alignment.horizontal, p["F2"].number_format) == (True, "#,##0.00", "right", "General")
    # Sin anchos en su archivo, se agregan los de las nuevas antes de las filas.
    sin_anchos = _partes(ExcelParaLlenar(_paquete(_hoja(filas)), "Catálogo").llenar(nuevas))["xl/worksheets/sheet1.xml"]
    assert b'<cols><col min="5" max="5" width="16" customWidth="1"/><col min="6" max="6" width="48" customWidth="1"/></cols><sheetData>' in sin_anchos


def test_una_celda_que_no_esta_en_el_archivo_toma_el_formato_de_su_fila_o_su_columna() -> None:
    antes = '<cols><col min="2" max="3" style="2"/></cols>'
    x = ExcelParaLlenar(_paquete(_hoja('<row r="1"><c r="A1"><v>1</v></c></row><row r="2" s="3" customFormat="1"><c r="A2"><v>1</v></c></row>', antes=antes)), "Catálogo")
    p = _leer(x.llenar([Celda(1, 2, Decimal(5)), Celda(1, 3, Decimal(5)), Celda(2, 2, Decimal(5))]))
    assert (p["C1"].font.b, p["D1"].font.b or False, p["C2"].number_format) == (True, False, '"$"#,##0')


@pytest.mark.parametrize("como", ["prefijo", "utf-16", "sin lugar", "latin-1", "con marca"])
def test_da_igual_con_que_programa_se_hizo(como: str) -> None:
    filas = '<row r="1"><c r="A1" t="inlineStr"><is><t>ñandú</t></is></c><c r="B1"/><c r="C1"><f>B1*2</f><v>0</v></c></row><row r="2"><c r="A2"/></row>'
    hoja: str | bytes = _hoja(filas, despues='<mergeCells count="1"><mergeCell ref="A2:$C$4"/></mergeCells>')
    assert isinstance(hoja, str)
    if como == "prefijo":
        hoja = re.sub(r"<(/?)(?=[a-zA-Z])", r"<\1x:", hoja).replace("xmlns=", "xmlns:x=")
    elif como == "utf-16":
        hoja = hoja.replace("UTF-8", "UTF-16").encode("utf-16")
    elif como == "sin lugar":
        hoja = re.sub(r' r="\w+"', "", hoja)
    elif como == "latin-1":
        hoja = hoja.replace("UTF-8", "ISO-8859-1").encode("latin-1")
    else:
        hoja = b"\xef\xbb\xbf" + hoja.encode()
    x = ExcelParaLlenar(_paquete(hoja), "Catálogo")
    assert (x.combinadas, x.formulas) == ([(2, 0, 4, 2)], {(1, 2)})
    lleno = x.llenar([_dinero("B1", "4.5"), Celda(2, 1, "CUÁTRO")])
    assert [c.value for c in _leer(lleno)[1]] == ["ñandú", 4.5, 9]
    assert "CUÁTRO" in _partes(lleno)["xl/worksheets/sheet1.xml"].decode()


def test_los_textos_compartidos_cuentan_para_las_formulas() -> None:
    textos = f'{_XML}<sst xmlns="{_HOJA}"><si><t>M2</t></si><si><r><t>so</t></r><r><t>lo</t></r><rPh sb="0" eb="1"><t>otro</t></rPh></si></sst>'
    filas = '<row r="1"><c r="A1" t="s"><v>1</v></c><c r="B1"/><c r="C1"><f>IF(A1="solo",B1,0)</f><v>0</v></c></row>'
    enlace = f'<Relationship Id="t" Type="{_REL}/sharedStrings" Target="sharedStrings.xml"/>'
    original = _paquete(_hoja(filas), partes={"xl/sharedStrings.xml": textos}, enlace=enlace)
    assert _leer(ExcelParaLlenar(original, "Catálogo").llenar([_dinero("B1", "8")]))["C1"].value == 8


def test_las_formulas_que_venian_sin_resultado_se_calculan_aunque_no_dependan_de_un_precio() -> None:
    filas = '<row r="1"><c r="A1"><v>2</v></c><c r="B1"/><c r="C1"><f>A1*3</f><v></v></c><c r="D1"><f>C1+1</f></c><c r="E1" t="str"><f>""</f><v></v></c><c r="F1"><f>A1*3</f><v>5</v></c></row>'
    lleno = ExcelParaLlenar(_paquete(_hoja(filas))).llenar([_dinero("B1", "8")])
    assert [c.value for c in _leer(lleno)[1]] == [2, 8, 6, 7, None, 5]


def test_lo_que_no_se_puede_abrir_se_dice() -> None:
    bomba = _hoja("").replace("<worksheet", '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><worksheet')
    for contenido, hoja, motivo in (
        (b"PK nada", "Catálogo", "No se pudo abrir"), (_paquete(_hoja("")), "Otra", "no tiene la hoja «Otra»"), (_paquete(bomba), "Catálogo", "un Excel no lleva"),
        (_paquete("<worksheet"), "Catálogo", "No se pudo abrir"), (_paquete(_hoja('<row r="1"><c r="A1" t="s"><v>8</v></c></row>')), None, "está dañado"),
    ):
        with pytest.raises(ErrorDeArchivo, match=motivo):
            ExcelParaLlenar(contenido, hoja)


def test_un_archivo_que_al_descomprimirse_es_enorme_no_se_abre(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("obractrl.adapters.excel.relleno._BYTES_DE_LAS_HOJAS", 1000)
    with pytest.raises(ErrorDeArchivo, match="demasiado grande"):
        ExcelParaLlenar(_paquete(_hoja(" " * 1000)), "Catálogo")
