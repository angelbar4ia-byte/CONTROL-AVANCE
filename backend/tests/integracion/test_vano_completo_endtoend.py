"""El vano completo (A3) por HTTP: la puerta o ventana cuenta su boquilla, su marco y su sellado, medidos de su perímetro y según a qué da."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import httpx

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import control, presupuesto
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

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


async def test_un_centimetro_fuera_de_la_losa_no_da_afuera(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """Las losas se dibujan a mano: que una puerta asome 1 cm de la suya no la vuelve de fachada."""
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    muro = await casa.muro("pb", (0, -40), (10, -40), nivel=1)
    await casa.losa("pb", casa.nivel[1], "POLYGON((-1 -42, 5 -42, 5 -38, -1 -38, -1 -42))")
    await poner(casa, a, await vano(casa, muro, "puerta", "4.56"))  # de 4.11 a 5.01
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}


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


# -- El artefacto de cada tipo de vano ------------------------------------------------------------------------------------------------------------

# (clave, unidad, precio de catálogo) de «Boquillas y marco», como en el presupuesto real.
CATALOGO = (
    ("ACA-01050", "m", "50.81"), ("ACA-01051", "m", "50.81"), ("ACA-01052", "m", "50.81"), ("ACA-01060", "m", "9.34"), ("ACA-01071", "m", "9.34"),
    ("ACA-07011", "m", "393.16"), ("ACA-07012", "m", "411.22"), ("ACA-08030", "m", "67.85"), ("ACA-08061", "m", "110"), ("ICA-01030", "pza", "1080"),
    ("CAR-01030", "pza", "1080"),
)
RAMAS_DE_BOQUILLAS = (
    ("PLANTA BAJA", ("ALBAÑILERÍAS PB",), "ACA-01050", "m"), ("PLANTA BAJA", ("OBRA GRIS PB",), "ACA-01060", "m"),
    ("PLANTA BAJA", ("OBRA GRIS PB",), "ACA-07012", "m"), ("AZOTEA", ("OBRA GRIS FACHADA",), "ACA-07011", "m"),
    ("PINTURA", ("FACHADA", "LIMPIEZA Y SELLADO SILICÓN FACHADA"), "ACA-08030", "m"), ("ACABADOS", ("ACABADOS FACHADAS",), "ACA-01052", "m"),
    ("ACABADOS", ("ACABADOS FACHADAS",), "ACA-01071", "m"),
)


async def casa_con_catalogo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], *, levantar: bool = True) -> CasaDePartidas:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    for clave, unidad, precio in CATALOGO:
        concepto = await casa.concepto(clave, unidad)
        await _sql(
            "insert into cpu (org_id, concepto_id, precio_unitario) values (:o, :c, :p)",
            o=str(escenario.org_id), c=concepto, p=Decimal(precio),
        )
    await casa.arbol(RAMAS_DE_BOQUILLAS)
    await _sql("update actividad set precio_unitario = c.precio_unitario from cpu c where c.concepto_id = actividad.concepto_id and actividad.obra_id = :o", o=str(escenario.obra_id))
    if levantar:
        await casa.levantar()
    return casa


async def cargar(c: httpx.AsyncClient, *, validar: bool = True) -> dict[str, Any]:
    carga = await ok(await c.post(f"{API}/artefactos/boquillas-y-marco"), 201)
    if validar and carga["artefacto_id"]:
        cuerpo = {"artefactos": [{"id": carga["artefacto_id"], "clave": "VAN-01"}], "aceptar_avisos": True}
        await ok(await c.post(f"{API}/artefactos/validaciones", json=cuerpo))
    return carga


async def tipos_de_vano(c: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    return {t["clave"]: t for t in await ok(await c.get(f"{API}/vanos-version"))}


async def colocar(casa: CasaDePartidas, muro: str, tipo: str, posicion: str, **mas: Any) -> dict[str, Any]:
    """Coloca un vano de un tipo del catálogo, como la pantalla."""
    clave = {"puerta": "P-01", "ventana": "V-01"}[tipo]
    version = (await tipos_de_vano(casa.c))[clave]
    cuerpo = {
        "clave": clave, "tipo": tipo, "version_id": version["id"], "ancho_m": "1.2" if tipo == "ventana" else "0.9",
        "alto_m": "1.2" if tipo == "ventana" else "2.1", "antepecho_m": "0.9" if tipo == "ventana" else "0", "posicion_m": posicion, **mas,
    }
    return await ok(await casa.c.post(f"{API}/trazos/{muro}/vanos", json=cuerpo), 201)


async def puestos(casa: CasaDePartidas, k: str = "pb") -> list[dict[str, Any]]:
    return await ok(await casa.c.get(f"{API}/planos/{casa.hoja[k]}/artefactos"))


async def test_el_tipo_de_vano_dice_que_artefacto_lleva(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto, levantar=False)
    tipos = await tipos_de_vano(control)
    assert tipos["P-01"]["artefacto"] is None
    a = await artefacto(casa)
    ruta = f"{API}/vanos-version/{tipos['P-01']['id']}"
    puesto = (await ok(await control.patch(ruta, json={"artefacto_id": a["id"]})))["artefacto"]
    assert (puesto["nombre"], puesto["puede_trazarse"], puesto["motivo"], puesto["se_traza_con_id"]) == (a["nombre"], True, None, a["id"])
    # La copia del tipo lleva lo mismo.
    copia = await ok(await control.post(f"{API}/vanos-version", json={"tipo": "puerta", "copiar_de": tipos["P-01"]["id"]}), 201)
    assert copia["artefacto"]["nombre"] == a["nombre"]
    # Por validar: se dice por qué no se puede trazar.
    otro = await ok(
        await control.post(
            f"{API}/artefactos",
            json={"nombre": "Sin validar", "forma": "vano", "elementos": [{"regla": "por_pieza", "cantidad": "1", "conceptos": [{"concepto_id": casa.ids["BOQ-INT"]}]}]},
        ),
        201,
    )
    sin = (await ok(await control.patch(ruta, json={"artefacto_id": otro["id"]})))["artefacto"]
    assert (sin["puede_trazarse"], sin["se_traza_con_id"], sin["motivo"]) == (False, None, "Falta que Control de obra lo valide y le ponga clave.")
    # Solo artefactos de puerta o ventana; los castillos no llevan ninguno.
    punto = await ok(
        await control.post(
            f"{API}/artefactos",
            json={"nombre": "De punto", "forma": "punto", "elementos": [{"regla": "por_pieza", "cantidad": "1", "conceptos": [{"concepto_id": casa.ids["BOQ-INT"]}]}]},
        ),
        201,
    )
    assert (await control.patch(ruta, json={"artefacto_id": punto["id"]})).status_code == 422
    assert (await control.patch(f"{API}/vanos-version/{tipos['K-01']['id']}", json={"artefacto_id": a["id"]})).status_code == 422
    assert (await control.patch(ruta, json={"artefacto_id": str(uuid.uuid4())})).status_code in (404, 422)
    # Borrar el artefacto deja al tipo sin él, no lo borra.
    r = await control.delete(f"{API}/artefactos/{otro['id']}")
    assert r.status_code == 204, r.text
    assert (await tipos_de_vano(control))["P-01"]["artefacto"] is None
    assert (await ok(await control.patch(f"{API}/vanos-version/{copia['id']}", json={"artefacto_id": None})))["artefacto"] is None


async def test_colocar_el_vano_pone_el_artefacto_de_su_tipo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    tipos = await tipos_de_vano(control)
    for clave in ("P-01", "V-01"):
        await ok(await control.patch(f"{API}/vanos-version/{tipos[clave]['id']}", json={"artefacto_id": a["id"]}))
    muro = casa.muros[("pb", 6)]
    r = await colocar(casa, muro, "puerta", "2")
    assert (r["artefacto"], r["aviso_de_artefacto"]) == (a["nombre"], None)
    (c,) = await puestos(casa)
    assert (c["vano_id"], c["caras"], [(m["nombre"], float(m["cantidad"])) for m in c["medidas"]]) == (
        r["vano_id"], ["interior"], [("Boquilla interior", 5.1), ("Goterón", 5.1)]
    )
    assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}
    # «Sin artefacto», y uno explícito con lo que se le cambió (rehacer un borrado).
    r = await colocar(casa, muro, "puerta", "4", sin_artefacto=True)
    assert r["artefacto"] is None
    uid = next(e["uid"] for e in a["elementos"] if e["nombre"] == "Goterón")
    r = await colocar(casa, muro, "puerta", "6", artefacto={"artefacto_id": a["id"], "opciones": {uid: {"va": False}}, "restaurar": True})
    assert await metros(casa) == {"BOQ-INT": 10.2, "BOQ-TOD": 5.1}
    assert len(await puestos(casa)) == 2
    # Cambiarle después el tipo o la medida al vano no le cambia el artefacto.
    patch = await control.patch(f"{API}/vanos/{r['vano_id']}/medidas", json={"ancho_m": "1.0"})
    assert patch.status_code == 200, patch.text
    assert await metros(casa) == {"BOQ-INT": 10.3, "BOQ-TOD": 5.1}
    # El artefacto del tipo sin validar: el vano se coloca y se dice.
    nuevo = await ok(
        await control.put(f"{API}/artefactos/{a['id']}", json={"nombre": a["nombre"] + " 2", "forma": "vano", "elementos": a["elementos"]})
    )
    assert nuevo["version_nueva"] is True
    r = await colocar(casa, muro, "puerta", "8")
    assert r["artefacto"] == a["nombre"], "se pone la versión que se esté trazando"


async def test_el_artefacto_sin_validar_no_impide_colocar(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    otro = await ok(
        await control.post(
            f"{API}/artefactos",
            json={"nombre": "Sin validar", "forma": "vano", "elementos": [{"regla": "por_pieza", "cantidad": "1", "conceptos": [{"concepto_id": casa.ids["BOQ-INT"]}]}]},
        ),
        201,
    )
    await ok(await control.patch(f"{API}/vanos-version/{(await tipos_de_vano(control))['P-01']['id']}", json={"artefacto_id": otro["id"]}))
    r = await colocar(casa, casa.muros[("pb", 6)], "puerta", "2")
    assert r["artefacto"] is None and "Sin validar" in r["aviso_de_artefacto"] and "valida" in r["aviso_de_artefacto"]
    assert await puestos(casa) == []


async def test_ponerlo_en_los_que_ya_estan_y_quitarlo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    muro = casa.muros[("pb", 6)]
    viejas = [(await colocar(casa, muro, "puerta", x))["vano_id"] for x in ("2", "4")]
    arriba = (await colocar(casa, casa.muros[("pa", 7)], "puerta", "3"))["vano_id"]
    a = await artefacto(casa)
    await ok(await control.patch(f"{API}/vanos-version/{(await tipos_de_vano(control))['P-01']['id']}", json={"artefacto_id": a["id"]}))
    assert await metros(casa) == {}, "los ya puestos no cambian solos"
    obra = escenario.obra_id
    antes = await ok(await control.get(f"{API}/obras/{obra}/vanos/artefacto"))
    assert (len(antes["vanos"]), antes["sin_validar"]) == (3, 0)
    r = await ok(await control.post(f"{API}/obras/{obra}/vanos/artefacto", json={}))
    assert (sorted(v["vano_id"] for v in r["vanos"]), r["sin_validar"]) == (sorted([*viejas, arriba]), 0)
    assert {v["artefacto"] for v in r["vanos"]} == {a["nombre"]}
    assert await metros(casa) == {"BOQ-INT": 15.3, "BOQ-TOD": 15.3}
    assert (await ok(await control.post(f"{API}/obras/{obra}/vanos/artefacto", json={})))["vanos"] == []
    # Deshacer: se quitan los que se pusieron, y rehacer pone esos mismos.
    r = await ok(await control.post(f"{API}/obras/{obra}/vanos/artefacto/quitar", json={"vano_ids": viejas}))
    assert r["quitados"] == 2 and await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}
    r = await ok(await control.post(f"{API}/obras/{obra}/vanos/artefacto", json={"vano_ids": viejas[:1]}))
    assert [v["vano_id"] for v in r["vanos"]] == viejas[:1]


async def test_quitar_el_artefacto_el_vano_o_el_muro_devuelve_la_obra(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    await ok(await control.patch(f"{API}/vanos-version/{(await tipos_de_vano(control))['P-01']['id']}", json={"artefacto_id": a["id"]}))
    sin_nada = await casa.por_partida(*{k.split("|")[1] for k in casa.actividad})
    muro = casa.muros[("pb", 6)]
    for camino in ("artefacto", "vano", "vanos", "muro", "muros"):
        v = (await colocar(casa, muro, "puerta", "3"))["vano_id"]
        assert await metros(casa) == {"BOQ-INT": 5.1, "BOQ-TOD": 5.1}, camino
        if camino == "artefacto":
            r = await control.delete(f"{API}/vanos/{v}/artefacto")
            assert r.status_code == 204, r.text
            assert await metros(casa) == {}
            r = await control.delete(f"{API}/vanos/{v}")
        elif camino == "vano":
            r = await control.delete(f"{API}/vanos/{v}")
        elif camino == "vanos":
            r = await control.post(f"{API}/obras/{escenario.obra_id}/vanos/artefacto/quitar", json={"vano_ids": [v]})
            assert r.status_code == 200, r.text
            r = await control.delete(f"{API}/vanos/{v}")
        elif camino == "muro":
            r = await control.delete(f"{API}/trazos/{muro}")
        else:
            r = await control.post(f"{API}/trazos/eliminar", json={"trazo_ids": [muro]})
        assert r.status_code == 200, (camino, r.text)
        assert await metros(casa) == {}, camino
        if camino == "muro":
            muro = await casa.muro("pb", (9, -10), (9, 0), nivel=1)
    assert await casa.por_partida(*{k.split("|")[1] for k in casa.actividad}) == sin_nada


async def test_el_orden_no_importa_y_partir_el_muro_conserva_el_artefacto(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    tipo = (await tipos_de_vano(control))["P-01"]["id"]
    muro = await casa.muro("pb", (0, -40), (10, -40), nivel=1)
    primero = (await colocar(casa, muro, "puerta", "2"))["vano_id"]
    await poner(casa, a, primero)
    despues = await metros(casa)
    await ok(await control.patch(f"{API}/vanos-version/{tipo}", json={"artefacto_id": a["id"]}))
    await ok(await control.delete(f"{API}/vanos/{primero}"))
    await colocar(casa, muro, "puerta", "2")
    assert await metros(casa) == despues == {"BOQ-FAC": 5.1, "BOQ-TOD": 5.1}
    await colocar(casa, muro, "puerta", "8")
    # Un muro que lo cruza lo parte en dos tramos: cada puerta se va con su pedazo, con su artefacto.
    await casa.muro("pb", (5, -42), (5, -38), nivel=1)
    assert len(await puestos(casa)) == 2
    assert await metros(casa) == {"BOQ-FAC": 10.2, "BOQ-TOD": 10.2}


async def test_cargar_boquillas_y_marco(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    await casa_con_catalogo(control, escenario, presupuesto, levantar=False)
    carga = await cargar(control, validar=False)
    assert (carga["creado"], carga["omitidos"]) == (True, [])
    a = await ok(await control.get(f"{API}/artefactos/{carga['artefacto_id']}"))
    assert (a["nombre"], a["forma"], a["clave_propuesta"], a["unidad"], a["familia"], a["validacion"]) == (
        "Boquillas y marco", "vano", "VAN-01", "pza", "Puertas y ventanas", "por_validar"
    )
    assert [(t["clave"], t["nombre"]) for t in a["tipos"]] == [
        ("solo_fachada", "Marco solo en fachada"), ("por_dentro", "Marco también por dentro"), ("sin_marco", "Sin marco")
    ]
    de_fachada = ["solo_fachada", "por_dentro"]
    assert [
        (e["nombre"], e["cara"], e["regla"], float(e["cantidad"]), [c["clave"] for c in e["conceptos"]], e["tipos"], e["va"]) for e in a["elementos"]
    ] == [
        ("Boquilla gruesa interior", "interior", "por_metro_de_perimetro", 1, ["ACA-01050", "ACA-01051"], None, True),
        ("Boquilla fina interior", "interior", "por_metro_de_perimetro", 1, ["ACA-01060"], None, True),
        ("Boquilla gruesa de fachada", "fachada", "por_metro_de_perimetro", 1, ["ACA-01052", "ACA-01051"], None, True),
        ("Boquilla fina de fachada", "fachada", "por_metro_de_perimetro", 1, ["ACA-01071"], None, True),
        ("Marco de cantera de fachada", "fachada", "por_metro_de_perimetro", 1, ["ACA-07011"], de_fachada, True),
        ("Sellado del marco de fachada", "fachada", "por_metro_de_perimetro", 1, ["ACA-08030"], de_fachada, True),
        ("Marco de cantera interior", "interior", "por_metro_de_perimetro", 1, ["ACA-07012"], ["por_dentro"], True),
        ("Sellado del marco interior", "interior", "por_metro_de_perimetro", 1, ["ACA-08030"], ["por_dentro"], True),
        ("Durmiente", "fachada", "por_pieza", 1, ["ICA-01030", "CAR-01030"], None, False),
        ("Sellado del durmiente", "fachada", "por_metro_de_ancho", 1, ["ACA-08061"], None, False),
    ]
    tipos = await tipos_de_vano(control)
    for clave, t in tipos.items():
        assert (t["artefacto"] is not None) == (t["tipo"] not in ("castillo", "domo", "cancel_bano")), clave
    assert carga["tipos_de_vano"] == len([t for t in tipos.values() if t["artefacto"]])
    # Repetir no duplica ni toca lo que alguien cambió.
    await ok(await control.patch(f"{API}/vanos-version/{tipos['P-01']['id']}", json={"artefacto_id": None}))
    otra = await cargar(control, validar=False)
    assert (otra["creado"], otra["artefacto_id"], otra["tipos_de_vano"]) == (False, carga["artefacto_id"], 0)
    assert (await tipos_de_vano(control))["P-01"]["artefacto"] is None
    assert len(await ok(await control.get(f"{API}/artefactos"))) == 1


async def test_lo_que_cuesta_una_puerta_interior_y_una_ventana_de_fachada(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_catalogo(control, escenario, presupuesto, levantar=False)
    carga = await cargar(control)
    (costo,) = await ok(await control.get(f"{API}/artefactos/costos", params={"obra_id": str(casa.e.obra_id)}))
    assert costo["artefacto_id"] == carga["artefacto_id"]
    puerta, ventana = "puerta interior de 0.90 × 2.10 m", "ventana de fachada de 1.20 × 1.20 m"
    assert [(m["por"], m["tipo"], float(m["costo"]), m["completo"]) for m in costo["muestras"]] == [
        (puerta, "solo_fachada", 306.77, True), (ventana, "solo_fachada", 2790.29, True),
        (puerta, "por_dentro", 2750.02, True), (ventana, "por_dentro", 5089.82, True),
        (puerta, "sin_marco", 306.77, True), (ventana, "sin_marco", 577.44, True),
    ]
    assert (float(costo["costo"]), costo["por"]) == (306.77, puerta)


async def test_se_coloca_con_el_marco_solo_en_fachada_y_se_puede_elegir_tambien_por_dentro(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_catalogo(control, escenario, presupuesto)
    await cargar(control)
    claves = ("ACA-01050", "ACA-01060", "ACA-01052", "ACA-01071", "ACA-07011", "ACA-07012", "ACA-08030")

    async def medido() -> dict[str, float]:
        return {k.split("|")[1]: v for k, v in (await casa.por_partida(*claves)).items()}

    # La ventana de fachada, sin decir tipo: el marco va solo en fachada y las boquillas en las dos caras.
    r = await colocar(casa, casa.muros[("pb", 0)], "ventana", "4")
    assert (r["artefacto"], r["aviso_de_artefacto"]) == ("Boquillas y marco", None), r
    assert await medido() == dict.fromkeys(("ACA-01050", "ACA-01060", "ACA-01052", "ACA-01071", "ACA-07011", "ACA-08030"), 4.8)
    # La puerta interior con el marco también por dentro.
    await colocar(casa, casa.muros[("pb", 6)], "puerta", "5", artefacto={"tipo": "por_dentro"})
    assert await medido() == {
        "ACA-01050": 9.9, "ACA-01060": 9.9, "ACA-01052": 4.8, "ACA-01071": 4.8, "ACA-07011": 4.8, "ACA-07012": 5.1, "ACA-08030": 9.9,
    }


async def test_ponerlo_en_los_que_ya_estan_usa_el_tipo_elegido(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_catalogo(control, escenario, presupuesto)
    await cargar(control)
    ventana = (await colocar(casa, casa.muros[("pb", 0)], "ventana", "4", sin_artefacto=True))["vano_id"]
    ruta = f"{API}/obras/{escenario.obra_id}/vanos/artefacto"

    async def marco_de_fachada() -> float:
        return sum((await casa.por_partida("ACA-07011")).values())

    await ok(await control.post(ruta, json={"tipo": "sin_marco"}))
    (puesto,) = await puestos(casa)
    assert (puesto["vano_id"], puesto["tipo"], await marco_de_fachada()) == (ventana, "sin_marco", 0)
    # Sin decirlo, o con uno que ese artefacto no tiene, el primero.
    for cuerpo in ({}, {"tipo": "no-existe"}):
        await ok(await control.post(f"{ruta}/quitar", json={"vano_ids": [ventana]}))
        await ok(await control.post(ruta, json=cuerpo))
        assert ((await puestos(casa))[0]["tipo"], await marco_de_fachada()) == ("solo_fachada", 4.8), cuerpo
