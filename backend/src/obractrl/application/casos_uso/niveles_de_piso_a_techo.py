"""Niveles por altura de piso a techo (D-662, migración 0214): verlos, darlos de alta, cambiarlos, quitarlos y actualizar los muros de un nivel cuando cambia su altura.

Solo **Control de obra** escribe (lo exige la API y RLS); los demás roles que ven la obra leen. Las reglas viven en ``domain.cuantificacion.niveles_de_piso_a_techo``. Cambiar la altura de
un nivel no cambia nada de lo ya medido en silencio: avisa cuántos muros siguen con la altura de antes y ofrece UNA acción, con vista previa, que los actualiza (menos los que traen
su alto a mano).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.aplicar_zona_al_muro import AplicarZonaAlMuro
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.niveles_de_obra import GestionarNivelesDeObra
from obractrl.application.casos_uso.parametrico import NivelNoEncontrado
from obractrl.application.casos_uso.usos_de_losa import RecalculadorDeUsosDeLosa
from obractrl.application.puertos.niveles_de_piso_a_techo import (
    RepositorioNivelesDePisoATecho,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.conversion import altura_de_tramo
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    ConfirmacionDeNivelRequerida,
    ErrorDeNivelDePisoATecho,
    NivelDePisoATecho,
    clave_corta_de_planta,
    exigir_altura_del_nivel,
    nivel_de_cada_muro,
    parece_planta,
    sugerir_partida,
    tipo_de_planta_por_su_nombre,
)
from obractrl.domain.cuantificacion.zonas_de_losa import uso_de_losa_del_nivel
from obractrl.domain.shared.diccionario import Rol

__all__ = ["GestionarNivelesDePisoATecho", "NivelDePisoATechoNoEncontrado"]

_MILIMETRO = Decimal("0.001")


class NivelDePisoATechoNoEncontrado(NivelNoEncontrado):
    """No existe ese nivel (o salió del alcance, RLS: indistinguibles a propósito)."""


def _dec(valor: Any, que: str, minimo: Decimal, maximo: Decimal) -> Decimal | None:
    if valor in (None, ""):
        return None
    try:
        d = Decimal(str(valor))
    except Exception as e:  # noqa: BLE001 - cualquier valor no numérico es el mismo error para quien captura
        raise ErrorDeNivelDePisoATecho(f"{que} tiene que ser un número.") from e
    if not d.is_finite() or not minimo < d <= maximo:
        raise ErrorDeNivelDePisoATecho(f"{que} va de más de {minimo} a {maximo} m.")
    return d.quantize(_MILIMETRO)


class GestionarNivelesDePisoATecho:
    def __init__(
        self,
        *,
        niveles: RepositorioNivelesDePisoATecho,
        uow: UnidadDeTrabajo,
        aplicar: AplicarZonaAlMuro | None = None,
        tomas: Any | None = None,
        niveles_de_obra: GestionarNivelesDeObra | None = None,
        usos: RecalculadorDeUsosDeLosa | None = None,
    ) -> None:
        self._niveles = niveles
        self._usos = usos or RecalculadorDeUsosDeLosa(niveles)
        self._niveles_de_obra = niveles_de_obra
        self._uow = uow
        self._aplicar = aplicar
        self._tomas = tomas

    # ── Lectura ──────────────────────────────────────────────────────────────────────────────────────

    async def _obra(self, obra_id: UUID) -> None:
        if not await self._niveles.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")

    @staticmethod
    def _exigir_que_edita(rol: str) -> None:
        if rol != Rol.CONTROL_OBRA.value:
            raise ErrorDeNivelDePisoATecho("Solo Control de obra edita los niveles de la obra.")

    async def _resincronizar(self, obra_id: UUID) -> None:
        if self._tomas is not None:
            await self._tomas.de_la_obra(obra_id)

    async def de_la_obra(self, obra_id: UUID) -> dict[str, Any]:
        """Los niveles de la obra, en orden, con su número, su etiqueta, su altura, su piso, dónde arrancan, su partida, cuántos muros tienen y lo que les falta; más lo que hace
        falta para dar uno de alta (plantas, hojas, partidas elegibles)."""
        await self._obra(obra_id)
        niveles = await self._niveles.niveles(obra_id)
        muros = await self._niveles.muros_de_la_obra(obra_id)
        por_muro = nivel_de_cada_muro(niveles, muros)
        conteo: dict[str, int] = {}
        for nivel, _origen in por_muro.values():
            if nivel is not None and nivel.id is not None:
                conteo[nivel.id] = conteo.get(nivel.id, 0) + 1
        poligonos = await self._niveles.poligonos_por_nivel(obra_id)
        ramas = await self._niveles.ramas_del_arbol(obra_id)
        por_rama = {str(r["id"]): r for r in ramas}
        hojas = await self._niveles.hojas_de_la_obra(obra_id)
        hoja_por_id = {str(h["id"]): h for h in hojas}
        por_id = {n.id: n for n in niveles if n.id is not None}
        plantas = await self._niveles.plantas_de_la_obra(obra_id)

        def salida(n: NivelDePisoATecho) -> dict[str, Any]:
            rama = por_rama.get(n.nodo_id) if n.nodo_id else None
            hoja = hoja_por_id.get(n.plano_id) if n.plano_id else None
            sin_techo = n.planta_tipo == "azotea" and n.altura_m is None  # una azotea sin altura no tiene techo: no hay losa que pagar
            sugerida = None if n.nodo_id or not n.de_alta or sin_techo else sugerir_partida(n.uso_de_losa, n.altura_m, ramas)
            return {
                "id": n.id,
                "planta_id": n.planta_id,
                "planta_clave": n.planta_clave,
                "planta_tipo": n.planta_tipo,
                "nombre": n.nombre,
                "numero": n.numero,
                "etiqueta": n.etiqueta,
                "altura_m": n.altura_m,
                "espesor_m": n.espesor_m,
                "piso_m": n.piso_m,
                "techo_m": n.techo_m,
                "arranca_en": [
                    {"id": a, "numero": por_id[a].numero, "etiqueta": por_id[a].etiqueta} for a in n.arranca_en if a in por_id
                ],
                "arranque_elegido": n.arranque_elegido,
                "arranque_pendiente": n.arranque_pendiente,
                "nodo_id": n.nodo_id,
                "partida": rama["ruta"] if rama else None,
                "partida_sugerida_id": sugerida,
                "plano_id": n.plano_id,
                "hoja": hoja["nombre"] if hoja else None,
                "uso_de_losa": n.uso_de_losa,
                "de_alta": n.de_alta,
                "ajusta_piso": n.ajusta_piso,
                "ajusta_altura": n.ajusta_altura,
                "n_muros": conteo.get(n.id, 0) if n.id else 0,
                "n_poligonos": poligonos.get(n.id, 0) if n.id else 0,
                "faltas": list(n.faltas),
                "falta_partida": n.falta_partida,
                "falta_altura": n.falta_altura,
            }

        return {
            "obra_id": obra_id,
            "niveles": [salida(n) for n in niveles],
            "plantas": [
                {
                    "id": p["id"], "clave": p["clave"], "clave_corta": clave_corta_de_planta(p["clave"], p["descripcion"]), "descripcion": p["descripcion"], "tipo": p["tipo"],
                    "numero_de_nivel": p["numero_de_nivel"],
                    "altura_libre_m": (
                        p["altura_entrepiso_m"] - p["espesor_losa_m"] if p["altura_entrepiso_m"] is not None and p["espesor_losa_m"] is not None else None
                    ),
                }
                for p in plantas
            ],
            "catalogo": [
                {
                    **dict(c), "clave_corta": clave_corta_de_planta(c["clave"], c["descripcion"]),
                    "tipo_sugerido": tipo_de_planta_por_su_nombre(c["clave"], c["descripcion"], c["numero_de_nivel"]),
                    "parece_planta": parece_planta(c["clave"], c["descripcion"], c["numero_de_nivel"]),
                }
                for c in await self._niveles.catalogo_de_plantas()
            ],
            "hojas": [{"id": h["id"], "nombre": h["nombre"], "nivel_de_obra_id": h["nivel_de_obra_id"]} for h in hojas],
            "partidas": [{"id": r["id"], "nombre": r["nombre"], "ruta": r["ruta"]} for r in ramas],
        }

    async def _nivel(self, nivel_id: UUID) -> tuple[UUID, NivelDePisoATecho, list[NivelDePisoATecho]]:
        obra_id = await self._niveles.obra_del_nivel(nivel_id)
        if obra_id is None:
            raise NivelDePisoATechoNoEncontrado(f"El nivel {nivel_id} no existe o está fuera de tu alcance.")
        niveles = await self._niveles.niveles(obra_id)
        for n in niveles:
            if n.id == str(nivel_id):
                return obra_id, n, niveles
        raise NivelDePisoATechoNoEncontrado(f"El nivel {nivel_id} no existe o está fuera de tu alcance.")

    # ── Alta, cambio y baja ──────────────────────────────────────────────────────────────────────────

    async def crear(self, obra_id: UUID, *, rol: str, autor_id: UUID, planta_id: UUID | None = None, **campos: Any) -> dict[str, Any]:
        """Da de alta un nivel en una planta de la obra, en una sola transacción: lo crea y, si trae una hoja sin planta, se la da a la planta. Si la planta es una del catálogo que la
        obra aún no usa (``nivel_catalogo_id``), también la da de alta ahí mismo. La altura es obligatoria salvo en la cimentación y la azotea; el espesor ya no (lo pide quien lo necesita)."""
        self._exigir_que_edita(rol)
        await self._obra(obra_id)
        catalogo_id = campos.get("nivel_catalogo_id")
        if (planta_id is None) == (catalogo_id is None):
            raise ErrorDeNivelDePisoATecho("Di en qué planta va el nivel: una de la obra o una del catálogo.")
        plantas = {str(p["id"]): p for p in await self._niveles.plantas_de_la_obra(obra_id)}
        alta_de_planta: dict[str, Any] | None = None
        if planta_id is None:
            hallada = next((p for p in plantas.values() if str(p["nivel_id"]) == str(catalogo_id)), None)
            if hallada is not None:
                planta_id = UUID(str(hallada["id"]))
            else:
                alta_de_planta = await self._planta_por_dar_de_alta(UUID(str(catalogo_id)), campos.get("tipo_de_planta"))
        if alta_de_planta is not None:
            planta = {**alta_de_planta, "id": None, "orden": alta_de_planta["numero_de_nivel"], "altura_entrepiso_m": None, "espesor_losa_m": None}
        else:
            planta = plantas.get(str(planta_id))
            if planta is None:
                raise NivelDePisoATechoNoEncontrado("La planta no es de esta obra: dala de alta primero.")
        altura_de_la_planta = (
            planta["altura_entrepiso_m"] - planta["espesor_losa_m"] if planta["altura_entrepiso_m"] is not None and planta["espesor_losa_m"] is not None else None
        )
        altura = exigir_altura_del_nivel(planta_tipo=planta["tipo"], altura_libre_m=campos.get("altura_libre_m"), altura_de_la_planta_m=altura_de_la_planta)
        existentes = [n for n in await self._niveles.niveles(obra_id) if n.planta_id == str(planta_id) and n.id is not None] if planta_id else []
        nombre = (campos.get("nombre") or "").strip() or (
            str(planta["descripcion"]) if not existentes else f"{planta['descripcion']} {len(existentes) + 1}"
        )
        datos = await self._datos(obra_id, planta, campos, altura, nombre)
        async with self._uow:
            if alta_de_planta is not None:
                # La planta y el nivel, en la misma transacción: si algo falla, no queda ninguna de las dos.
                if self._niveles_de_obra is None:
                    raise ErrorDeNivelDePisoATecho("Falta armar el alta de la planta.")
                await self._niveles_de_obra.escribir(obra_id, UUID(str(catalogo_id)), rol=rol, autor_id=autor_id, tipo=alta_de_planta["tipo"])
                planta_id = next(UUID(str(p["id"])) for p in await self._niveles.plantas_de_la_obra(obra_id) if str(p["nivel_id"]) == str(catalogo_id))
            assert planta_id is not None
            if datos["plano_id"]:
                await self._dar_hoja(obra_id, UUID(str(datos["plano_id"])), planta_id)
            nuevo = await self._niveles.crear(planta_id=planta_id, datos=datos, autor_id=autor_id)
            await self._usos.recalcular(obra_id)
            await self._resincronizar(obra_id)
            await self._uow.commit()
        return await self._uno(nuevo)

    async def _planta_por_dar_de_alta(self, catalogo_id: UUID, tipo: str | None) -> dict[str, Any]:
        """La planta del catálogo y de qué tipo se da de alta: número 0 = cimentación, la que se llama azotea = azotea, las demás = planta."""
        fila = next((c for c in await self._niveles.catalogo_de_plantas() if str(c["id"]) == str(catalogo_id)), None)
        if fila is None:
            raise NivelDePisoATechoNoEncontrado("La planta del catálogo no existe.")
        por_defecto = tipo_de_planta_por_su_nombre(fila["clave"], fila["descripcion"], fila["numero_de_nivel"])
        return {**fila, "tipo": tipo or por_defecto}

    async def _dar_hoja(self, obra_id: UUID, plano_id: UUID, planta_id: UUID) -> None:
        hoja = await self._niveles.planta_de_la_hoja(plano_id)
        if hoja is None or str(hoja["obra_id"]) != str(obra_id):
            raise NivelDePisoATechoNoEncontrado("La hoja no es de esta obra.")
        if hoja["nivel_de_obra_id"] is None:
            await self._niveles.fijar_hoja_de_la_planta(plano_id, planta_id)
        elif str(hoja["nivel_de_obra_id"]) != str(planta_id):
            raise ErrorDeNivelDePisoATecho("La hoja es de otra planta: elige una hoja de esta planta o una sin planta.")

    async def _datos(self, obra_id: UUID, planta: dict[str, Any], campos: dict[str, Any], altura: Decimal | None, nombre: str) -> dict[str, Any]:
        arranca = campos.get("arranca_en_id")
        if arranca is not None and await self._niveles.obra_del_nivel(UUID(str(arranca))) != obra_id:
            raise ErrorDeNivelDePisoATecho("El nivel donde arranca tiene que ser de esta obra.")
        nodo = campos.get("nodo_id")
        if nodo is not None and str(nodo) not in {str(r["id"]) for r in await self._niveles.ramas_del_arbol(obra_id)}:
            raise ErrorDeNivelDePisoATecho("La partida tiene que ser una rama del árbol de esta obra.")
        return {
            "plano_id": campos.get("plano_id"),
            "nombre": nombre,
            "altura_libre_m": altura if altura is not None else _dec(campos.get("altura_libre_m"), "La altura de piso a techo", Decimal(0), Decimal(30)),
            "espesor_m": _dec(campos.get("espesor_m"), "El espesor de la losa", Decimal(0), Decimal(3)),
            "cota_piso_m": campos.get("cota_piso_m"),
            # Lo que eligió la persona se queda; si no, nace con el uso de su planta y se recalcula (`RecalculadorDeUsosDeLosa`) al cambiar las plantas de la obra.
            "uso_de_losa": campos.get("uso_de_losa") or uso_de_losa_del_nivel(planta["tipo"]),
            "uso_elegido": bool(campos.get("uso_de_losa")),
            "arranca_en_id": arranca,
            "nodo_id": nodo,
        }

    async def _uno(self, nivel_id: UUID) -> dict[str, Any]:
        obra_id, _, _ = await self._nivel(nivel_id)
        todo = await self.de_la_obra(obra_id)
        return next(n for n in todo["niveles"] if n["id"] == str(nivel_id))

    async def cambiar(self, nivel_id: UUID, *, rol: str, cambios: dict[str, Any]) -> dict[str, Any]:
        """Cambia lo que viene en ``cambios`` (lo que no viene se queda). Si cambia la altura, el resultado dice cuántos muros del nivel siguen con la altura de antes."""
        self._exigir_que_edita(rol)
        obra_id, actual, _ = await self._nivel(nivel_id)
        planta = {str(p["id"]): p for p in await self._niveles.plantas_de_la_obra(obra_id)}[actual.planta_id]
        campos = ("plano_id", "nombre", "altura_libre_m", "espesor_m", "cota_piso_m", "uso_de_losa", "arranca_en_id", "nodo_id")
        # Solo se guarda lo que viene: lo que la planta le heredaba (espesor, hoja, altura, piso) sigue heredado. Un `null` explícito lo regresa a heredar.
        propios = {k: cambios[k] for k in cambios if k in campos}
        if "altura_libre_m" in propios:
            propios["altura_libre_m"] = exigir_altura_del_nivel(
                planta_tipo=planta["tipo"], altura_libre_m=propios["altura_libre_m"],
                altura_de_la_planta_m=(
                    planta["altura_entrepiso_m"] - planta["espesor_losa_m"] if planta["altura_entrepiso_m"] is not None and planta["espesor_losa_m"] is not None else None
                ),
            )
        if "nombre" in propios:
            propios["nombre"] = str(propios["nombre"] or "").strip() or actual.nombre
        # Las validaciones de dato (`_datos`) se hacen sobre lo que cambia, no sobre lo que ya estaba guardado.
        if "arranca_en_id" in propios or "nodo_id" in propios:
            await self._datos(obra_id, planta, {k: propios.get(k) for k in ("arranca_en_id", "nodo_id")}, None, actual.nombre)
        if "espesor_m" in propios:
            propios["espesor_m"] = _dec(propios["espesor_m"], "El espesor de la losa", Decimal(0), Decimal(3))
        if propios.get("cota_piso_m") is not None:
            propios["cota_piso_m"] = _dec(propios["cota_piso_m"], "El piso", Decimal(-31), Decimal(100))
        async with self._uow:
            if propios.get("plano_id"):
                await self._dar_hoja(obra_id, UUID(str(propios["plano_id"])), UUID(actual.planta_id))
            await self._niveles.actualizar(nivel_id, propios, propios.get("nombre") or actual.nombre)
            await self._resincronizar(obra_id)
            await self._uow.commit()
        resultado = await self._uno(nivel_id)
        if "altura_libre_m" in propios:
            previo = await self.muros_del_nivel(nivel_id)
            resultado["muros_con_la_altura_de_antes"] = previo["con_cambio"]
        return resultado

    async def quitar(self, nivel_id: UUID, *, rol: str, confirmar: bool = False) -> None:
        """Quita el nivel. Si otro nivel arranca sobre él, o tiene muros, avisa y pide confirmar: los niveles que arrancaban sobre este quedan sin arranque y los muros conservan lo medido."""
        self._exigir_que_edita(rol)
        obra_id, nivel, niveles = await self._nivel(nivel_id)
        dependientes = [n for n in niveles if nivel.id in n.arranca_en and n.id is not None and n.id != nivel.id and n.arranque_elegido]
        muros = (await self.de_la_obra(obra_id))
        n_muros = next((n["n_muros"] for n in muros["niveles"] if n["id"] == str(nivel_id)), 0)
        if (dependientes or n_muros) and not confirmar:
            partes = []
            if dependientes:
                partes.append("el nivel " + ", ".join(str(d.numero) for d in dependientes) + " arranca sobre su losa")
            if n_muros:
                partes.append("1 muro está en él" if n_muros == 1 else f"{n_muros} muros están en él")
            raise ConfirmacionDeNivelRequerida(f"No se quitó el nivel {nivel.numero}: {' y '.join(partes)}. Confirma para quitarlo igual.")
        async with self._uow:
            await self._niveles.eliminar(nivel_id)
            await self._usos.recalcular(obra_id)
            await self._resincronizar(obra_id)
            await self._uow.commit()

    # ── Actualizar los muros de un nivel ─────────────────────────────────────────────────────────────

    async def _muros_de(self, nivel_id: UUID) -> list[dict[str, Any]]:
        obra_id, nivel, niveles = await self._nivel(nivel_id)
        muros = await self._niveles.muros_de_la_obra(obra_id)
        de_nivel = nivel_de_cada_muro(niveles, muros)
        return [m for m in muros if (de_nivel[str(m["trazo_id"])][0] is not None and de_nivel[str(m["trazo_id"])][0].id == nivel.id)]

    async def muros_del_nivel(self, nivel_id: UUID) -> dict[str, Any]:
        """Vista previa: de los muros del nivel, cuáles siguen con una altura distinta a la del nivel (altura de antes → altura ahora, m² por cara antes y después) y cuáles no se
        tocan por traer su alto a mano. No cambia nada."""
        if self._aplicar is None:
            raise ErrorDeNivelDePisoATecho("Falta armar la actualización de muros.")
        _, nivel, _ = await self._nivel(nivel_id)
        con_cambio: list[dict[str, Any]] = []
        a_mano = 0
        sin_cambio = 0
        for m in await self._muros_de(nivel_id):
            trazo_id = UUID(str(m["trazo_id"]))
            datos = await self._aplicar.resolucion(trazo_id)
            if datos["altura_explicita_m"] is not None:
                a_mano += 1
                continue
            r = datos["resolucion"]
            tramos = datos["tramos_de_conversion"]
            nueva = max(Decimal(str(altura_de_tramo(t))) for t in tramos) if r.con_zona and tramos else datos["altura_base_m"]
            antes = datos["altura_guardada_m"]
            largo = Decimal(str(max((t.hasta_m for t in r.tramos), default=0)))
            if antes is None or nueva is None or Decimal(str(antes)).quantize(_MILIMETRO) == Decimal(str(nueva)).quantize(_MILIMETRO):
                sin_cambio += 1
                continue
            con_cambio.append(
                {
                    "trazo_id": trazo_id,
                    "altura_antes_m": Decimal(str(antes)),
                    "altura_despues_m": Decimal(str(nueva)),
                    "largo_m": largo.quantize(_MILIMETRO),
                    "m2_por_cara_antes": (largo * Decimal(str(antes))).quantize(_MILIMETRO),
                    "m2_por_cara_despues": (largo * Decimal(str(nueva))).quantize(_MILIMETRO),
                }
            )
        return {
            "nivel_id": nivel_id, "numero": nivel.numero, "etiqueta": nivel.etiqueta, "altura_m": nivel.altura_m, "con_cambio": con_cambio, "con_alto_a_mano": a_mano,
            "sin_cambio": sin_cambio,
        }

    async def actualizar_muros(self, nivel_id: UUID, *, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> dict[str, Any]:
        """La acción única: pone en los muros del nivel la altura que hoy tiene el nivel (por la cadena de siempre: losa dibujada, nivel, planta). No toca los que traen su alto a mano."""
        self._exigir_que_edita(rol.value)
        if self._aplicar is None:
            raise ErrorDeNivelDePisoATecho("Falta armar la actualización de muros.")
        previa = await self.muros_del_nivel(nivel_id)
        actualizados = 0
        async with self._uow:
            for m in previa["con_cambio"]:
                if await self._aplicar.reevaluar(m["trazo_id"], rol=rol, usuario_id=usuario_id, detectada_en=detectada_en, con_nivel=True):
                    actualizados += 1
            obra_id = await self._niveles.obra_del_nivel(nivel_id)
            if obra_id is not None and actualizados:
                await self._resincronizar(obra_id)
            await self._uow.commit()
        return {"nivel_id": nivel_id, "actualizados": actualizados, "con_alto_a_mano": previa["con_alto_a_mano"]}
