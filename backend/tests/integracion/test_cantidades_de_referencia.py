"""Prueba de cantidades de referencia (fase 0.1 del reordenamiento del Cuantificador): la red de seguridad de todo el reordenamiento.

Arma por código (por HTTP contra Postgres real, con los fixtures y ayudas de las pruebas de cada tema) un juego de OBRAS DE PRUEBA que cubre los caminos de
cuantificación que existen hoy, y compara EXACTO lo que el Cuantificador escribe por concepto y actividad con `tests/referencia/cantidades_de_referencia.json`.
Una fase que cambie un número sin anunciarlo hace fallar esta prueba; una fase que lo cambia a propósito regenera el archivo y pega el diff en su PR:

    REGENERAR_CANTIDADES=1 pytest tests/integracion/test_cantidades_de_referencia.py

No son datos reales: cada escenario nace de un `escenario` nuevo (organización, obra y actividad de prueba) y se borra al terminar. El archivo fija lo que HAY,
aunque esté mal: los valores que hoy son un hueco conocido llevan la nota «valor actual conocido, ver fase 0.4» en el nombre del escenario o en su paso.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import json
import sys
import uuid
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural
from tests.integracion import (
    test_cimiento_endtoend as t_cimiento,
)
from tests.integracion import (
    test_escalera_endtoend as t_escalera,
)
from tests.integracion import (
    test_instalacion_electrica_endtoend as t_electrica,
)
from tests.integracion import (
    test_instalacion_gas_endtoend as t_gas,
)
from tests.integracion import (
    test_instalacion_hidrosanitaria_endtoend as t_hidro,
)
from tests.integracion import (
    test_muro_de_concreto_endtoend as t_muro_concreto,
)
from tests.integracion import (
    test_relleno_endtoend as t_relleno,
)
from tests.integracion import (
    test_zapata_corrida_endtoend as t_zapata,
)
from tests.integracion.conftest import (
    DATABASE_URL_ADMIN,
    Escenario,
    autorizar_artefacto,
    nivel_de_la_hoja,
    quitar_escala,
)
from tests.integracion.red_de_prueba import a_la_red
from tests.integracion.test_acabados_de_espacio_endtoend import (
    _catalogo_y_arbol as _arbol_de_acabados,
)
from tests.integracion.test_acabados_de_espacio_endtoend import (
    _elegir as _elegir_acabados,
)
from tests.integracion.test_acabados_de_espacio_endtoend import (
    _recamara as _recamara_con_acabados,
)
from tests.integracion.test_acabados_de_espacio_endtoend import (
    concepto_de_la_actividad_de_la_red,
)
from tests.integracion.test_elementos_parametricos_endtoend import _plano_con_trazos
from tests.integracion.test_espacios_endtoend import (  # noqa: F401
    _con_la_plantilla_de_cadena,
    _espacio,
    _rama_de_espacio,
    _zona_de_dos_cuartos,
)
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401  (fixtures y ayudas compartidas)
    _trazo,
    control,
)
from tests.integracion.test_muros_y_cadena_endtoend import (  # noqa: F401
    _plantilla_2,
    _segundo_castillo_con_sus_conceptos,
    _sembrar,
)
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401
    PLANTILLAS,
    _conceptos_de_los_elementos,
    _elementos_de_oro,
    _muro,
    arbol,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    SEMILLA,
    _muro_con_plantilla,
    _plantilla_confinada,
    _vanos_del_ejemplo,
    presupuesto,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    _plano as _plano_del_presupuesto,
)
from tests.referencia import cantidades as ref

API = "/api/v1"

ESCENARIOS = (
    "01_trazo_simple_enlace_directo",
    "02_medicion_reutilizada_varias_asignaciones",
    "03_vanos_que_restan",
    "04_muro_confinado_con_plantilla",
    "05_muro_con_cadena_y_castillos_ubicados",
    "06_espacios_tomas_por_partida",
    "07_dos_niveles_misma_partida_general",
    "08_zona_de_losa_con_losa_y_relleno",
    "09_escalera",
    "10_cimentacion_losa_y_cimiento",
    "11_zapata_corrida",
    "12_muro_de_concreto",
    "13_instalacion_hidrosanitaria",
    "14_instalacion_de_gas",
    "15_instalacion_electrica",
    "16_zona_en_partida_general_con_dos_niveles",
    "17_trazo_con_enlace_directo_y_elemento",
    "18_red_de_muros_por_nodos",
    "19_castillos_en_la_red",
    "20_carpinteria_y_cancelaria",
    "21_acabados_de_espacio",
)


@pytest.fixture(scope="module", autouse=True)
def _regenerar_al_terminar(request: pytest.FixtureRequest) -> Iterator[None]:
    """Con `REGENERAR_CANTIDADES=1` las pruebas no comparan: anotan lo que observaron y aquí se reescribe el archivo y se imprime el diff."""
    yield
    if ref.REGENERAR and ref.OBSERVADO:
        diff = ref.escribir_regenerado(ESCENARIOS)
        captura = request.config.pluginmanager.getplugin("capturemanager")
        with captura.global_and_fixture_disabled():  # sin esto pytest se traga lo que se imprime al cerrar el módulo
            print(f"\n=== cantidades de referencia regeneradas: {ref.ARCHIVO} ===\n" + (diff or "(sin diferencias)\n"), file=sys.stderr)


def test_el_archivo_de_referencia_trae_justo_los_escenarios_declarados() -> None:
    if ref.REGENERAR:
        pytest.skip("regenerando")
    assert sorted(ref._leer()) == sorted(ESCENARIOS)


# ── Ayudas de armado ─────────────────────────────────────────────────────────────────────────────────


async def _actividades(escenario: Escenario, conceptos: dict[str, str]) -> dict[str, str]:
    """Una actividad por concepto (clave → unidad) en la obra del escenario, sin nivel ni partida: devuelve clave → id de la actividad."""
    org, obra = str(escenario.org_id), str(escenario.obra_id)
    ids: dict[str, str] = {}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            for clave, unidad in conceptos.items():
                await c.execute(text("insert into unidad (org_id, clave, nombre) values (:o, :u, :u) on conflict (org_id, clave) do nothing"), {"o": org, "u": unidad})
                u = (await c.execute(text("select id from unidad where org_id = :o and clave = :u"), {"o": org, "u": unidad})).scalar_one()
                concepto = (
                    await c.execute(
                        text("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) returning id"), {"o": org, "k": clave, "u": str(u)}
                    )
                ).scalar_one()
                ids[clave] = str(uuid.uuid4())
                await c.execute(
                    text(
                        "insert into actividad (id, org_id, obra_id, concepto_id, cant_base, cant_programada, precio_unitario) "
                        "values (:i, :o, :ob, :c, 100, 100, 10)"
                    ),
                    {"i": ids[clave], "o": org, "ob": obra, "c": str(concepto)},
                )
    finally:
        await motor.dispose()
    return ids


async def _plano(c: httpx.AsyncClient, escenario: Escenario, nombre: str = "PB") -> str:
    r = await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": f"e2e/{nombre}.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _trazar(c: httpx.AsyncClient, plano: str, wkt: str, *enlaces: dict[str, Any], **extra: Any) -> str:
    r = await c.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": list(enlaces), **extra})
    assert r.status_code == 201, r.text
    return str(r.json()["trazo_id"])


def _enlace(actividad: str, medida: str, conversion: dict[str, Any] | None = None, factor: str = "1") -> dict[str, Any]:
    return {"medida": medida, "factor": factor, "actividad_id": actividad, **({"conversion": conversion} if conversion else {})}


# ── 1. Trazo simple con enlace directo ───────────────────────────────────────────────────────────────


async def test_trazo_simple_con_enlace_directo(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Área, lineal con altura y caras (dos muros sobre el mismo concepto), lineal pura, conteo y volumen: cada trazo enlazado directo a su actividad."""
    a = await _actividades(escenario, {"TRZ-AREA": "m2", "TRZ-MURO": "m2", "TRZ-LIN": "ml", "TRZ-CONT": "pza", "TRZ-VOL": "m3"})
    plano = await _plano(control, escenario)
    await _trazar(control, plano, "POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))", _enlace(a["TRZ-AREA"], "area"))  # 12 m²
    # Un muro de 10 m con dos caras y 2.60 m (52 m²) y otro de 10 m con una cara y 3.00 m (30 m²) sobre el mismo concepto.
    await _trazar(control, plano, "LINESTRING(0 10, 10 10)", _enlace(a["TRZ-MURO"], "longitud", {"modo": "area", "mide": "cara2", "alt": 2.6}), grosor_m="0.15", alineacion="centro")
    await _trazar(control, plano, "LINESTRING(0 12, 10 12)", _enlace(a["TRZ-MURO"], "longitud", {"modo": "area", "mide": "cara1", "alt": 3}), grosor_m="0.15", alineacion="centro")
    await _trazar(control, plano, "LINESTRING(0 20, 7 20)", _enlace(a["TRZ-LIN"], "longitud"))  # 7 ml
    for x in (1, 3, 5):
        await _trazar(control, plano, f"POINT({x} 30)", _enlace(a["TRZ-CONT"], "conteo"))  # 3 piezas
    await _trazar(control, plano, "POLYGON((0 40, 6 40, 6 42, 0 42, 0 40))", _enlace(a["TRZ-VOL"], "area", {"modo": "vol", "esp": 0.12}))  # 12 m² × 0.12 m
    ref.verificar("01_trazo_simple_enlace_directo", await ref.observar(control, escenario))


