"""PRUEBA GUARDIA de la clasificación elemento / artefacto / especial (fase 0.3 del reordenamiento; modelo D-659 §2).

Falla si (a) aparece una familia nueva en la biblioteca de elementos o en los demás registros sin entrar en
`domain/cuantificacion/clasificacion.py`, o (b) un «elemento» declara o produce más de 2 conceptos; desde la fase 3.3 ya no hay excepciones: las salidas de instalaciones son artefactos de elementos de un concepto.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import obractrl.domain.cuantificacion as paquete
from obractrl.domain.cuantificacion import (
    clasificacion_de_elementos,
    elementos_lineales,
    elementos_parametricos,
    instalacion_electrica,
    instalacion_gas,
    instalacion_hidrosanitaria,
    muro_de_concreto,
    muro_tipo,
)
from obractrl.domain.cuantificacion.biblioteca_de_elementos import BIBLIOTECA
from obractrl.domain.cuantificacion.clasificacion import (
    ARTEFACTO,
    CLASES,
    ELEMENTO,
    ESPECIAL,
    FAMILIAS,
    MAXIMO_DE_CONCEPTOS_DE_UN_ELEMENTO,
    clasificar,
    familia_de_biblioteca,
    familia_por_clave,
)

CARPETA = Path(paquete.__file__).parent
DECLARADOS = {m for f in FAMILIAS for m in f.modulos}


def _pares_de_la_biblioteca() -> set[tuple[str, str]]:
    return {(c["clave"], e["tipo"]) for c in BIBLIOTECA for s in c["subcategorias"] for e in s["elementos"]}


# ── (a) Toda familia que existe está clasificada ──────────────────────────────────────────────────────────────────────────


def test_cada_elemento_de_la_biblioteca_pertenece_a_una_familia_clasificada() -> None:
    sin_familia = sorted(p for p in _pares_de_la_biblioteca() if familia_de_biblioteca(*p) is None)
    assert not sin_familia, (
        f"Familia nueva en la biblioteca de elementos sin clasificar: {sin_familia}. "
        "Declárala en domain/cuantificacion/clasificacion.py (clase, máximo de conceptos, dónde vive)."
    )


def test_no_hay_entradas_de_la_clasificacion_que_ya_no_existan() -> None:
    pares = _pares_de_la_biblioteca()
    obsoletas = sorted(par for f in FAMILIAS for par in f.biblioteca if par not in pares)
    assert not obsoletas, f"La clasificación declara elementos que la biblioteca ya no trae: {obsoletas}"


def test_un_par_de_la_biblioteca_no_se_declara_en_dos_familias() -> None:
    todos = [par for f in FAMILIAS for par in f.biblioteca]
    assert len(todos) == len(set(todos))
    assert len({f.clave for f in FAMILIAS}) == len(FAMILIAS)


def test_las_categorias_de_clasificacion_estan_cubiertas() -> None:
    declaradas = {c for f in FAMILIAS for c in f.categorias}
    existentes = {c["clave"] for c in clasificacion_de_elementos.CATEGORIAS}
    assert existentes <= declaradas, f"Categorías sin familia: {sorted(existentes - declaradas)}"
    assert declaradas <= existentes, f"La clasificación declara categorías inexistentes: {sorted(declaradas - existentes)}"


def test_los_tipos_parametricos_de_la_base_estan_cubiertos() -> None:
    declarados = {t for f in FAMILIAS for t in f.tipos_parametricos}
    assert set(elementos_parametricos.TIPOS_DE_ELEMENTO) == declarados


def test_los_tipos_de_muro_y_lineales_estan_cubiertos() -> None:
    assert set(muro_tipo.TIPOS_DE_MURO) == {t for f in FAMILIAS for t in f.tipos_de_muro}
    tipos_de_biblioteca = {par[1] for f in FAMILIAS for par in f.biblioteca}
    assert set(elementos_lineales.TIPOS) <= tipos_de_biblioteca


def test_todo_modulo_que_aporta_a_la_biblioteca_esta_declarado() -> None:
    con_categorias = {p.stem for p in CARPETA.glob("*.py") if "def categorias_de_biblioteca" in p.read_text(encoding="utf-8")}
    assert con_categorias <= DECLARADOS, f"Módulos con categorias_de_biblioteca sin familia: {sorted(con_categorias - DECLARADOS)}"
    fuente = (CARPETA / "biblioteca_de_elementos.py").read_text(encoding="utf-8")
    importados: set[str] = set()
    for nodo in ast.walk(ast.parse(fuente)):
        if isinstance(nodo, ast.ImportFrom) and nodo.module:
            if nodo.module == "obractrl.domain.cuantificacion":
                importados |= {a.name for a in nodo.names}
            elif nodo.module.startswith("obractrl.domain.cuantificacion."):
                importados.add(nodo.module.rsplit(".", 1)[1])
    assert importados <= DECLARADOS, f"La biblioteca importa módulos sin familia: {sorted(importados - DECLARADOS)}"


def test_los_modulos_declarados_existen() -> None:
    faltan = sorted(m for m in DECLARADOS if not (CARPETA / f"{m}.py").exists())
    assert not faltan, f"Módulos declarados que no existen: {faltan}"


def test_clasificar_responde_para_lo_que_existe_y_none_para_lo_nuevo() -> None:
    assert clasificar("castillos", "estructura_de_catalogo") == ELEMENTO
    assert clasificar("losas", "losa_de_concreto") == ESPECIAL
    assert clasificar("instalacion_electrica", "salida_electrica") == ARTEFACTO
    assert clasificar("inventada", "tipo_inventado") is None
    assert familia_por_clave("plantilla_de_muro") is not None


# ── (b) Un elemento no pasa de 2 conceptos ────────────────────────────────────────────────────────────────────────────────


def test_las_clases_son_validas_y_cada_familia_tiene_nota() -> None:
    for f in FAMILIAS:
        assert f.clase in CLASES, f.clave
        assert f.nota.strip(), f.clave
        assert f.vive_en in ("base", "codigo", "ambos"), f.clave
        assert f.max_conceptos >= 1, f.clave


def test_un_elemento_declara_a_lo_mas_dos_conceptos() -> None:
    for f in FAMILIAS:
        if f.clase == ELEMENTO:
            assert f.max_conceptos <= MAXIMO_DE_CONCEPTOS_DE_UN_ELEMENTO, f"«{f.clave}» es elemento con {f.max_conceptos} conceptos: debe ser artefacto."


def test_lo_que_pasa_de_dos_conceptos_es_artefacto() -> None:
    for f in FAMILIAS:
        if f.max_conceptos > MAXIMO_DE_CONCEPTOS_DE_UN_ELEMENTO:
            assert f.clase == ARTEFACTO, f.clave
    assert not hasattr(FAMILIAS[0], "pendiente"), "Ya no hay familias pendientes: las salidas se convirtieron en artefactos en la fase 3.3."


def test_los_casos_especiales_son_la_losa_y_la_zapata_corrida_con_un_concepto() -> None:
    especiales = {f.clave: f for f in FAMILIAS if f.clase == ESPECIAL}
    assert set(especiales) == {"losa", "zapata_corrida"}
    assert all(f.max_conceptos == 1 for f in especiales.values())


def test_los_artefactos_son_la_plantilla_de_muro_y_las_cuatro_salidas_con_sus_partes() -> None:
    assert {f.clave for f in FAMILIAS if f.clase == ARTEFACTO} == {"plantilla_de_muro", "salida_hidraulica", "salida_sanitaria", "salida_gas", "salida_electrica"}
    for clave, partes in {
        "salida_electrica": ("salida", "ranura", "cableado", "mecanismo"),
        "salida_hidraulica": ("salida", "ranura", "mueble"),
        "salida_sanitaria": ("salida", "ranura", "mueble"),
        "salida_gas": ("salida", "ranura", "mueble"),
    }.items():
        f = familia_por_clave(clave)
        assert f is not None and f.partes == partes and f.max_conceptos == len(partes), clave
        assert "artefactos_de_instalacion" in f.modulos, clave


def test_cada_elemento_de_la_biblioteca_trae_un_solo_concepto_propio() -> None:
    for c in BIBLIOTECA:
        for s in c["subcategorias"]:
            for e in s["elementos"]:
                assert isinstance(e["concepto"], dict), e["clave"]


# Lo que el código PRODUCE hoy, medido con los cálculos reales (no con lo declarado).


def _medir(calculos: list) -> int:  # type: ignore[type-arg]
    maximo = 0
    for calculo in calculos:
        try:
            maximo = max(maximo, len(calculo()["conceptos"]))
        except Exception:  # noqa: BLE001 — combinaciones que el catálogo no trae
            continue
    return maximo


def _conceptos_de_salidas_electricas() -> int:
    e = instalacion_electrica
    return _medir([
        lambda ap=ap, t=t: e.calcular_salida(e.EntradaDeSalida("SAL-ELE", ap, tipo=t[0], con_ranura=True, con_cableado=True, con_mecanismo=True))
        for ap in e.APARATOS for t in e.APARATOS[ap]["tipos"]
    ])


def _conceptos_de_salidas_de_gas() -> int:
    g = instalacion_gas
    return _medir([lambda ap=ap: g.calcular_salida(g.EntradaDeSalida("SAL-GAS", ap, con_ranura=True, con_mueble=True)) for ap in g.APARATOS["gas"]])


def _conceptos_de_salidas_hidrosanitarias(clave: str, servicio: str) -> int:
    h = instalacion_hidrosanitaria
    return _medir([lambda ap=ap: h.calcular_salida(h.EntradaDeSalida(clave, ap, con_ranura=True, con_mueble=True)) for ap in h.APARATOS[servicio]])


@pytest.mark.parametrize(
    ("familia", "medido"),
    [
        ("salida_electrica", _conceptos_de_salidas_electricas),
        ("salida_gas", _conceptos_de_salidas_de_gas),
        ("salida_hidraulica", lambda: _conceptos_de_salidas_hidrosanitarias("SAL-HID", "hidraulica")),
        ("salida_sanitaria", lambda: _conceptos_de_salidas_hidrosanitarias("SAL-SAN", "sanitaria")),
    ],
)
def test_las_salidas_producen_lo_que_declaran(familia: str, medido: object) -> None:
    f = familia_por_clave(familia)
    assert f is not None
    producido = medido()  # type: ignore[operator]
    assert 0 < producido <= f.max_conceptos, f"«{familia}» produce {producido} conceptos y declara {f.max_conceptos}."
    if producido > MAXIMO_DE_CONCEPTOS_DE_UN_ELEMENTO:
        assert f.clase == ARTEFACTO, f"«{familia}» produce más de 2 conceptos y no es un artefacto."
        assert producido <= len(f.partes), f"«{familia}» produce {producido} conceptos y declara {len(f.partes)} partes."


def test_los_recorridos_y_el_muro_de_concreto_producen_lo_que_declaran() -> None:
    assert len(muro_de_concreto.conceptos_nuevos()) <= familia_por_clave("muro_de_concreto").max_conceptos  # type: ignore[union-attr]
    for clave in ("recorrido_hidraulico", "recorrido_sanitario", "recorrido_gas", "recorrido_de_ducto", "recorrido_de_cableado"):
        f = familia_por_clave(clave)
        assert f is not None and f.clase == ELEMENTO and f.max_conceptos == 1
