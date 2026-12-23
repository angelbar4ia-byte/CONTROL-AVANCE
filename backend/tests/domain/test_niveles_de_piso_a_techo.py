"""Niveles por altura de piso a techo (D-662), con el ejemplo de Zafiro Plus: número, etiqueta, arranque, piso, a qué nivel pertenece un muro y dónde busca su acero un castillo."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    ErrorDeNivelDePisoATecho,
    PlantaDeObra,
    ZonaComoNivel,
    acero_del_nivel,
    exigir_altura_del_nivel,
    nivel_del_elemento,
    resolver_niveles,
    sugerir_partida,
)

D = Decimal

PLANTAS = [
    PlantaDeObra("p0", "CIM", "cimentacion", 0, "Cimentación", cota_piso_m=D(0)),
    PlantaDeObra("p1", "PB", "planta", 1, "Planta baja", cota_piso_m=D(0)),
    PlantaDeObra("p2", "PA", "planta", 2, "Planta alta", cota_piso_m=D("3.25")),
    PlantaDeObra("p3", "AZ", "azotea", 3, "Azotea"),
]


def _zafiro(**cambios: object) -> list[ZonaComoNivel]:
    base = {
        "z0": ZonaComoNivel("z0", "p0", "Cimentación", nodo_id="n-cim", espesor_m=D("0.20"), uso_de_losa="cimentacion"),
        "z1": ZonaComoNivel("z1", "p1", "PB 3.00", nodo_id="n-3", altura_libre_m=D("3.00"), espesor_m=D("0.25")),
        "z2": ZonaComoNivel("z2", "p1", "PB 4.20", nodo_id="n-42", altura_libre_m=D("4.20"), espesor_m=D("0.25")),
        "z3": ZonaComoNivel("z3", "p2", "PA a", altura_libre_m=D("3.00"), espesor_m=D("0.12"), arranca_en_id="z1", nodo_id="n-az", uso_de_losa="azotea"),
        "z4": ZonaComoNivel("z4", "p2", "PA b", altura_libre_m=D("3.00"), espesor_m=D("0.12"), arranca_en_id="z2", nodo_id="n-az", uso_de_losa="azotea"),
        "z5": ZonaComoNivel("z5", "p3", "Azotea", uso_de_losa="azotea"),
    }
    base.update({k: v for k, v in cambios.items() if v is not None})  # type: ignore[misc]
    return list(base.values())


def _por_numero(niveles: list) -> dict:
    return {n.numero: n for n in niveles}


def test_el_numero_sale_de_las_plantas_y_las_alturas_y_no_se_captura() -> None:
    n = _por_numero(resolver_niveles(PLANTAS, _zafiro()))
    assert [n[i].nombre for i in range(6)] == ["Cimentación", "PB 3.00", "PB 4.20", "PA a", "PA b", "Azotea"]
    assert [n[i].etiqueta for i in range(6)] == ["0 CIM +0.00", "1 PB +3.00", "2 PB +4.20", "3 PA +3.00", "4 PA +3.00", "5 AZ"]


def test_al_agregar_un_nivel_los_demas_se_recorren() -> None:
    extra = ZonaComoNivel("zx", "p1", "PB 3.60", altura_libre_m=D("3.60"), espesor_m=D("0.25"))
    n = _por_numero(resolver_niveles(PLANTAS, [*_zafiro(), extra]))
    assert n[2].nombre == "PB 3.60" and n[3].nombre == "PB 4.20" and n[6].nombre == "Azotea"


def test_el_piso_sale_del_nivel_donde_arranca() -> None:
    n = _por_numero(resolver_niveles(PLANTAS, _zafiro()))
    assert n[1].piso_m == D("0.000") and n[2].piso_m == D("0.000")  # arrancan sobre la cimentación: PB = 0
    assert n[3].piso_m == D("3.250")  # 0 + 3.00 + 0.25
    assert n[4].piso_m == D("4.450")  # 0 + 4.20 + 0.25
    assert n[3].techo_m == D("6.250") and n[4].techo_m == D("7.450")
    assert n[5].piso_m == D("7.570")  # sobre 3 y 4: la losa más alta (4.45 + 3.00 + 0.12), no la baja (3.25 + 3.00 + 0.12)


def test_el_ajuste_propio_del_piso_manda() -> None:
    a_mano = ZonaComoNivel("z4", "p2", "PA b", altura_libre_m=D("3.00"), espesor_m=D("0.12"), arranca_en_id="z2", cota_piso_m=D("4.40"))
    n = _por_numero(resolver_niveles(PLANTAS, _zafiro(z4=a_mano)))
    assert n[4].piso_m == D("4.400") and n[4].ajusta_piso


def test_sin_espesor_se_toma_cero_y_se_avisa_cual_falta() -> None:
    sin = ZonaComoNivel("z1", "p1", "PB 3.00", nodo_id="n-3", altura_libre_m=D("3.00"))
    n = _por_numero(resolver_niveles(PLANTAS, _zafiro(z1=sin)))
    assert n[3].piso_m == D("3.000")
    assert any("espesor de la losa del nivel 1" in f for f in n[3].faltas)


def test_arranca_en_sin_elegir_se_infiere_o_queda_pendiente() -> None:
    zonas = [z for z in _zafiro() if z.id not in ("z3", "z4")]
    zonas += [ZonaComoNivel("z3", "p2", "PA a", altura_libre_m=D("3.00"), espesor_m=D("0.12")), ZonaComoNivel("z4", "p2", "PA b", altura_libre_m=D("3.00"), espesor_m=D("0.12"))]
    n = _por_numero(resolver_niveles(PLANTAS, zonas))
    assert n[1].arranca_en == ("z0",) and n[2].arranca_en == ("z0",)  # la cimentación tiene uno solo
    assert n[3].arranque_pendiente and n[3].arranca_en == ()  # la planta de abajo tiene dos: no se adivina
    assert n[3].arranque_pendiente and not any("arranca" in f for f in n[3].faltas)
    assert n[3].piso_m == D("3.250")  # sin arranque conocido: la cota de la planta, como hoy
    assert set(n[5].arranca_en) == {"z3", "z4"}  # la azotea arranca sobre todos los de la planta de abajo


def test_arranca_en_sale_por_numero_de_nivel_sin_importar_el_orden_de_las_zonas() -> None:
    zonas = [z for z in _zafiro() if z.id not in ("z3", "z4")]
    zonas += [ZonaComoNivel("z3", "p2", "PA a", altura_libre_m=D("3.00"), espesor_m=D("0.12")), ZonaComoNivel("z4", "p2", "PA b", altura_libre_m=D("3.00"), espesor_m=D("0.12"))]
    de_ida = _por_numero(resolver_niveles(PLANTAS, zonas))
    de_vuelta = _por_numero(resolver_niveles(PLANTAS, list(reversed(zonas))))
    assert de_ida[5].arranca_en == ("z3", "z4")  # «Niveles 3 y 4», no «4 y 3»
    assert [n.arranca_en for n in de_ida.values()] == [n.arranca_en for n in de_vuelta.values()]


def test_una_planta_sin_niveles_cuenta_como_un_nivel_y_se_porta_como_hoy() -> None:
    plantas = [
        PlantaDeObra("a", "PB", "planta", 1, cota_piso_m=D(0), altura_entrepiso_m=D("3.25"), espesor_losa_m=D("0.25")),
        PlantaDeObra("b", "PA", "planta", 2, cota_piso_m=D("3.25"), altura_entrepiso_m=D("3.12"), espesor_losa_m=D("0.12")),
    ]
    n = resolver_niveles(plantas, [])
    assert [(x.numero, x.id, x.altura_m, x.piso_m, x.de_alta) for x in n] == [(1, None, D("3.000"), D("0.000"), False), (2, None, D("3.000"), D("3.250"), False)]
    assert n[0].etiqueta == "1 PB +3.00"


def test_un_vacio_no_es_un_nivel() -> None:
    vacio = ZonaComoNivel("zv", "p1", "Doble altura", sin_losa=True)
    assert len(resolver_niveles(PLANTAS, [*_zafiro(), vacio])) == 6


def test_la_altura_es_obligatoria_salvo_cimentacion_y_azotea() -> None:
    assert exigir_altura_del_nivel(planta_tipo="cimentacion", altura_libre_m=None) is None
    assert exigir_altura_del_nivel(planta_tipo="azotea", altura_libre_m="") is None
    assert exigir_altura_del_nivel(planta_tipo="planta", altura_libre_m="4.2") == D("4.200")
    with pytest.raises(ErrorDeNivelDePisoATecho, match="Falta la altura"):
        exigir_altura_del_nivel(planta_tipo="planta", altura_libre_m=None)
    with pytest.raises(ErrorDeNivelDePisoATecho):
        exigir_altura_del_nivel(planta_tipo="planta", altura_libre_m="0")


def test_a_que_nivel_pertenece_un_muro() -> None:
    n = resolver_niveles(PLANTAS, _zafiro())
    por = {x.numero: x for x in n}
    # 1. La losa dibujada que lo cubre; entre dos, la de piso más alto.
    assert nivel_del_elemento(cubiertos=[por[3], por[4]], elegido=por[3]) == (por[4], "losa")
    # 2. El nivel elegido al trazar.
    assert nivel_del_elemento(elegido=por[2], de_su_planta=[por[1], por[2]]) == (por[2], "elegido")
    # 3. El único nivel de su planta.
    assert nivel_del_elemento(de_su_planta=[por[5]]) == (por[5], "unico")
    # 4. Ninguno: dos en la planta y ninguno elegido.
    assert nivel_del_elemento(de_su_planta=[por[1], por[2]]) == (None, None)


def test_el_acero_va_a_la_losa_donde_arranca() -> None:
    por = {x.id: x for x in resolver_niveles(PLANTAS, _zafiro()) if x.id}
    nombres = {"n-cim": "LOSA CIMENTACIÓN", "n-3": "LOSA ENTREPISO - 3.00", "n-42": "LOSA ENTREPISO - 4.20"}
    assert acero_del_nivel(por["z1"], por, nombres).nodos == ("n-cim",)  # niveles 1 y 2: la cimentación
    assert acero_del_nivel(por["z3"], por, nombres).nodos == ("n-3",)  # el 3: la de 3.00
    assert acero_del_nivel(por["z4"], por, nombres).nodos == ("n-42",)  # el 4: la de 4.20
    azotea = acero_del_nivel(por["z5"], por, nombres)
    assert azotea.nodos == ("n-az",) and azotea.motivo is None  # la azotea arranca sobre el 3 y el 4, que comparten partida: esa
    assert acero_del_nivel(por["z0"], por, nombres) is None


def test_el_acero_dice_que_falta_en_palabras_de_obra() -> None:
    sin_nodo = ZonaComoNivel("z0", "p0", "Cimentación", espesor_m=D("0.20"), uso_de_losa="cimentacion")
    por = {x.id: x for x in resolver_niveles(PLANTAS, _zafiro(z0=sin_nodo)) if x.id}
    assert acero_del_nivel(por["z1"], por).motivo == "El nivel 0 no tiene partida."
    pendiente = [z for z in _zafiro() if z.id != "z3"] + [ZonaComoNivel("z3", "p2", "PA a", altura_libre_m=D("3.00"), espesor_m=D("0.12"))]
    por = {x.id: x for x in resolver_niveles(PLANTAS, pendiente) if x.id}
    # El que no dice dónde arranca va al final de su planta (regla de numeración de la revisión): es el 4.
    assert por["z3"].numero == 4
    assert acero_del_nivel(por["z3"], por).motivo == "Di sobre qué losa arranca el nivel 4."


def test_la_partida_se_sugiere_por_nombre_y_altura_sin_guardarse() -> None:
    cand = [{"id": "a", "nombre": "LOSA CIMENTACIÓN"}, {"id": "b", "nombre": "LOSA ENTREPISO - 3.00"}, {"id": "c", "nombre": "LOSA ENTREPISO - 4.20"}, {"id": "d", "nombre": "LOSA AZOTEA"}, {"id": "e", "nombre": "MUROS"}]
    assert sugerir_partida("cimentacion", None, cand) == "a"
    assert sugerir_partida("entrepiso", D("3.00"), cand) == "b"
    assert sugerir_partida("entrepiso", D("4.20"), cand) == "c"
    assert sugerir_partida("azotea", D("3.00"), cand) == "d"
    assert sugerir_partida("entrepiso", D("3.60"), cand) is None


# ── Revisión del PR: numeración por arranque, cimentación = 0, azotea sin altura ──────────────────────────


def test_la_azotea_pareja_numera_por_donde_arranca_y_no_por_la_altura() -> None:
    """3 = 4.20 sobre el 1 y 4 = 3.00 sobre el 2 (el usuario lo confirmó): por altura iría al revés."""
    pareja = _zafiro(
        z3=ZonaComoNivel("z3", "p2", "Azotea sobre 3.00", altura_libre_m=D("4.20"), espesor_m=D("0.12"), arranca_en_id="z1", nodo_id="n-az", uso_de_losa="azotea"),
        z4=ZonaComoNivel("z4", "p2", "Azotea sobre 4.20", altura_libre_m=D("3.00"), espesor_m=D("0.12"), arranca_en_id="z2", nodo_id="n-az", uso_de_losa="azotea"),
    )
    n = _por_numero(resolver_niveles(PLANTAS, pareja))
    assert (n[3].nombre, n[3].arranca_en, n[3].altura_m) == ("Azotea sobre 3.00", ("z1",), D("4.200"))
    assert (n[4].nombre, n[4].arranca_en, n[4].altura_m) == ("Azotea sobre 4.20", ("z2",), D("3.000"))


def test_el_que_no_dice_dónde_arranca_va_al_final_de_su_planta() -> None:
    """En la planta alta hay dos niveles abajo: el que dice sobre cuál arranca va primero; el pendiente, al final, aunque sea más bajo."""
    zonas = [z for z in _zafiro() if z.id not in ("z3", "z4")] + [
        ZonaComoNivel("zp", "p2", "Pendiente 2.50", altura_libre_m=D("2.50"), espesor_m=D("0.12")),
        ZonaComoNivel("zq", "p2", "Sobre el 2", altura_libre_m=D("3.00"), espesor_m=D("0.12"), arranca_en_id="z2"),
    ]
    por = {n.nombre: n for n in resolver_niveles(PLANTAS, zonas)}
    assert (por["Sobre el 2"].numero, por["Pendiente 2.50"].numero) == (3, 4)
    assert por["Pendiente 2.50"].arranque_pendiente


def test_dos_niveles_sin_arranque_van_por_altura_y_nombre() -> None:
    plantas = [PlantaDeObra("p1", "PB", "planta", 1, "Planta baja", cota_piso_m=D(0))]
    zonas = [
        ZonaComoNivel("c", "p1", "C", altura_libre_m=D("4.20"), espesor_m=D("0.25")),
        ZonaComoNivel("b", "p1", "B", altura_libre_m=D("3.00"), espesor_m=D("0.25")),
        ZonaComoNivel("a", "p1", "A", altura_libre_m=D("3.00"), espesor_m=D("0.25")),
    ]
    assert [n.nombre for n in sorted(resolver_niveles(plantas, zonas), key=lambda n: n.numero)] == ["A", "B", "C"]


def test_todos_los_niveles_de_la_cimentacion_son_el_0() -> None:
    dos = ZonaComoNivel("zc", "p0", "Zapatas", nodo_id="n-cim", espesor_m=D("0.20"), uso_de_losa="cimentacion")
    n = resolver_niveles(PLANTAS, [*_zafiro(), dos])
    assert sorted(x.numero for x in n if x.planta_clave == "CIM") == [0, 0]
    # PB sigue siendo 1 y 2: la segunda zona de cimentación no recorre nada.
    assert [x.numero for x in n if x.planta_clave == "PB"] == [1, 2]
    assert max(x.numero for x in n) == 5


def test_una_azotea_sin_altura_no_pide_partida_y_con_altura_si() -> None:
    sin = _por_numero(resolver_niveles(PLANTAS, [z for z in _zafiro() if z.id != "z5"] + [ZonaComoNivel("z5", "p3", "Azotea", uso_de_losa="azotea")]))[5]
    assert sin.altura_m is None and not sin.falta_partida and not any("partida" in f for f in sin.faltas)
    cuarto = _por_numero(resolver_niveles(PLANTAS, [z for z in _zafiro() if z.id != "z5"] + [ZonaComoNivel("z5", "p3", "Cuarto", altura_libre_m=D("2.40"), uso_de_losa="azotea")]))[5]
    assert cuarto.falta_partida and not any("partida" in f for f in cuarto.faltas)


def test_una_planta_sin_niveles_dice_que_falta_darla_de_alta() -> None:
    """La cimentación o una planta sin niveles cuenta como un nivel sin dar de alta: dice qué le falta en palabras de obra. La azotea sin niveles no pide nada."""
    plantas = [
        PlantaDeObra("c", "CIM", "cimentacion", 0, "Cimentación", cota_piso_m=D(0)),
        PlantaDeObra("p", "PB", "planta", 1, "Planta baja", cota_piso_m=D(0), altura_entrepiso_m=D("3.25"), espesor_losa_m=D("0.25")),
        PlantaDeObra("a", "AZ", "azotea", 2, "Azotea"),
    ]
    por = {n.planta_id: n for n in resolver_niveles(plantas, [])}
    assert por["c"].id is None and por["c"].faltas == ("El nivel 0 no está dado de alta: sin él, el acero de los castillos no tiene losa.",)
    assert por["p"].faltas == ("El nivel 1 no está dado de alta: sin él, el acero de los castillos no tiene losa.",)
    assert por["a"].faltas == ()
