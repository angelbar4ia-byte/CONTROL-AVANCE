"""Cargar a la base la semilla del muro confinado: K-1 a K-8, los aparentes y las cadenas con sus conceptos (primer artefacto muro, F1).

Es **idempotente** y solo suma: un elemento que ya existe (por clave) no se toca; un concepto que el elemento ya tiene en ese contexto y
escalón tampoco. Lo que falta se agrega con las mismas reglas del alta manual (`GestionarElementosParametricos.crear`,
`GestionarConceptosDeElemento.agregar`): un concepto del catálogo de la organización se **enlaza**; uno que aún no está cargado se deja como
**propuesto** con su clave (pendiente de autorizar por Control de obra, sin precio), y la siguiente corrida lo enlaza en cuanto el catálogo lo traiga.
`ver` dice qué haría sin escribir nada. Los elementos de Control de obra nacen autorizados; los de Costos, pendientes (como siempre).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.conceptos_de_elemento import (
    ComandoAgregarConceptoDeElemento,
)
from obractrl.application.casos_uso.elementos_parametricos import (
    ComandoCrearElementoParametrico,
)
from obractrl.domain.cuantificacion.clasificacion_de_elementos import ElementoDuplicado
from obractrl.domain.cuantificacion.conceptos_de_elemento import (
    normalizar_clave_propuesta,
)
from obractrl.domain.cuantificacion.semilla_de_confinado import (
    RANURAS_DE_CADENA,
    ConceptoDeSemilla,
    ElementoDeSemilla,
    ranura_de_cadena,
    semilla_de_confinado,
)

__all__ = ["CargarSemillaDeConfinado"]


def _mismo_alto(a: Any, b: Any) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and abs(float(a) - float(b)) < 0.0005)


def _ya_esta(c: ConceptoDeSemilla, filas: list[dict[str, Any]]) -> dict[str, Any] | None:
    for f in filas:
        if (
            str(f["clave"]).upper() == c.clave.upper()
            and f["nivel_min"] == c.nivel_min and f["nivel_max"] == c.nivel_max and (f["ubicacion"] or None) == c.ubicacion
            and _mismo_alto(f["alto_hasta_m"], c.alto_hasta_m)
        ):
            return f
    return None


class CargarSemillaDeConfinado:
    def __init__(self, *, elementos: Any, elementos_uc: Any, conceptos_uc: Any, uow: Any) -> None:
        self._uow = uow
        self._elementos = elementos
        self._elementos_uc = elementos_uc
        self._conceptos_uc = conceptos_uc

    async def _existentes(self) -> dict[str, dict[str, Any]]:
        return {str(e["clave"]).upper(): e for e in await self._elementos.listar()}

    async def ver(self) -> dict[str, Any]:
        """Qué hay de la semilla en la base y qué falta, sin escribir."""
        existentes = await self._existentes()
        salida = []
        for s in semilla_de_confinado():
            e = existentes.get(s.clave.upper())
            filas = await self._elementos.conceptos_por_contexto(e["id"]) if e is not None else []
            salida.append(
                {
                    "clave": s.clave, "nombre": s.nombre, "existe": e is not None,
                    "conceptos": [
                        {
                            "clave": c.clave, "unidad": c.unidad, "alto_hasta_m": float(c.alto_hasta_m) if c.alto_hasta_m is not None else None,
                            "por_confirmar": c.por_confirmar, "esta": _ya_esta(c, filas) is not None,
                        }
                        for c in s.conceptos
                    ],
                }
            )
        return {"elementos": salida, "cadenas": [self._cadena(r) for r in RANURAS_DE_CADENA]}

    @staticmethod
    def _cadena(r: Any) -> dict[str, str]:
        return {"ranura": r.ranura, "elemento": r.elemento, "posicion": r.posicion, "concepto": r.concepto, "fuente": r.fuente, "pregunta": r.pregunta}

    async def _crear(self, s: ElementoDeSemilla, autor_id: UUID, rol: str, avisos: list[str]) -> UUID | None:
        try:
            return await self._elementos_uc.crear(
                ComandoCrearElementoParametrico(
                    clave=s.clave, nombre=s.nombre, tipo=s.tipo, parametros=dict(s.parametros), autor_id=autor_id,
                    categoria=s.categoria, subcategoria=s.subcategoria, rol=rol,
                )
            )
        except ElementoDuplicado as e:
            avisos.append(f"{s.clave}: ya existe un elemento idéntico ({e.clave_igual}); no se creó otro. Sus conceptos no se cargaron.")
            return None
        except Exception:  # noqa: BLE001  (se vuelve a levantar abajo si no fue una carga en paralelo)
            # Dos cargas a la vez: la otra ganó la carrera y el elemento ya existe (si no es eso, el error es otro y sigue).
            ya = (await self._existentes()).get(s.clave.upper())
            if ya is None:
                raise
            return UUID(str(ya["id"]))

    async def _concepto(self, elemento_id: UUID, c: ConceptoDeSemilla, filas: list[dict[str, Any]], autor_id: UUID, rol: str) -> str:
        """`agregado`, `propuesto`, `autorizado` (una propuesta que ya se pudo enlazar) o `existente`."""
        concepto_id = await self._elementos.concepto_id_de_clave(c.clave)
        actual = _ya_esta(c, filas)
        if actual is not None:
            if actual["concepto_id"] is None and concepto_id is not None:
                async with self._uow:
                    await self._elementos.autorizar_concepto(actual["id"], concepto_id)
                    await self._uow.commit()
                return "autorizado"
            return "existente"
        cmd = ComandoAgregarConceptoDeElemento(
            elemento_id=elemento_id, unidad=c.unidad, toma=dict(c.toma), autor_id=autor_id, nivel_min=c.nivel_min, nivel_max=c.nivel_max,
            ubicacion=c.ubicacion, alto_hasta_m=c.alto_hasta_m, rol=rol,
            **(
                {"concepto_id": concepto_id}
                if concepto_id is not None
                else {"clave_propuesta": normalizar_clave_propuesta(c.clave), "descripcion": c.descripcion}
            ),
        )
        try:
            await self._conceptos_uc.agregar(cmd)
        except Exception:  # noqa: BLE001  (se vuelve a levantar abajo si no fue una carga en paralelo)
            # Dos cargas a la vez: la otra ya lo puso (si no es eso, el error es otro y sigue).
            if _ya_esta(c, await self._elementos.conceptos_por_contexto(elemento_id)) is None:
                raise
            return "existente"
        return "agregado" if concepto_id is not None else "propuesto"

    async def cargar(self, *, autor_id: UUID, rol: str) -> dict[str, Any]:
        existentes = await self._existentes()
        creados: list[str] = []
        ya_estaban: list[str] = []
        avisos: list[str] = []
        conceptos = {"agregados": 0, "propuestos": [], "autorizados": 0, "existentes": 0}
        for s in semilla_de_confinado():
            e = existentes.get(s.clave.upper())
            if e is None:
                elemento_id = await self._crear(s, autor_id, rol, avisos)
                if elemento_id is None:
                    continue
                creados.append(s.clave)
                filas: list[dict[str, Any]] = []
            else:
                elemento_id = UUID(str(e["id"]))
                ya_estaban.append(s.clave)
                filas = await self._elementos.conceptos_por_contexto(elemento_id)
            for c in s.conceptos:
                r = await self._concepto(elemento_id, c, filas, autor_id, rol)
                if r == "agregado":
                    conceptos["agregados"] += 1
                elif r == "propuesto":
                    conceptos["propuestos"].append(f"{s.clave}:{c.clave}")
                elif r == "autorizado":
                    conceptos["autorizados"] += 1
                else:
                    conceptos["existentes"] += 1
                filas = await self._elementos.conceptos_por_contexto(elemento_id)
        if conceptos["propuestos"]:
            avisos.append(
                f"Conceptos aún no cargados en el catálogo de la organización (quedan propuestos, sin precio): {', '.join(conceptos['propuestos'])}."
            )
        return {
            "creados": creados, "ya_estaban": ya_estaban, "conceptos": conceptos, "avisos": avisos,
            "cadenas": [self._cadena(r) for r in RANURAS_DE_CADENA if ranura_de_cadena(r.elemento) is not None],
        }
