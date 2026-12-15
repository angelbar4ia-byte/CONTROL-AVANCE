"""El flujo único de conceptos nuevos (reordenamiento del Cuantificador, fase 1.4; modelo D-659 §9 y §16).

Hay UN solo camino para que un concepto nuevo entre al catálogo, y este es su caso de uso:

1. **El Cuantificador propone** (`proponer`): cada familia de elementos (losa, estructura, bastón, sillar, tabique, instalaciones…) calcula QUÉ concepto
   pide y se lo entrega a este caso de uso, que es el único que escribe `propuesta_de_estructura`. La propuesta nace siempre **pendiente**, con la clave
   provisional con que el código del elemento se refiere al concepto y el capítulo del catálogo que se sugiere.
2. **Control de obra revisa en la bandeja** (`bandeja`) y **autoriza o rechaza** (`autorizar`, `rechazar`); solo Control de obra decide (lo exige el caso de
   uso y también la base: RLS).
3. **Al autorizar, Control de obra da el concepto de alta en el catálogo** con su **clave definitiva**: la siguiente libre del prefijo del capítulo
   (EST, BAP, ALB…), nunca EJ. Sin precio ni destajo: Costos los define. La clave provisional queda como alias del concepto dado de alta, y las filas
   «propuestas» de los elementos que la citan se enlazan al concepto nuevo.

Todo es atómico. Proponer serializa por clave provisional (`pg_advisory_xact_lock`: N peticiones simultáneas de la misma clave dejan UNA propuesta) y
autorizar serializa por propuesta y por capítulo (N autorizaciones simultáneas del mismo capítulo reciben claves distintas y consecutivas).
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID, uuid4

from obractrl.application.casos_uso.elementos_parametricos import (
    ElementoParametricoNoEncontrado,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.autorizacion_de_elementos import (
    validar_que_autoriza,
    validar_que_propone,
)
from obractrl.domain.cuantificacion.conceptos_nuevos import (
    ErrorDeConceptoNuevo,
    capitulos_disponibles,
    normalizar_clave_provisional,
    normalizar_prefijo,
    prefijo_sugerido,
    siguiente_clave,
    validar_propuesta,
)
from obractrl.domain.cuantificacion.correcciones_de_catalogo import numero_de_version
from obractrl.domain.cuantificacion.elementos_parametricos import (
    ErrorDeElementoParametrico,
)

__all__ = ["FlujoDeConceptosNuevos"]

_log = logging.getLogger(__name__)

ESTADOS_DE_LA_BANDEJA = ("pendiente", "autorizada", "rechazada")


class FlujoDeConceptosNuevos:
    def __init__(
        self,
        *,
        propuestas: Any,
        uow: UnidadDeTrabajo,
        conceptos: Any = None,
        unidades: Any = None,
        elementos: Any = None,
        sincronizador: Any = None,
    ) -> None:
        self._propuestas = propuestas
        self._uow = uow
        self._conceptos = conceptos
        self._unidades = unidades
        self._elementos = elementos
        self._sincronizador = sincronizador

    # -- Proponer ------------------------------------------------------------------------------------------------------------------

    async def proponer(
        self,
        propuestas: list[dict[str, Any]],
        *,
        usuario_id: UUID,
        rol: str,
        confirmar: bool = True,
        compartida_entre_elementos: bool = False,
        quien_propone: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        """Registra las propuestas que aún no están propuestas ni autorizadas (idempotente, atómico). Una clave provisional que ya está propuesta para
        OTRO elemento se rechaza (dos elementos no pueden compartir una clave provisional del código), salvo que quien propone la comparta a propósito
        (`compartida_entre_elementos`: las filas de concepto de los elementos, donde varios elementos pagan el mismo concepto). Siempre quedan pendientes:
        decidirlas es de Control de obra. Con `confirmar=False` no cierra la transacción: quien la abrió escribe más y la confirma él (todo o nada)."""
        if quien_propone is None:
            validar_que_propone(rol)
        elif rol not in quien_propone:
            raise ErrorDeConceptoNuevo(f"Solo {', '.join(quien_propone)} piden un concepto nuevo.")
        for p in propuestas:
            validar_propuesta(p)
        creadas: list[UUID] = []
        omitidas: list[str] = []
        async with self._uow:
            for p in propuestas:
                clave = p["concepto_clave"]
                await self._propuestas.bloquear_concepto(clave)
                vigentes = [v for v in await self._propuestas.vigentes_del_concepto(clave) if v["clase"] == p["clase"]]
                if p["clase"] == "concepto_nuevo" and not compartida_entre_elementos:
                    ajenas = [v for v in vigentes if v["elemento_clave"] != p["elemento_clave"]]
                    if ajenas:
                        raise ErrorDeConceptoNuevo(
                            f"La clave provisional {clave} ya está propuesta para {ajenas[0]['elemento_clave']}: no puede ser también de {p['elemento_clave']}."
                        )
                if vigentes:
                    omitidas.append(clave)
                    continue
                sugerido = prefijo_sugerido(clave, elemento_clave=p["elemento_clave"]) if p["clase"] == "concepto_nuevo" else None
                prefijo = p.get("prefijo") or sugerido
                creadas.append(
                    await self._propuestas.registrar(
                        elemento_clave=p["elemento_clave"], concepto_clave=clave, clase=p["clase"], resumen=p["resumen"], detalle=p["detalle"],
                        propuso_id=usuario_id, propuso_rol=rol, prefijo=normalizar_prefijo(prefijo) if prefijo else None,
                    )
                )
            if confirmar:
                await self._uow.commit()
        return {"creadas": creadas, "omitidas": omitidas}

    async def proponer_nuevo(
        self,
        *,
        descripcion: str,
        unidad: str,
        usuario_id: UUID,
        rol: str,
        elemento_clave: str | None = None,
        clave_provisional: str | None = None,
        prefijo: str | None = None,
        familia_id: UUID | None = None,
        familia: str | None = None,
        quien_propone: tuple[str, ...] | None = None,
        confirmar: bool = True,
    ) -> dict[str, Any]:
        """Proponer a mano un concepto que el catálogo no trae (desde el Cuantificador, sin pasar por la calculadora de una familia). Sin clave
        provisional se le da una propia. Es el mismo camino: queda pendiente en la bandeja de Control de obra."""
        limpia = " ".join(descripcion.split())
        clave = normalizar_clave_provisional(clave_provisional) if clave_provisional else f"NUEVO-{uuid4().hex[:8].upper()}"
        return await self.proponer(
            [
                {
                    "elemento_clave": (elemento_clave or "").strip() or "CATALOGO",
                    "concepto_clave": clave,
                    "clase": "concepto_nuevo",
                    "resumen": f"Concepto nuevo {clave} (clave provisional): {limpia}, por {unidad}{f', familia {familia}' if familia else ''}, sin precio ni destajo",
                    "detalle": {
                        "descripcion": limpia, "unidad": unidad.strip(), "clave_provisional": True,
                        **({"familia_id": str(familia_id), "familia": familia} if familia_id else {}),
                    },
                    "prefijo": prefijo,
                }
            ],
            usuario_id=usuario_id, rol=rol, quien_propone=quien_propone, confirmar=confirmar,
        )

    # -- Lo que se ve --------------------------------------------------------------------------------------------------------------

    async def del_elemento(self, elemento_clave: str) -> list[dict[str, Any]]:
        return list(await self._propuestas.del_elemento(elemento_clave))

    async def vigentes_del_concepto(self, concepto_clave: str) -> list[dict[str, Any]]:
        """Las propuestas pendientes o autorizadas de un concepto."""
        return list(await self._propuestas.vigentes_del_concepto(concepto_clave))

    async def estado_de(self, concepto_clave: str) -> dict[str, Any] | None:
        """La propuesta vigente (pendiente o autorizada) de un concepto nuevo: `{id, estado, version, elemento_clave, clave_definitiva}`, o `None` si
        nadie lo ha propuesto."""
        vigentes = [v for v in await self._propuestas.vigentes_del_concepto(concepto_clave) if v["clase"] == "concepto_nuevo"]
        if not vigentes:
            return None
        v = sorted(vigentes, key=lambda x: (x["estado"] != "autorizada", x["propuesto_en"]))[0]
        return {
            "id": v["id"], "estado": v["estado"], "version": v["version"], "elemento_clave": v["elemento_clave"],
            "clave_definitiva": v.get("clave_definitiva"),
        }

    async def bandeja(self, estado: str | None = "pendiente") -> list[dict[str, Any]]:
        """La bandeja de autorización de Control de obra: lo pendiente (y, con `estado=None`, también lo ya decidido)."""
        if estado is not None and estado not in ESTADOS_DE_LA_BANDEJA:
            raise ErrorDeConceptoNuevo(f"El estado de la bandeja es uno de: {', '.join(ESTADOS_DE_LA_BANDEJA)}.")
        return list(await self._propuestas.bandeja(estado))

    async def capitulos(self) -> list[dict[str, Any]]:
        """Los capítulos del catálogo donde se puede dar de alta un concepto, cada uno con la clave que recibiría el siguiente."""
        return capitulos_disponibles(await self._propuestas.claves_del_catalogo())

    # -- Decidir -------------------------------------------------------------------------------------------------------------------

    async def _pendiente(self, propuesta_id: UUID) -> dict[str, Any]:
        p = await self._propuestas.obtener(propuesta_id)
        if p is None:
            raise ElementoParametricoNoEncontrado(f"La propuesta {propuesta_id} no existe o está fuera de tu alcance.")
        if p["estado"] != "pendiente":
            raise ErrorDeElementoParametrico("Esta propuesta ya fue decidida.")
        return p  # type: ignore[no-any-return]

    async def autorizar(
        self, propuesta_id: UUID, *, usuario_id: UUID, rol: str, prefijo: str | None = None, rehacer_tomas: bool = True
    ) -> dict[str, Any]:
        """Control de obra autoriza. Una versión de concepto crea la versión siguiente; un concepto nuevo se da de alta en el catálogo con su clave
        definitiva (la siguiente libre del prefijo de su capítulo) y devuelve `{version, clave_definitiva, concepto_id}`."""
        validar_que_autoriza(rol)
        previa = await self._pendiente(propuesta_id)
        elegido = normalizar_prefijo(prefijo) if prefijo else None
        resultado: dict[str, Any]
        async with self._uow:
            # Dos autorizaciones de la misma propuesta (o de la misma clave provisional) esperan aquí; la segunda ya ve lo que la primera confirmó.
            await self._propuestas.bloquear_concepto(previa["concepto_clave"])
            p = await self._pendiente(propuesta_id)
            if p["clase"] == "version_de_concepto":
                numero = numero_de_version(p["clase"], await self._propuestas.autorizadas(p["concepto_clave"], p["clase"]))
                await self._propuestas.decidir(propuesta_id, estado="autorizada", version=numero, decidio_id=usuario_id, decidio_rol=rol)
                resultado = {"version": numero, "clave_definitiva": None, "concepto_id": None}
            else:
                resultado = await self._dar_de_alta(p, usuario_id=usuario_id, rol=rol, prefijo=elegido)
            await self._uow.commit()
        if rehacer_tomas:
            await self.rehacer_las_tomas(resultado)
        return resultado

    async def _dar_de_alta(self, p: dict[str, Any], *, usuario_id: UUID, rol: str, prefijo: str | None) -> dict[str, Any]:
        if self._conceptos is None or self._unidades is None:
            raise ErrorDeConceptoNuevo("Este caso de uso no puede dar de alta conceptos en el catálogo.")
        capitulo = prefijo or (normalizar_prefijo(p["prefijo"]) if p.get("prefijo") else None)
        if capitulo is None:
            raise ErrorDeConceptoNuevo(f"Elige el capítulo del catálogo donde se da de alta {p['concepto_clave']} (EST, BAP, ALB…).")
        detalle = dict(p.get("detalle") or {})
        descripcion = " ".join(str(detalle.get("descripcion") or "").split())
        unidad = await self._unidades.unidad_id(str(detalle.get("unidad") or ""))
        if not descripcion or unidad is None:
            raise ErrorDeConceptoNuevo(f"La unidad «{detalle.get('unidad')}» de {p['concepto_clave']} no existe en el catálogo de unidades.")
        if not await self._propuestas.claves_del_catalogo(capitulo):
            raise ErrorDeConceptoNuevo(
                f"El capítulo {capitulo} no existe en el catálogo: elige uno de los que ya trae (un prefijo nuevo se da de alta primero en el catálogo)."
            )
        # Dos autorizaciones del mismo capítulo a la vez no se llevan la misma clave: la segunda espera el candado y lee el catálogo ya con la primera.
        await self._propuestas.bloquear_prefijo(capitulo)
        definitiva = siguiente_clave(capitulo, await self._propuestas.claves_del_catalogo(capitulo))
        concepto_id = await self._conceptos.crear(
            {"tipo": "concepto", "clave": definitiva, "descripcion": descripcion, "unidad_id": unidad, "familia_id": detalle.get("familia_id")}
        )
        # Las partidas que se midieron con la clave provisional toman el concepto recién dado de alta (D-659: la medición queda ligada a la solicitud).
        await self._propuestas.enlazar_actividades(p["id"], concepto_id)
        if self._elementos is not None:
            await self._elementos.enlazar_filas_propuestas(p["concepto_clave"], concepto_id)
        numero = numero_de_version(p["clase"], await self._propuestas.autorizadas(p["concepto_clave"], p["clase"]))
        await self._propuestas.decidir(
            p["id"], estado="autorizada", version=numero, decidio_id=usuario_id, decidio_rol=rol,
            prefijo=capitulo, clave_definitiva=definitiva, concepto_id=concepto_id,
        )
        return {"version": numero, "clave_definitiva": definitiva, "concepto_id": concepto_id}

    async def rehacer_las_tomas(self, resultado: dict[str, Any]) -> None:
        """Un concepto recién dado de alta empieza a contar donde antes «no contaba» (regla F7): se rehacen las tomas de las obras. Es idempotente; si
        falla no deshace la autorización (que ya está confirmada): la siguiente escritura del Cuantificador las rehace. Recorre las obras con algo que medir, así que la API
        lo pide en segundo plano (`rehacer_tomas=False` al autorizar) para no hacer esperar a quien autoriza."""
        if resultado.get("concepto_id") is None or self._sincronizador is None:
            return
        try:
            async with self._uow:
                for obra_id in await self._propuestas.obras_de_la_organizacion():
                    await self._sincronizador.de_la_obra(obra_id)
                await self._uow.commit()
        except Exception:
            _log.exception("No se pudieron rehacer las tomas tras dar de alta un concepto nuevo")

    async def rechazar(self, propuesta_id: UUID, *, usuario_id: UUID, rol: str, motivo: str | None) -> None:
        validar_que_autoriza(rol)
        previa = await self._pendiente(propuesta_id)
        limpio = " ".join((motivo or "").split())[:300] or None
        async with self._uow:
            await self._propuestas.bloquear_concepto(previa["concepto_clave"])
            p = await self._pendiente(propuesta_id)
            await self._propuestas.decidir(
                propuesta_id, estado="rechazada", version=None, decidio_id=usuario_id, decidio_rol=rol, motivo=limpio
            )
            if p["clase"] == "concepto_nuevo" and self._elementos is not None:
                await self._elementos.quitar_filas_propuestas(p["concepto_clave"])
            await self._uow.commit()

