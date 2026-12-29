"""El programa de una hoja de presupuesto y los suministros que pide (0234)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.hojas_de_presupuesto import (
    ConMatrices,
    SobreUnaHoja,
    renglon_de_dominio,
)
from obractrl.domain.insumos.programado import Periodo
from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    RenglonCalculado,
    ResumenDeHoja,
    TipoRenglon,
    calcular_hoja,
)
from obractrl.domain.presupuesto.programa import (
    Cada,
    DeQuien,
    Montos,
    Programado,
    Ventana,
    colocar,
    montos,
    periodos,
    programar,
    validar_duracion,
)
from obractrl.domain.presupuesto.suministros import (
    ProgramaDeSuministros,
    programar_suministros,
)

__all__ = ["ConsultarPrograma", "ProgramaDeHoja", "ProgramarHoja"]


@dataclass(frozen=True, slots=True)
class ProgramaDeHoja:
    """Una hoja ya programada: sus renglones en el orden en que se leen, cuándo se hacen y cuánto cuestan por periodo."""

    hoja: dict[str, Any]
    semanas: int
    filas: dict[UUID, dict[str, Any]]
    renglones: list[RenglonCalculado]
    resumen: ResumenDeHoja
    programa: dict[UUID, Programado]
    propias: dict[UUID, Ventana]
    periodos: tuple[Periodo, ...]
    montos: Montos

    @classmethod
    def de(cls, hoja: dict[str, Any], filas: Sequence[dict[str, Any]], cada: Cada) -> ProgramaDeHoja:
        semanas = hoja["semanas"]
        if semanas is None:
            raise ErrorDeHoja("Primero di cuántas semanas dura la obra.")
        renglones = [renglon_de_dominio(f) for f in filas]
        propias = {f["id"]: Ventana(f["semana"], f["semanas"]) for f in filas if f["semana"] is not None}
        calculados, resumen = calcular_hoja(renglones)
        entre, programa = periodos(cada, semanas, hoja["arranque"]), programar(renglones, propias, semanas)
        return cls(
            hoja=hoja, semanas=semanas, filas={f["id"]: f for f in filas}, renglones=calculados, resumen=resumen, programa=programa,
            propias=propias, periodos=entre, montos=montos(renglones, programa, entre),
        )

    @property
    def sin_programar(self) -> int:
        """Los conceptos que toman toda la obra porque nadie dijo cuándo se hacen."""
        return sum(1 for i, p in self.programa.items() if p.de_quien is DeQuien.OBRA and self.filas[i]["tipo"] == TipoRenglon.CONCEPTO)

    def fechas(self, p: Periodo) -> tuple[date | None, date | None]:
        """El primer día y el último. Nulos si no hay fecha de arranque."""
        return (p.desde, p.hasta - timedelta(days=1)) if self.hoja["arranque"] else (None, None)


class ConsultarPrograma(ConMatrices):
    async def ver(self, hoja_id: UUID, cada: Cada) -> dict[str, Any]:
        """Sin programa todavía: `semanas` nula y lo demás vacío."""
        hoja = await self._hoja(hoja_id)
        if hoja["semanas"] is None:
            return {"semanas": None, "arranque": hoja["arranque"], "periodos": [], "renglones": [], "costo": [], "sin_programar": 0}
        p = ProgramaDeHoja.de(hoja, await self._hojas.renglones(hoja_id), cada)
        return {
            "semanas": p.semanas, "arranque": hoja["arranque"], "periodos": self._periodos(p), "costo": p.montos.total, "sin_programar": p.sin_programar,
            "renglones": [
                {"id": r.id, **asdict(p.programa[r.id].ventana), "de_quien": p.programa[r.id].de_quien, "propia": p.propias.get(r.id)} for r in p.renglones
            ],
        }

    async def suministros(self, hoja_id: UUID, cada: Cada) -> dict[str, Any]:
        p, s, catalogo = await self.completo(hoja_id, cada)
        return {
            "periodos": self._periodos(p), "de_insumos": s.de_insumos, "de_sin_desglose": s.sin_desglose, "sin_desglose": s.explosion.sin_desglose,
            "total": s.explosion.total, "costo_directo": s.explosion.costo_directo, "diferencia": s.explosion.diferencia,
            "suministros": [
                {**asdict(x.insumo), **catalogo[x.insumo.clave], "cantidades": x.cantidades, "importes": x.importes} for x in s.suministros
            ],
        }

    async def completo(self, hoja_id: UUID, cada: Cada) -> tuple[ProgramaDeHoja, ProgramaDeSuministros, dict[str, dict[str, Any]]]:
        """El programa, los suministros y lo que el catálogo sabe de cada insumo."""
        hoja = await self._hoja(hoja_id)
        filas = await self._hojas.renglones(hoja_id)
        p = ProgramaDeHoja.de(hoja, filas, cada)
        renglones, composiciones, costos = await self._leer(filas)
        s = programar_suministros([(p.programa[i].ventana, r) for i, r in renglones], composiciones, costos, p.periodos)
        claves = [x.insumo.clave for x in s.suministros]
        del_catalogo = await self._versiones.hijos(claves, [])
        return p, s, {c: self._del_catalogo(del_catalogo.get(("insumo", c))) for c in claves}

    @staticmethod
    def _periodos(p: ProgramaDeHoja) -> list[dict[str, Any]]:
        return [{"etiqueta": x.etiqueta, "desde": p.fechas(x)[0], "hasta": p.fechas(x)[1]} for x in p.periodos]


class ProgramarHoja(SobreUnaHoja):
    async def fijar(self, hoja_id: UUID, cambios: dict[str, Any]) -> None:
        """`cambios`: `semanas`, `arranque` o las dos."""
        async with self._uow:
            await self._abierta(hoja_id)
            if "semanas" in cambios:
                filas = {f["id"]: f for f in await self._hojas.renglones(hoja_id)}
                calculados, _ = calcular_hoja([renglon_de_dominio(f) for f in filas.values()])
                validar_duracion(
                    cambios["semanas"],
                    (
                        (f"{c.numero} {filas[c.id]['descripcion'][:60]}", Ventana(filas[c.id]["semana"], filas[c.id]["semanas"]))
                        for c in calculados
                        if filas[c.id]["semana"] is not None
                    ),
                )
            if cambios:
                await self._hojas.cambiar(hoja_id, cambios)
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()

    async def colocar(self, hoja_id: UUID, renglon_id: UUID, *, semana: int | None, semanas: int | None) -> None:
        """Con las dos nulas vuelve a hacerse en las de su partida o en toda la obra."""
        async with self._uow:
            hoja = await self._abierta(hoja_id)
            filas, _ = await self._renglones(hoja_id, renglon_id)
            nueva: Ventana | None = None
            if semana is not None or semanas is not None:
                p = ProgramaDeHoja.de(hoja, filas, Cada.SEMANA)
                actual = p.propias.get(renglon_id, p.programa[renglon_id].ventana)
                nueva = colocar(actual, semana=semana, semanas=semanas, obra=p.semanas)
            await self._hojas.cambiar_renglon(renglon_id, asdict(nueva) if nueva else {"semana": None, "semanas": None})
            await self._hojas.tocar(hoja_id)
            await self._uow.commit()
