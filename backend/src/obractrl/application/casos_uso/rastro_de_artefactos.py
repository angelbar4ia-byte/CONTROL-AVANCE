"""Qué aporta cada artefacto a la obra y qué se está quedando sin sumar. **Solo lee**: no cambia ninguna cantidad.

Usa las MISMAS piezas con que se escribe: los aportes de `SincronizarTomas` (con las omisiones anotadas), el plan de escritura del dominio
(`planear_aportes`, el que `aplicar_aportes` ejecuta), la decisión de la mampostería (`MamposteriaDelMuro.decidir`) y los enlaces vigentes. Así lo que
aquí se dice que suma es lo que está escrito, y lo que se dice que falta es lo que la escritura dejó fuera.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    ObraNoEncontrada,
    altura_del_muro,
    area_de_muro,
    conversion_con_altura_base,
)
from obractrl.application.casos_uso.mamposteria_del_muro import CONCEPTOS_DE_MAMPOSTERIA
from obractrl.domain.cuantificacion.aportes import Aporte, FuenteDeAporte
from obractrl.domain.cuantificacion.conversion import normalizar_conversion
from obractrl.domain.cuantificacion.mamposteria_del_muro import (
    CONVERSION_DE_LA_MAMPOSTERIA,
)
from obractrl.domain.cuantificacion.plan_de_escritura import MotivoDeEscritura, Omitido
from obractrl.domain.cuantificacion.rastro import (
    TITULOS,
    MotivoSinSumar,
    Omision,
    cuantas,
    lista_de,
    que_hacer,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["RastroDeArtefactos"]

AVISO_DE_ARTEFACTO_SIN_AUTORIZAR = "Este artefacto no está autorizado: sus muros se conservan y suman, pero falta que Control de obra lo valide y le ponga clave."
_CERO = Decimal(0)
_CENT = Decimal("0.01")
_SEIS = Decimal("0.000001")


def _uuid(valor: Any) -> UUID | None:
    return UUID(str(valor)) if valor else None


@dataclass
class _Concepto:
    """Lo que un artefacto suma a un concepto en una unidad, repartido por la partida que lo recibe."""

    partidas: dict[UUID | None, Decimal] = field(default_factory=dict)
    importes: dict[UUID | None, Decimal] = field(default_factory=dict)


class RastroDeArtefactos:
    def __init__(
        self,
        *,
        tomas: Any,
        matrices: Any,
        elementos: Any,
        trazos: Any,
        enlaces: Any,
        castillos_de_la_red: Any,
        mamposteria: Any,
        rastro: Any,
        planos: Any,
        parametrico: Any,
        tramos_de_zona: Callable[[UUID], Awaitable[list[dict[str, Any]] | None]] | None = None,
    ) -> None:
        self._tomas = tomas
        self._matrices = matrices
        self._elementos = elementos
        self._trazos = trazos
        self._enlaces = enlaces
        self._castillos = castillos_de_la_red
        self._mamposteria = mamposteria
        self._rastro = rastro
        self._planos = planos
        self._parametrico = parametrico
        self._tramos_de_zona = tramos_de_zona

    async def de_la_obra(self, obra_id: UUID, *, con_importes: bool) -> dict[str, Any]:
        if not await self._planos.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o no está en tu alcance.")
        muros = {_uuid(f["trazo_id"]): f for f in await self._tomas.muros_con_plantilla(obra_id)}
        lineas = {_uuid(f["trazo_id"]): f for f in await self._rastro.lineas_de_la_obra(obra_id)}

        omisiones: list[Omision] = []
        renglones: list[Any] = []
        aportes = await self._tomas.aportes_de_la_obra(obra_id, omisiones, renglones)
        plan = await self._matrices.planear_aportes(obra_id, aportes, await self._tomas.partidas_de_espacio(obra_id))
        mamposteria = await self._rastro.enlaces_de_mamposteria(obra_id, CONCEPTOS_DE_MAMPOSTERIA)
        omisiones.extend(await self._mamposteria_que_falta(muros, {_uuid(f["trazo_id"]) for f in mamposteria}))
        castillos = await self._castillos.de_la_obra(obra_id)
        omisiones.extend(await self._castillos_sin_elemento(obra_id, muros))

        # Lo que SÍ suma, por artefacto: lo que el plan escribe con aportes de sus muros, y su mampostería (los enlaces).
        escrito = [(e, a) for p in plan.actividades for e in p.escrituras for a in e.aportes if a.plantilla_id is not None and a.trazo_id in muros]
        actividades = await self._rastro.actividades(
            {e.actividad_id for e, _ in escrito} | {_uuid(f["actividad_id"]) for f in mamposteria if f["actividad_id"]}
        )
        ids_de_concepto = {e.concepto_id for e, _ in escrito} | {_uuid(f["concepto_id"]) for f in mamposteria}
        ids_de_concepto |= {o.concepto_id for o in omisiones if o.concepto_id} | {o.aporte.concepto_id for o in plan.omitidos if o.aporte.concepto_id}
        conceptos = await self._rastro.conceptos(ids_de_concepto)

        por_raiz: dict[UUID, dict[tuple[UUID, str], _Concepto]] = {}

        def sumar(trazo_id: UUID, concepto_id: UUID, unidad: str, actividad_id: UUID | None, cantidad: Decimal, precio: Decimal) -> None:
            raiz = _uuid(muros[trazo_id]["plantilla_raiz_id"])
            c = por_raiz.setdefault(raiz, {}).setdefault((concepto_id, unidad), _Concepto())
            c.partidas[actividad_id] = c.partidas.get(actividad_id, _CERO) + cantidad
            c.importes[actividad_id] = c.importes.get(actividad_id, _CERO) + cantidad * precio

        for e, a in escrito:
            actividad = actividades.get(e.actividad_id, {})
            # Con el precio con que hoy se valúa: el de la partida y, si es una matriz interna que no es la que cuenta, el de la matriz.
            de_la_partida = e.propia or _uuid(actividad.get("matriz_cuenta_id")) == e.concepto_id
            precio = actividad.get("precio_unitario") if de_la_partida else conceptos.get(e.concepto_id, {}).get("precio_unitario")
            sumar(a.trazo_id, e.concepto_id, e.unidad, e.actividad_id, a.cantidad, Decimal(str(precio or 0)))
        for f in mamposteria:
            trazo_id, actividad_id = _uuid(f["trazo_id"]), _uuid(f["actividad_id"])
            if trazo_id not in muros:
                continue
            concepto_id = _uuid(f["concepto_id"])
            precio = Decimal(str(actividades.get(actividad_id, {}).get("precio_unitario") or 0))
            sumar(trazo_id, concepto_id, str(conceptos.get(concepto_id, {}).get("unidad") or "m2"), actividad_id, Decimal(str(f["cantidad"])), precio)

        artefactos = await self._artefactos(muros, lineas, por_raiz, actividades, conceptos, castillos, con_importes)
        capas = self._capas_por_artefacto(muros, [a for _, a in escrito if a.fuente is FuenteDeAporte.CAPA], renglones)
        for artefacto in artefactos:
            artefacto["capas"] = capas.get(artefacto["raiz_id"], [])
        sin_sumar = await self._filas_sin_sumar(muros, lineas, omisiones, plan.omitidos, conceptos)
        return {
            "obra_id": obra_id,
            "artefactos": artefactos,
            "sin_sumar": sin_sumar,
            "resumen": {
                "artefactos": len(artefactos),
                "muros_con_artefacto": len(muros),
                "muros_sin_artefacto": sum(1 for t, f in lineas.items() if f["es_muro"] and t not in muros),
                "pendientes": len(sin_sumar),
            },
        }

    # ── Lo que la toma no ve ─────────────────────────────────────────────────────────────────────────────

    async def _mamposteria_que_falta(self, muros: dict[UUID, dict[str, Any]], con_mamposteria: set[UUID]) -> list[Omision]:
        """Los muros con artefacto sin enlace de mampostería vigente, con la razón que daría `asegurar` (sin escribir nada)."""
        salida: list[Omision] = []
        for trazo_id in muros:
            if trazo_id in con_mamposteria:
                continue
            d = await self._mamposteria.decidir(trazo_id)
            estado = d["estado"]
            if estado in ("sin_plantilla", "ya_tenia"):
                continue
            motivo = {
                "sin_concepto": MotivoSinSumar.MAMPOSTERIA_SIN_CONCEPTO, "falta_nivel": MotivoSinSumar.MURO_SIN_NIVEL,
            }.get(estado, MotivoSinSumar.MAMPOSTERIA_SIN_PARTIDA)
            texto = (
                f"La partida de {d['concepto']} ya está en el presupuesto y el muro no está enlazado: vuelve a elegir el artefacto en el muro."
                if estado == "por_enlazar"
                else " ".join(d["avisos"])
            )
            concepto = await self._parametrico.concepto_por_clave(d["concepto"]) if d["concepto"] else None
            concepto_id = _uuid(concepto["id"]) if concepto else None
            cantidad, unidad = await self._m2_de_mamposteria(trazo_id)
            # La unidad como la escribe el catálogo (`m2`), igual que en lo que sí suma.
            unidad = (concepto or {}).get("unidad") or ("m2" if unidad == "m²" else unidad)
            salida.append(Omision(motivo, "Mampostería", texto, trazo_id, concepto_id, d["concepto"], cantidad, unidad))
        return salida

    async def _m2_de_mamposteria(self, trazo_id: UUID) -> tuple[Decimal | None, str | None]:
        """Lo que mediría la mampostería de este muro: la misma conversión con que la enlazaría el artefacto."""
        try:
            tipo = str((await self._enlaces.calcular_conversion(trazo_id, {"modo": "largo"}))["tipo"])
            conversion = normalizar_conversion(
                tipo, await conversion_con_altura_base(self._enlaces, self._tramos_de_zona, trazo_id, tipo, dict(CONVERSION_DE_LA_MAMPOSTERIA))
            )
            r = await self._enlaces.calcular_conversion(trazo_id, conversion)
        except ErrorDeCuantificacion:
            return None, None
        return Decimal(str(r["valor"])).quantize(_SEIS), str(r["unidad"])

    async def _castillos_sin_elemento(self, obra_id: UUID, muros: dict[UUID, dict[str, Any]]) -> list[Omision]:
        return [
            Omision(
                MotivoSinSumar.ELEMENTO_FUERA_DEL_CATALOGO, f"Castillo {f['ref']}", f"La hoja colocó {f['ref']} y ese elemento ya no está en el catálogo.",
                _uuid(f["trazo_id"]), cantidad=Decimal(int(f["piezas"])), unidad="pza",
            )
            for f in await self._rastro.castillos_sin_elemento(obra_id)
            if _uuid(f["trazo_id"]) in muros
        ]

    # ── Por artefacto ────────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _nombre_del_muro(trazo_id: UUID, lineas: dict[UUID, dict[str, Any]]) -> str:
        f = lineas.get(trazo_id)
        if f is None:
            return "Muro"
        return str(f["rotulo"]) if f.get("rotulo") else f"Muro {f['numero']}"

    async def _artefactos(
        self,
        muros: dict[UUID, dict[str, Any]],
        lineas: dict[UUID, dict[str, Any]],
        por_raiz: dict[UUID, dict[tuple[UUID, str], _Concepto]],
        actividades: dict[UUID, dict[str, Any]],
        conceptos: dict[UUID, dict[str, Any]],
        castillos: list[dict[str, Any]],
        con_importes: bool,
    ) -> list[dict[str, Any]]:
        def dinero(valor: Decimal) -> Decimal | None:
            return valor.quantize(_CENT) if con_importes else None

        de_la_hoja: dict[UUID, set[str]] = {}
        a_mano: dict[UUID, set[str]] = {}
        for c in castillos:
            de_la_hoja.setdefault(_uuid(c["trazo_id"]), set()).add(str(c["ref"]).strip())
            if c.get("tipo_a_mano"):
                a_mano.setdefault(_uuid(c["trazo_id"]), set()).add(str(c["ref"]).strip())

        grupos: dict[UUID, list[UUID]] = {}
        for trazo_id, f in muros.items():
            grupos.setdefault(_uuid(f["plantilla_raiz_id"]), []).append(trazo_id)

        salida: list[dict[str, Any]] = []
        for raiz, trazos in grupos.items():
            filas_muros: list[dict[str, Any]] = []
            for trazo_id in trazos:
                f = muros[trazo_id]
                largo = m2 = None
                try:
                    largo = await self._trazos.largo_del_eje(trazo_id)
                    m2 = (await area_de_muro(self._trazos, trazo_id, largo, await altura_del_muro(self._trazos, trazo_id)))[2]
                except ErrorDeCuantificacion:
                    pass
                filas_muros.append(
                    {
                        "trazo_id": trazo_id, "nombre": self._nombre_del_muro(trazo_id, lineas), "plano_id": f["plano_id"], "hoja": f["hoja"],
                        "nivel": f["nivel_nombre"], "version": f["plantilla_version"],
                        "metros": largo.quantize(_SEIS) if largo is not None else None, "m2": m2.quantize(_SEIS) if m2 is not None else None,
                    }
                )
            filas_muros.sort(key=lambda m: (str(m["hoja"]), lineas.get(m["trazo_id"], {}).get("numero", 0)))
            ultima = max((muros[t] for t in trazos), key=lambda f: f["plantilla_version"])
            versiones: dict[int, dict[str, Any]] = {}
            for t in trazos:
                f = muros[t]
                v = versiones.setdefault(f["plantilla_version"], {"version": f["plantilla_version"], "validacion": f["plantilla_validacion"], "muros": 0})
                v["muros"] += 1

            filas_conceptos: list[dict[str, Any]] = []
            for (concepto_id, unidad), c in por_raiz.get(raiz, {}).items():
                ficha = conceptos.get(concepto_id, {})
                partidas = [
                    {
                        "actividad_id": actividad_id, "nombre": self._nombre_de_partida(actividades.get(actividad_id)),
                        "cantidad": cantidad.quantize(_SEIS), "importe": dinero(c.importes[actividad_id]),
                    }
                    for actividad_id, cantidad in c.partidas.items()
                ]
                partidas.sort(key=lambda p: (p["nombre"], str(p["actividad_id"])))
                filas_conceptos.append(
                    {
                        "concepto_id": concepto_id, "clave": ficha.get("clave") or "", "descripcion": ficha.get("descripcion") or "", "unidad": unidad,
                        "cantidad": sum(c.partidas.values(), _CERO).quantize(_SEIS), "importe": dinero(sum(c.importes.values(), _CERO)), "partidas": partidas,
                    }
                )
            filas_conceptos.sort(key=lambda x: (x["clave"], x["unidad"]))

            avisos = self._avisos_de_castillos(trazos, muros, de_la_hoja, a_mano)
            # D-661: un muro trazado con un artefacto que no está autorizado (validado y con clave) se conserva y suma, pero se dice en su rastro.
            if any(v["validacion"] != "validada" for v in versiones.values()) or not ultima["plantilla_clave"]:
                avisos = [AVISO_DE_ARTEFACTO_SIN_AUTORIZAR, *avisos]
            total = sum((sum(c.importes.values(), _CERO) for c in por_raiz.get(raiz, {}).values()), _CERO)
            salida.append(
                {
                    "raiz_id": raiz, "clave": ultima["plantilla_clave"], "nombre": ultima["plantilla_nombre"],
                    "por_validar": any(v["validacion"] != "validada" for v in versiones.values()),
                    "versiones": [versiones[n] for n in sorted(versiones)],
                    "muros_total": len(filas_muros),
                    "metros": sum((m["metros"] or _CERO for m in filas_muros), _CERO),
                    "m2": sum((m["m2"] or _CERO for m in filas_muros), _CERO),
                    "importe": dinero(total), "conceptos": filas_conceptos, "muros": filas_muros, "avisos": avisos,
                }
            )
        salida.sort(key=lambda a: (str(a["clave"] or "~"), a["nombre"]))
        return salida

    def _avisos_de_castillos(
        self, trazos: list[UUID], muros: dict[UUID, dict[str, Any]], de_la_hoja: dict[UUID, set[str]], a_mano: dict[UUID, set[str]]
    ) -> list[str]:
        """El artefacto pide un castillo y en el plano hay otro (la hoja lo colocó antes del artefacto, o se le cambió el tipo a mano): se suma el que hay en el plano. Solo se dice;
        si el otro tipo es de una hoja que ya existía, se dice cómo ponerla al día. Si se cambió a mano, no se sugiere deshacerlo."""
        distintos: dict[tuple[str, str], list[int]] = {}
        for t in trazos:
            pide = sorted({str(e.get("ref")) for e in muros[t]["elementos"] or [] if e.get("clase") == "castillo" and e.get("ref")})
            if not pide:
                continue
            otros = sorted(r for r in de_la_hoja.get(t, set()) if r.upper() not in {p.upper() for p in pide})
            if otros:
                llave = (lista_de(pide), lista_de(otros))
                cuenta = distintos.setdefault(llave, [0, 0])
                cuenta[0] += 1
                if not all(o in a_mano.get(t, set()) for o in otros):
                    cuenta[1] += 1
        return [
            f"El artefacto pide {pide} y en el plano hay {puso} en {n} {'muro' if n == 1 else 'muros'}: se suma lo que hay en el plano."
            + (" Para ponerlo al día, elige el muro y pulsa «Volver al artefacto»." if sugerir else "")
            for (pide, puso), (n, sugerir) in sorted(distintos.items())
        ]

    @staticmethod
    def _nombre_de_partida(a: dict[str, Any] | None) -> str:
        if not a:
            return "Partida"
        return " · ".join(str(x) for x in (a.get("nivel"), a.get("descripcion") or a.get("clave")) if x) or "Partida"

    @staticmethod
    def _capas_por_artefacto(muros: dict[Any, dict[str, Any]], escritos: list[Aporte], renglones: list[Any]) -> dict[UUID, list[dict[str, Any]]]:
        """Las capas que suman en los muros de cada artefacto: cada capa, cara, concepto y partida con sus m² (solo lo que sí se escribió)."""
        suman = {(a.trazo_id, a.elemento_uid, a.concepto_id, a.partida_id, a.actividad_id) for a in escritos}
        filas: dict[Any, dict[tuple[str, str, UUID, UUID], dict[str, Any]]] = {}  # la última llave: el nodo o la actividad sin nodo
        for r in renglones:
            donde = r.donde
            nodo_id, actividad_id = (r.partida.id, None) if r.partida else (None, r.actividad.id if r.actividad else None)
            if not r.cuenta or donde is None or (r.trazo_id, f"capa:{r.lado}:{r.uid}", r.concepto_id, nodo_id, actividad_id) not in suman:
                continue
            raiz = _uuid(muros[r.trazo_id]["plantilla_raiz_id"])
            fila = filas.setdefault(raiz, {}).setdefault(
                (r.nombre, r.cara, r.concepto_id, donde.id),
                {
                    "nombre": r.nombre, "cara": r.cara, "concepto_id": r.concepto_id, "clave": r.clave, "m2": _CERO, "partida_id": nodo_id,
                    "partida": donde.nombre,
                },
            )
            fila["m2"] += r.m2
        orden = {"interior": 0, "fachada": 1}
        return {raiz: sorted(f.values(), key=lambda x: (orden[x["cara"]], x["nombre"], x["clave"], x["partida"])) for raiz, f in filas.items()}

    # ── Sin sumar ────────────────────────────────────────────────────────────────────────────────────────

    async def _filas_sin_sumar(
        self,
        muros: dict[UUID, dict[str, Any]],
        lineas: dict[UUID, dict[str, Any]],
        omisiones: list[Omision],
        omitidos: tuple[Omitido, ...],
        conceptos: dict[UUID, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        de_la_escritura = [o for o in omitidos if o.aporte.cantidad > 0]
        # Lo que comparte problema (A1f: puertas, piezas, acabados sin partida o con duda) va en UNA fila por concepto y planta: se junta aparte.
        por_cosa = [o for o in de_la_escritura if _lo_dice_la_regla(o) and o.aporte.cosa is not None]
        de_la_escritura = [o for o in de_la_escritura if not _lo_dice_la_regla(o) or o.aporte.cosa is None]
        sueltos = {o.aporte.trazo_id for o in (*de_la_escritura, *por_cosa) if o.aporte.trazo_id} - set(muros)
        hojas = await self._rastro.hojas_de_los_trazos(sueltos)
        nombres = await self._rastro.nombres_de_origenes(
            {o.aporte.origen_id for o in de_la_escritura if o.aporte.origen_id and o.aporte.plantilla_id is None}
        )

        filas: dict[tuple[Any, ...], dict[str, Any]] = {}

        def anotar(llave: tuple[Any, ...], cantidad: Decimal | None, fila: Callable[[], dict[str, Any]]) -> None:
            actual = filas.get(llave)
            if actual is None:
                filas[llave] = {**fila(), "cantidad": cantidad}
            elif cantidad is not None:
                actual["cantidad"] = (actual["cantidad"] or _CERO) + cantidad

        def de_un_muro(trazo_id: UUID) -> dict[str, Any]:
            f = muros[trazo_id]
            return {
                "origen": "muro", "origen_id": trazo_id, "nombre": self._nombre_del_muro(trazo_id, lineas), "trazo_id": trazo_id, "plano_id": f["plano_id"],
                "hoja": f["hoja"], "nivel": f["nivel_nombre"],
                "artefacto": {"raiz_id": f["plantilla_raiz_id"], "clave": f["plantilla_clave"], "nombre": f["plantilla_nombre"]},
            }

        def ficha(concepto_id: UUID | None, clave: str | None) -> dict[str, Any] | None:
            c = conceptos.get(concepto_id) if concepto_id else None
            if c is not None:
                return {"id": concepto_id, "clave": c["clave"], "descripcion": c["descripcion"]}
            return {"id": None, "clave": clave, "descripcion": ""} if clave else None

        def renglon(motivo: MotivoSinSumar, base: dict[str, Any], parte: str, concepto: dict[str, Any] | None, unidad: str | None, texto: str) -> dict[str, Any]:
            return {
                **base, "parte": parte, "concepto": concepto, "unidad": unidad, "motivo": motivo.value, "titulo": TITULOS[motivo], "texto": texto,
                "que_hacer": que_hacer(motivo),
            }

        # Las omisiones que se agrupan (las capas): el mismo problema en muchos muros de un artefacto es UNA fila.
        de_varios: dict[tuple[Any, ...], set[UUID]] = {}
        for o in omisiones:
            if o.trazo_id not in muros or (o.cantidad is not None and o.cantidad <= 0):
                continue
            if o.agrupa:
                llave = ("capa", o.motivo, muros[o.trazo_id]["plantilla_raiz_id"], o.concepto_id, o.concepto_clave, o.parte, o.unidad, o.texto)
                de_varios.setdefault(llave, set()).add(o.trazo_id)
                anotar(llave, o.cantidad, partial(renglon, o.motivo, de_un_muro(o.trazo_id), o.parte, ficha(o.concepto_id, o.concepto_clave), o.unidad, o.texto))
                continue
            anotar(
                (o.motivo, o.trazo_id, o.concepto_id, o.concepto_clave, o.parte, o.unidad), o.cantidad,
                lambda o=o: renglon(o.motivo, de_un_muro(o.trazo_id), o.parte, ficha(o.concepto_id, o.concepto_clave), o.unidad, o.texto),
            )

        for fuera in de_la_escritura:
            a = fuera.aporte
            motivo = _MOTIVOS[fuera.motivo]
            if a.plantilla_id is not None and a.trazo_id in muros:
                base = de_un_muro(a.trazo_id)
                parte = self._parte_del_muro(a, muros[a.trazo_id])
            else:
                base, parte = self._de_otra_fuente(a, lineas, hojas, nombres)
            concepto = ficha(a.concepto_id, a.concepto_clave)
            anotar(
                (motivo, base["origen_id"], a.concepto_id, parte, a.unidad), a.cantidad.quantize(_SEIS),
                lambda fuera=fuera, base=base, parte=parte, concepto=concepto, motivo=motivo, a=a: renglon(motivo, base, parte, concepto, a.unidad, _texto(fuera)),
            )

        juntas: dict[tuple[Any, ...], list[Omitido]] = {}
        for fuera in por_cosa:
            a, sin = fuera.aporte, fuera.aporte.sin_partida
            assert sin is not None
            juntas.setdefault((_MOTIVOS[fuera.motivo], a.concepto_id, sin.planta_id, a.unidad, a.cosa, sin.texto), []).append(fuera)
        for de_la_cosa, grupo in juntas.items():
            motivo, concepto_id, _, unidad, cosa, texto = de_la_cosa
            a, sin = grupo[0].aporte, grupo[0].aporte.sin_partida
            assert sin is not None
            cosas = {x for o in grupo for x in o.aporte.cosas}
            planos = {hojas[o.aporte.trazo_id] for o in grupo if o.aporte.trazo_id in hojas}
            plano_id, hoja = next(iter(planos)) if len(planos) == 1 else (None, None)
            fila = renglon(
                motivo,
                {
                    "origen": _ORIGEN[a.fuente], "origen_id": a.origen_id, "nombre": cuantas(len(cosas), cosa), "trazo_id": a.trazo_id, "plano_id": plano_id,
                    "hoja": hoja, "nivel": sin.planta, "artefacto": None,
                },
                _NOMBRE_DE_FUENTE[a.fuente], ficha(concepto_id, a.concepto_clave), unidad, texto,
            )
            if motivo is MotivoSinSumar.FALTA_PARTIDA:
                fila["que_hacer"] = "Ponlo con «Elegir del catálogo»."
            filas[de_la_cosa] = {
                **fila, "cantidad": sum((o.aporte.cantidad for o in grupo), _CERO).quantize(_SEIS),
                "trazo_ids": sorted({o.aporte.trazo_id for o in grupo if o.aporte.trazo_id}, key=str),
            }

        for de_la_cosa, trazos in de_varios.items():
            fila = filas[de_la_cosa]
            fila["muros"] = len(trazos)
            fila["trazo_ids"] = sorted(trazos, key=str)
            if len(trazos) > 1:
                hojas_de_la_fila = {muros[t]["plano_id"] for t in trazos}
                fila["nombre"] = f"{len(trazos)} muros"
                if len(hojas_de_la_fila) > 1:
                    fila["plano_id"] = fila["hoja"] = fila["nivel"] = None

        salida = list(filas.values())
        for f in salida:
            f.setdefault("trazo_ids", [f["trazo_id"]] if f["trazo_id"] else [])
        orden = list(MotivoSinSumar)
        salida.sort(key=lambda f: (orden.index(MotivoSinSumar(f["motivo"])), str(f["hoja"] or ""), f["nombre"], f["parte"], str((f["concepto"] or {}).get("clave"))))
        return salida

    @staticmethod
    def _parte_del_muro(a: Aporte, muro: dict[str, Any]) -> str:
        if a.fuente is FuenteDeAporte.CAPA:
            return f"Capa {a.origen_nombre}"
        for e in muro["elementos"] or []:
            if a.elemento_uid and str(e.get("uid") or e.get("ref")) == a.elemento_uid:
                return f"{'Cadena' if e.get('clase') == 'cadena' else 'Castillo'} {e.get('ref')}"
        return f"Castillo {a.elemento_uid}" if a.elemento_uid else "Elemento del artefacto"

    @staticmethod
    def _de_otra_fuente(
        a: Aporte,
        lineas: dict[UUID, dict[str, Any]],
        hojas: dict[UUID, tuple[UUID, str]],
        nombres: dict[UUID, tuple[str, str, UUID | None]],
    ) -> tuple[dict[str, Any], str]:
        tipo, nombre, plano_id = nombres.get(a.origen_id, (None, None, None)) if a.origen_id else (None, None, None)
        hoja = None
        if a.trazo_id in hojas:
            plano_id, hoja = hojas[a.trazo_id]
        origen = tipo or _ORIGEN[a.fuente]
        nombre = nombre or a.origen_nombre or _NOMBRE_DE_FUENTE[a.fuente]
        if a.fuente is FuenteDeAporte.VANO and a.origen_nombre:
            nombre = a.origen_nombre.removeprefix("El ").capitalize()
        return (
            {
                "origen": origen, "origen_id": a.origen_id, "nombre": nombre, "trazo_id": a.trazo_id, "plano_id": plano_id, "hoja": hoja, "nivel": None,
                "artefacto": None,
            },
            _NOMBRE_DE_FUENTE[a.fuente],
        )


_MOTIVOS = {
    MotivoDeEscritura.VARIAS_PARTIDAS: MotivoSinSumar.VARIAS_PARTIDAS,
    MotivoDeEscritura.NINGUNA_PARTIDA: MotivoSinSumar.NINGUNA_PARTIDA,
    MotivoDeEscritura.LO_MEDIDO_MANDA: MotivoSinSumar.LO_MEDIDO_MANDA,
    MotivoDeEscritura.UNIDAD_DISTINTA: MotivoSinSumar.UNIDAD_DISTINTA,
    MotivoDeEscritura.ELIGE_SU_PARTIDA: MotivoSinSumar.ELIGE_SU_PARTIDA,
    MotivoDeEscritura.FALTA_PARTIDA: MotivoSinSumar.FALTA_PARTIDA,
}

_ORIGEN = {
    FuenteDeAporte.ELEMENTO: "elemento", FuenteDeAporte.ZONA: "zona", FuenteDeAporte.ESPACIO: "espacio", FuenteDeAporte.VANO: "vano",
    FuenteDeAporte.CANCEL_DE_BANO: "cancel_de_bano", FuenteDeAporte.DOMO: "domo", FuenteDeAporte.ACABADO: "acabado",
    FuenteDeAporte.TRAZO_SIMPLE: "trazo", FuenteDeAporte.MEDICION: "medicion", FuenteDeAporte.CAPA: "capa", FuenteDeAporte.ARTEFACTO: "artefacto",
}

_NOMBRE_DE_FUENTE = {
    FuenteDeAporte.ELEMENTO: "Elemento", FuenteDeAporte.ZONA: "Zona", FuenteDeAporte.ESPACIO: "Espacio", FuenteDeAporte.VANO: "Vano",
    FuenteDeAporte.CANCEL_DE_BANO: "Cancel de baño", FuenteDeAporte.DOMO: "Domo", FuenteDeAporte.ACABADO: "Acabado",
    FuenteDeAporte.TRAZO_SIMPLE: "Trazo", FuenteDeAporte.MEDICION: "Medición", FuenteDeAporte.CAPA: "Capa de acabado", FuenteDeAporte.ARTEFACTO: "Artefacto",
}


def _lo_dice_la_regla(o: Omitido) -> bool:
    """Si quedó fuera por lo que la regla de su partida ya sabía. Lo que falta como partida pero es matriz de varias actividades es otro problema (lo dice la escritura)."""
    return o.aporte.sin_partida is not None and o.motivo.value == o.aporte.sin_partida.motivo.value


def _texto(o: Omitido) -> str:
    """La omisión de la escritura, dicha con sus datos (cuáles partidas, en qué unidad)."""
    if o.aporte.sin_partida is not None and _lo_dice_la_regla(o):
        return o.aporte.sin_partida.texto
    if o.motivo is MotivoDeEscritura.VARIAS_PARTIDAS:
        return f"Puede contar en {lista_de(sorted(o.candidatas))}: no se escribe en ninguna."
    if o.motivo is MotivoDeEscritura.NINGUNA_PARTIDA:
        return "Ninguna partida del presupuesto lo recibe donde se trazó."
    if o.motivo is MotivoDeEscritura.LO_MEDIDO_MANDA:
        return "La partida ya se mide con trazos propios: lo medido manda y esto no se suma encima."
    return f"Viene en «{o.aporte.unidad}» y lo que se sumó está en «{o.unidad_de_la_partida}»: esta cantidad no entró."

