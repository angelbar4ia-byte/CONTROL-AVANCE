"""Soporte de la prueba de cantidades de referencia (fase 0.1 del reordenamiento del Cuantificador).

La prueba `tests/integracion/test_cantidades_de_referencia.py` arma por código un juego de OBRAS DE PRUEBA (no datos reales), mide lo que el Cuantificador
escribe en cada actividad y lo compara, número por número, con `cantidades_de_referencia.json`. Quien cambie un número sin anunciarlo la hace fallar.

Qué se fija por escenario (`observar`): por cada actividad de la obra, etiquetada `concepto | nivel | partida`, la cantidad medida que ve el usuario
(`GET /obras/{id}/cuantificacion`) y las matrices internas que el Cuantificador escribe (`actividad_matriz`: concepto, cantidad, origen). Cada escenario puede
sumar «cálculos»: lo que dicen los endpoints de cálculo de la zona (cantidad por espacio y concepto, con su estado).

Los números se guardan como texto decimal con 6 decimales como máximo (la precisión de `actividad_matriz.cantidad_medida`), sin ceros de relleno: así el
archivo es estable entre plataformas y legible. Los números que hoy están mal pero son los actuales llevan una nota en el escenario («valor actual
conocido»): el archivo fija lo que HAY, no lo que debería haber.

Para REGENERAR el archivo (una fase que cambia números a propósito):

    REGENERAR_CANTIDADES=1 pytest tests/integracion/test_cantidades_de_referencia.py     (o `python scripts/regenerar_cantidades_de_referencia.py`)

Reescribe el archivo (conserva los escenarios que no se corrieron) e IMPRIME el diff: esa es la tabla de diferencias que una fase [Δ] pega en su PR.
"""

from __future__ import annotations

import difflib
import json
import os
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

ARCHIVO = Path(__file__).with_name("cantidades_de_referencia.json")
REGENERAR = os.environ.get("REGENERAR_CANTIDADES", "") not in ("", "0")
_SEIS = Decimal("0.000001")