# ── 2. Medición reutilizada (0088) con varias asignaciones ──────────────────────────────────────────


async def test_medicion_reutilizada_con_varias_asignaciones(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Una losa con dos recámaras, asignada por área y por perímetro a un concepto y la recámara 2 a otro; muros por longitud y castillos por conteo."""
    a = await _actividades(escenario, {"MED-AREA": "m2", "MED-AREA-B": "m2", "MED-LIN": "ml", "MED-CONT": "pza"})
    plano = await _plano(control, escenario)

    async def medicion(nombre: str, tipo: str = "area", padre: str | None = None) -> str:
        r = await control.post(f"{API}/planos/{plano}/mediciones", json={"nombre": nombre, "tipo": tipo, "parent_id": padre})
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    async def poner(trazo: str, med: str) -> None:
        assert (await control.put(f"{API}/trazos/{trazo}/medicion", json={"medicion_id": med})).status_code == 200

    async def asignar(med: str, actividad: str, medida: str) -> None:
        r = await control.post(f"{API}/mediciones/{med}/asignaciones", json={"actividad_id": actividad, "medida": medida, "factor": "1"})
        assert r.status_code == 201, r.text

    losa, r1, r2 = await medicion("Losa"), None, None
    r1, r2 = await medicion("Recámara 1", padre=losa), await medicion("Recámara 2", padre=losa)
    await poner(await _trazar(control, plano, "POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))"), r1)  # 100 m², perímetro 40
    await poner(await _trazar(control, plano, "POLYGON((20 0, 24 0, 24 4, 20 4, 20 0))"), r2)  # 16 m²
    muros = await medicion("Muros", "lineal")
    for wkt in ("LINESTRING(0 20, 10 20)", "LINESTRING(0 25, 5 25)"):
        await poner(await _trazar(control, plano, wkt), muros)  # 10 + 5 ml
    castillos = await medicion("Castillos K1", "conteo")
    for x in (1, 2, 3):
        await poner(await _trazar(control, plano, f"POINT({x} 30)"), castillos)
    await asignar(losa, a["MED-AREA"], "area")  # 116 m²
    await asignar(r1, a["MED-AREA"], "perimetro")  # + 40 ml del perímetro de la recámara 1 en el mismo concepto
    await asignar(r2, a["MED-AREA-B"], "area")  # la recámara 2 también va a otro concepto
    await asignar(muros, a["MED-LIN"], "longitud")
    await asignar(castillos, a["MED-CONT"], "conteo")
    ref.verificar("02_medicion_reutilizada_varias_asignaciones", await ref.observar(control, escenario))


# ── 3. Vanos que restan ───────────────────────────────────────────────────────────────────────────────


async def test_vanos_que_restan(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Un muro de 10 m, dos caras y 2.60 m: sin vanos, con una puerta 0.90 × 2.10 y con la ventana 1.20 × 1.20 (cada vano resta por las dos caras)."""
    a = await _actividades(escenario, {"VAN-MURO": "m2"})
    plano = await _plano(control, escenario)
    muro = await _trazar(control, plano, "LINESTRING(0 0, 10 0)", _enlace(a["VAN-MURO"], "longitud", {"modo": "area", "mide": "cara2", "alt": 2.6}), grosor_m="0.15", alineacion="centro")
    await a_la_red(control, plano)  # un vano solo se coloca sobre un tramo de la red (fase 2.3): el muro pasa a la red con el mismo trazo
    pasos = {"sin_vanos": await ref.observar(control, escenario)}
    r = await control.post(f"{API}/trazos/{muro}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "posicion_m": "2"})
    assert r.status_code == 201, r.text
    pasos["con_puerta"] = await ref.observar(control, escenario)
    r = await control.post(f"{API}/trazos/{muro}/vanos", json={"clave": "V-01", "tipo": "ventana", "ancho_m": "1.2", "alto_m": "1.2", "antepecho_m": "0.9", "posicion_m": "7"})
    assert r.status_code == 201, r.text
    pasos["con_puerta_y_ventana"] = await ref.observar(control, escenario)
    ref.verificar("03_vanos_que_restan", pasos)


# ── 4. Muro con plantilla de confinado (el ejemplo del PR 223) ──────────────────────────────────────


async def test_muro_confinado_con_plantilla_y_vanos(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """10 m × 3.00 m con puerta 0.90 × 2.10 y ventana 1.20 × 1.20: mampostería neta 24.42 m², 5 pza de K-1, 15 ml de colado y 10 ml de la cadena intermedia (el muro de tabique no lleva desplante)."""
    n1, n2 = presupuesto["nivel"][1], presupuesto["nivel"][2]
    await control.post(SEMILLA)
    plano, plantilla = await _plano_del_presupuesto(control, escenario), await _plantilla_confinada(control)
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=n1, en_la_red=True)  # un tramo de la red, con los castillos K-1 cada 3.00 m de las reglas de la hoja
    pasos = {"sin_vanos": await ref.observar(control, escenario)}  # 30 − 5 × 0.15 × 3.00 = 27.75 m²
    await _vanos_del_ejemplo(control, muro)
    pasos["con_puerta_y_ventana"] = await ref.observar(control, escenario)  # 24.42 m²
    await _muro_con_plantilla(control, plano, plantilla, nivel=n2, wkt="LINESTRING(0 5, 10 5)")  # mismo muro en el nivel 2: cada nivel recibe lo suyo
    pasos["con_un_segundo_muro_en_el_nivel_2"] = await ref.observar(control, escenario)
    informe = (await control.get(f"{API}/trazos/{muro}/muro/plantilla/colocacion")).json()
    pasos["colocacion_del_muro"] = {
        "nivel": informe["nivel"], "descuento_castillos_m2": ref.n(informe["descuento_castillos_m2"]),
        "elementos": {e["ref"]: {"piezas_contadas": ref.n(e["piezas_contadas"]), "conceptos": {c["clave"]: ref.n(c["cantidad"]) for c in e["conceptos"]}} for e in informe["elementos"]},
    }
    ref.verificar("04_muro_confinado_con_plantilla", pasos)


# ── 5. Muro con cadena y castillos ubicados a mano ─────────────────────────────────────────────────


async def test_muro_con_cadena_y_castillos_ubicados(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Plantilla «muros y cadena»: la cadena toma los 10 m del muro y cada castillo sembrado a mano paga con los conceptos de SU elemento (K-1 y K-2)."""
    ids = await _elementos_de_oro(control)
    await _conceptos_de_los_elementos(control, arbol, ids)
    await _segundo_castillo_con_sus_conceptos(control, escenario, ids)
    plantilla = (await control.post(PLANTILLAS, json=_plantilla_2())).json()
    await autorizar_artefacto(plantilla["id"])
    muro = await _muro(control, escenario)
    assert (await control.put(f"{API}/trazos/{muro}/muro/plantilla", json={"plantilla_id": plantilla["id"]})).status_code == 200
    pasos = {"solo_la_cadena": await ref.observar(control, escenario)}
    for clave, posicion, k in (("K-01", "1", "K-1"), ("K-02", "5", "K-2"), ("K-03", "9", "K-2")):
        assert (await _sembrar(control, muro, clave, posicion, k)).status_code == 201
    pasos["con_tres_castillos"] = await ref.observar(control, escenario)
    ref.verificar("05_muro_con_cadena_y_castillos_ubicados", pasos)


# ── 6. Espacios: las tomas por partida ──────────────────────────────────────────────────────────────


async def test_espacios_con_tomas_por_partida(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """La cadena de un muro de 10 m: sin espacio va a la partida general; con espacio, a la partida de ese espacio; compartida se reparte (50/50 y 30/70)."""
    muro = await _con_la_plantilla_de_cadena(control, escenario, arbol)
    pasos = {"sin_espacios": await ref.observar(control, escenario)}
    recamara, bano = await _espacio(control, escenario.obra_id, "Recámara 1"), await _espacio(control, escenario.obra_id, "Baño")
    for espacio in (recamara, bano):
        rama = await _rama_de_espacio(escenario, arbol, espacio["nombre"], arbol["cadena"])
        assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [rama["rama"]]})).status_code == 200
    pasos["con_partidas_de_espacio_y_muro_sin_espacio"] = await ref.observar(control, escenario)
    for nombre, cuerpo in (
        ("muro_de_la_recamara", {"espacio_id": recamara["id"]}),
        ("compartido_50_50", {"espacio_id": recamara["id"], "espacio_comparte_id": bano["id"]}),
        ("compartido_30_70", {"espacio_id": recamara["id"], "espacio_comparte_id": bano["id"], "reparto_pct": "30"}),
        ("otra_vez_sin_espacio", {}),
    ):
        assert (await control.put(f"{API}/trazos/{muro}/espacio", json=cuerpo)).status_code == 200
        pasos[nombre] = await ref.observar(control, escenario)
    ref.verificar("06_espacios_tomas_por_partida", pasos)


# ── 7. Dos niveles con la misma partida general (el hueco H1) ───────────────────────────────────────


async def test_dos_niveles_con_la_misma_partida_general(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Dos castillos K-9 colocados en el plano toman un concepto de matriz que existe en DOS niveles, sin partida de espacio.

    Regla H1 (fase 0.4, paso B): una toma se escribe solo donde cae. Sin nivel, espacio ni partida el concepto es ambiguo (dos actividades lo cuentan) y no se
    escribe en ninguna (antes: 2 piezas en el nivel 1 y 2 en el nivel 2, 4 en total para 2 castillos). Con cada castillo en su nivel, cada actividad recibe el suyo
    (1 y 1 = 2 piezas), y el paso `con_cada_castillo_en_su_nivel` lo prueba."""
    org, obra = str(escenario.org_id), str(escenario.obra_id)
    unidad, madre, hab, n1, n2 = (str(uuid.uuid4()) for _ in range(5))
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'pza', 'Pieza')"), {"i": unidad, "o": org})
            await c.execute(text("insert into concepto (id, org_id, clave, descripcion) values (:i, :o, 'MAD-K9', 'Castillos')"), {"i": madre, "o": org})
            await c.execute(text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, 'HAB-K9', 'Habilitado K-9', :u)"), {"i": hab, "o": org, "u": unidad})
            await c.execute(
                text("insert into explosion (org_id, concepto_id, tipo_hijo, concepto_hijo_id, categoria, cantidad) values (:o, :p, 'concepto', :h, 'matriz', 1)"),
                {"o": org, "p": madre, "h": hab},
            )
            for ident, numero in ((n1, 1), (n2, 2)):
                await c.execute(
                    text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, :k, :k, :n, :n)"),
                    {"i": ident, "o": org, "k": f"NIV-{numero}", "n": numero},
                )
                await c.execute(
                    text(
                        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, cant_base, cant_programada, precio_unitario) "
                        "values (gen_random_uuid(), :o, :ob, :c, :n, 10, 10, 100)"
                    ),
                    {"o": org, "ob": obra, "c": madre, "n": ident},
                )
    finally:
        await motor.dispose()
    k9 = (await control.post(f"{API}/elementos-parametricos", json={"clave": "K-9", "nombre": "Castillo K-9", "tipo": "castillo"})).json()["id"]
    assert (await control.put(f"{API}/elementos-parametricos/{k9}/conceptos/{hab}", json={"unidad": "pza", "toma": {"acero": True}})).status_code == 204
    _plano, trazos = await _plano_con_trazos(control, escenario)
    for t in (trazos["punto"], trazos["punto2"]):
        assert (await control.put(f"{API}/trazos/{t}/elemento-parametrico", json={"elemento_id": k9})).status_code == 204
    observado = await ref.observar(control, escenario)
    # Lo que no cuenta por ambiguo SÍ avisa en el reporte de lo colocado del plano, con las actividades candidatas (el aviso lo dice el dominio).
    reporte = (await control.get(f"{API}/planos/{_plano}/elementos-parametricos/conceptos")).json()
    avisos = {
        f"{f['clave']}": {"aviso": f["aviso"], "candidatas": sorted(c["etiqueta"] for c in f["actividades_candidatas"])} for f in reporte
    }
    # Cada castillo en su nivel (el nivel de un trazo es el que se le fija o el de la partida que ya mide): el castillo 1 en el nivel 1 y el 2 en el 2.
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            for t, n in ((trazos["punto"], n1), (trazos["punto2"], n2)):
                await c.execute(text("update trazo set muro_nivel_id = :n where id = :t"), {"n": n, "t": t})
    finally:
        await motor.dispose()
    assert (await control.post(f"{API}/obras/{escenario.obra_id}/tomas/sincronizar")).status_code in (200, 204)
    ref.verificar(
        "07_dos_niveles_misma_partida_general",
        {
            "nota": "regla H1: la toma se escribe solo donde cae; sin nivel ni partida y con dos actividades es ambigua y no cuenta",
            **observado,
            "avisos_sin_nivel": avisos,
            "con_cada_castillo_en_su_nivel": {
                **await ref.observar(control, escenario),
                "avisos": {
                    f["clave"]: f["aviso"] for f in (await control.get(f"{API}/planos/{_plano}/elementos-parametricos/conceptos")).json()
                },
            },
        },
    )


