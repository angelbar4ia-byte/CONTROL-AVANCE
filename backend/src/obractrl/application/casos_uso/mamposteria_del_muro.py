"""La plantilla de un muro enlaza su mampostería (primer artefacto muro, F2).

Un muro dibujado con plantilla debe sumar sus conceptos sin que quien traza tenga que adivinar el de la mampostería. Hasta aquí el concepto del muro
(EST-02010…) lo fijaba solo la actividad que quien traza elegía a mano, con 2 caras por defecto (duplicaba los m²). Ahora el artefacto lo decide por
**material y nivel** (`domain.cuantificacion.mamposteria_del_muro`) y crea el enlace con la actividad de ese concepto en medida **Eje** (1 cara); quien
traza puede cambiarlo (un enlace que el muro ya trae NUNCA se pisa: solo se avisa si difiere de lo que decidiría el artefacto).

`asegurar` se llama **dentro de la transacción** de quien lo usa (elegir la plantilla en el trazo, registrar un muro con plantilla) y deja el nivel y la etapa
del muro **explícitos** cuando la actividad que eligió los fija con claridad. Todo se avisa; nada falla en silencio: si falta la actividad del concepto en el
presupuesto, o hay varias y el muro no tiene nivel, no se enlaza y el aviso dice qué hacer.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    _recalcular_nodo,
    conversion_con_altura_base,
)
from obractrl.application.casos_uso.parametrico import _a_enlace, _a_partida
from obractrl.domain.cuantificacion.conversion import (
    medida_natural,
    normalizar_conversion,
)
from obractrl.domain.cuantificacion.enlaces_de_ranura import Contexto, resolver_ranura
from obractrl.domain.cuantificacion.mamposteria_del_muro import (
    CONVERSION_DE_LA_MAMPOSTERIA,
    concepto_por_defecto,
)
from obractrl.domain.cuantificacion.muro_sillar import ELEMENTOS_DE_SILLAR
from obractrl.domain.cuantificacion.muro_tabique import ELEMENTOS_DE_TABIQUE
from obractrl.domain.cuantificacion.muro_ubicacion import MATERIALES_DE_MURO
from obractrl.domain.cuantificacion.reglas import TipoNodoCuantificacion

__all__ = ["MamposteriaDelMuro", "es_concepto_de_mamposteria"]

_CONCEPTOS_DE_MAMPOSTERIA = frozenset(
    {str(m["concepto"]).upper() for m in MATERIALES_DE_MURO.values() if m["concepto"]}
    | {"EST-02011"}
    | {k.upper() for k, e in ELEMENTOS_DE_TABIQUE.items() if e.categoria[0] == "muros"}
    | {k.upper() for k in ELEMENTOS_DE_SILLAR}
)


def es_concepto_de_mamposteria(clave: str | None) -> bool:
    """El concepto es el de un muro de mampostería (tabique, sillar o cantera) del catálogo o de los elementos."""
    return clave is not None and clave.upper() in _CONCEPTOS_DE_MAMPOSTERIA


class MamposteriaDelMuro:
    def __init__(
        self,
        *,
        elementos: Any,
        parametrico: Any,
        trazos: Any,
        enlaces: Any,
        actividades: Any,
        prototipo_nodos: Any,
        desviaciones: Any,
        matrices: Any | None = None,
        tramos_de_zona: Any | None = None,
    ) -> None:
        self._elementos = elementos
        self._parametrico = parametrico
        self._trazos = trazos
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._matrices = matrices
        self._tramos_de_zona = tramos_de_zona

    async def _concepto_decidido(self, contexto: dict[str, Any], material: str | None, ubicacion: str | None) -> tuple[str | None, str, list[str]]:
        """(clave, origen, avisos): el enlace de ranura de la obra manda; sin él, el defecto del artefacto por material y nivel."""
        avisos: list[str] = []
        if material is not None and contexto.get("obra_id"):
            obra_id = UUID(str(contexto["obra_id"]))
            enlaces = [_a_enlace(f) for f in await self._parametrico.enlaces(obra_id)]
            partidas = [_a_partida(f) for f in await self._parametrico.partidas(obra_id)]
            ubic = ubicacion if ubicacion in ("interior", "fachada_a", "fachada_b", "pretil", "barda") else None
            r = resolver_ranura(
                enlaces, partidas, f"mamposteria:{material}", Contexto(contexto.get("nivel_id"), contexto.get("etapa_id"), ubic, contexto.get("espacio_id"))
            )
            if r.estado == "enlazado" and r.enlace is not None:
                return r.enlace.concepto_clave, "ranura", avisos
            if r.estado == "falta_partida" and r.aviso:
                avisos.append(f"{r.aviso} Se usa el concepto por defecto del artefacto.")
        d = concepto_por_defecto(material, contexto.get("numero_de_nivel"))
        if d.aviso:
            avisos.append(d.aviso)
        return d.clave, d.origen, avisos

    async def _enlaces_de_mamposteria(self, trazo_id: UUID) -> list[str]:
        """Las claves de concepto de mampostería a las que el muro ya está enlazado (vigente)."""
        return [c for c in await self._elementos.conceptos_enlazados_del_trazo(trazo_id) if es_concepto_de_mamposteria(c)]

    async def fijar_contexto(self, trazo_id: UUID, *, nivel_id: UUID | None, etapa_id: UUID | None) -> None:
        """El nivel y la etapa EXPLÍCITOS del muro (0154), dentro de la transacción de quien llama."""
        await self._elementos.fijar_contexto_del_muro(trazo_id, nivel_id=nivel_id, etapa_id=etapa_id, conservar=True)

    async def asegurar(self, trazo_id: UUID, *, detectada_en: datetime | None = None) -> dict[str, Any]:
        """Enlaza la mampostería del muro si no la trae. Devuelve `{estado, concepto, avisos}`; `estado` es `creado`, `ya_tenia`, `sin_plantilla`,
        `sin_concepto`, `falta_actividad` o `falta_nivel`."""
        plantilla = await self._trazos.plantilla_de_muro(trazo_id)
        if plantilla is None:
            return {"estado": "sin_plantilla", "concepto": None, "avisos": []}
        contexto = await self._elementos.contexto_de_trazo(trazo_id) or {}
        clasificacion = await self._trazos.clasificacion_de_muro(trazo_id)
        material = clasificacion.get("material") or plantilla.get("material")
        ubicacion = clasificacion.get("ubicacion") or plantilla.get("ubicacion")
        decidido, origen, avisos = await self._concepto_decidido(contexto, material, ubicacion)
        ya = await self._enlaces_de_mamposteria(trazo_id)
        if ya:
            if decidido is not None and decidido.upper() not in {c.upper() for c in ya}:
                avisos.append(
                    f"El muro mide {', '.join(ya)} pero la plantilla ({material}) decide {decidido} para su nivel: se respeta lo que se eligió al trazar; "
                    "cámbialo si fue un error."
                )
            return {"estado": "ya_tenia", "concepto": ya[0], "avisos": list(dict.fromkeys(avisos))}
        if decidido is None:
            return {"estado": "sin_concepto", "concepto": None, "avisos": list(dict.fromkeys(avisos))}
        obra_id = UUID(str(contexto["obra_id"]))
        candidatas = await self._elementos.actividades_de_concepto(obra_id, decidido)
        if not candidatas:
            avisos.append(f"El concepto {decidido} no está en el presupuesto de la obra: agrégalo y vuelve a elegir la plantilla; mientras tanto el muro no mide su mampostería.")
            return {"estado": "falta_actividad", "concepto": decidido, "avisos": list(dict.fromkeys(avisos))}
        nivel_id, etapa_id = contexto.get("nivel_id"), contexto.get("etapa_id")
        elegibles = [
            a for a in candidatas
            if (nivel_id is None or a["nivel_id"] in (None, nivel_id)) and (etapa_id is None or a["etapa_id"] in (None, etapa_id))
        ]
        if nivel_id is not None:
            exactas = [a for a in elegibles if a["nivel_id"] == nivel_id]
            elegibles = exactas or elegibles
        if not elegibles:
            avisos.append(f"El concepto {decidido} está en el presupuesto pero no en el nivel ni en la etapa del muro: agrégalo ahí o cambia el nivel del muro.")
            return {"estado": "falta_actividad", "concepto": decidido, "avisos": list(dict.fromkeys(avisos))}
        if len(elegibles) > 1 and nivel_id is None:
            avisos.append(f"El concepto {decidido} está en varios niveles y el muro no tiene nivel: fija el nivel del muro y vuelve a elegir la plantilla.")
            return {"estado": "falta_nivel", "concepto": decidido, "avisos": list(dict.fromkeys(avisos))}
        if len(elegibles) > 1:
            avisos.append(f"Hay {len(elegibles)} actividades de {decidido} en ese nivel y esa etapa: se enlazó la primera del presupuesto.")
        actividad = elegibles[0]
        # Con una sola actividad posible, su nivel y su etapa quedan como los del muro: explícitos, no inferidos (y se avisa).
        if contexto.get("nivel_explicito") is not True and (actividad["nivel_id"] is not None or actividad["etapa_id"] is not None):
            await self._elementos.fijar_contexto_del_muro(trazo_id, nivel_id=actividad["nivel_id"], etapa_id=actividad["etapa_id"], conservar=True)
            avisos.append("El nivel y la etapa del muro se fijaron con los de la actividad de su mampostería; cámbialos en el muro si no son los que van.")
        tipo = str((await self._enlaces.calcular_conversion(trazo_id, {"modo": "largo"}))["tipo"])
        conversion = normalizar_conversion(
            tipo, await conversion_con_altura_base(self._enlaces, self._tramos_de_zona, trazo_id, tipo, dict(CONVERSION_DE_LA_MAMPOSTERIA))
        )
        await self._enlaces.crear(
            trazo_id=trazo_id, actividad_id=UUID(str(actividad["id"])), prototipo_nodo_id=None, matriz_concepto_id=None,
            medida=medida_natural(tipo), factor=Decimal(1), conversion=conversion,
        )
        await _recalcular_nodo(
            tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD, actividad_id=UUID(str(actividad["id"])), prototipo_nodo_id=None, matriz_concepto_id=None,
            enlaces=self._enlaces, actividades=self._actividades, prototipo_nodos=self._prototipo_nodos, desviaciones=self._desviaciones,
            detectada_en=detectada_en or datetime.now(UTC), matrices=self._matrices,
        )
        return {"estado": "creado", "concepto": decidido, "origen": origen, "avisos": list(dict.fromkeys(avisos))}

