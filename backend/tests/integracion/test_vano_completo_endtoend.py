"""El vano completo (A3) por HTTP: la puerta o ventana cuenta su boquilla, su marco y su sellado, medidos de su perímetro y según a qué da."""

from __future__ import annotations

from typing import Any

import httpx

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import control, presupuesto

__all__ = ["control", "presupuesto"]

# (nombre del elemento, concepto, cara, lados)
ELEMENTOS = (("Boquilla interior", "BOQ-INT", "interior", None), ("Boquilla de fachada", "BOQ-FAC", "fachada", None), ("Goterón", "BOQ-TOD", None, None))


async def casa_con_boquillas(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], *, levantar: bool = True) -> CasaDePartidas:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.arbol(tuple(("ACABADOS", ("ACABADOS PB",), clave, "m") for clave in ("BOQ-INT", "BOQ-FAC", "BOQ-TOD", "BOQ-CUATRO", "BOQ-TRES")))
    if levantar:
        await casa.levantar()
    return casa


async def artefacto(casa: CasaDePartidas, elementos: tuple[tuple[str, str, str | None, int | None], ...] = ELEMENTOS, nombre: str = "Boquillas de prueba") -> dict[str, Any]:
    cuerpo = {
        "nombre": nombre, "forma": "vano", "clave": f"ART-{nombre[:20].replace(' ', '')}",
        "elementos": [
            {"nombre": n, "regla": "por_metro_de_perimetro", "cantidad": "1", "cara": cara, "lados": lados, "conceptos": [{"concepto_id": casa.ids[c]}]}
            for n, c, cara, lados in elementos
        ],
    }
    a = await ok(await casa.c.post(f"{API}/artefactos", json=cuerpo), 201)
    await ok(await casa.c.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))
    return a


async def poner(casa: CasaDePartidas, a: dict[str, Any], vano: str) -> dict[str, Any]:
    return await ok(await casa.c.put(f"{API}/vanos/{vano}/artefacto", json={"artefacto_id": a["id"]}))


async def vano(casa: CasaDePartidas, trazo: str, tipo: str, posicion: str, *, ancho: str = "0.9", alto: str | None = None, antepecho: str | None = None) -> str:
    cuerpo = {
        "clave": "V-1" if tipo == "ventana" else "P-1", "tipo": tipo, "ancho_m": ancho, "alto_m": alto or ("1.2" if tipo == "ventana" else "2.1"),
        "antepecho_m": antepecho or ("0.9" if tipo == "ventana" else "0"), "posicion_m": posicion,
    }
    return str((await ok(await casa.c.post(f"{API}/trazos/{trazo}/vanos", json=cuerpo), 201))["vano_id"])


async def metros(casa: CasaDePartidas) -> dict[str, float]:
    """Lo que mide cada concepto de boquilla."""
    medido = await casa.por_partida("BOQ-INT", "BOQ-FAC", "BOQ-TOD", "BOQ-CUATRO", "BOQ-TRES")
    return {llave.split("|")[1]: v for llave, v in medido.items()}


async def test_los_lados_del_vano_salen_de_si_llega_al_piso_salvo_que_el_elemento_los_fije(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa, (("Del vano", "BOQ-TOD", None, None), ("Cuatro", "BOQ-CUATRO", None, 4), ("Tres", "BOQ-TRES", None, 3)))
    puerta = await vano(casa, casa.muros[("pb", 6)], "puerta", "5")
    await poner(casa, a, puerta)
    assert await metros(casa) == {"BOQ-TOD": 5.1, "BOQ-CUATRO": 6.0, "BOQ-TRES": 5.1}
    ventana = await vano(casa, casa.muros[("pb", 0)], "ventana", "4", ancho="1.2")
    await poner(casa, a, ventana)
    assert await metros(casa) == {"BOQ-TOD": 9.9, "BOQ-CUATRO": 10.8, "BOQ-TRES": 8.7}


async def test_cada_cara_cuenta_si_el_vano_da_a_ella_y_una_sola_vez(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    # Entre dos cuartos: una boquilla interior, no dos.
    entre_cuartos = await vano(casa, casa.muros[("pb", 6)], "puerta", "5")
    await poner(casa, a, entre_cuartos)
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}
    # En una fachada se ven las dos caras: lleva las dos boquillas.
    de_fachada = await vano(casa, casa.muros[("pb", 0)], "ventana", "4", ancho="1.2")
    await poner(casa, a, de_fachada)
    assert await metros(casa) == {"BOQ-INT": 9.9, "BOQ-TOD": 9.9, "BOQ-FAC": 4.8}
    # Lo que no aplica por su cara no se lista ni sale en «Sin sumar».
    assert await casa.sin_sumar("BOQ-INT", "BOQ-FAC") == []