# ── Ayudas de las zonas ─────────────────────────────────────────────────────────────────────────────


async def _espacio_con_ramas(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str], nombre: str, conceptos: list[tuple[str, str, str]]
) -> dict[str, Any]:
    """Un espacio con una rama del árbol por concepto `(sufijo, id del concepto, unidad)`: devuelve el espacio con sus ramas por sufijo."""
    espacio = await _espacio(control, escenario.obra_id, nombre)
    ramas = {suf: await _rama_de_espacio(escenario, arbol, f"{nombre} {suf}", concepto, unidad) for suf, concepto, unidad in conceptos}
    r = await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [x["rama"] for x in ramas.values()]})
    assert r.status_code == 200, r.text
    return {**espacio, "ramas": ramas}


def _resumen_de_matriz(m: dict[str, Any]) -> dict[str, Any]:
    """Lo que la matriz de una zona de losa dice que cuesta: áreas, volúmenes y cada concepto con su cantidad (por parte y elemento)."""
    conceptos: dict[str, Any] = {}
    for c in m["conceptos"]:
        clave = f"{c['parte']} | {c['concepto']['clave']} | {c.get('elemento_clave') or '-'}"
        # Dos elementos iguales en la zona (misma parte, concepto y elemento) se suman: el total es lo que se compara.
        antes = Decimal(conceptos[clave]["cantidad"]) if clave in conceptos else Decimal(0)
        conceptos[clave] = {"cantidad": ref.n(antes + Decimal(str(c["cantidad"]))), "estado": c["concepto"].get("estado")}
    return {
        "area_m2": ref.n(m["area_m2"]), "concreto_m3": ref.n(m["totales"]["concreto_m3"]), "longitud_de_elementos_ml": ref.n(m["totales"]["longitud_de_elementos_ml"]),
        "conceptos": dict(sorted(conceptos.items())), "por_espacio": ref.conceptos_por_espacio(m),
    }


