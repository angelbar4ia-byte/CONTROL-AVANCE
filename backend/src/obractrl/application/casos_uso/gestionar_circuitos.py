"""El cuadro de circuitos de una hoja y lo que Control de obra cambia en él (0243): volver a armar, un circuito nuevo, mover salidas, pastilla y calibre, y quitar uno vacío.

Lo cambiado a mano marca sus circuitos `a_mano` y ya no se rearman solos; los arcos y los metros se rehacen con `CircuitosDeLaHoja`. Cada gesto confirma y rehace las tomas una vez.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.circuitos_de_la_hoja import (
    CircuitosDeLaHoja,
    HojaElectrica,
)
from obractrl.application.casos_uso.cuantificar import (
    MedicionNoEncontrada,
    PlanoNoEncontrado,
)
from obractrl.application.puertos.circuitos_electricos import (
    RepositorioCircuitosElectricos,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion import circuitos_electricos as ce
from obractrl.domain.cuantificacion import instalacion_electrica as ele

__all__ = ["CircuitoNoEncontrado", "ErrorDeCircuito", "GestionarCircuitos"]

POR_ARMAR_VIEJA = "Esta hoja todavía no tiene circuitos armados. Ármalos para verlos; mientras tanto sus metros se quedan como estaban."
POR_ARMAR_CAMBIADA = "Lo guardado ya no coincide con lo que saldría hoy (por ejemplo, cambió el tipo de un cuarto). Vuelve a armar los circuitos."


class ErrorDeCircuito(ele.ErrorDeInstalacionElectrica):
    """Ese cambio no se puede hacer en el circuito."""


class CircuitoNoEncontrado(MedicionNoEncontrada):
    """El circuito no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


