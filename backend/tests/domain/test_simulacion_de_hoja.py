from __future__ import annotations

import random
from decimal import Decimal
from uuid import uuid4

from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.presupuesto.explosion import RenglonAExplotar, explotar_hoja
from obractrl.domain.presupuesto.simulacion import Simulacion, simular
from obractrl.domain.presupuesto.sobrecosto import ModoDeSobrecosto, Sobrecosto
from obractrl.domain.shared.diccionario import CategoriaExplosion as Cat

D = Decimal


def _c(clave: str, cantidad: str, costo: str | None = None, *, matriz: bool = False) -> Componente:
    return Componente(
        categoria=Cat.MATRIZ if matriz else Cat.MATERIAL, cantidad=D(cantidad), costo_unitario=D(costo) if costo else None,
        clave_insumo=None if matriz else clave, clave_concepto=clave if matriz else None,
    )


MEZCLA = {"MEZCLA": [_c("CEMENTO", "2")]}
CATALOGO = {"CEMENTO": D(10)}
FACTOR = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.5"))


def _simular(*renglones: RenglonAExplotar, **pct: int) -> Simulacion:
    def _cambiar(clave: str, costo: Decimal) -> Decimal:
        return costo * (1 + D(pct.get(clave, 0)) / 100)

    return simular([(uuid4(), r) for r in renglones], MEZCLA, CATALOGO, cambiar=_cambiar, vender=FACTOR.precio)


# 12 × $5 de block y 0.5 de mezcla con 2 de cemento a $10: su matriz da $70, y alguien le capturó $75.
MURO = RenglonAExplotar("MURO", "Muro", D(10), D(75), (_c("BLOCK", "12", "5"), _c("MEZCLA", "0.5", matriz=True)))


def test_mueve_lo_que_lleva_el_insumo_aunque_este_dentro_de_otra_matriz() -> None:
    s = _simular(MURO, CEMENTO=20)
    # 1 de cemento por muro, de $10 a $12. Lo que se capturó de más se queda.
    [cemento] = s.insumos
    assert (cemento.clave, cemento.cantidad, cemento.costo_antes, cemento.costo_ahora, cemento.importe_antes, cemento.importe_ahora) == ("CEMENTO", 10, 10, 12, 100, 120)
    [muro] = s.conceptos
    assert (muro.precio_antes, muro.precio_ahora, muro.importe_ahora) == (75, 77, 770)
    assert (s.costo_antes, s.costo_ahora, s.venta_antes, s.venta_ahora) == (750, 770, 1500, 1540)
    # Si al cliente se le sigue cobrando $1,500: 1500 ÷ 770.
    assert s.sobrecosto_sin_subir_pct == D("94.8052")


def test_lo_que_no_tiene_matriz_se_queda_igual_y_se_dice() -> None:
    domo = RenglonAExplotar("DOMO", "Domo", D(1), D(900), None)
    sin_precio = RenglonAExplotar("REJA", "Reja", D(1), None, None)
    en_cero = RenglonAExplotar("MURO", "Muro", D(0), D(75), MURO.matriz)
    s = _simular(MURO, domo, sin_precio, en_cero, BLOCK=10)
    assert [(x.clave, x.importe, x.motivo) for x in s.sin_desglose] == [("DOMO", 900, "Precio sin matriz")]
    assert (s.costo_antes, s.costo_ahora) == (1650, 1710) and len(s.conceptos) == 1


def test_sin_cambios_no_se_mueve_nada_y_sin_costo_no_hay_sobrecosto() -> None:
    s = _simular(MURO)
    assert (s.insumos, s.conceptos, s.costo_ahora, s.venta_ahora, s.sobrecosto_sin_subir_pct) == ((), (), 750, 1500, 100)
    assert _simular().sobrecosto_sin_subir_pct is None


def _de(cantidades: list[tuple[str, Decimal]], costos: dict[str, Decimal]) -> tuple[Componente, ...]:
    return tuple(Componente(categoria=Cat.MATERIAL, cantidad=q, clave_insumo=c, costo_unitario=costos[c]) for c, q in cantidades)


def test_un_precio_que_salio_de_su_matriz_queda_como_si_se_recalculara() -> None:
    azar = random.Random(229)
    for _ in range(200):
        costos = {c: D(str(round(azar.uniform(0.5, 900), 2))) for c in "ABCD"}
        pct = {c: azar.choice([0, 0, -15, 10, 33]) for c in "ABCD"}
        nuevos = {c: (v * (1 + D(pct[c]) / 100)).quantize(D("0.0001")) for c, v in costos.items()}
        antes, despues = [], []
        for i in range(azar.randint(1, 4)):
            cantidades = [(c, D(str(round(azar.uniform(0.01, 20), 3)))) for c in azar.sample("ABCD", azar.randint(1, 4))]
            cuanto = D(str(round(azar.uniform(0.1, 500), 2)))
            for lista, k in ((antes, costos), (despues, nuevos)):
                precio = sum((q * k[c] for c, q in cantidades), D(0)).quantize(D("0.0001"))
                lista.append(RenglonAExplotar(f"C{i}", "C", cuanto, precio, _de(cantidades, k)))
        s = simular([(uuid4(), r) for r in antes], {}, {}, cambiar=lambda c, _v, n=nuevos: n[c], vender=FACTOR.precio)  # type: ignore[misc]
        directo = explotar_hoja(despues, {}, {}).costo_directo
        # El precio va a cuatro decimales: por renglón se puede ir hasta medio diezmilésimo por unidad, y un centavo del importe.
        assert abs(s.costo_ahora - directo) <= sum((r.cantidad * D("0.0002") + D("0.01") for r in antes), D(0))