async def _con_cuadro(control: httpx.AsyncClient, escenario: Escenario, **calculos: Any) -> dict[str, Any]:
    """Lo escrito en las actividades más los cálculos que se pasan ya resumidos (nombre → resumen)."""
    return {**(await ref.observar(control, escenario)), "calculos": calculos}


# ── 8. Zona de losa con losa (matriz) y relleno ─────────────────────────────────────────────────────


async def test_zona_de_losa_con_losa_y_relleno(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Dos cuartos de 12 y 8 m² en una zona de 12 cm: la losa (matriz con trabes por ml) y el relleno de azotea, sin espacios y repartidos por espacio."""
    plano, zona, p_recamara, p_bano = await _zona_de_dos_cuartos(control, escenario)
    await t_relleno._calibrar(control, plano)
    aux = elemento_estructural("T-1-15x25")["catalogo"][0]["clave"]
    ml = await t_zapata._catalogo(escenario, aux, "ml")
    alb = await t_relleno._catalogo_del_relleno(escenario)
    recamara = await _espacio_con_ramas(control, escenario, arbol, "Recámara 1", [("losa", ml, "ml"), ("relleno", alb, "m2")])
    bano = await _espacio_con_ramas(control, escenario, arbol, "Baño", [("losa", ml, "ml"), ("relleno", alb, "m2")])
    for cantidad in (5, 2.5):
        r = await control.post(f"{API}/zonas-de-losa/{zona}/elementos", json={"elemento_clave": "T-1-15x25", "cantidad": cantidad})
        assert r.status_code == 201, r.text
    assert (await control.post(t_relleno._rellenos(zona), json={"elemento_clave": "REL-AZOTEA"})).status_code == 201

    async def instantanea() -> dict[str, Any]:
        matriz = _resumen_de_matriz((await control.get(f"{API}/zonas-de-losa/{zona}/matriz")).json())
        relleno = (await t_relleno._calculo(control, zona))
        return await _con_cuadro(
            control, escenario, matriz=matriz, relleno={"area_m2": ref.n(relleno["totales"]["area_m2"]) if "area_m2" in relleno["totales"] else None, "por_espacio": ref.conceptos_por_espacio(relleno)}
        )

    pasos = {"sin_espacios": await instantanea()}
    for trazo, espacio in ((p_recamara, recamara), (p_bano, bano)):
        assert (await control.put(f"{API}/trazos/{trazo}/espacio", json={"espacio_id": espacio["id"]})).status_code == 200
    elementos = (await control.get(f"{API}/zonas-de-losa/{zona}/elementos")).json()
    for elemento, espacio in zip(sorted(elementos, key=lambda e: -e["cantidad"]), (recamara, bano), strict=True):
        r = await control.put(f"{API}/elementos-de-losa/{elemento['id']}", json={"elemento_clave": "T-1-15x25", "cantidad": elemento["cantidad"], "espacio_id": espacio["id"]})
        assert r.status_code == 200, r.text
    pasos["por_espacio"] = await instantanea()
    ref.verificar("08_zona_de_losa_con_losa_y_relleno", pasos)


# ── 9. Escalera ─────────────────────────────────────────────────────────────────────────────────────


async def test_escalera(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Una escalera de 3.12 m de desnivel (18 escalones de 1.20 m): sin espacio, en su espacio, una segunda más ancha y con descanso."""
    plano, z = await t_escalera._vacia(control, escenario)
    await t_escalera._calibrar(control, plano)
    est = await t_escalera._catalogo_de_la_escalera(escenario)
    esc1 = await _espacio_con_ramas(control, escenario, arbol, "Escalera 1", [("escalones", est, "pza")])
    esc2 = await _espacio_con_ramas(control, escenario, arbol, "Escalera 2", [("escalones", est, "pza")])

    async def instantanea() -> dict[str, Any]:
        return await _con_cuadro(control, escenario, escaleras=ref.conceptos_por_espacio(await t_escalera._calculo(control, z["id"])))

    a = (await control.post(t_escalera._escaleras(z["id"]), json={})).json()
    pasos = {"sin_espacio": await instantanea()}
    assert (await control.put(f"{API}/escaleras-de-zona/{a['id']}", json={"espacio_id": esc1["id"]})).status_code == 200
    pasos["en_el_espacio_1"] = await instantanea()
    b = await control.post(t_escalera._escaleras(z["id"]), json={"ancho_m": 2.4, "espacio_id": esc2["id"]})
    assert b.status_code == 201, b.text
    pasos["segunda_escalera_en_el_espacio_2"] = await instantanea()
    assert (await control.put(f"{API}/escaleras-de-zona/{b.json()['id']}", json={"ancho_m": 2.4, "espacio_id": esc1["id"]})).status_code == 200
    pasos["las_dos_en_el_espacio_1"] = await instantanea()
    assert (await control.delete(f"{API}/escaleras-de-zona/{b.json()['id']}")).status_code == 204
    assert (await control.put(f"{API}/escaleras-de-zona/{a['id']}", json={"espacio_id": esc1["id"], "rampas": 2})).status_code == 200
    pasos["dos_rampas_con_descanso_propuesto"] = await instantanea()
    ref.verificar("09_escalera", pasos)


# ── 10. Cimentación: losa y cimiento ────────────────────────────────────────────────────────────────


async def test_cimentacion_losa_y_cimiento(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """La losa de cimentación de 100 m² (concreto TD-200, concepto propuesto) y dos cimientos de 4 y 8 m con desplante en −0.80 m, cada uno en su espacio."""
    plano, z = await t_cimiento._zona_de_cimentacion(control, escenario)
    losa = await _trazo(control, plano, "POLYGON((0 -10, 10 -10, 10 0, 0 0, 0 -10))")
    assert (await control.put(f"{API}/trazos/{losa}/losa", json={"zona_id": z["id"]})).status_code == 200
    await t_cimiento._calibrar(control, plano)
    matriz = _resumen_de_matriz((await control.get(f"{API}/zonas-de-losa/{z['id']}/matriz")).json())
    mct = await t_cimiento._catalogo_del_muro(escenario)
    norte = await _espacio_con_ramas(control, escenario, arbol, "Cimiento norte", [("muro", mct, "m3")])
    sur = await _espacio_con_ramas(control, escenario, arbol, "Cimiento sur", [("muro", mct, "m3")])
    lineas = (await _trazo(control, plano, "LINESTRING(20 0, 24 0)"), await _trazo(control, plano, "LINESTRING(20 2, 28 2)"))

    async def instantanea() -> dict[str, Any]:
        c = await t_cimiento._calculo(control, z["id"])
        return await _con_cuadro(control, escenario, losa=matriz, cimientos={"volumen_m3": ref.n(c["totales"]["volumen_m3"]), "por_espacio": ref.conceptos_por_espacio(c)})

    pasos = {"sin_cimientos": await instantanea()}
    for linea in lineas:
        r = await control.post(t_cimiento._cimientos(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -0.8})
        assert r.status_code == 201, r.text
    pasos["sin_espacio"] = await instantanea()
    for cimiento, linea, espacio in zip((await control.get(t_cimiento._cimientos(z["id"]))).json(), lineas, (norte, sur), strict=True):
        r = await control.put(f"{API}/cimientos-de-zona/{cimiento['id']}", json={"trazo_id": linea, "cota_desplante_m": -0.8, "espacio_id": espacio["id"]})
        assert r.status_code == 200, r.text
    pasos["cada_cimiento_en_su_espacio"] = await instantanea()
    ref.verificar("10_cimentacion_losa_y_cimiento", pasos)


# ── 11. Zapata corrida ──────────────────────────────────────────────────────────────────────────────


async def test_zapata_corrida(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Dos zapatas corridas de 4 y 8 m (desplante −0.80 m): con el concepto propuesto no cuentan; autorizado (EJ-860), cada una en la partida de su espacio."""
    plano, z = await t_zapata._zona(control, escenario)
    await t_zapata._calibrar(control, plano)
    norte, sur = await _espacio(control, escenario.obra_id, "Zapata norte"), await _espacio(control, escenario.obra_id, "Zapata sur")
    lineas = (await _trazo(control, plano, "LINESTRING(0 0, 4 0)"), await _trazo(control, plano, "LINESTRING(0 2, 8 2)"))
    zapatas = []
    for linea, espacio in zip(lineas, (norte, sur), strict=True):
        r = await control.post(t_zapata._zapatas(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -0.8, "espacio_id": espacio["id"]})
        assert r.status_code == 201, r.text
        zapatas.append(r.json())

    async def instantanea() -> dict[str, Any]:
        c = await t_zapata._calculo(control, z["id"])
        return await _con_cuadro(control, escenario, zapatas={"longitud_m": ref.n(c["totales"]["longitud_m"]), "por_espacio": ref.conceptos_por_espacio(c)})

    pasos = {"concepto_propuesto": await instantanea()}
    ejc = await t_zapata._catalogo(escenario, "EJ-860", "m")
    for espacio, nombre in ((norte, "Zapata norte"), (sur, "Zapata sur")):
        rama = await _rama_de_espacio(escenario, arbol, nombre, ejc, "m")
        assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [rama["rama"]]})).status_code == 200
    for zapata, linea, espacio in zip(zapatas, lineas, (norte, sur), strict=True):
        r = await control.put(f"{API}/zapatas-corridas-de-zona/{zapata['id']}", json={"trazo_id": linea, "cota_desplante_m": -0.8, "espacio_id": espacio["id"]})
        assert r.status_code == 200, r.text
    pasos["concepto_autorizado_en_cada_espacio"] = await instantanea()
    ref.verificar("11_zapata_corrida", pasos)


# ── 12. Muro de concreto ────────────────────────────────────────────────────────────────────────────


async def test_muro_de_concreto(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Un muro de concreto de 4 m × 3.00 m × 0.12 m: concreto (m³) y acero con cimbra (m²) propuestos al principio y autorizados en la partida de su espacio."""
    plano, z = await t_muro_concreto._zona(control, escenario)
    await t_muro_concreto._calibrar(control, plano)
    muro = await _trazo(control, plano, "LINESTRING(0 0, 4 0)")
    espacio = await _espacio(control, escenario.obra_id, "Muro norte")
    a = (await control.post(t_muro_concreto._muros(z["id"]), json={"trazo_id": muro, "espacio_id": espacio["id"]})).json()

    async def instantanea() -> dict[str, Any]:
        c = await t_muro_concreto._calculo(control, z["id"])
        return await _con_cuadro(control, escenario, muros={"volumen_m3": ref.n(c["totales"]["volumen_m3"]), "por_espacio": ref.conceptos_por_espacio(c)})

    pasos = {"conceptos_propuestos": await instantanea()}
    ids = await t_muro_concreto._catalogo(escenario, {"EJ-850": "m3", "EJ-851": "m2"})
    ramas = [await _rama_de_espacio(escenario, arbol, f"Muro norte {clave}", ids[clave], unidad) for clave, unidad in (("EJ-850", "m3"), ("EJ-851", "m2"))]
    assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas]})).status_code == 200
    assert (await control.put(f"{API}/muros-de-concreto-de-zona/{a['id']}", json={"trazo_id": muro, "espacio_id": espacio["id"]})).status_code == 200
    pasos["conceptos_autorizados_en_el_espacio"] = await instantanea()
    ref.verificar("12_muro_de_concreto", pasos)


