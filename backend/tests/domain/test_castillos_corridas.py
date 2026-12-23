"""D-661: la separación se reparte sobre el muro recto completo (la corrida), no trazo por trazo. Un caso por renglón de la tabla de la revisión de la parte B."""

from __future__ import annotations

from decimal import Decimal as D  # noqa: N817

from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ORIGEN_MANUAL,
    ORIGEN_REGLA,
    CastilloDeRegla,
    CastilloGuardado,
    PlanDeTramo,
    Reconciliacion,
    ReglasDeCastillos,
    VanoParaJamba,
    reconciliar,
    repartir_al_partir,
)
from obractrl.domain.cuantificacion.red_de_muros import Nodo, RedDeMuros, Tramo

ANCHOS = {"K-1": D("0.15"), "K-2": D("0.30")}
SEP3 = PlanDeTramo(True, "K-1", "K-1", D("3.00"), "K-1", True)
SEP3_K2 = PlanDeTramo(True, "K-2", "K-2", D("3.00"), "K-2", True)
TABIQUE = PlanDeTramo(False, None, None, None, None, True)


def _recta(*largos: float) -> RedDeMuros:
    """Una recta sobre x: nodos n0, n1, … y tramos t1, t2, … de los largos dados."""
    xs = [0.0]
    for largo in largos:
        xs.append(xs[-1] + largo)
    red = RedDeMuros(nodos={f"n{i}": Nodo(f"n{i}", x, 0.0) for i, x in enumerate(xs)})
    for i in range(len(largos)):
        red = red.con_tramo(Tramo(f"t{i + 1}", f"n{i}", f"n{i + 1}", D("0.15"), i + 1), 1.0)
    return red


def _x(red: RedDeMuros, nodo_id: str | None, tramo_id: str | None, d: D | None) -> D:
    if nodo_id is not None:
        return D(str(red.nodos[nodo_id].x))
    assert tramo_id is not None and d is not None
    return D(str(red.nodos[red.tramos[tramo_id].nodo_ini].x)) + d


class Obra:
    """Una hoja con sus castillos guardados: aplica lo que dice `reconciliar` como lo hace el caso de uso."""

    def __init__(self, red: RedDeMuros, planes: dict[str, PlanDeTramo] | None = None, vanos: list[VanoParaJamba] | None = None) -> None:
        self.red, self.planes, self.vanos = red, planes, vanos or []
        self.filas: list[CastilloGuardado] = []
        self.tipos: dict[str, str] = {}
        self._n = 0

    def calcular(self) -> Reconciliacion:
        return reconciliar(
            self.red, ReglasDeCastillos(), self.filas, escala=1.0, ancho_m=D("0.15"), vanos=self.vanos,
            planes={t: p for t, p in (self.planes or {}).items() if t in self.red.tramos} or None, anchos=ANCHOS,
        )

    def _fila(self, c: CastilloDeRegla) -> CastilloGuardado:
        self._n += 1
        ref = c.elemento_ref or "K-1"
        self.tipos[c.clave] = ref
        return CastilloGuardado(f"c{self._n}", ANCHOS[ref], ORIGEN_REGLA, c.clave, nodo_id=c.nodo_id, tramo_id=c.tramo_id, distancia_m=c.distancia_m, regla=c.regla.value)

    def rehacer(self) -> None:
        r = self.calcular()
        por_id = {f.id: f for f in self.filas}
        for i, c in r.mover:
            f = por_id[i]
            por_id[i] = CastilloGuardado(f.id, f.ancho_m, f.origen, f.clave, f.suprimido, f.movido, c.nodo_id, c.tramo_id, c.distancia_m, f.regla, f.tipo_a_mano)
        self.filas = [f for f in por_id.values() if f.id not in set(r.borrar)]
        self.filas.extend(self._fila(c) for c in r.crear)

    def lugares(self) -> list[tuple[D, str]]:
        """(metros desde la primera punta, tipo) de lo que se cuenta: sin los quitados."""
        return sorted(
            (_x(self.red, f.nodo_id, f.tramo_id, f.distancia_m), "K-2" if f.ancho_m == ANCHOS["K-2"] else "K-1") for f in self.filas if not f.suprimido
        )

    def xs(self) -> list[D]:
        return [x for x, _ in self.lugares()]

    def fila_en(self, x: str) -> CastilloGuardado:
        return min((f for f in self.filas), key=lambda f: abs(_x(self.red, f.nodo_id, f.tramo_id, f.distancia_m) - D(x)))

    def cambiar(self, f: CastilloGuardado, **cambios: object) -> CastilloGuardado:
        nueva = _con(f, **cambios)
        self.filas = [nueva if g.id == f.id else g for g in self.filas]
        return nueva

    def partir(self, tramo_id: str, d: str) -> None:
        """Parte un tramo en `d` m de su inicio (nodo nuevo, tramo nuevo con el resto), repartiendo los castillos como el caso de uso."""
        t = self.red.tramos[tramo_id]
        a = self.red.nodos[t.nodo_ini]
        nodo = f"p{len(self.red.nodos)}"
        nuevo = f"t{len(self.red.tramos) + 1}"
        red = RedDeMuros(nodos={**self.red.nodos, nodo: Nodo(nodo, a.x + float(d), 0.0)}, tramos={k: v for k, v in self.red.tramos.items() if k != tramo_id})
        red = RedDeMuros(nodos=red.nodos, tramos={**red.tramos, tramo_id: Tramo(tramo_id, t.nodo_ini, nodo, t.grosor_m, t.orden), nuevo: Tramo(nuevo, nodo, t.nodo_fin, t.grosor_m, len(self.red.tramos) + 1)})
        deste = [f for f in self.filas if f.tramo_id == tramo_id]
        _, pasan = repartir_al_partir(deste, D(d))
        for i, dist in pasan:
            self.filas = [_con(f, tramo_id=nuevo, distancia_m=dist) if f.id == i else f for f in self.filas]
        if self.planes is not None:
            self.planes[nuevo] = self.planes[tramo_id]
        self.red = red


