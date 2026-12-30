from __future__ import annotations

import random
from decimal import ROUND_HALF_UP, Decimal

from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.presupuesto.explosion import RenglonAExplotar, explotar_hoja
from obractrl.domain.presupuesto.programa import Cada, Ventana, periodos
from obractrl.domain.presupuesto.suministros import programar_suministros
from obractrl.domain.shared.diccionario import CategoriaExplosion as Cat

D = Decimal


def _c(clave: str, cantidad: str, costo: str | None = None, *, matriz: bool = False) -> Componente:
    return Componente(
        categoria=Cat.MATRIZ if matriz else Cat.MATERIAL, cantidad=D(cantidad), costo_unitario=D(costo) if costo else None,
        clave_insumo=None if matriz else clave, clave_concepto=clave if matriz else None,
    )


MEZCLA = {"MEZCLA": [_c("CEMENTO", "2")]}
CATALOGO = {"CEMENTO": D(10)}
MURO = RenglonAExplotar("MURO", "Muro", D(10), D(70), (_c("BLOCK", "12", "5"), _c("MEZCLA", "0.5", matriz=True)))
FIRME = RenglonAExplotar("FIRME", "Firme", D(20), D(20), (_c("CEMENTO", "2"),))
DOMO = RenglonAExplotar("DOMO", "Domo", D(1), D(900), None)
REJA = RenglonAExplotar("REJA", "Reja", D(1), None, None)


def test_cada_insumo_se_usa_mientras_se_hace_el_concepto_que_lo_lleva() -> None:
    p = programar_suministros(
        [(Ventana(1, 2), FIRME), (Ventana(2, 2), MURO), (Ventana(4, 1), DOMO), (Ventana(1, 4), REJA)], MEZCLA, CATALOGO, periodos(Cada.SEMANA, 4)
    )
    de = {s.insumo.clave: s for s in p.suministros}
    # 40 de cemento en el firme (semanas 1 y 2) y 10 en la mezcla del muro (semanas 2 y 3).
    assert de["CEMENTO"].cantidades == (20, 25, 5, 0) and de["CEMENTO"].importes == (200, 250, 50, 0)
    assert de["BLOCK"].cantidades == (0, 60, 60, 0) and de["BLOCK"].importes == (0, 300, 300, 0)
    assert (p.de_insumos, p.sin_desglose) == ((200, 550, 350, 0), (0, 0, 0, 900))
    assert [(x.clave, x.motivo) for x in p.explosion.sin_desglose] == [("DOMO", "Precio sin matriz"), ("REJA", "Sin precio")]


def test_los_totales_son_los_de_la_explosion_al_centavo() -> None:
    azar = random.Random(2340)
    for _ in range(80):
        semanas = azar.randint(1, 80)
        renglones = []
        for i in range(azar.randint(1, 15)):
            matriz = tuple(
                _c(clave, str(round(azar.uniform(0.001, 9), 5)), str(round(azar.uniform(0.5, 700), 4))) for clave in azar.sample("ABCDE", azar.randint(1, 5))
            )
            inicio = azar.randint(1, semanas)
            r = RenglonAExplotar(f"C{i}", "C", D(str(round(azar.uniform(0, 400), 3))), D(str(round(azar.uniform(1, 900), 4))), azar.choice([matriz, matriz, None]))
            renglones.append((Ventana(inicio, azar.randint(1, semanas - inicio + 1)), r))
        p = programar_suministros(renglones, {}, {}, periodos(azar.choice(list(Cada)), semanas))
        explosion = explotar_hoja([r for _, r in renglones], {}, {})
        assert p.explosion == explosion
        for s in p.suministros:
            assert (sum(s.cantidades), sum(s.importes)) == (s.insumo.cantidad.quantize(D("0.000001"), ROUND_HALF_UP), s.insumo.importe)
            assert all(q >= 0 for q in (*s.cantidades, *s.importes))
        assert sum(p.de_insumos) + sum(p.sin_desglose) == explosion.total