# ── 13 a 15. Una instalación por familia: salidas, recorrido y exceso ───────────────────────────────


async def test_instalacion_hidrosanitaria(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Tres WC (dos en el baño norte, uno en el sur) y un recorrido de 10 m conectado a los dos del norte: el exceso es lo medido menos el tubo de las salidas."""
    plano, z = await t_zapata._zona(control, escenario)
    await t_zapata._calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    await quitar_escala(plano)
    conceptos = [(await t_zapata._catalogo(escenario, c, u), u) for c, u in (("IHD-01040", "sal"), ("IHD-02040", "sal"), ("EJ-870", "ml"))]
    norte = await _espacio_con_ramas(control, escenario, arbol, "Baño norte", [(str(n), c, u) for n, (c, u) in enumerate(conceptos)])
    sur = await _espacio_con_ramas(control, escenario, arbol, "Baño sur", [(str(n), c, u) for n, (c, u) in enumerate(conceptos)])

    async def instantanea() -> dict[str, Any]:
        return await _con_cuadro(control, escenario, instalacion=ref.conceptos_por_espacio(await t_hidro._calculo(control, z["id"])))

    a = await t_hidro._salida(control, z["id"], plano, "SAL-HID", "wc", espacio_id=norte["id"])
    b = await t_hidro._salida(control, z["id"], plano, "SAL-HID", "wc", "POINT(2 1)", espacio_id=norte["id"])
    await t_hidro._salida(control, z["id"], plano, "SAL-HID", "wc", "POINT(3 1)", espacio_id=sur["id"])
    pasos = {"salidas_sin_escala": await instantanea()}
    rec = {"elemento_clave": "REC-HID", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": norte["id"]}
    r = await control.post(t_hidro._url(z["id"]), json=rec)
    assert r.status_code == 201, r.text
    pasos["recorrido_sin_escala"] = await instantanea()
    await t_zapata._calibrar(control, plano)  # 4 unidades = 4 m: la línea mide 10 m
    assert (await control.put(t_hidro._una(r.json()["id"]), json=rec)).status_code == 200
    pasos["recorrido_con_escala_y_exceso"] = await instantanea()
    ref.verificar("13_instalacion_hidrosanitaria", pasos)


async def test_instalacion_de_gas(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Tres estufas (dos en la cocina norte, una en la sur) y un recorrido de 40 m conectado a las dos del norte: 40 − 2 × 12 m de tubo."""
    plano, z = await t_zapata._zona(control, escenario)
    await t_zapata._calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 40 0)")
    await quitar_escala(plano)
    conceptos = [(await t_zapata._catalogo(escenario, c, u), u) for c, u in (("IGAS-01030", "sal"), ("IGAS-02030", "sal"), ("EJ-880", "ml"))]
    norte = await _espacio_con_ramas(control, escenario, arbol, "Cocina norte", [(str(n), c, u) for n, (c, u) in enumerate(conceptos)])
    sur = await _espacio_con_ramas(control, escenario, arbol, "Cocina sur", [(str(n), c, u) for n, (c, u) in enumerate(conceptos)])

    async def instantanea() -> dict[str, Any]:
        return await _con_cuadro(control, escenario, instalacion=ref.conceptos_por_espacio(await t_gas._calculo(control, z["id"])))

    a = await t_gas._salida(control, z["id"], plano, "estufa", espacio_id=norte["id"])
    b = await t_gas._salida(control, z["id"], plano, "estufa", "POINT(2 1)", espacio_id=norte["id"])
    await t_gas._salida(control, z["id"], plano, "estufa", "POINT(3 1)", espacio_id=sur["id"])
    pasos = {"salidas_sin_escala": await instantanea()}
    rec = {"elemento_clave": "REC-GAS", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": norte["id"]}
    r = await control.post(t_gas._url(z["id"]), json=rec)
    assert r.status_code == 201, r.text
    pasos["recorrido_sin_escala"] = await instantanea()
    await t_zapata._calibrar(control, plano)  # 4 unidades = 4 m: la línea mide 40 m
    assert (await control.put(t_gas._una(r.json()["id"]), json=rec)).status_code == 200
    pasos["recorrido_con_escala_y_exceso"] = await instantanea()
    ref.verificar("14_instalacion_de_gas", pasos)


async def test_instalacion_electrica(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Tres contactos (dos en la sala, uno en la cocina) y un recorrido de ducto de 10 m conectado a los dos de la sala: 10 − 2 × 4 m de ducto."""
    plano, z = await t_zapata._zona(control, escenario)
    await t_zapata._calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    await quitar_escala(plano)
    claves = (("IEC-01011", "sal"), ("IEC-02010", "sal"), ("IEC-10040", "pza"), ("IEC-11040", "pza"), ("EJ-890", "ml"))
    conceptos = [(await t_zapata._catalogo(escenario, c, u), u) for c, u in claves]
    sala = await _espacio_con_ramas(control, escenario, arbol, "Sala", [(str(n), c, u) for n, (c, u) in enumerate(conceptos)])
    cocina = await _espacio_con_ramas(control, escenario, arbol, "Cocina", [(str(n), c, u) for n, (c, u) in enumerate(conceptos)])

    async def instantanea() -> dict[str, Any]:
        return await _con_cuadro(control, escenario, instalacion=ref.conceptos_por_espacio(await t_electrica._calculo(control, z["id"])))

    a = await t_electrica._salida(control, z["id"], plano, "contacto", espacio_id=sala["id"])
    b = await t_electrica._salida(control, z["id"], plano, "contacto", "POINT(2 1)", espacio_id=sala["id"])
    await t_electrica._salida(control, z["id"], plano, "contacto", "POINT(3 1)", espacio_id=cocina["id"])
    pasos = {"salidas_sin_escala": await instantanea()}
    rec = {"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": sala["id"]}
    r = await control.post(t_electrica._url(z["id"]), json=rec)
    assert r.status_code == 201, r.text
    pasos["recorrido_sin_escala"] = await instantanea()
    await t_zapata._calibrar(control, plano)  # 4 unidades = 4 m: la línea mide 10 m
    assert (await control.put(t_electrica._una(r.json()["id"]), json=rec)).status_code == 200
    pasos["recorrido_con_escala_y_exceso"] = await instantanea()
    ref.verificar("15_instalacion_electrica", pasos)


# ── 16. Una zona cuyo concepto cae en una partida GENERAL, con el mismo concepto en dos niveles (hueco H1 de las zonas) ──────────────────


async def test_zona_en_partida_general_con_dos_niveles(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Una escalera de 18 escalones en un espacio SIN partida propia: el concepto de los escalones se mide en la partida general del nivel 1 y el nivel 2 trae el mismo concepto.

    Regla H1 (fase 0.4, paso B): lo que paga la escalera se escribe solo en la actividad de la partida donde se resolvió (la del nivel 1). Antes se escribía en CADA actividad
    con el concepto: 18 escalones en el nivel 1 y otros 18 en el nivel 2."""
    plano, z = await t_escalera._vacia(control, escenario)
    await t_escalera._calibrar(control, plano)
    est = await t_escalera._catalogo_de_la_escalera(escenario)
    general_1 = await _rama_de_espacio(escenario, arbol, "General nivel 1", est, "pza")
    general_2 = await _rama_de_espacio(escenario, arbol, "General nivel 2", est, "pza")
    nivel_2 = str(uuid.uuid4())
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) values (:i, :o, 'NIV-2', 'Nivel 2', 2, 2)"),
                {"i": nivel_2, "o": str(escenario.org_id)},
            )
            await c.execute(text("update actividad set nivel_id = :n where id = :a"), {"n": nivel_2, "a": general_2["actividad"]})
            await c.execute(text("update prototipo_nodo set orden = 1 where id = :p"), {"p": general_2["partida"]})
    finally:
        await motor.dispose()
    espacio = await _espacio(control, escenario.obra_id, "Escalera sin partida propia")
    a = (await control.post(t_escalera._escaleras(z["id"]), json={"espacio_id": espacio["id"]})).json()
    assert a["id"]
    # Las dos partidas generales están en la misma rama: desde A1f no se toma la primera, se elige (la del nivel 1).
    await t_escalera._calculo(control, z["id"])
    (duda,) = [x for x in (await control.get(f"{API}/obras/{escenario.obra_id}/partidas-de-capa")).json()["por_elegir"] if x["clave"] == "EST-01510"]
    elegida = await control.put(
        f"{API}/obras/{escenario.obra_id}/partidas-de-capa", json={"concepto_id": est, "planta_id": duda["planta_id"], "fachada": False, "nodo_id": general_1["partida"]}
    )
    assert elegida.status_code < 300, elegida.text
    calculo = ref.conceptos_por_espacio(await t_escalera._calculo(control, z["id"]))
    ref.verificar("16_zona_en_partida_general_con_dos_niveles", await _con_cuadro(control, escenario, escaleras=calculo))