class GestionarCircuitos:
    def __init__(self, *, armador: CircuitosDeLaHoja, circuitos: RepositorioCircuitosElectricos, uow: UnidadDeTrabajo, sincronizador: Any | None = None) -> None:
        self._armador = armador
        self._circuitos = circuitos
        self._uow = uow
        self._sincronizador = sincronizador

    async def _hoja(self, plano_id: UUID) -> HojaElectrica:
        hoja = await self._armador.leer(plano_id)
        if hoja is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        return hoja

    # ── leer ──
    async def cuadro(self, plano_id: UUID) -> dict[str, Any]:
        hoja = await self._hoja(plano_id)
        deseo = self._armador.pensar(hoja)
        suyos = _recorridos_por_salida(hoja)
        circuito_de = {m["salida"]: c for c in hoja.circuitos for m in c["miembros"] if m["salida"] in hoja.salidas}
        medidas = _medir(hoja, suyos, circuito_de)
        circuitos = []
        avisos: list[str] = []
        for c in hoja.circuitos:
            regla = ce.REGLAS[c["clase"]]
            salidas = [hoja.salidas[m["salida"]] for m in c["miembros"] if m["salida"] in hoja.salidas]
            cuentan = sum(1 for s in salidas if c["clase"] != "alumbrado" or ce.es_foco(s.aparato))
            if cuentan > regla.limite:
                que = "focos" if c["clase"] == "alumbrado" else "salidas"
                avisos.append(f"C{c['numero']} tiene {cuentan} {que}: la regla general es hasta {regla.limite}.")
            circuitos.append(
                {
                    "id": c["id"], "numero": c["numero"], "clase": c["clase"], "nombre": regla.nombre, "polos": c["polos"], "amperes": c["amperes"], "calibre": c["calibre"],
                    "tierra": c["tierra"], "a_mano": c["a_mano"], "salidas": [_salida(hoja, s) for s in salidas], "cuentan": cuentan, "limite": regla.limite,
                    "watts": None if regla.watts_por_salida is None else regla.watts_por_salida * cuentan,
                    **medidas.get(c["numero"], {"mangueras": [], "cables": []}),
                }
            )
        sin_circuito = []
        for s in hoja.salidas.values():
            if s.id in circuito_de:
                continue
            if s.clase is None:
                porque = ce.sin_circuito(s.aparato)
            elif not hoja.origenes:
                porque = "Falta marcar el centro de carga en esta hoja."
            else:
                porque = "Todavía no se arma en un circuito."
            sin_circuito.append({**_salida(hoja, s), "porque": porque})
        sin_circuito.extend(
            {"id": i, "nombre": n, "espacio": None, "porque": "El punto no cae en ninguna zona de losa de la hoja."} for i, n in hoja.sin_zona
        )
        if hoja.salidas and not hoja.origenes:
            avisos.insert(0, "Falta marcar el centro de carga en esta hoja: sin él no se arman circuitos ni se trazan sus recorridos.")
        if hoja.escala is None:
            avisos.append("El plano no tiene escala calibrada: no hay metros.")
        por_armar = None
        if deseo.hay_cambios():
            por_armar = POR_ARMAR_CAMBIADA if hoja.circuitos else POR_ARMAR_VIEJA
        return {"plano_id": plano_id, "circuitos": circuitos, "sin_circuito": sin_circuito, "avisos": avisos, "por_armar": por_armar}

    # ── lo que cambia Control de obra ──
    async def _bloquear(self, plano_id: UUID) -> HojaElectrica:
        hoja = await self._hoja(plano_id)
        await self._circuitos.bloquear(hoja.obra_id)
        return await self._hoja(plano_id)

    async def _terminar(self, hoja: HojaElectrica, *, autor_id: UUID, de_nuevo: bool = False) -> None:
        await self._armador.armar(hoja.plano_id, autor_id=autor_id, de_nuevo=de_nuevo)
        if self._sincronizador is not None:
            await self._sincronizador.de_la_obra(hoja.obra_id)
        await self._uow.commit()

    async def _armada(self, hoja: HojaElectrica, *, autor_id: UUID) -> HojaElectrica:
        """Una hoja guardada antes se arma antes de cambiarle algo."""
        if hoja.circuitos:
            return hoja
        await self._armador.armar(hoja.plano_id, autor_id=autor_id)
        return await self._hoja(hoja.plano_id)

    async def armar(self, plano_id: UUID, *, autor_id: UUID) -> dict[str, Any]:
        """«Volver a armar»: olvida lo cambiado a mano en los circuitos (los recorridos ajustados a mano no se tocan)."""
        async with self._uow:
            hoja = await self._bloquear(plano_id)
            await self._terminar(hoja, autor_id=autor_id, de_nuevo=True)
        return await self.cuadro(plano_id)

    @staticmethod
    def _elegidas(hoja: HojaElectrica, salidas: Sequence[str]) -> list[str]:
        ids = list(dict.fromkeys(salidas))
        if not ids:
            raise ErrorDeCircuito("Elige al menos una salida.")
        for i in ids:
            if i not in hoja.salidas:
                raise ErrorDeCircuito("Una de las salidas no es de esta hoja.")
            if hoja.salidas[i].clase is None:
                raise ErrorDeCircuito(ce.sin_circuito(hoja.salidas[i].aparato))
        return ids

    @staticmethod
    def _exigir_mini_split_solo(hoja: HojaElectrica, clase: str, salidas: Sequence[str], ya: int) -> None:
        son = {hoja.salidas[s].clase == "mini_split" for s in salidas}
        if son != {clase == "mini_split"} or (clase == "mini_split" and ya + len(salidas) > 1):
            raise ErrorDeCircuito("El mini split va solo en su circuito.")

    async def _mover(self, hoja: HojaElectrica, destino: UUID, salidas: Sequence[str]) -> None:
        """Saca las salidas de donde estén y las deja en `destino`; los dos lados quedan hechos a mano."""
        filas: list[UUID] = []
        for c in hoja.circuitos:
            suyas = [m["fila_id"] for m in c["miembros"] if m["salida"] in salidas and str(c["id"]) != str(destino)]
            if suyas:
                filas.extend(suyas)
                await self._circuitos.cambiar_circuito(UUID(str(c["id"])), {**c, "a_mano": True})
        await self._circuitos.quitar_miembros(filas)
        ya = {m["salida"] for c in hoja.circuitos if str(c["id"]) == str(destino) for m in c["miembros"]}
        await self._circuitos.agregar_miembros([(destino, s) for s in salidas if s not in ya])

    async def nuevo(self, plano_id: UUID, *, salidas: Sequence[str], autor_id: UUID) -> dict[str, Any]:
        async with self._uow:
            hoja = await self._armada(await self._bloquear(plano_id), autor_id=autor_id)
            ids = self._elegidas(hoja, salidas)
            clase = hoja.salidas[ids[0]].clase
            assert clase is not None
            self._exigir_mini_split_solo(hoja, clase, ids, 0)
            regla = ce.REGLAS[clase]
            numero = 1
            usados = {*hoja.ocupados, *(c["numero"] for c in hoja.circuitos)}
            while numero in usados:
                numero += 1
            circuito_id = uuid4()
            await self._circuitos.agregar_circuito(
                circuito_id=circuito_id, obra_id=hoja.obra_id, plano_id=plano_id, version=hoja.version,
                datos={"numero": numero, "clase": clase, "polos": regla.polos, "amperes": regla.amperes, "calibre": regla.calibre, "tierra": regla.tierra, "a_mano": True},
            )
            await self._mover(hoja, circuito_id, ids)
            await self._terminar(hoja, autor_id=autor_id)
        return await self.cuadro(plano_id)

    async def _circuito(self, circuito_id: UUID) -> tuple[UUID, HojaElectrica, dict[str, Any]]:
        """``(hoja del circuito, lo leído ya con la obra bloqueada, el circuito)``."""
        c = await self._circuitos.circuito(circuito_id)
        if c is None:
            raise CircuitoNoEncontrado(f"El circuito {circuito_id} no existe o no está en tu alcance.")
        plano_id = UUID(str(c["plano_id"]))
        hoja = await self._bloquear(plano_id)
        suyo = next((x for x in hoja.circuitos if str(x["id"]) == str(circuito_id)), None)
        if suyo is None:
            raise ErrorDeCircuito("El circuito es de una versión anterior de la hoja: ya no se cambia.")
        return plano_id, hoja, suyo

    async def mover_salidas(self, circuito_id: UUID, *, salidas: Sequence[str], autor_id: UUID) -> dict[str, Any]:
        async with self._uow:
            plano_id, hoja, c = await self._circuito(circuito_id)
            ids = self._elegidas(hoja, salidas)
            ya = {m["salida"] for m in c["miembros"]}
            ids = [i for i in ids if i not in ya]
            if ids:
                self._exigir_mini_split_solo(hoja, c["clase"], ids, len(ya))
                await self._circuitos.cambiar_circuito(circuito_id, {**c, "a_mano": True})
                await self._mover(hoja, circuito_id, ids)
            await self._terminar(hoja, autor_id=autor_id)
        return await self.cuadro(plano_id)

    async def cambiar(self, circuito_id: UUID, *, amperes: int | None, calibre: str | None, autor_id: UUID) -> dict[str, Any]:
        """La pastilla y el calibre. El calibre nuevo es el de todos los recorridos de sus salidas, también los ajustados a mano."""
        if calibre is not None and calibre not in ele.CALIBRES:
            raise ErrorDeCircuito(f"El calibre «{calibre}» no está en el catálogo: {', '.join(ele.CALIBRES)}.")
        async with self._uow:
            plano_id, hoja, c = await self._circuito(circuito_id)
            nuevo = {**c, "a_mano": True, "amperes": amperes or c["amperes"], "calibre": calibre or c["calibre"]}
            await self._circuitos.cambiar_circuito(circuito_id, nuevo)
            if calibre is not None:
                suyos = _recorridos_por_salida(hoja)
                for m in c["miembros"]:
                    for r in suyos.get(m["salida"], []):
                        if r["elemento_clave"] == "REC-CAB" and r["trazado"] != "auto":
                            espacio = UUID(str(r["espacio_id"])) if r["espacio_id"] else None
                            await self._circuitos.cambiar_cableado(r["id"], calibre=calibre, tierra=r["tierra"], espacio_id=espacio)
            await self._terminar(hoja, autor_id=autor_id)
        return await self.cuadro(plano_id)

    async def quitar(self, circuito_id: UUID, *, autor_id: UUID) -> dict[str, Any]:
        async with self._uow:
            plano_id, hoja, c = await self._circuito(circuito_id)
            if any(m["salida"] in hoja.salidas for m in c["miembros"]):
                raise ErrorDeCircuito("Solo se quita un circuito vacío: pasa antes sus salidas a otro.")
            await self._circuitos.borrar_circuitos([circuito_id])
            await self._terminar(hoja, autor_id=autor_id)
        return await self.cuadro(plano_id)


