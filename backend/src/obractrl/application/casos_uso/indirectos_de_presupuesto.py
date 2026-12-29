"""Los indirectos y el financiamiento de una hoja de presupuesto, calculados con sus gastos, su programa y cómo paga el cliente (0234).

Calcular no cambia el precio de venta. Lo que resulta es una propuesta de sobrecosto que se guarda como cualquier otro, con su mínimo.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.hojas_de_presupuesto import (
    HojaNoEncontrada,
    SobreUnaHoja,
    renglon_de_dominio,
    sobrecosto_de,
)
from obractrl.application.casos_uso.programa_de_presupuesto import ProgramaDeHoja
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.application.puertos.repositorios import (
    RepositorioConfiguracion,
    RepositorioUnidades,
    UnidadDeTrabajo,
)
from obractrl.domain.presupuesto.financiamiento import (
    Condiciones,
    Financiamiento,
    financiar,
    proponer,
    ya_lo_usa,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, calcular_hoja
from obractrl.domain.presupuesto.indirectos import (
    CadaGasto,
    Gasto,
    calcular_indirectos,
)
from obractrl.domain.presupuesto.programa import Cada
from obractrl.domain.presupuesto.sobrecosto import (
    ConceptoDeSobrecosto,
    Sobrecosto,
    desglosar,
)

__all__ = ["CLAVE_COSTO_ANUAL", "ConsultarIndirectos", "EditarIndirectos"]

CLAVE_COSTO_ANUAL = "costo_directo_anual"
"""Configurable: el costo directo que la empresa construye al año. Entre él se divide el gasto de la oficina central."""


def _gasto(f: dict[str, Any]) -> Gasto:
    return Gasto(f["importe"], CadaGasto(f["cada"]), f["veces"])


class ConsultarIndirectos:
    def __init__(self, *, hojas: RepositorioHojas, config: RepositorioConfiguracion) -> None:
        self._hojas = hojas
        self._config = config

    async def ver(self, hoja_id: UUID) -> dict[str, Any]:
        return (await self.completo(hoja_id))[1]

    async def completo(self, hoja_id: UUID) -> tuple[dict[str, Any], dict[str, Any]]:
        """La hoja y lo que se calculó de ella."""
        hoja = await self._hojas.obtener(hoja_id)
        if hoja is None:
            raise HojaNoEncontrada(f"No existe la hoja {hoja_id} o está fuera de tu alcance.")
        filas = await self._hojas.renglones(hoja_id)
        campo, central = await self._hojas.gastos(hoja_id), await self._hojas.gastos(None)
        anual = await self._config.obtener(CLAVE_COSTO_ANUAL)
        costo_anual = None if anual is None else Decimal(str(anual))
        _, resumen = calcular_hoja([renglon_de_dominio(f) for f in filas])

        gastos = [_gasto(f) for f in campo]
        indirectos = calcular_indirectos(
            gastos, [_gasto(f) for f in central], costo_directo=resumen.total, semanas=hoja["semanas"], costo_directo_anual=costo_anual
        )
        sobrecosto = sobrecosto_de(hoja)
        falta = self._falta_para_financiar(hoja, resumen.total)
        financiamiento = None if falta else self._financiar(hoja, filas, sobrecosto, indirectos.pct)
        calculados: dict[ConceptoDeSobrecosto, Decimal] = {}
        if indirectos.pct is not None:
            calculados[ConceptoDeSobrecosto.INDIRECTOS] = indirectos.pct
        if financiamiento is not None:
            calculados[ConceptoDeSobrecosto.FINANCIAMIENTO] = financiamiento.pct
        return hoja, {
            "semanas": hoja["semanas"], "costo_directo": resumen.total, "sin_precio": resumen.sin_precio, "costo_directo_anual": costo_anual,
            "campo": [{**f, "veces_en_la_obra": g.veces_en(hoja["semanas"]), "total": g.total_en(hoja["semanas"])} for f, g in zip(campo, gastos, strict=True)],
            "central": [{**f, "al_anio": _gasto(f).al_anio} for f in central],
            "indirectos": asdict(indirectos),
            "condiciones": {c: hoja[c] for c in ("anticipo_pct", "estimaciones_cada", "dias_de_cobro", "tasa_anual_pct")},
            "financiamiento": financiamiento and asdict(financiamiento), "falta_para_financiar": falta,
            **self._propuesta(filas, sobrecosto, calculados),
        }

    @staticmethod
    def _falta_para_financiar(hoja: dict[str, Any], costo_directo: Decimal) -> list[str]:
        """Sin anticipo capturado es sin anticipo: no falta nada."""
        falta = [
            ("Costo directo: ningún concepto tiene precio y cantidad.", costo_directo <= 0),
            ("Cuántas semanas dura la obra.", hoja["semanas"] is None),
            ("Cada cuándo se estima.", hoja["estimaciones_cada"] is None),
            ("Cuántos días tarda el cliente en pagar.", hoja["dias_de_cobro"] is None),
            ("La tasa anual.", hoja["tasa_anual_pct"] is None),
        ]
        return [texto for texto, si in falta if si]

    @staticmethod
    def _financiar(hoja: dict[str, Any], filas: Sequence[dict[str, Any]], sobrecosto: Sobrecosto, indirectos_pct: Decimal | None) -> Financiamiento:
        cada = Cada(hoja["estimaciones_cada"])
        return financiar(
            ProgramaDeHoja.de(hoja, filas, cada).montos.total, [(f["cantidad"], f["precio_unitario"]) for f in filas if f["precio_unitario"] is not None],
            sobrecosto, indirectos_pct=indirectos_pct,
            condiciones=Condiciones(
                anticipo_pct=hoja["anticipo_pct"] or Decimal(0), cada=cada, dias_de_cobro=hoja["dias_de_cobro"], tasa_anual_pct=hoja["tasa_anual_pct"]
            ),
        )

    @staticmethod
    def _propuesta(
        filas: Sequence[dict[str, Any]], sobrecosto: Sobrecosto, calculados: Mapping[ConceptoDeSobrecosto, Decimal]
    ) -> dict[str, Any]:
        """El sobrecosto con lo calculado y cómo quedaría la venta. Nulo: todavía no hay nada calculado, o no cabe y se dice por qué."""
        nada = {"propuesta": None, "no_cabe": None, "ya_se_usa": False}
        if not calculados:
            return nada
        try:
            nuevo = proponer(sobrecosto, calculados)
        except ErrorDeHoja as exc:
            return {**nada, "no_cabe": str(exc)}
        _, resumen = calcular_hoja([renglon_de_dominio(f) for f in filas], nuevo.precio)
        return {
            "no_cabe": None, "ya_se_usa": ya_lo_usa(sobrecosto, calculados),
            "propuesta": {
                "modo": nuevo.modo, "factor": nuevo.factor, "ajusta": nuevo.ajusta, "capturados": {c: nuevo.capturados.get(c) for c in ConceptoDeSobrecosto},
                "total_venta": resumen.total_venta, **asdict(desglosar(nuevo, costo=resumen.total, venta=resumen.total_venta)),
            },
        }


class EditarIndirectos(SobreUnaHoja):
    """Sin hoja, los de la oficina central: valen para todas."""

    def __init__(self, *, hojas: RepositorioHojas, unidades: RepositorioUnidades, config: RepositorioConfiguracion, uow: UnidadDeTrabajo) -> None:
        super().__init__(hojas=hojas, unidades=unidades, uow=uow)
        self._config = config

    async def agregar(self, hoja_id: UUID | None, datos: dict[str, Any]) -> UUID:
        async with self._uow:
            await self._tocar(hoja_id)
            gasto_id = await self._hojas.crear_gasto(hoja_id, datos)
            await self._uow.commit()
        return gasto_id

    async def cambiar(self, hoja_id: UUID | None, gasto_id: UUID, datos: dict[str, Any]) -> None:
        async with self._uow:
            await self._tocar(hoja_id)
            await self._es_de(hoja_id, gasto_id)
            await self._hojas.cambiar_gasto(gasto_id, datos)
            await self._uow.commit()

    async def quitar(self, hoja_id: UUID | None, gasto_id: UUID) -> None:
        async with self._uow:
            await self._tocar(hoja_id)
            await self._es_de(hoja_id, gasto_id)
            await self._hojas.borrar_gasto(gasto_id)
            await self._uow.commit()

    async def fijar_condiciones(self, hoja_id: UUID, cambios: dict[str, Any]) -> None:
        async with self._uow:
            await self._tocar(hoja_id)
            if cambios:
                await self._hojas.cambiar(hoja_id, cambios)
            await self._uow.commit()

    async def fijar_costo_anual(self, costo: Decimal | None) -> None:
        async with self._uow:
            await self._config.fijar(CLAVE_COSTO_ANUAL, None if costo is None else float(costo))
            await self._uow.commit()

    async def _tocar(self, hoja_id: UUID | None) -> None:
        if hoja_id is not None:
            await self._abierta(hoja_id)
            await self._hojas.tocar(hoja_id)

    async def _es_de(self, hoja_id: UUID | None, gasto_id: UUID) -> None:
        gasto = await self._hojas.gasto(gasto_id)
        if gasto is None or gasto["hoja_id"] != hoja_id:
            raise HojaNoEncontrada(f"El gasto {gasto_id} no es de {'la oficina central' if hoja_id is None else 'esta hoja'}.")