# ── 17. Un trazo con enlace directo y a la vez elemento (hueco H3) ─────────────────────────────────


async def test_trazo_con_enlace_directo_y_elemento(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Un castillo (punto) enlazado por conteo a una actividad y marcado como elemento K-9 que paga otro concepto: una sola fuente por trazo.

    Regla H3 (fase 0.4, paso B): el elemento manda. Antes la pieza se contaba dos veces (1 en la actividad del enlace y 1 en la del elemento); ahora solo en la del
    elemento, y al quitarle la marca de elemento el enlace vuelve a sumar."""
    a = await _actividades(escenario, {"H3-ENLACE": "pza", "H3-ELEMENTO": "pza"})
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            concepto = (await c.execute(text("select id from concepto where org_id = :o and clave = 'H3-ELEMENTO'"), {"o": str(escenario.org_id)})).scalar_one()
    finally:
        await motor.dispose()
    k9 = (await control.post(f"{API}/elementos-parametricos", json={"clave": "K-9", "nombre": "Castillo K-9", "tipo": "castillo"})).json()["id"]
    assert (await control.put(f"{API}/elementos-parametricos/{k9}/conceptos/{concepto}", json={"unidad": "pza", "toma": {"acero": True}})).status_code == 204
    plano = await _plano(control, escenario)
    trazo = await _trazar(control, plano, "POINT(1 1)", _enlace(a["H3-ENLACE"], "conteo"))
    pasos = {"solo_con_enlace": await ref.observar(control, escenario)}
    assert (await control.put(f"{API}/trazos/{trazo}/elemento-parametrico", json={"elemento_id": k9})).status_code == 204
    pasos["con_enlace_y_elemento"] = await ref.observar(control, escenario)
    assert (await control.put(f"{API}/trazos/{trazo}/elemento-parametrico", json={"elemento_id": None})).status_code == 204
    pasos["sin_la_marca_de_elemento"] = await ref.observar(control, escenario)
    ref.verificar("17_trazo_con_enlace_directo_y_elemento", pasos)


# ── 18. Red de muros por nodos (fase 2.1) ─────────────────────────────────────────────────────────────


async def test_red_de_muros_por_nodos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Muros a ejes de nodo a nodo, dos caras y 3.00 m: una L (10 m de 0.15 y 8 m de 0.30: el que llega recorta medio grosor del que pasa), una T que parte el muro en dos
    tramos, un nodo movido y una puerta 0.90 × 2.10. Es la medición NUEVA de la fase 2.1; las 17 anteriores (muros de varios vértices o sueltos) no cambian."""
    a = await _actividades(escenario, {"RED-MURO": "m2"})
    plano = await _plano(control, escenario)
    conversion = {"modo": "area", "mide": "cara2", "alt": 3}

    async def tramo(desde: Any, hasta: Any, grosor: str) -> dict[str, Any]:
        def punto(p: Any) -> dict[str, Any]:
            return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}

        r = await control.post(
            f"{API}/planos/{plano}/red-de-muros/tramos",
            json={"version_plano": 1, "desde": punto(desde), "hasta": punto(hasta), "grosor_m": grosor, "enlaces": [_enlace(a["RED-MURO"], "longitud", conversion)]},
        )
        assert r.status_code == 201, r.text
        return r.json()

    pasos: dict[str, Any] = {}
    t1 = await tramo((0, 0), (10, 0), "0.15")
    pasos["un_tramo_suelto"] = await ref.observar(control, escenario)  # 2 × 10 × 3 = 60 m²
    t2 = await tramo(t1["nodo_fin_id"], (10, 8), "0.30")
    pasos["esquina_en_l"] = await ref.observar(control, escenario)  # (10 − 0.15) × 2 × 3 + 8 × 2 × 3 = 107.1 m²
    t3 = await tramo((20, 0), (25, 0), "0.15")
    await tramo(t3["nodo_fin_id"], (30, 0), "0.15")
    t5 = await tramo(t3["nodo_fin_id"], (25, 4), "0.12")
    pasos["te_con_un_muro_partido_en_dos_tramos"] = await ref.observar(control, escenario)  # el muro de 10 m en dos tramos mide 60 m²; la rama recorta 0.075
    r = await control.patch(f"{API}/red-de-muros/nodos/{t1['nodo_fin_id']}", json={"x": 12.0, "y": 0.0})
    assert r.status_code == 200, r.text
    pasos["nodo_de_la_esquina_movido_a_12_0"] = await ref.observar(control, escenario)
    r = await control.post(f"{API}/trazos/{t2['trazo_id']}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "posicion_m": "2"})
    assert r.status_code == 201, r.text
    pasos["con_una_puerta_en_el_segundo_tramo"] = await ref.observar(control, escenario)
    assert (await control.delete(f"{API}/trazos/{t5['trazo_id']}")).status_code == 200
    pasos["sin_la_rama_de_la_te"] = await ref.observar(control, escenario)
    ref.verificar("18_red_de_muros_por_nodos", pasos)


# ── 19. Castillos de la red de muros (fase 2.2) ───────────────────────────────────────────────────────


async def test_castillos_en_la_red(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """La misma L del 18 (10 m de 0.15 y 8 m de 0.30, dos caras, 3.00 m) con el castillo K-1 (0.15 m de ancho): las reglas lo ponen en los dos extremos libres y en la esquina, y
    cada uno resta su ancho del largo del tramo al que se carga (el de la esquina, al que pasa: no se descuenta además del recorte). Después un castillo a mano que parte el
    tramo (nace un nodo de paso), quitar el de la esquina, partir sin castillo (no cambia nada) y apagar las reglas (solo queda el manual). Es medición NUEVA de la fase 2.2:
    los 18 escenarios anteriores no cambian (sin K-1 en la biblioteca las reglas no colocan nada)."""
    a = await _actividades(escenario, {"RED-MURO": "m2"})
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text(
                    "insert into elemento_parametrico (org_id, clave, nombre, tipo, parametros, categoria, subcategoria) "
                    "values (:o, 'K-1', 'Castillo K-1', 'castillo', cast(:p as jsonb), 'castillos', 'muro')"
                ),
                {"o": str(escenario.org_id), "p": json.dumps({"largo": 0.15, "ancho": 0.15, "alto": 2.6})},
            )
    finally:
        await motor.dispose()
    plano = await _plano(control, escenario)
    conversion = {"modo": "area", "mide": "cara2", "alt": 3}

    async def tramo(desde: Any, hasta: Any, grosor: str) -> dict[str, Any]:
        def punto(p: Any) -> dict[str, Any]:
            return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}

        r = await control.post(
            f"{API}/planos/{plano}/red-de-muros/tramos",
            json={"version_plano": 1, "desde": punto(desde), "hasta": punto(hasta), "grosor_m": grosor, "enlaces": [_enlace(a["RED-MURO"], "longitud", conversion)]},
        )
        assert r.status_code == 201, r.text
        return r.json()

    pasos: dict[str, Any] = {}
    t1 = await tramo((0, 0), (10, 0), "0.15")
    await tramo(t1["nodo_fin_id"], (10, 8), "0.30")
    pasos["l_con_castillos_de_regla"] = await ref.observar(control, escenario)  # 2 × 3 × (9.70 + 7.70) = 104.4 m²
    r = await control.post(f"{API}/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": t1["trazo_id"], "distancia_m": "5", "partir": True})
    assert r.status_code == 201, r.text
    pasos["castillo_a_mano_que_parte_el_tramo"] = await ref.observar(control, escenario)  # un castillo más: −0.15 × 2 × 3 = −0.9 m²
    d = (await control.get(f"{API}/planos/{plano}/castillos", params={"version_plano": 1})).json()
    esquina = next(c for c in d["castillos"] if c["regla"] == "esquina")
    assert (await control.delete(f"{API}/castillos/{esquina['id']}")).status_code == 200
    pasos["sin_el_castillo_de_la_esquina"] = await ref.observar(control, escenario)
    r = await control.put(
        f"{API}/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json={"extremos": False, "esquinas": False, "tes": False, "cruces": False}
    )
    assert r.status_code == 200, r.text
    pasos["reglas_apagadas_solo_el_manual"] = await ref.observar(control, escenario)
    ref.verificar("19_castillos_en_la_red", pasos)


