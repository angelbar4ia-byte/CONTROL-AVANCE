"""Trazar un muro no puede tardar más que hoy, y no por segundos (en la CI varían) sino por cuántas consultas hace a la base: cada una viaja a Supabase.

Una hoja de rejilla de 4 x 3 cuartos de 2.50 m (31 muros, cada uno unido a sus vecinos): el muro 31 se traza con pocas consultas y cada muro más en la hoja casi no le suma. Borrar un muro y
mover un grupo cerrado rehacen la obra UNA vez. Y mientras se rehacen los aportes (solo lectura, con la memoria de lectura abierta) nada escribe en la base."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import pairwise
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from obractrl.adapters.repos.cuantificacion_sql import RepositorioMatricesSQL
from obractrl.adapters.repos.memoria_de_lectura import lecturas_abiertas
from tests.integracion.conftest import Escenario
from tests.integracion.test_castillos_por_nivel_endtoend import API, _muro, _prepara
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)

_ESCRIBE = re.compile(r"^\s*(insert|update|delete)\b", re.IGNORECASE)


@contextmanager
def _contar_consultas(*, vigilar_escrituras: bool = False) -> Iterator[list[int]]:
    cuenta = [0]

    def antes(conn: Any, cur: Any, sentencia: str, *resto: Any) -> None:
        cuenta[0] += 1
        if vigilar_escrituras and lecturas_abiertas() and _ESCRIBE.match(sentencia):
            raise AssertionError(
                f"Se escribió con la memoria de lectura abierta: {sentencia[:120]}"
            )

    event.listen(Engine, "before_cursor_execute", antes)
    try:
        yield cuenta
    finally:
        event.remove(Engine, "before_cursor_execute", antes)


@contextmanager
def _contar_sincronizaciones(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    cuenta = [0]
    original = RepositorioMatricesSQL.aplicar_aportes

    async def contando(self: RepositorioMatricesSQL, *a: Any, **k: Any) -> Any:
        cuenta[0] += 1
        return await original(self, *a, **k)

    monkeypatch.setattr(RepositorioMatricesSQL, "aplicar_aportes", contando)
    yield cuenta


def _rejilla(nx: int, ny: int) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    horizontales = [
        ((i * 2.5, -10 + j * 2.5), ((i + 1) * 2.5, -10 + j * 2.5))
        for j in range(ny + 1)
        for i in range(nx)
    ]
    verticales = [
        ((i * 2.5, -10 + j * 2.5), (i * 2.5, -10 + (j + 1) * 2.5))
        for i in range(nx + 1)
        for j in range(ny)
    ]
    return horizontales + verticales


async def test_el_muro_31_de_una_hoja_se_traza_con_pocas_consultas_y_cada_muro_mas_casi_no_suma(
    control, escenario: Escenario, presupuesto
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    consultas: list[int] = []
    for lado in _rejilla(4, 3):
        with _contar_consultas(vigilar_escrituras=True) as n:
            await _muro(c, o, "pb", lado[0], lado[1], a["k1"], red=True, nivel=1)
        consultas.append(n[0])
    assert len(consultas) == 31
    assert consultas[30] <= 700, f"el muro 31 hizo {consultas[30]} consultas"
    por_muro = (consultas[30] - consultas[14]) / 16
    assert por_muro <= 15, f"del muro 15 al 31 cada muro suma {por_muro:.1f} consultas"


async def _cuadro(c, o, a, lado: float = 2.5) -> list[str]:
    esquinas = ((0, 0), (lado, 0), (lado, lado), (0, lado), (0, 0))
    return [
        await _muro(c, o, "pb", p, q, a["k1"], red=True, nivel=1)
        for p, q in pairwise(esquinas)
    ]


# Se borra el PRIMER muro del cuadro: recorta a sus vecinos (en un empate pasa el primero que se trazó), así que antes sincronizaba por los vecinos y otra vez por la toma del muro.
async def test_borrar_un_muro_de_la_hoja_rehace_la_obra_una_sola_vez(
    control, escenario: Escenario, presupuesto, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    lados = await _cuadro(c, o, a)
    with _contar_sincronizaciones(monkeypatch) as sincronizaciones:
        assert (await c.delete(f"{API}/trazos/{lados[0]}")).status_code in (200, 204)
    assert sincronizaciones[0] == 1


async def test_mover_un_grupo_cerrado_de_4_muros_rehace_la_obra_una_sola_vez(
    control, escenario: Escenario, presupuesto, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    lados = await _cuadro(c, o, a)
    with _contar_sincronizaciones(monkeypatch) as sincronizaciones:
        r = await c.post(
            f"{API}/trazos/transformar", json={"trazo_ids": lados, "dx": "1", "dy": "0"}
        )
        assert r.status_code == 200, r.text
    assert sincronizaciones[0] == 1


async def test_con_la_memoria_abierta_no_se_escribe_con_vanos_ni_castillos_movidos_a_mano(
    control, escenario: Escenario, presupuesto
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    lados = await _cuadro(
        c, o, a, 4.0
    )  # de 4 m, para que cada muro lleve un castillo a media pared
    hoja = o["hoja"]["pb"]
    with _contar_consultas(vigilar_escrituras=True):
        assert (
            await c.get(f"{API}/vanos-version")
        ).status_code == 200  # nace el catálogo de vanos de la organización
        r = await c.post(
            f"{API}/trazos/{lados[0]}/vanos",
            json={
                "clave": "P-01",
                "tipo": "puerta",
                "posicion_m": "1.2",
                "ancho_m": "0.9",
                "alto_m": "2.1",
            },
        )
        assert r.status_code == 201, r.text
        castillos = (
            await c.get(f"{API}/planos/{hoja}/castillos", params={"version_plano": 1})
        ).json()["castillos"]
        en_tramo = [
            k
            for k in castillos
            if k.get("distancia_m") is not None and not k["suprimido"]
        ]
        # uno movido a mano y otro quitado: lo que más lee la tabla del panel y los aportes
        r = await c.patch(
            f"{API}/castillos/{en_tramo[0]['id']}",
            json={"tramo_id": en_tramo[0]["tramo_id"], "distancia_m": "3.0"},
        )
        assert r.status_code == 200, r.text
        assert (await c.delete(f"{API}/castillos/{en_tramo[1]['id']}")).status_code in (
            200,
            204,
        )
        r = await c.get(f"{API}/planos/{hoja}/castillos", params={"version_plano": 1})
        assert r.status_code == 200
        r = await c.post(
            f"{API}/trazos/transformar", json={"trazo_ids": lados, "dx": "0.5", "dy": "0"}
        )
        assert r.status_code == 200, r.text