async def test_una_barda_es_fachada_por_los_dos_lados(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    barda = await casa.muro("pb", (0, -20), (9, -20), nivel=1)
    await poner(casa, a, await vano(casa, barda, "puerta", "3"))
    assert await metros(casa) == {"BOQ-FAC": 5.1, "BOQ-TOD": 5.1}


async def test_el_muro_sin_artefacto_y_la_hoja_sin_losas(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)

    async def sin_artefacto(k: str, y: float) -> str:
        cuerpo = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "desde": {"x": 0, "y": y}, "hasta": {"x": 9, "y": y}}
        return str((await ok(await control.post(f"{API}/planos/{casa.hoja[k]}/red-de-muros/tramos", json=cuerpo), 201))["trazo_id"])

    # Un muro sin artefacto, afuera de las losas: se clasifica igual.
    await poner(casa, a, await vano(casa, await sin_artefacto("pb", -30), "puerta", "3"))
    assert await metros(casa) == {"BOQ-FAC": 5.1, "BOQ-TOD": 5.1}
    # En una hoja sin losas dibujadas manda la ubicación y, sin nada que la diga, las dos caras son interiores (como en las capas).
    hoja = str((await ok(await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Sin losas", "archivo_url": "e2e/s.pdf"}), 201))["id"])
    await ok(await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": casa.planta["pb"]}))
    casa.hoja["sin"] = hoja
    await poner(casa, a, await vano(casa, await sin_artefacto("sin", 0), "puerta", "3"))
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-FAC": 5.1, "BOQ-TOD": 10.2}


async def test_la_cara_puesta_a_mano_en_el_muro_manda(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    muro = casa.muros[("pb", 6)]
    await poner(casa, a, await vano(casa, muro, "puerta", "5"))
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}
    await ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": "a", "cara": "fachada"}))
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-FAC": 5.1, "BOQ-TOD": 5.1}
    await ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": "b", "cara": "fachada"}))
    assert await metros(casa) == {"BOQ-FAC": 5.1, "BOQ-TOD": 5.1}
    await ok(await control.delete(f"{API}/trazos/{muro}/muro/capas"))
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}


async def test_la_cara_la_dice_lo_que_el_vano_toca(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """En planta alta, sobre x = 9, el muro que arranca en la losa de 4.20 (+4.45) tiene de un lado el cuarto bajo, que llega a +6.25: arriba de eso da afuera."""
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    await ok(await control.delete(f"{API}/trazos/{casa.muros[('pa', 6)]}"), 200)
    muro = await casa.muro("pa", (9, -10), (9, 0), nivel=4)
    abajo = await vano(casa, muro, "ventana", "3", antepecho="0.2", alto="1.2", ancho="1.2")
    await poner(casa, a, abajo)
    assert await metros(casa) == {"BOQ-INT": 4.8, "BOQ-TOD": 4.8}
    arriba = await vano(casa, muro, "ventana", "7", antepecho="2.0", alto="0.6", ancho="1.2")
    await poner(casa, a, arriba)
    assert await metros(casa) == {"BOQ-INT": 8.4, "BOQ-FAC": 3.6, "BOQ-TOD": 8.4}


async def test_el_vano_de_un_muro_que_cambia_de_cara_a_lo_largo_y_el_que_la_sigue(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    muro = await casa.muro("pb", (0, -40), (10, -40), nivel=1)
    puertas = [await vano(casa, muro, "puerta", x) for x in ("2", "5", "8")]
    for p in puertas:
        await poner(casa, a, p)
    assert await metros(casa) == {"BOQ-FAC": 15.3, "BOQ-TOD": 15.3}
    # Se dibuja la losa que cubre la primera mitad: los vanos la siguen sin tocarlos. El de en medio toca las dos partes.
    await casa.losa("pb", casa.nivel[1], "POLYGON((-1 -42, 5 -42, 5 -38, -1 -38, -1 -42))")
    assert await metros(casa) == {"BOQ-INT": 10.2, "BOQ-FAC": 10.2, "BOQ-TOD": 15.3}
    # Al ensancharlo o moverlo se rehacen la cara y los metros.
    r = await control.patch(f"{API}/vanos/{puertas[2]}/posicion", json={"posicion_m": "3.6"})
    assert r.status_code == 204, r.text
    assert await metros(casa) == {"BOQ-INT": 15.3, "BOQ-FAC": 5.1, "BOQ-TOD": 15.3}


async def casa_con_fachada(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> CasaDePartidas:
    """Las ramas del presupuesto real: la boquilla de fachada de recambio está en la albañilería de planta alta y la primera, en los acabados de fachada."""
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.arbol((
        ("PLANTA BAJA", ("ALBAÑILERÍAS PB",), "BOQ-INT", "m"), ("PLANTA ALTA", ("ALBAÑILERÍAS PA",), "BOQ-INT", "m"),
        ("ACABADOS", ("ACABADOS FACHADAS",), "BOQ-52", "m"),
        ("PLANTA ALTA", ("ALBAÑILERÍAS PA",), "BOQ-51", "m"), ("AZOTEA", ("ALBAÑILERÍA AZ",), "BOQ-51", "m"),
        ("ACABADOS", ("ACABADOS FACHADAS",), "SEL-01", "m"), ("AZOTEA", ("OBRA GRIS FACHADA",), "SEL-01", "m"),
    ))
    await casa.levantar()
    return casa


async def test_en_fachada_la_rama_de_fachada_es_el_lugar_y_la_de_planta_no_se_la_quita(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_fachada(control, escenario, presupuesto)
    cuerpo = {
        "nombre": "Boquillas", "forma": "vano", "clave": "BOQ",
        "elementos": [
            {"nombre": "Interior", "regla": "por_metro_de_perimetro", "cantidad": "1", "cara": "interior", "conceptos": [{"concepto_id": casa.ids["BOQ-INT"]}]},
            {
                "nombre": "Fachada", "regla": "por_metro_de_perimetro", "cantidad": "1", "cara": "fachada",
                "conceptos": [{"concepto_id": casa.ids["BOQ-52"]}, {"concepto_id": casa.ids["BOQ-51"]}],
            },
        ],
    }
    a = await ok(await control.post(f"{API}/artefactos", json=cuerpo), 201)
    await ok(await control.post(f"{API}/artefactos/{a['id']}/validacion", json={"aceptar_avisos": True}))
    for planta in ("pb", "pa"):
        await poner(casa, a, await vano(casa, casa.muros[(planta, 0)], "ventana", "4", ancho="1.2"))
    medido = await casa.por_partida("BOQ-INT", "BOQ-52", "BOQ-51")
    assert medido == {"ALBAÑILERÍAS PB|BOQ-INT": 4.8, "ALBAÑILERÍAS PA|BOQ-INT": 4.8, "ACABADOS FACHADAS|BOQ-52": 9.6}


async def test_la_partida_de_fachada_se_elige_sin_planta_desde_los_dos_lugares(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_fachada(control, escenario, presupuesto)
    a = await artefacto(casa, (("Sellado", "SEL-01", "fachada", None),))
    puerta = await vano(casa, casa.muros[("pa", 0)], "puerta", "4")
    await poner(casa, a, puerta)
    await casa.por_partida("SEL-01")
    obra = escenario.obra_id
    (espera,) = [x for x in (await ok(await control.get(f"{API}/obras/{obra}/partidas-de-capa")))["por_elegir"] if x["clave"] == "SEL-01"]
    assert (espera["fachada"], espera["planta_id"], len(espera["opciones"])) == (True, None, 2)
    (renglon,) = [x for x in (await ok(await control.get(f"{API}/obras/{obra}/donde-cuenta/{puerta}")))["renglones"] if x["clave"] == "SEL-01"]
    assert (renglon["cuenta"], renglon["fachada"], renglon["planta_id"]) == (False, True, None)
    assert "en la fachada" in renglon["texto"]
    elegir = {"concepto_id": casa.ids["SEL-01"], "fachada": True, "nodo_id": casa.nodo["OBRA GRIS FACHADA|SEL-01"]}
    await ok(await control.put(f"{API}/obras/{obra}/partidas-de-capa", json=elegir))
    assert await casa.por_partida("SEL-01") == {"OBRA GRIS FACHADA|SEL-01": 5.1}
    assert await casa.sin_sumar("SEL-01") == []