# ── 20. Ventanas, ventanales, canceles y domos (fase 2.6) ─────────────────────────────────────────────


async def test_carpinteria_y_cancelaria(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Un muro de 10 m (dos caras, 2.60 m) con una ventana V-01 (1.20 × 1.20), un ventanal VT-01 (2.40 × 1.50) y un cancel de acceso CA-02 (2.40 × 2.30), un cancel de baño CB-02
    (1.00 × 1.90) en un baño y un domo D-01 (0.90 × 0.90) sobre la losa de la azotea. Cada pieza cuenta POR PIEZA en el concepto de su tipo y sus m² en la matriz de subcontrato de su tipo.
    Es la medición NUEVA de la fase 2.6: las 19 anteriores no cambian (las ventanas de la 03 no tienen concepto por pieza, así que no escriben)."""
    claves = {"CP-VENT": "pza", "CP-VENT-SUB": "m2", "CP-VT": "pza", "CP-VT-SUB": "m2", "CP-CA": "pza", "CP-CA-SUB": "m2", "CP-CB": "pza", "CP-CB-SUB": "m2", "CP-DOMO": "pza", "CP-DOMO-SUB": "m2", "CP-MURO": "m2"}
    a = await _actividades(escenario, claves)
    plano = await _plano(control, escenario)
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200
    muro = await _trazar(control, plano, "LINESTRING(0 0, 10 0)", _enlace(a["CP-MURO"], "longitud", {"modo": "area", "mide": "cara2", "alt": 2.6}), grosor_m="0.15", alineacion="centro")
    await a_la_red(control, plano)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            conceptos = {k: str(v) for k, v in (await c.execute(text("select clave, id from concepto where org_id = :o and clave like 'CP-%'"), {"o": str(escenario.org_id)})).all()}
    finally:
        await motor.dispose()
    assert len((await control.get(f"{API}/vanos-version")).json()) > 0
    versiones = {v["clave"]: v["id"] for v in (await control.get(f"{API}/vanos-version")).json()}
    for tipo, pieza, sub in (("V-01", "CP-VENT", "CP-VENT-SUB"), ("VT-01", "CP-VT", "CP-VT-SUB"), ("CA-02", "CP-CA", "CP-CA-SUB"), ("CB-02", "CP-CB", "CP-CB-SUB"), ("D-01", "CP-DOMO", "CP-DOMO-SUB")):
        r = await control.patch(f"{API}/vanos-version/{versiones[tipo]}", json={"concepto_id": conceptos[pieza], "concepto_subcontrato_id": conceptos[sub]})
        assert r.status_code == 200, r.text
    pasos: dict[str, Any] = {"sin_piezas": await ref.observar(control, escenario)}

    async def vano(**cuerpo: Any) -> None:
        r = await control.post(f"{API}/trazos/{muro}/vanos", json=cuerpo)
        assert r.status_code == 201, r.text

    await vano(clave="V-01", tipo="ventana", ancho_m="1.2", alto_m="1.2", antepecho_m="0.9", posicion_m="1.5")
    pasos["con_una_ventana"] = await ref.observar(control, escenario)  # 1 pza y 1.44 m²
    await vano(clave="VT-01", tipo="ventanal", ancho_m="2.4", alto_m="1.5", antepecho_m="0.9", posicion_m="4.5")
    pasos["con_un_ventanal"] = await ref.observar(control, escenario)  # 1 pza y 3.60 m² más
    await vano(clave="CA-02", tipo="cancel_acceso", ancho_m="2.4", posicion_m="8")  # sin alto: 2.30 m, la cadena intermedia
    pasos["con_un_cancel_de_acceso"] = await ref.observar(control, escenario)  # 1 pza y 5.52 m²; el muro pierde sus 2.4 × 2.3 por dos caras
    espacio = (await control.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": "Baño", "tipo": "bano"})).json()["id"]
    r = await control.post(f"{API}/planos/{plano}/canceles-de-bano", json={"espacio_id": espacio, "desde": {"x": 1, "y": 3}, "hasta": {"x": 2, "y": 3}})
    assert r.status_code == 201, r.text
    pasos["con_un_cancel_de_bano"] = await ref.observar(control, escenario)  # 1 pza y 1.90 m²; no descuenta muro
    azotea = await _plano(control, escenario, "AZOTEA")
    nivel = await nivel_de_la_hoja(azotea, tipo="azotea", cota_piso_m="2.7")
    assert (await control.put(f"{API}/planos/{azotea}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200
    z = await control.post(f"{API}/planos/{azotea}/zonas-de-losa", json={"nombre": "Azotea", "altura_libre_m": "2.5", "espesor_m": "0.12", "uso_de_losa": "azotea"})
    assert z.status_code == 201, z.text
    poligono = await _trazar(control, azotea, "POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))")
    assert (await control.put(f"{API}/trazos/{poligono}/losa", json={"zona_id": z.json()["id"]})).status_code == 200
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("update actividad set nivel_id = (select nivel_id from nivel_de_obra where id = :n) where id in (:a, :b)"), {"n": nivel, "a": a["CP-DOMO"], "b": a["CP-DOMO-SUB"]}
            )
            # La clave del nivel nace al azar en cada corrida: se fija para que la referencia sea estable.
            await c.execute(text("update nivel set clave = 'NIV-AZOTEA' where id = (select nivel_id from nivel_de_obra where id = :n)"), {"n": nivel})
    finally:
        await motor.dispose()
    r = await control.post(f"{API}/planos/{azotea}/domos", json={"x": 5, "y": 5})
    assert r.status_code == 201, r.text
    pasos["con_un_domo_en_la_azotea"] = await ref.observar(control, escenario)  # 1 pza y 0.81 m²
    assert (await control.delete(f"{API}/domos/{r.json()['id']}")).status_code == 204
    pasos["sin_el_domo"] = await ref.observar(control, escenario)
    ref.verificar("20_carpinteria_y_cancelaria", pasos)


# ── 21. Acabados de un tipo de espacio como partidas (decisión del 2026-12-13, migración 0188) ───────────────


async def test_acabados_de_un_tipo_de_espacio_como_partidas(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """Un cuarto de 4 × 3 m (a paño 3.85 × 2.85, muros de 3.00 m) confirmado como «Recámara 1». El tipo «recámara» trae sus acabados SIN concepto (solo describen): no se mide nada. Al elegir
    el concepto del piso y del plafón cada uno suma el área del espacio (10.97 m²) en la partida de ese espacio; con el muro y el azulejo (1.20 m), cada cara a paño × altura − vanos; una puerta
    de 0.90 × 2.10 resta de las dos; una subzona de 1 m² sale del piso base y cuenta con su concepto. Es el escenario NUEVO de la fase: los 20 anteriores no cambian."""
    await concepto_de_la_actividad_de_la_red(escenario)
    ids = await _arbol_de_acabados(escenario, ("PISO", "PLAFON", "MURO", "AZULEJO", "SUBZONA"))
    plano, espacio = await _recamara_con_acabados(control, escenario, ids)
    pasos = {"sin_conceptos_en_el_tipo": await ref.observar(control, escenario)}
    assert (await _elegir_acabados(control, "recamara", piso_concepto_id=ids["PISO"], plafon_concepto_id=ids["PLAFON"])).status_code == 200
    pasos["piso_y_plafon"] = await ref.observar(control, escenario)
    cuerpo = {"piso_concepto_id": ids["PISO"], "plafon_concepto_id": ids["PLAFON"], "muro_concepto_id": ids["MURO"], "azulejo_concepto_id": ids["AZULEJO"], "azulejo_altura_m": "1.2"}
    assert (await _elegir_acabados(control, "recamara", **cuerpo)).status_code == 200
    pasos["con_muro_y_azulejo"] = await ref.observar(control, escenario)
    tramo = (await control.get(f"{API}/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()["tramos"][0]["trazo_id"]
    assert (await control.post(f"{API}/trazos/{tramo}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1"})).status_code == 201
    pasos["con_una_puerta"] = await ref.observar(control, escenario)
    cuadro = [[1, 1], [2, 1], [2, 2], [1, 2]]
    s = await control.post(f"{API}/espacios/{espacio['id']}/subzonas", json={"nombre": "Charola", "vertices": cuadro, "concepto_id": ids["SUBZONA"]})
    assert s.status_code == 201, s.text
    pasos["con_una_subzona_de_piso"] = await ref.observar(control, escenario)
    lineas = (await control.get(f"{API}/obras/{escenario.obra_id}/acabados-de-espacio")).json()
    pasos["lineas_de_acabado"] = {
        f"{ln['rotulo']} | {ln['concepto_clave']}": {"cantidad": ref.n(ln["cantidad"]), "estado": ln["estado"], "unidad": ln["unidad"]} for ln in lineas
    }
    ref.verificar("21_acabados_de_espacio", pasos)
