"""D-661 · 0.1: un solo criterio de «mismo lugar». Los puntos donde se juntan muros (nodos, cruces sin nodo) cuyos castillos se encimarían son un lugar; cada muro se parte en los
lugares que caen sobre él; los lugares los decide el artefacto y lo tocado a mano no mueve ni agrega otros. Con trazos imprecisos (como un clic a 6 cm) nunca truena."""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal as D  # noqa: N817

import pytest

from obractrl.domain.cuantificacion.castillos_de_la_red import (
    CastilloDeRegla,
    CastilloGuardado,
    PlanDeTramo,
    Reconciliacion,
    ReglasDeCastillos,
    apoyos_de_tramo,
    punto_del_castillo,
    reconciliar,
    separaciones_excedidas,
)
from obractrl.domain.cuantificacion.red_de_muros import Nodo, RedDeMuros, Tramo

ANCHOS = {"K-1": D("0.15"), "K-2": D("0.15"), "K-3": D("0.30")}
RANGOS = {
    "K-1": (D("0.0225"), D(16)),
    "K-2": (D("0.0225"), D(36)),
    "K-3": (D("0.045"), D(48)),
}
PLANES = {
    "K-1": PlanDeTramo(True, "K-1", "K-1", D(3), "K-1", True),
    "K-2": PlanDeTramo(True, "K-2", "K-2", D(3), "K-2", True),
    "K-3": PlanDeTramo(True, "K-3", "K-3", D(4), "K-3", True),
    "TAB": PlanDeTramo(False, None, None, None, None, True),
}
ENGANCHE_M = 0.05
Muro = tuple[str, tuple[float, float], tuple[float, float], str]


def _red(muros: list[Muro]) -> RedDeMuros:
    """La red como la dejaría el trazo: las puntas a 5 cm o menos de un nodo se enganchan a él."""
    nodos: dict[str, Nodo] = {}
    tramos: dict[str, Tramo] = {}

    def nodo(p: tuple[float, float]) -> str:
        for n in nodos.values():
            if math.dist(p, (n.x, n.y)) <= ENGANCHE_M:
                return n.id
        nodos[f"n{len(nodos):02}"] = Nodo(f"n{len(nodos):02}", *p)
        return f"n{len(nodos) - 1:02}"

    for orden, (tid, a, b, _) in enumerate(muros, 1):
        na, nb = nodo(a), nodo(b)
        if na != nb:
            tramos[tid] = Tramo(tid, na, nb, D("0.15"), orden)
    return RedDeMuros(nodos=nodos, tramos=tramos)


def _corre(
    red: RedDeMuros,
    planes: dict[str, PlanDeTramo],
    guardados: list[CastilloGuardado] | None = None,
) -> Reconciliacion:
    return reconciliar(
        red,
        ReglasDeCastillos(),
        guardados or [],
        escala=1.0,
        ancho_m=D("0.15"),
        planes=planes,
        anchos=ANCHOS,
        rangos=RANGOS,
    )


def _guardados(r: Reconciliacion) -> list[CastilloGuardado]:
    return [
        CastilloGuardado(
            f"c{k}",
            ANCHOS[c.elemento_ref or "K-1"],
            "regla",
            c.clave,
            nodo_id=c.nodo_id,
            tramo_id=c.tramo_id,
            distancia_m=c.distancia_m,
            regla=c.regla.value,
        )
        for k, c in enumerate(r.crear)
    ]


def _puntos(
    red: RedDeMuros, cs: Sequence[CastilloDeRegla]
) -> list[tuple[float, float, str]]:
    return sorted(
        (round(p[0], 2), round(p[1], 2), c.elemento_ref)
        for c in cs
        for p in [punto_del_castillo(red, c.nodo_id, c.tramo_id, c.distancia_m, 1.0)]
        if p
    )


def _quedan(
    red: RedDeMuros, guardados: list[CastilloGuardado], r: Reconciliacion
) -> list[CastilloGuardado]:
    """Lo guardado después de aplicar el recálculo (borrados, movidos y creados)."""
    fuera, donde = set(r.borrar), dict(r.mover)
    quedan = [
        replace(
            g,
            nodo_id=donde[g.id].nodo_id,
            tramo_id=donde[g.id].tramo_id,
            distancia_m=donde[g.id].distancia_m,
        )
        if g.id in donde
        else g
        for g in guardados
        if g.id not in fuera
    ]
    quedan = [
        replace(g, ancho_m=ANCHOS[r.tipos[g.clave or ""]])
        if g.clave in r.tipos and not g.tipo_a_mano
        else g
        for g in quedan
    ]
    n = len(guardados)
    return quedan + [
        CastilloGuardado(
            f"n{n}-{k}",
            ANCHOS[c.elemento_ref or "K-1"],
            "regla",
            c.clave,
            nodo_id=c.nodo_id,
            tramo_id=c.tramo_id,
            distancia_m=c.distancia_m,
            regla=c.regla.value,
        )
        for k, c in enumerate(r.crear)
    ]


