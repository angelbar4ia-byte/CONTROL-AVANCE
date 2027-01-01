"""Las salidas y los recorridos de la instalación hidrosanitaria de una zona de losa: puntos y líneas del plano, hidráulica y sanitaria separadas.

- **Salida** (`SAL-HID`, `SAL-SAN`): un punto del plano por aparato; toma del catálogo vigente su salida (IHD-01xxx / ISN-01xxx), su ranura en muro y su mueble, cada uno en la partida del
  árbol del espacio donde esté (la etapa y el nivel los pone la partida). Su cálculo no depende de la escala.
- **Recorrido** (`REC-HID`, `REC-SAN`): una línea del plano con diámetro; su largo sale de la línea con la escala **al calcular**. Solo cuenta el **exceso** sobre el tubo que ya trae cada
  salida conectada. Una salida se conecta a un solo recorrido (lo exige también la base): su tubo no se resta dos veces. Se paga con un concepto nuevo propuesto por ml (EJ-870…878).

Solo Control de obra escribe (la API y RLS). **Sin doble conteo**: un punto o una línea mide una sola instalación y cada una cae en **un** espacio. El cálculo vive en el dominio
(`instalacion_hidrosanitaria`); aquí solo se arma su entrada desde la base. No toca el catálogo ni usa las claves en revisión.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.autotrazo_de_instalaciones import (
    TrazoAutomaticoDeRecorridos,
)
from obractrl.application.casos_uso.cuantificar import TrazoNoEncontrado
from obractrl.application.casos_uso.dejar_de_contar import DejarDeContar
from obractrl.application.casos_uso.elementos_parametricos import (
    ElementoParametricoNoEncontrado,
)
from obractrl.application.casos_uso.lugares_de_obra import (
    LugaresDeLaObra,
    avisos_de_variante,
    lugares_para_las_variantes,
    regla_para_lo_calculado,
    variante_del_presupuesto,
)
from obractrl.application.casos_uso.matriz_de_losa import (
    CONSERVAR_ESPACIO,
    _largo_de_linea_m,
)
from obractrl.application.casos_uso.propuestas_de_losa import (
    GestionarPropuestasDeLosa,
)
from obractrl.application.casos_uso.zonas_de_losa import ZonaDeLosaNoEncontrada
from obractrl.application.lecturas_recordadas import recordando_lecturas
from obractrl.application.puertos.instalacion_hidrosanitaria_de_zona import (
    RepositorioInstalacionesHidrosanitariasDeZona,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajoConRetorno
from obractrl.application.puertos.zonas_de_losa import RepositorioZonasDeLosa
from obractrl.domain.cuantificacion import instalacion_hidrosanitaria
from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    aporte_de_zona,
    resolucion_aporta,
)
from obractrl.domain.cuantificacion.escala import sin_cantidad_por_falta_de_escala
from obractrl.domain.cuantificacion.espacios import resolver_matriz_por_espacio
from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacion,
)
from obractrl.domain.cuantificacion.partidas_de_obra import Partida
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["GestionarInstalacionesHidrosanitarias", "GestionarPropuestasDeInstalacion", "InstalacionNoEncontrada", "TomasDeInstalaciones"]


class InstalacionNoEncontrada(ElementoParametricoNoEncontrado):
    """La salida o el recorrido no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


def _numero(valor: Any) -> Any:
    return float(valor) if isinstance(valor, Decimal) else valor


