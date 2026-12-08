"""Ayuda de las pruebas de integración: un vano solo se coloca sobre un tramo de la red de muros (fase 2.3), así que los muros de dos vértices con grosor que las pruebas trazan
sueltos pasan a la red con el mismo trazo (y el mismo id) antes de ponerles vanos."""

from __future__ import annotations

import httpx


async def a_la_red(
    cliente: httpx.AsyncClient, plano: str, version_plano: int = 1
) -> None:
    r = await cliente.post(
        f"/api/v1/planos/{plano}/red-de-muros/adoptar",
        json={"version_plano": version_plano},
    )
    assert r.status_code == 200, r.text


async def tramo(
    cliente: httpx.AsyncClient,
    plano: str,
    desde: tuple[float, float],
    hasta: tuple[float, float],
    *,
    grosor: str = "0.15",
    version_plano: int = 1,
    enlaces: list[dict] | None = None,
) -> str:
    """Traza un tramo de la red (dos vértices, grosor) con su nodo en cada extremo y devuelve el id de su trazo."""
    r = await cliente.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={
            "version_plano": version_plano,
            "desde": {"x": desde[0], "y": desde[1]},
            "hasta": {"x": hasta[0], "y": hasta[1]},
            "grosor_m": grosor,
            "enlaces": enlaces or [],
        },
    )
    assert r.status_code == 201, r.text
    return str(r.json()["trazo_id"])