# --- El generador: plantas con las puntas desviadas, como un clic impreciso ------------------------------------------------------


def _planta(rng: random.Random, desvio: float) -> list[Muro]:
    ancho, fondo = rng.choice([6, 7.5, 9, 13]), rng.choice([5, 8, 10])
    base = [
        ((0, 0), (ancho, 0)),
        ((ancho, 0), (ancho, fondo)),
        ((ancho, fondo), (0, fondo)),
        ((0, fondo), (0, 0)),
    ]
    xs, ys = [0.0, float(ancho)], [0.0, float(fondo)]
    for _ in range(rng.randint(0, 5)):
        if rng.random() < 0.5:
            x = round(rng.uniform(0.8, ancho - 0.8), 2)
            if min(abs(x - o) for o in xs) >= 0.8:
                xs.append(x)
                base.append(
                    (
                        (x, rng.choice([0, round(rng.uniform(0.5, fondo - 1), 2)])),
                        (x, rng.choice([fondo, fondo - 1.5])),
                    )
                )
        else:
            y = round(rng.uniform(0.8, fondo - 0.8), 2)
            if min(abs(y - o) for o in ys) >= 0.8:
                ys.append(y)
                base.append(
                    (
                        (0, y),
                        (rng.choice([ancho, round(rng.uniform(1, ancho - 0.5), 2)]), y),
                    )
                )
    muros = [
        tuple(
            (p[0] + rng.uniform(-desvio, desvio), p[1] + rng.uniform(-desvio, desvio))
            for p in m
        )
        for m in base
    ]
    return [
        (f"t{i:02}", m[0], m[1], rng.choice(["K-1", "K-2", "K-2", "K-3", "TAB"]))
        for i, m in enumerate(muros)
    ]


def _parecidos(
    a: list[tuple[float, float, str]],
    b: list[tuple[float, float, str]],
    tol: float = 0.05,
) -> bool:
    resto = list(b)
    for x in a:
        c = min(
            (y for y in resto if y[2] == x[2]),
            key=lambda y: math.dist(x[:2], y[:2]),
            default=None,
        )
        if c is None or math.dist(x[:2], c[:2]) > tol:
            return False
        resto.remove(c)
    return not resto


def test_doscientas_plantas_con_trazos_imprecisos_no_truenan_no_se_encilman_ni_cambian_al_recalcular() -> (
    None
):
    fallas: dict[str, list[int]] = {}
    for semilla in range(200):
        rng = random.Random(semilla)
        muros = _planta(rng, rng.choice([0, 0.02, 0.04, 0.06, 0.09, 0.14]))
        planes = {m[0]: PLANES[m[3]] for m in muros}
        red = _red(muros)

        def falla(que: str, s: int = semilla) -> None:
            fallas.setdefault(que, []).append(s)

        r = _corre(red, planes)  # no truena
        ps = _puntos(red, r.crear)
        # Dos castillos de regla se encimarían (menos de media suma de anchos, con 1 cm de margen).
        if any(
            math.dist(a[:2], b[:2]) < float(ANCHOS[a[2]] + ANCHOS[b[2]]) / 2 - 0.01
            for a, b in itertools.combinations(ps, 2)
        ):
            falla("encimados")
        g = _guardados(r)
        r2 = _corre(red, planes, g)
        if r2.crear or r2.mover or r2.borrar or r2.reclasificar:
            falla("recalcular cambia")
        # El orden de dibujo no cambia los lugares.
        otra = list(muros)
        rng.shuffle(otra)
        red2 = RedDeMuros(
            nodos=red.nodos,
            tramos={
                i: replace(red.tramos[i], orden=o)
                for o, (i, *_) in enumerate(otra, 1)
                if i in red.tramos
            },
        )
        if not _parecidos(ps, _puntos(red2, _corre(red2, planes).crear)):
            falla("depende del orden")
        # Lo que se toca a mano: uno quitado sigue quitado y uno movido no deja otro en su lugar.
        if g:
            k = rng.randrange(len(g))
            p0 = punto_del_castillo(
                red, g[k].nodo_id, g[k].tramo_id, g[k].distancia_m, 1.0
            )
            assert p0 is not None
            for que, tocado in (
                ("quitado", replace(g[k], suprimido=True)),
                ("movido", _movido(red, g[k])),
            ):
                g5 = [*g[:k], tocado, *g[k + 1 :]]
                final = _quedan(red, g5, _corre(red, planes, g5))
                vivos = [x for x in final if x.id != tocado.id and not x.suprimido]
                if any(
                    math.dist(p0, p) < 0.1
                    for x in vivos
                    for p in [
                        punto_del_castillo(red, x.nodo_id, x.tramo_id, x.distancia_m, 1.0)
                    ]
                    if p
                ):
                    falla(f"vuelve el {que}")
                r6 = _corre(red, planes, final)
                if r6.crear or r6.mover or r6.borrar:
                    falla(f"con uno {que} no se asienta")
    # Dos muros que terminan a 7 cm uno del otro sin tocarse siguen encimados: es lo único que se acepta, en una de cada cien plantas.
    assert {k: v for k, v in fallas.items() if k != "encimados"} == {}
    assert len(fallas.get("encimados", [])) <= 2