def n(valor: Any) -> str | None:
    """Un número como texto estable: 6 decimales como máximo, sin ceros de relleno (`24.42`, `0`, `-1.5`)."""
    if valor is None:
        return None
    d = Decimal(str(valor)).quantize(_SEIS)
    texto = format(d, "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return "0" if texto in ("-0", "") else texto


async def observar(cliente: httpx.AsyncClient, escenario: Escenario) -> dict[str, Any]:
    """Todo lo que el Cuantificador dejó en las actividades de la obra del escenario, sin ids (solo claves y nombres)."""
    r = await cliente.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")
    assert r.status_code == 200, r.text
    medido = {str(x["nodo_id"]): x["cantidad_medida"] for x in r.json()}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            actividades = (
                await c.execute(
                    text(
                        "select a.id, coalesce(co.clave, '-') as concepto, coalesce(ni.clave, '-') as nivel, coalesce(pn.nombre, '-') as partida "
                        "from actividad a left join concepto co on co.id = a.concepto_id left join nivel ni on ni.id = a.nivel_id "
                        "left join prototipo_nodo pn on pn.id = a.prototipo_nodo_id where a.obra_id = :o"
                    ),
                    {"o": str(escenario.obra_id)},
                )
            ).all()
            matrices = (
                await c.execute(
                    text(
                        "select m.actividad_id, co.clave, m.cantidad_medida, m.origen from actividad_matriz m "
                        "join concepto co on co.id = m.concepto_id where m.obra_id = :o"
                    ),
                    {"o": str(escenario.obra_id)},
                )
            ).all()
    finally:
        await motor.dispose()
    por_actividad: dict[str, dict[str, Any]] = {}
    for ident, concepto, nivel, partida in actividades:
        if concepto == "-":
            continue  # la actividad base del `escenario` (sin concepto) no es parte de lo que se mide
        etiqueta = f"{concepto} | {nivel} | {partida}"
        assert etiqueta not in por_actividad, f"Dos actividades de la obra de prueba comparten la etiqueta «{etiqueta}»: la prueba debe distinguirlas."
        por_actividad[etiqueta] = {
            "cantidad_medida": n(medido.get(str(ident))),
            "matrices": {
                clave: {"cantidad": n(cantidad), "origen": origen}
                for actividad_id, clave, cantidad, origen in sorted(matrices, key=lambda f: f[1])
                if actividad_id == ident
            },
        }
    return {"actividades": dict(sorted(por_actividad.items()))}


def conceptos_por_espacio(calculo: dict[str, Any]) -> dict[str, Any]:
    """De la respuesta de un cálculo de zona: `espacio | concepto` → cantidad, unidad y estado de la resolución (si cuenta o por qué no)."""
    salida: dict[str, Any] = {}
    for grupo in calculo.get("por_espacio", []):
        for c in grupo["conceptos"]:
            clave = f"{grupo.get('espacio_nombre') or '(sin espacio)'} | {c['concepto']['clave']}"
            previo = salida.get(clave)
            # Varias filas del mismo concepto en el mismo espacio (p. ej. dos elementos iguales) se suman.
            cantidad = Decimal(str(c["cantidad"])) + (Decimal(previo["cantidad"]) if previo else Decimal(0))
            salida[clave] = {"cantidad": n(cantidad), "unidad": c.get("unidad"), "estado": (c.get("resolucion") or {}).get("estado")}
    return dict(sorted(salida.items()))


def aplanar(valor: Any, prefijo: str = "") -> dict[str, Any]:
    if isinstance(valor, dict):
        salida: dict[str, Any] = {}
        for k, v in valor.items():
            salida.update(aplanar(v, f"{prefijo}.{k}" if prefijo else str(k)))
        return salida
    return {prefijo: valor}


def diferencias(esperado: dict[str, Any], observado: dict[str, Any]) -> list[str]:
    """Una línea por cada número que cambió, apareció o desapareció: la tabla de diferencias."""
    antes, despues = aplanar(esperado), aplanar(observado)
    filas = []
    for clave in sorted(antes.keys() | despues.keys()):
        if antes.get(clave, "(no existe)") != despues.get(clave, "(no existe)"):
            filas.append(f"  {clave}: {antes.get(clave, '(no existe)')!r} -> {despues.get(clave, '(no existe)')!r}")
    return filas


def _leer() -> dict[str, Any]:
    return json.loads(ARCHIVO.read_text(encoding="utf-8")) if ARCHIVO.exists() else {}


def _texto(datos: dict[str, Any]) -> str:
    return json.dumps(datos, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


# Lo que se observó en esta corrida (se vuelca al final cuando se regenera).
OBSERVADO: dict[str, dict[str, Any]] = {}


def verificar(escenario: str, observado: dict[str, Any]) -> None:
    """Compara lo observado con el archivo de referencia (exacto), o lo anota para regenerarlo."""
    observado = json.loads(json.dumps(observado))  # solo JSON: lo que se compara es lo que se guarda
    OBSERVADO[escenario] = observado
    if REGENERAR:
        return
    referencia = _leer()
    assert escenario in referencia, (
        f"El escenario «{escenario}» no está en {ARCHIVO.name}. Regenera con REGENERAR_CANTIDADES=1 y revisa el diff."
    )
    filas = diferencias(referencia[escenario], observado)
    assert not filas, (
        f"Las cantidades del escenario «{escenario}» cambiaron (antes -> ahora):\n" + "\n".join(filas)
        + "\nSi el cambio es a propósito, regenera con REGENERAR_CANTIDADES=1 y pega este diff en el PR."
    )


def escribir_regenerado(escenarios_declarados: tuple[str, ...]) -> str:
    """Escribe el archivo con lo observado (conservando los escenarios que no se corrieron) y devuelve el diff."""
    antes = _leer()
    despues = {k: v for k, v in antes.items() if k in escenarios_declarados} | OBSERVADO
    ARCHIVO.write_text(_texto(despues), encoding="utf-8")
    return "".join(difflib.unified_diff(_texto(antes).splitlines(True), _texto(despues).splitlines(True), "referencia (antes)", "referencia (ahora)", n=2))


def nuevo_uuid() -> str:
    return str(uuid.uuid4())