def _con(f: CastilloGuardado, **cambios: object) -> CastilloGuardado:
    datos = {k: getattr(f, k) for k in ("id", "ancho_m", "origen", "clave", "suprimido", "movido", "nodo_id", "tramo_id", "distancia_m", "regla", "tipo_a_mano")}
    datos.update(cambios)
    return CastilloGuardado(**datos)  # type: ignore[arg-type]


def _todos(n: int, plan: PlanDeTramo = SEP3) -> dict[str, PlanDeTramo]:
    return {f"t{i}": plan for i in range(1, n + 1)}


def test_12_m_en_un_trazo() -> None:
    o = Obra(_recta(12), _todos(1))
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9), D(12)]


def test_12_m_en_dos_trazos_de_6_reparte_sobre_el_muro_completo() -> None:
    o = Obra(_recta(6, 6), _todos(2))
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9), D(12)]
    assert any(f.nodo_id == "n1" for f in o.filas)  # el de 6 m cuelga del nodo de paso


def test_12_m_en_tres_trazos_de_4() -> None:
    o = Obra(_recta(4, 4, 4), _todos(3))
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9), D(12)]


def test_el_mismo_muro_en_1_2_o_3_trazos_da_los_mismos_castillos() -> None:
    resultados = []
    for largos in ((12,), (6, 6), (4, 4, 4), (5, 7)):
        o = Obra(_recta(*largos), _todos(len(largos)))
        o.rehacer()
        resultados.append(o.lugares())
    assert all(r == resultados[0] for r in resultados)


def test_partir_un_muro_de_9_m_a_4_50_no_cambia_nada() -> None:
    o = Obra(_recta(9), _todos(1))
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9)]
    antes = {f.id for f in o.filas}
    o.partir("t1", "4.5")
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9)]
    assert {f.id for f in o.filas} == antes  # son las mismas filas: ninguna nació ni murió


def test_partir_con_el_de_3_quitado_y_el_de_6_cambiado_a_k2_sigue_igual() -> None:
    o = Obra(_recta(9), _todos(1))
    o.rehacer()
    o.cambiar(o.fila_en("3"), suprimido=True)
    k2 = o.fila_en("6")
    o.cambiar(k2, tipo_a_mano=True, ancho_m=ANCHOS["K-2"])
    o.partir("t1", "4.5")
    o.rehacer()
    assert o.lugares() == [(D(0), "K-1"), (D(6), "K-2"), (D(9), "K-1")]  # el quitado sigue quitado, no revive
    assert sum(1 for f in o.filas if f.suprimido) == 1