def _movido(red: RedDeMuros, c: CastilloGuardado) -> CastilloGuardado:
    """El mismo castillo 0.40 m más allá sobre su muro (como se arrastra en la planta)."""
    tid = c.tramo_id or red.tramos_en(c.nodo_id or "")[0].id
    t = red.tramos[tid]
    largo = red.largo_m(t, 1.0)
    d = (
        float(c.distancia_m)
        if c.tramo_id and c.distancia_m is not None
        else (0.0 if t.nodo_ini == c.nodo_id else largo)
    )
    return replace(
        c,
        movido=True,
        nodo_id=None,
        tramo_id=tid,
        distancia_m=D(str(round(d + 0.4 if d + 0.4 < largo else max(d - 0.4, 0), 3))),
    )


# --- Una prueba por regla ---------------------------------------------------------------------------------------------------------


def test_regla_1_un_nodo_sobre_un_muro_ajeno_y_un_cruce_sin_nodo_son_puntos() -> None:
    # La T: el nodo del tabique cae a 4 cm del eje del muro y está en su proyección. El cruce: dos muros que no comparten nodo.
    t = _red([("m", (0, 0), (6, 0), "K-2"), ("t", (3, 0.04), (3, 4), "K-1")])
    # El castillo es el del tipo mayor (K-2) y cae donde el tabique toca al muro.
    assert [
        (x, y)
        for x, y, ref in _puntos(
            t, _corre(t, {"m": PLANES["K-2"], "t": PLANES["K-1"]}).crear
        )
        if ref == "K-2" and x == 3.0 and y < 0.05
    ]
    x = _red([("m", (0, 2), (6, 2), "K-1"), ("t", (3, 0), (3, 4), "K-2")])
    assert (3.0, 2.0, "K-2") in _puntos(
        x, _corre(x, {"m": PLANES["K-1"], "t": PLANES["K-2"]}).crear
    )


@pytest.mark.parametrize("separacion", [0.06, 0.10, 0.14])
def test_regla_2_dos_puntas_que_casi_se_tocan_son_un_solo_lugar_en_cualquier_orden(
    separacion: float,
) -> None:
    for orden in (("a", "b"), ("b", "a")):
        muros = {
            "a": ("a", (0, 0), (3, 0), "K-1"),
            "b": ("b", (3 + separacion, 0), (6, 0), "K-1"),
        }
        red = _red([muros[orden[0]], muros[orden[1]]])
        ps = _puntos(red, _corre(red, {"a": PLANES["K-1"], "b": PLANES["K-1"]}).crear)
        # Los dos muros terminan a menos de la mitad de la suma de sus anchos (0.15 m) o a un clic de distancia: no truena y no hay dos juntos.
        assert len(ps) == 3
        assert not any(
            math.dist(p[:2], q[:2]) < 0.14 for p, q in itertools.combinations(ps, 2)
        ), ps