class GestionarPropuestasDeInstalacion(GestionarPropuestasDeLosa):
    """Las propuestas de los conceptos nuevos por ml del recorrido (EJ-870…876): el mismo ciclo y la misma tabla que la losa (`propuesta_de_estructura`, 0131).

    `_d` es el módulo de dominio de la instalación (hidrosanitaria aquí; la de gas lo cambia): mismas funciones, otros aparatos y conceptos.
    """

    _d: Any = instalacion_hidrosanitaria
    _NOMBRE = "instalación hidrosanitaria"
    _RECORRIDOS = "REC-HID, REC-SAN"

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        if not self._d.elemento_de_instalacion(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de {self._NOMBRE} «{elemento_clave}» en la biblioteca.")
        return list(await self._flujo.del_elemento(elemento_clave))

    async def proponer_conceptos_de_recorrido(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Los conceptos nuevos por ml del recorrido (uno por diámetro; regla F7), con clave provisional, sin destajo ni precio. Idempotente."""
        if not self._d.es_recorrido(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"«{elemento_clave}» no es un recorrido de tubería de la biblioteca ({self._RECORRIDOS}).")
        servicio = self._d.servicio_de(elemento_clave)
        return await self.proponer([self._d.concepto_nuevo_de(servicio, d) for d in self._d.DIAMETROS[servicio]], usuario_id=usuario_id, rol=rol)


class GestionarInstalacionesHidrosanitarias(TrazoAutomaticoDeRecorridos):
    # El módulo de dominio de la instalación: la de gas hereda de esta clase y solo cambia el módulo y su repositorio (0155).
    _d: Any = instalacion_hidrosanitaria
    _NOMBRE = "instalación hidrosanitaria"
    _CLAVES = "SAL-HID, SAL-SAN, REC-HID, REC-SAN"

    def __init__(
        self,
        *,
        zonas: RepositorioZonasDeLosa,
        instalaciones: RepositorioInstalacionesHidrosanitariasDeZona,
        propuestas: GestionarPropuestasDeInstalacion,
        uow: UnidadDeTrabajoConRetorno,
        parametrico: Any | None = None,
        sincronizador: Any | None = None,
        origenes: Any | None = None,
        dejar_de_contar: DejarDeContar | None = None,
    ) -> None:
        # Cada salida cuenta una sola vez (D1): el trazo que se vuelve salida o recorrido deja de contar donde se guardó.
        self._dejar_de_contar = dejar_de_contar
        # Con el repositorio de orígenes (0175), la salida que se agrega trae su recorrido autotrazado.
        self._origenes = origenes
        # Con el sincronizador de tomas, una instalación que se agrega, cambia o quita rehace lo que paga en las partidas (0143).
        self._sincronizador = sincronizador
        # Con el repositorio del Paramétrico (0143), el cálculo dice en qué partida del árbol se mide lo de cada espacio.
        self._parametrico = parametrico
        self._zonas = zonas
        self._instalaciones = instalaciones
        self._propuestas = propuestas
        self._uow = uow

    async def _zona(self, zona_id: UUID) -> dict[str, Any]:
        z = await self._zonas.zona(zona_id)
        if z is None:
            raise ZonaDeLosaNoEncontrada(f"La zona de losa {zona_id} no existe o no está en tu alcance.")
        return z

    async def _escala(self, plano_id: UUID) -> tuple[float, bool, UUID]:
        plano = await self._zonas.plano(plano_id)
        if plano is None:
            raise ZonaDeLosaNoEncontrada(f"El plano {plano_id} no existe o no está en tu alcance.")
        definida = plano["escala_m_por_unidad"] is not None
        return (float(plano["escala_m_por_unidad"]) if definida else 1.0), definida, plano["obra_id"]

    async def _resincronizar(self, plano_id: UUID) -> None:
        if self._sincronizador is None:
            return
        _, _, obra_id = await self._escala(plano_id)
        await self._sincronizador.de_la_obra(obra_id)

    @staticmethod
    def _fila(f: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": f["id"], "zona_id": f["zona_id"], "elemento_clave": f["elemento_clave"], "trazo_id": f["trazo_id"], "aparato": f.get("aparato"), "variante": f.get("variante"),
            "con_ranura": f["con_ranura"], "con_mueble": f["con_mueble"], "diametro": f.get("diametro"), "servicio_de_agua": f.get("servicio_de_agua"),
            "subida_m": _numero(f.get("subida_m")) or 0.0, "espacio_id": f.get("espacio_id"), "salidas_conectadas": list(f.get("conectadas") or []),
            "trazado": f.get("trazado") or "manual",
        }

    def _maneja_salida(self, clave: str) -> bool:
        return bool(self._d.elemento_de_instalacion(clave)) and self._d.es_salida(clave)

    def _parametros_de_recorrido(self, clave: str, salida: dict[str, Any]) -> dict[str, Any]:
        """El diámetro del recorrido que sale con la salida: el del tubo que ya trae su APU, si es de los del catálogo; si no, el de omisión."""
        servicio = self._d.servicio_de(clave)
        diametro = next((t["diametro"] for t in self._tubos_de(salida) if t["diametro"] in self._d.DIAMETROS[servicio]), None)
        return {"diametro": diametro}

    def _tubos_de(self, salida: dict[str, Any]) -> Sequence[dict[str, Any]]:
        """Lo que trae la salida: la de un mueble ya lo dice (`tubos`); la suelta, su APU."""
        if "tubos" in salida:
            return salida["tubos"]  # type: ignore[no-any-return]
        tubos: list[dict[str, Any]] = self._d.tubo_de_salida(salida["elemento_clave"], aparato=salida["aparato"], variante=salida.get("variante"))
        return tubos

    async def _ajustar_diametro(self, salida: dict[str, Any], recorrido: dict[str, Any]) -> None:
        """Un recorrido automático no se queda con un tubo que sus salidas no traen: la sanitaria cambia de material con el aparato."""
        servicio = self._d.servicio_de(recorrido["elemento_clave"])
        suyos = self._tubos_de(salida)
        if self._d.diametro_que_toma(servicio, recorrido["diametro"], suyos) is None:
            return
        # Solo cuando la suya no trae ese material se leen las demás salidas que alimenta, sueltas y de muebles.
        otras: list[dict[str, Any]] = []
        for salida_id in recorrido["conectadas"]:
            s = await self._instalaciones.uno(salida_id)
            if s is not None:
                otras.extend(self._tubos_de(s))
        for m in (await self._traidos_por_muebles([recorrido])).get(str(recorrido["id"]), []):
            otras.extend(m.tubos)
        nuevo = self._d.diametro_que_toma(servicio, recorrido["diametro"], suyos, otras)
        if nuevo is not None:
            await self._instalaciones.fijar_diametro(recorrido["id"], nuevo)

    async def _una_fila(self, instalacion_id: UUID) -> dict[str, Any]:
        return await self._una(instalacion_id)

    async def instalaciones(self, zona_id: UUID) -> list[dict[str, Any]]:
        await self._zona(zona_id)
        return [self._fila(f) for f in await self._instalaciones.de_la_zona(zona_id)]

    def _variantes(self, elemento_clave: str, aparato: str | None) -> tuple[tuple[str, str], ...]:
        variantes: tuple[tuple[str, str], ...] = self._d.APARATOS.get(self._d.servicio_de(elemento_clave), {}).get(aparato or "", {}).get("variantes", ())
        return variantes

    async def _datos(
        self, zona: dict[str, Any], *, elemento_clave: str, trazo_id: UUID, espacio_id: UUID | None, propio: UUID | None = None, aparato: str | None = None,
        variante: str | None = None, con_ranura: bool | None = None, con_mueble: bool | None = None, diametro: str | None = None, servicio_de_agua: str | None = None,
        subida_m: float | None = None, salidas_conectadas: list[UUID] | None = None,
    ) -> dict[str, Any]:
        if not self._d.elemento_de_instalacion(elemento_clave):
            raise ErrorDeInstalacion(f"«{elemento_clave}» no es un elemento de la {self._NOMBRE} de la biblioteca ({self._CLAVES}).")
        escala, _, obra_id = await self._escala(zona["plano_id"])
        if espacio_id is not None and not await self._instalaciones.espacio_existe(obra_id, espacio_id):
            raise ErrorDeInstalacion("El espacio no existe en esta obra.")
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if trazo["hueco_de"] is not None:
            raise ErrorDeInstalacion("Un hueco no puede medir una salida ni un recorrido.")
        if trazo["plano_id"] != zona["plano_id"]:
            raise ErrorDeInstalacion("El trazo es de otro plano que la zona.")
        ya = await self._instalaciones.con_el_trazo(trazo_id)
        if ya is not None and ya != propio:
            raise ErrorDeInstalacion("Ese trazo ya mide otra salida o recorrido: se contaría dos veces.")
        conectadas = list(dict.fromkeys(salidas_conectadas or []))
        if self._d.es_salida(elemento_clave):
            if trazo["tipo"] != "POINT":
                raise ErrorDeInstalacion("La salida de un aparato se mide con un punto del plano (no una línea ni un polígono).")
            if conectadas:
                raise ErrorDeInstalacion("Solo un recorrido se conecta a salidas: la salida no lleva salidas conectadas.")
            if propio is None and variante is None:  # una salida nueva sin variante elegida toma la del presupuesto
                variante = await variante_del_presupuesto(self._parametrico, obra_id, zona["id"], self._variantes(elemento_clave, aparato), espacio_id=espacio_id)
            p = self._d.normalizar_salida(elemento_clave, aparato=aparato or "", variante=variante, con_ranura=con_ranura, con_mueble=con_mueble)
            datos = {**p, "diametro": None, "servicio_de_agua": None, "subida_m": 0.0}
        else:
            if trazo["tipo"] != "LINESTRING":
                raise ErrorDeInstalacion("El recorrido de tubería se mide con una línea del plano (no un punto ni un polígono).")
            if _largo_de_linea_m(trazo["geojson"], escala) < 0.001:
                raise ErrorDeInstalacion("La línea no tiene largo.")
            p = self._d.normalizar_recorrido(elemento_clave, diametro=diametro, servicio_de_agua=servicio_de_agua, subida_m=subida_m)
            datos = {"aparato": None, "variante": None, "con_ranura": True, "con_mueble": False, **p}
            await self._validar_conexiones(zona, elemento_clave, conectadas, propio)
        return {"elemento_clave": elemento_clave, "trazo_id": trazo_id, "espacio_id": espacio_id, "salidas_conectadas": conectadas, **datos}

    async def _validar_conexiones(self, zona: dict[str, Any], elemento_clave: str, conectadas: list[UUID], propio: UUID | None) -> None:
        for salida_id in conectadas:
            s = await self._instalaciones.uno(salida_id)
            if s is None or s["zona_id"] != zona["id"]:
                raise ErrorDeInstalacion("Una salida conectada no existe en esta zona.")
            if not self._d.es_salida(s["elemento_clave"]):
                raise ErrorDeInstalacion("Un recorrido solo se conecta con salidas de aparato.")
            if self._d.servicio_de(s["elemento_clave"]) != self._d.servicio_de(elemento_clave):
                raise ErrorDeInstalacion("El recorrido y la salida son de instalaciones distintas (hidráulica o sanitaria): se conectan por separado.")
            ocupada = await self._instalaciones.recorrido_de(salida_id)
            if ocupada is not None and ocupada != propio:
                raise ErrorDeInstalacion("Una salida ya está conectada a otro recorrido: su tubo se restaría dos veces.")

    async def agregar(self, zona_id: UUID, *, autor_id: UUID, autotrazar: bool = True, **campos: Any) -> dict[str, Any]:
        """Agrega una salida o un recorrido. Una salida con `autotrazar` (por omisión) trae su recorrido: sale con ella hacia el origen más cercano de su servicio en la hoja (0175)."""
        zona = await self._zona(zona_id)
        datos = await self._datos(zona, **campos)
        con_recorrido = autotrazar and self._origenes is not None and self._maneja_salida(datos["elemento_clave"])
        traza = None
        async with self._uow:
            nueva = await self._instalaciones.agregar(zona_id=zona_id, datos=datos, autor_id=autor_id)
            dejo = await self._dejan_de_contar(datos["trazo_id"])
            if self._d.es_recorrido(datos["elemento_clave"]):
                await self._instalaciones.conectar(nueva, datos["salidas_conectadas"])
            if con_recorrido:
                traza = await self._trazar_y_confirmar(nueva, zona["plano_id"], autor_id=autor_id)
            else:
                await self._resincronizar(zona["plano_id"])
                await self._uow.commit()
        fila = await self._una(nueva)
        fila["dejo_de_contar"] = dejo
        if traza is not None:
            fila["autotrazo"] = traza
        return fila

    async def _dejan_de_contar(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Dentro de la transacción del alta o del cambio y antes de rehacer las tomas, para que se haga una sola vez."""
        return [] if self._dejar_de_contar is None else await self._dejar_de_contar.del_trazo(trazo_id)

    async def _una(self, instalacion_id: UUID) -> dict[str, Any]:
        f = await self._instalaciones.uno(instalacion_id)
        if f is None:
            raise InstalacionNoEncontrada(f"La salida o el recorrido {instalacion_id} no existe o no está en tu alcance.")
        return self._fila(f)

    async def cambiar(self, instalacion_id: UUID, *, espacio_id: Any = CONSERVAR_ESPACIO, autotrazar: bool = True, autor_id: UUID | None = None, **campos: Any) -> dict[str, Any]:
        f = await self._instalaciones.uno(instalacion_id)
        if f is None:
            raise InstalacionNoEncontrada(f"La salida o el recorrido {instalacion_id} no existe o no está en tu alcance.")
        if espacio_id is CONSERVAR_ESPACIO:
            espacio_id = f.get("espacio_id")
        nueva_clave = campos.get("elemento_clave", f["elemento_clave"])
        if self._d.elemento_de_instalacion(nueva_clave) and self._d.es_salida(nueva_clave) != self._d.es_salida(f["elemento_clave"]):
            raise ErrorDeInstalacion("Una salida no se vuelve recorrido ni al revés: quítala y agrega la otra.")
        cambia_de_servicio = self._d.es_salida(f["elemento_clave"]) and self._d.elemento_de_instalacion(nueva_clave) and self._d.servicio_de(nueva_clave) != self._d.servicio_de(f["elemento_clave"])
        if cambia_de_servicio and await self._instalaciones.recorrido_de(instalacion_id) is not None:
            raise ErrorDeInstalacion("La salida está conectada a un recorrido: desconéctala antes de cambiarla de instalación.")
        zona = await self._zona(f["zona_id"])
        datos = await self._datos(zona, espacio_id=espacio_id, propio=instalacion_id, **campos)
        con_recorrido = autotrazar and autor_id is not None and self._origenes is not None and self._maneja_salida(datos["elemento_clave"])
        traza = None
        async with self._uow:
            await self._instalaciones.actualizar(instalacion_id, datos)
            # Solo si pasa a medir OTRO trazo: lo ya guardado conserva su cuenta hasta que alguien la quite («Dejar de contar ahí»).
            dejo = await self._dejan_de_contar(datos["trazo_id"]) if str(datos["trazo_id"]) != str(f["trazo_id"]) else []
            if self._d.es_recorrido(datos["elemento_clave"]):
                await self._instalaciones.conectar(instalacion_id, datos["salidas_conectadas"])
            if con_recorrido:
                traza = await self._trazar_y_confirmar(instalacion_id, zona["plano_id"], autor_id=autor_id)  # type: ignore[arg-type]
            else:
                await self._resincronizar(zona["plano_id"])
                await self._uow.commit()
        fila = await self._una(instalacion_id)
        fila["dejo_de_contar"] = dejo
        if traza is not None:
            fila["autotrazo"] = traza
        return fila

    async def quitar(self, instalacion_id: UUID) -> None:
        f = await self._instalaciones.uno(instalacion_id)
        if f is None:
            raise InstalacionNoEncontrada(f"La salida o el recorrido {instalacion_id} no existe o no está en tu alcance.")
        zona = await self._zona(f["zona_id"])
        async with self._uow:
            if self._origenes is not None:
                if self._maneja_salida(f["elemento_clave"]):
                    for r in await self._recorridos_que_se_van_con(instalacion_id):
                        await self._quitar_recorrido_automatico(r)
                elif f.get("trazado") == "auto":
                    await self._origenes.borrar_trazo(f["trazo_id"])
            await self._instalaciones.eliminar(instalacion_id)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()

    async def medido(self, zona_id: UUID) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """``(filas, lo calculado de cada una)`` de la zona: lo que mide cada salida y cada recorrido, sin conceptos propuestos ni partidas. Es la primera
        parte de `calculo`; las láminas la leen así."""
        zona = await self._zona(zona_id)
        escala, escala_definida, _ = await self._escala(zona["plano_id"])
        return await self._medir_filas(zona_id, escala, escala_definida)

    async def _medir_filas(self, zona_id: UUID, escala: float, escala_definida: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        filas = await self._instalaciones.de_la_zona(zona_id)
        por_id = {UUID(str(f["id"])): f for f in filas}
        de_muebles = await self._traidos_por_muebles(filas)
        calculados: list[dict[str, Any]] = []
        for f in filas:
            clave = f["elemento_clave"]
            espacio = str(f["espacio_id"]) if f.get("espacio_id") else None
            item: dict[str, Any] = {"id": f["id"], "elemento_clave": clave, "trazo_id": f["trazo_id"], "espacio_id": f.get("espacio_id"), "longitud_m": None, "error": None, "calculo": None}
            try:
                if self._d.es_salida(clave):
                    r = self._d.calcular_salida(
                        EntradaDeSalida(elemento_clave=clave, aparato=f["aparato"], variante=f.get("variante"), con_ranura=f["con_ranura"], con_mueble=f["con_mueble"], espacio_id=espacio)
                    )
                else:
                    largo = _largo_de_linea_m(f["geojson"], escala) if f.get("geojson") else 0.0
                    item["longitud_m"] = largo
                    conectadas = []
                    for sid in f.get("conectadas") or []:
                        s = por_id.get(UUID(str(sid)))
                        if s is None:
                            continue
                        conectadas.append(
                            Conectada(
                                salida_id=str(s["id"]), aparato=s["aparato"], variante=s.get("variante"),
                                concepto=(self._d.calcular_salida(EntradaDeSalida(s["elemento_clave"], s["aparato"], s.get("variante")))["salida"] or {}).get("clave"),
                                tubo=tuple(self._d.tubo_de_salida(s["elemento_clave"], aparato=s["aparato"], variante=s.get("variante"))),
                            )
                        )
                    conectadas.extend(
                        Conectada(salida_id=m.salida_id, aparato=m.aparato, variante=m.variante, concepto=m.concepto, tubo=m.tubos)
                        for m in de_muebles.get(str(f["id"]), [])
                    )
                    r = self._d.calcular_recorrido(
                        EntradaDeRecorrido(
                            elemento_clave=clave, largo_m=largo, diametro=f["diametro"], servicio_de_agua=f.get("servicio_de_agua"), subida_m=_numero(f["subida_m"]),
                            conectadas=tuple(conectadas), espacio_id=espacio,
                        )
                    )
                    if not escala_definida:
                        sin_cantidad_por_falta_de_escala(r)
                        r["advertencias"].insert(0, "El plano no tiene escala calibrada: el recorrido no tiene cantidad y no se escribe en ninguna partida.")
            except ErrorDeInstalacion as e:
                item["error"] = str(e)
                calculados.append(item)
                continue
            item["calculo"] = r
            calculados.append(item)
        return filas, calculados

    async def calculo(self, zona_id: UUID) -> dict[str, Any]:
        """Las salidas y recorridos de la zona con la longitud de sus líneas, lo que resta cada recorrido, el estado de sus conceptos y lo que paga cada espacio. Una instalación con un dato
        que no vale se devuelve con su `error` y sin cálculo."""
        zona = await self._zona(zona_id)
        escala, escala_definida, obra_id = await self._escala(zona["plano_id"])
        filas, calculados = await self._medir_filas(zona_id, escala, escala_definida)
        # La propuesta de cada concepto se lee una vez, no una por salida o recorrido.
        propuestas: dict[str, Any] = {}
        for item in calculados:
            for c in (item["calculo"] or {}).get("conceptos", []):
                clave_del_concepto = c["concepto"]["clave"]
                if c["concepto"]["provisional"] and clave_del_concepto not in propuestas:
                    propuestas[clave_del_concepto] = await self._propuestas.estado_de(clave_del_concepto)
                c["propuesta"] = propuestas.get(clave_del_concepto) if c["concepto"]["provisional"] else None
        validas = [c["calculo"] for c in calculados if c["calculo"] is not None]
        guardadas = [
            (f["variante"], self._variantes(f["elemento_clave"], f["aparato"]), f.get("espacio_id")) for f in filas if self._d.es_salida(f["elemento_clave"]) and f.get("variante")
        ]
        lugares = await lugares_para_las_variantes(self._parametrico, obra_id, guardadas)
        por_espacio = await self._por_espacio(obra_id, zona_id, _juntar_por_espacio(validas), lugares)
        return {
            "zona": {"id": zona["id"], "plano_id": zona["plano_id"], "nombre": zona["nombre"], "nivel": zona["nivel"], "cota_piso_m": float(zona["cota_piso_m"])},
            "escala_definida": escala_definida,
            "instalaciones": calculados,
            "totales": _totales(validas),
            "por_espacio": por_espacio,
            "advertencias": [f"Una instalación no se puede calcular: {c['error']}" for c in calculados if c["error"]]
            + await avisos_de_variante(self._parametrico, lugares, zona_id, guardadas),
        }

    async def _por_espacio(
        self, obra_id: UUID, zona_id: UUID, grupos: list[dict[str, Any]], lugares: LugaresDeLaObra | None = None
    ) -> list[dict[str, Any]]:
        nombres: dict[UUID, str] = {}
        partidas: list[Partida] = []
        concepto_id_de: dict[str, UUID] = {}
        if self._parametrico is not None:
            nombres = {UUID(str(e["id"])): e["nombre"] for e in (await self._parametrico.capas(obra_id)).get("espacios", [])}
            partidas = [
                Partida(
                    id=f["id"], concepto_id=f["concepto_id"], nivel_id=f["nivel_id"], etapa_id=f["etapa_id"], nombre=f["nombre"],
                    orden=f["orden"], espacio_id=f.get("espacio_id"),
                )
                for f in await self._parametrico.partidas(obra_id)
            ]
            for clave in sorted({c["concepto"]["clave"] for g in grupos for c in g["conceptos"]}):
                concepto = await self._parametrico.concepto_por_clave(clave)
                if concepto is not None:
                    concepto_id_de[clave] = UUID(str(concepto["id"]))
        regla = await regla_para_lo_calculado(self._parametrico, obra_id, zona_id, grupos, lugares=lugares)
        return resolver_matriz_por_espacio(grupos, partidas=partidas, concepto_id_de=concepto_id_de, nombres=nombres, regla=regla)

    async def proponer_conceptos(self, zona_id: UUID, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Propone los conceptos nuevos por ml de los diámetros que los recorridos de la zona usan. Idempotente: lo ya propuesto o autorizado se omite."""
        await self._zona(zona_id)
        usados = {(self._d.servicio_de(f["elemento_clave"]), f["diametro"]) for f in await self._instalaciones.de_la_zona(zona_id) if self._d.es_recorrido(f["elemento_clave"])}
        if not usados:
            return {"creadas": [], "omitidas": []}
        return await self._propuestas.proponer([self._d.concepto_nuevo_de(s, d) for s, d in sorted(usados)], usuario_id=usuario_id, rol=rol)


def _juntar_por_espacio(calculados: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un grupo por espacio con las cantidades sumadas por concepto; cada salida y cada recorrido cae en un solo espacio, así que la suma de los grupos es la de las instalaciones."""
    grupos: dict[str | None, dict[str, Any]] = {}
    for r in calculados:
        propuestas = {x["concepto"]["clave"]: x.get("propuesta") for x in r["conceptos"]}
        for g in r["por_espacio"]:
            suyo = grupos.setdefault(g["espacio_id"], {"espacio_id": g["espacio_id"], "conceptos": {}})
            for c in g["conceptos"]:
                clave = c["concepto"]["clave"]
                previo = suyo["conceptos"].get(clave)
                if previo is None:
                    suyo["conceptos"][clave] = {**c, "propuesta": propuestas.get(clave)}
                else:
                    previo["cantidad"] += c["cantidad"]
    orden = sorted(grupos, key=lambda e: (e is not None, str(e)))
    return [{**grupos[e], "conceptos": list(grupos[e]["conceptos"].values())} for e in orden]


def _totales(calculados: list[dict[str, Any]]) -> dict[str, Any]:
    conceptos: dict[str, dict[str, Any]] = {}
    for r in calculados:
        for c in r["conceptos"]:
            clave = c["concepto"]["clave"]
            previo = conceptos.get(clave)
            if previo is None:
                conceptos[clave] = {"concepto": c["concepto"], "unidad": c["unidad"], "cantidad": c["cantidad"], "propuesta": c.get("propuesta")}
            else:
                previo["cantidad"] += c["cantidad"]
    recorridos = [r for r in calculados if r["forma"] == "recorrido"]
    return {
        "salidas": sum(1 for r in calculados if r["forma"] == "salida"),
        "recorridos": len(recorridos),
        "medido_m": sum(r["medido_m"] for r in recorridos),
        "resta_m": sum(r["resta_m"] for r in recorridos),
        "exceso_m": sum(r["exceso_m"] for r in recorridos),
        "conceptos": list(conceptos.values()),
    }


class TomasDeInstalaciones:
    """Lo que paga cada espacio de una zona (salidas, ranuras, muebles y exceso de recorrido), escrito en la partida del árbol donde se mide (0143, 0153).

    Igual que `TomasDeCimientos`, con una diferencia: las salidas no dependen de la escala y sí se escriben sin ella; el recorrido, que sale del largo de una línea, no.
    Solo cuenta lo asignado a un espacio, con concepto en el catálogo y partida en el árbol (un concepto propuesto no cuenta hasta autorizarse).
    """

    def __init__(self, *, zonas: Any, instalaciones: Any) -> None:
        self._zonas = zonas
        self._instalaciones = instalaciones

    async def aportes_de_la_obra(self, obra_id: UUID) -> list[Aporte]:
        salida: list[Aporte] = []
        calculos: list[tuple[dict[str, Any], dict[str, Any]]] = []
        with recordando_lecturas(self._instalaciones):
            for zona in await self._zonas.zonas_de_la_obra(obra_id):
                try:
                    calculos.append((zona, await self._instalaciones.calculo(UUID(str(zona["id"])))))
                except ErrorDeCuantificacion:
                    continue
        for zona, r in calculos:
            for grupo in r["por_espacio"]:
                for c in grupo["conceptos"]:
                    if c["parte"] == "recorrido" and not r.get("escala_definida"):
                        continue
                    res = c["resolucion"]
                    if resolucion_aporta(res, zona.get("nivel_id")):
                        salida.append(aporte_de_zona(zona_id=UUID(str(zona["id"])), espacio_id=grupo.get("espacio_id"), resolucion=res, cantidad=c["cantidad"], unidad=c["unidad"], nivel_id=zona.get("nivel_id")))
        return salida