def test_y_luego_un_tabique_que_llega_al_corte_la_te_reparte_de_nuevo_y_cada_uno_toma_el_lugar_libre_mas_cercano() -> None:
    o = Obra(_recta(9), _todos(1))
    o.rehacer()
    o.cambiar(o.fila_en("3"), suprimido=True)
    o.cambiar(o.fila_en("6"), tipo_a_mano=True, ancho_m=ANCHOS["K-2"])
    o.partir("t1", "4.5")
    # Llega un tabique al nodo del corte (una T): el nodo lleva castillo y parte el muro en dos huecos de 4.50.
    red = o.red
    nodos = {**red.nodos, "q": Nodo("q", 4.5, 4.0)}
    tramos = {**red.tramos, "t9": Tramo("t9", "q", "p2", D("0.15"), 9)}
    o.red = RedDeMuros(nodos=nodos, tramos=tramos)
    assert o.red.tipo_de_nodo("p2").value == "te"
    o.planes["t9"] = TABIQUE  # type: ignore[index]
    o.rehacer()
    en_el_muro = o.lugares()
    xs = [x for x, _ in en_el_muro]
    assert D("4.5") in xs and D("6.75") in xs and D(0) in xs and D(9) in xs
    assert (D("6.75"), "K-2") in en_el_muro  # el de tipo cambiado tomó el lugar libre más cercano (6.75)
    assert D("2.25") not in xs and D(3) not in xs  # el quitado tomó el de 2.25: sigue quitado


def test_en_linea_k1_y_k2_cada_uno_con_lo_suyo_y_el_nodo_de_junta_es_k2() -> None:
    """Regla 1 bis: en el nodo gana el castillo de mayor sección (antes quedaba el del muro trazado primero)."""
    o = Obra(_recta(6, 6), {"t1": SEP3, "t2": SEP3_K2})
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9), D(12)]
    assert [t for _, t in o.lugares()] == ["K-1", "K-1", "K-2", "K-2", "K-2"]


def test_en_linea_k1_y_tabique() -> None:
    o = Obra(_recta(6, 6), {"t1": SEP3, "t2": TABIQUE})
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6)]


def test_en_linea_k1_y_sin_artefacto() -> None:
    o = Obra(_recta(6, 6), {"t1": SEP3})  # el segundo sigue la hoja: K-1 en extremos, sin separación
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(12)]


def test_entre_dos_muros_sin_artefacto_el_nodo_de_paso_no_lleva() -> None:
    o = Obra(_recta(6, 6))
    o.rehacer()
    assert o.xs() == [D(0), D(12)]


def test_un_vano_no_quita_castillos_se_corre_a_la_jamba_libre() -> None:
    o = Obra(_recta(9), _todos(1), vanos=[VanoParaJamba("v1", "t1", D("2.6"), D("0.9"))])
    o.rehacer()
    assert o.xs() == [D(0), D("3.125"), D(6), D(9)]


def test_agregar_uno_a_mano_no_mueve_a_los_demas() -> None:
    o = Obra(_recta(9), _todos(1))
    o.planes = {"t1": SEP3_K2}  # type: ignore[assignment]
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D(9)]
    o.filas.append(CastilloGuardado("m1", ANCHOS["K-2"], ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("7.5")))
    o.rehacer()
    assert o.xs() == [D(0), D(3), D(6), D("7.5"), D(9)]


def test_un_lugar_de_la_regla_que_se_encima_con_uno_a_mano_no_se_pone() -> None:
    o = Obra(_recta(9), _todos(1))
    o.filas.append(CastilloGuardado("m1", ANCHOS["K-1"], ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("3.05")))
    o.rehacer()
    assert o.xs() == [D(0), D("3.05"), D(6), D(9)]


def test_un_nodo_con_un_castillo_a_mano_no_recibe_otro_por_regla() -> None:
    o = Obra(_recta(4, 4), {"t1": SEP3, "t2": SEP3})
    o.filas.append(CastilloGuardado("m1", ANCHOS["K-1"], ORIGEN_MANUAL, nodo_id="n1"))
    o.rehacer()
    assert sum(1 for f in o.filas if f.nodo_id == "n1") == 1


def test_recalcular_dos_veces_no_cambia_nada() -> None:
    o = Obra(_recta(6, 6), {"t1": SEP3, "t2": SEP3_K2})
    o.rehacer()
    antes = sorted((f.id, f.clave, f.nodo_id, f.tramo_id, f.distancia_m) for f in o.filas)
    r = o.calcular()
    assert (r.crear, r.mover, r.borrar) == ([], [], [])
    o.rehacer()
    assert antes == sorted((f.id, f.clave, f.nodo_id, f.tramo_id, f.distancia_m) for f in o.filas)