def test_regla_3_el_muro_se_parte_con_el_largo_y_la_direccion_de_su_eje() -> None:
    # Un muro de 9.00 m con un tabique que llega a 3.00 m (a 4 cm de su eje): la cadena del tramo se apoya en el castillo de la T, a 3.00 de su punta.
    red = _red([("m", (0, 0), (9, 0), "K-2"), ("t", (3.0, 0.04), (3.0, 4), "K-1")])
    planes = {"m": PLANES["K-2"], "t": PLANES["K-1"]}
    r = _corre(red, planes)
    apoyos = apoyos_de_tramo(red, "m", _guardados(r), 1.0)
    assert [round(float(d), 2) for d, _ in apoyos] == [0.0, 3.0, 6.0, 9.0]


def test_regla_4_quitar_o_mover_el_castillo_de_una_t_no_pone_otro_ni_corre_los_demas() -> (
    None
):
    red = _red(
        [
            ("m1", (0, 0), (4, 0), "K-2"),
            ("m2", (4, 0), (9, 0), "K-2"),
            ("t", (4, 0), (4, 4), "K-1"),
        ]
    )
    planes = {"m1": PLANES["K-2"], "m2": PLANES["K-2"], "t": PLANES["K-1"]}
    g = _guardados(_corre(red, planes))
    el = next(
        x
        for x in g
        if x.nodo_id is not None
        and punto_del_castillo(red, x.nodo_id, None, None, 1.0) == (4.0, 0.0)
    )
    for tocado in (
        replace(el, suprimido=True),
        replace(el, movido=True, nodo_id=None, tramo_id="m2", distancia_m=D("0.6")),
    ):
        r = _corre(red, planes, [tocado if x is el else x for x in g])
        assert (r.crear, r.mover, r.borrar) == ([], [], [])


def test_regla_5_lo_guardado_en_cualquiera_de_los_nodos_juntados_es_de_ese_lugar() -> (
    None
):
    # La esquina trazada con las dos puntas a 10 cm: son un lugar. Lo que se le hizo a mano al castillo de una de ellas manda; el repetido que nadie tocó se borra.
    red = _red([("a", (0, 0), (3, 0), "K-1"), ("b", (3.1, 0), (3.1, 4), "K-1")])
    planes = {"a": PLANES["K-1"], "b": PLANES["K-1"]}
    for que in ("quitado", "movido", "sin tocar"):
        guardados = []
        for n in sorted(red.nodos):
            g = CastilloGuardado(
                f"h{n}",
                D("0.15"),
                "regla",
                f"nodo:{n}",
                nodo_id=n,
                regla="esquina" if n in ("n01", "n02") else "extremo",
            )
            if n == "n01" and que == "quitado":
                g = replace(g, suprimido=True)
            if n == "n01" and que == "movido":
                g = replace(
                    g, movido=True, nodo_id=None, tramo_id="a", distancia_m=D("2.5")
                )
            guardados.append(g)
        r = _corre(red, planes, guardados)
        assert r.borrar == ["hn02"], que  # el repetido sin tocar
        assert not [c for c in r.crear if c.clave and c.clave.startswith("nodo:")], (
            que
        )  # no vuelve a sembrar la esquina
        assert r.mover == [], que


def test_regla_6_el_castillo_de_un_cruce_sin_nodo_sigue_al_cruce_si_se_corre() -> None:
    def red(x: float) -> RedDeMuros:
        return _red([("m", (0, 2), (6, 2), "K-2"), ("t", (x, 0), (x, 4), "K-1")])

    planes = {"m": PLANES["K-2"], "t": PLANES["K-1"]}
    g = _guardados(_corre(red(3), planes))
    en_cruce = [x for x in g if x.tramo_id is not None]
    assert en_cruce
    r = _corre(red(4), planes, g)
    movidos = dict(r.mover)
    assert en_cruce[0].id in movidos
    assert float(movidos[en_cruce[0].id].distancia_m or 0) == pytest.approx(4.0, abs=0.01)


def test_regla_7_un_espacio_que_se_pasa_hasta_2_cm_de_la_separacion_no_pide_otro_castillo() -> (
    None
):
    for largo, esperados in ((9.00, 4), (9.04, 4), (9.10, 5)):
        red = _red([("m", (0, 0), (largo, 0), "K-2")])
        planes = {"m": PLANES["K-2"]}
        r = _corre(red, planes)
        assert len(r.crear) == esperados, (largo, len(_puntos(red, r.crear)))
        avisos = separaciones_excedidas(
            red, planes, 1.0, _guardados(r), [], anchos=ANCHOS
        )
        assert avisos == []