def _salida(hoja: HojaElectrica, s: Any) -> dict[str, Any]:
    return {"id": s.id, "nombre": s.nombre, "espacio": hoja.espacios.get(s.espacio_id or "")}


def _recorridos_por_salida(hoja: HojaElectrica) -> dict[str, list[dict[str, Any]]]:
    suyos: dict[str, list[dict[str, Any]]] = {}
    for r in hoja.recorridos:
        salidas = [f"{r['colocado_id']}:{r['elemento_uid']}"] if r["colocado_id"] else [str(s) for s in r["conectadas"]]
        for s in salidas[:1]:
            suyos.setdefault(s, []).append(r)
    return suyos


def _medir(hoja: HojaElectrica, suyos: dict[str, list[dict[str, Any]]], circuito_de: dict[str, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Por número de circuito: sus metros de manguera por tipo y diámetro y de cable por calibre, con lo que se paga de más. Sin escala no hay metros."""
    if hoja.escala is None:
        return {}
    entradas: list[ele.EntradaDeRecorrido] = []
    numeros: list[int] = []
    for salida_id, c in circuito_de.items():
        salida = hoja.salidas[salida_id]
        for r in suyos.get(salida_id, []):
            puntos = (r["geojson"] or {}).get("coordinates") or []
            largo = sum(math.dist(a[:2], b[:2]) for a, b in pairwise(puntos)) * hoja.escala
            entradas.append(
                ele.EntradaDeRecorrido(
                    elemento_clave=r["elemento_clave"], largo_m=largo, tipo_de_ducto=r["tipo_de_ducto"], diametro=r["diametro"], calibre=r["calibre"],
                    conductores=r["conductores"], subida_m=float(r["subida_m"] or 0), tierra=r["tierra"], circuito=f"C{c['numero']}",
                    conectadas=(ele.Conectada(salida_id=salida_id, aparato=salida.aparato, tubo=salida.tubos),),
                )
            )
            numeros.append(c["numero"])
    totales: dict[int, dict[tuple[str, str], list[float]]] = {}
    for numero, entrada in zip(numeros, ele.repartir_por_circuito(entradas), strict=True):
        try:
            r = ele.calcular_recorrido(entrada)
        except ele.ErrorDeInstalacionElectrica:
            continue
        de_este = totales.setdefault(numero, {})
        if r["familia"] == "ducto":
            renglones = [(("ducto", f"{r['parametros']['tipo_de_ducto']} {r['parametros']['diametro']}"), r["medido_m"], r["exceso_m"])]
        else:
            renglones = [(("cable", c["calibre"]), c["medido_m"], c["cantidad"]) for c in r["conceptos"]]
        for llave, medido, de_mas in renglones:
            suma = de_este.setdefault(llave, [0.0, 0.0])
            suma[0] += medido
            suma[1] += de_mas
    por_numero: dict[int, dict[str, Any]] = {}
    for numero, materiales in totales.items():
        por_numero[numero] = {
            "mangueras": [
                {"tipo": nombre.split()[0], "diametro": nombre.split()[1], "metros": m, "de_mas": x} for (que, nombre), (m, x) in sorted(materiales.items()) if que == "ducto"
            ],
            "cables": [{"calibre": nombre, "metros": m, "de_mas": x} for (que, nombre), (m, x) in sorted(materiales.items()) if que == "cable"],
        }
    return por_numero
