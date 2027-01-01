"""Las salidas y los recorridos de la instalación eléctrica de una zona de losa: puntos y líneas del plano.

- **Salida** (`SAL-ELE`): un punto del plano por contacto, apagador, luminaria, TV, acometida o centro de carga; toma del catálogo vigente su salida con ducto (IEC-01xxx), su ranura en
  muro (IEC-02xxx), su cableado (IEC-10xxx) y su mecanismo (placa, tapa o luminaria), cada uno en la partida del árbol del espacio donde esté (la etapa y el nivel los pone la partida). Su
  cálculo no depende de la escala.
- **Recorrido** (`REC-DUC` de ducto, `REC-CAB` de cableado): una línea del plano con tipo y diámetro o con calibre; su largo sale de la línea con la escala **al calcular**. Solo cuenta el
  **exceso** sobre el ducto o el cable que ya trae cada salida conectada. Una salida se conecta a un recorrido de ducto y a uno de cableado como máximo (lo exige también la base): su
  ducto o su cable no se resta dos veces. Se paga con un concepto nuevo propuesto por ml (EJ-890…898).

**Precedencia de campo (D-387/D-388)**: la ranura eléctrica en muro va antes de la cadena de cerramiento. El cálculo avisa, con los datos que ya hay (la etapa de la partida de la ranura
y la de la cadena en el mismo nivel y espacio), cuando la cadena está en una etapa anterior; no hay programa ni CPM aquí.

Las salidas, los recorridos a mano y los ajustes son de Control de obra; el recorrido automático que sale con un mueble lo escribe quien lo pone (API y RLS). **Sin doble conteo**: un punto o una línea mide una sola instalación y cada una cae en **un** espacio. El cálculo vive en el dominio
(`instalacion_electrica`); aquí solo se arma su entrada desde la base. No toca el catálogo ni usa las claves en revisión.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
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
from obractrl.application.casos_uso.instalacion_hidrosanitaria_de_zona import (
    InstalacionNoEncontrada,
    _juntar_por_espacio,
    _numero,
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
from obractrl.application.puertos.instalacion_electrica_de_zona import (
    RepositorioInstalacionesElectricasDeZona,
)
from obractrl.application.puertos.repositorios import UnidadDeTrabajoConRetorno
from obractrl.application.puertos.zonas_de_losa import RepositorioZonasDeLosa
from obractrl.domain.cuantificacion import instalacion_electrica as ele
from obractrl.domain.cuantificacion.circuitos_electricos import (
    lleva_recorrido_por_muros,
)
from obractrl.domain.cuantificacion.escala import sin_cantidad_por_falta_de_escala
from obractrl.domain.cuantificacion.espacios import resolver_matriz_por_espacio
from obractrl.domain.cuantificacion.instalacion_electrica import (
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacionElectrica,
)
from obractrl.domain.cuantificacion.partidas_de_obra import Partida

__all__ = ["GestionarInstalacionesElectricas", "GestionarPropuestasDeInstalacionElectrica"]


def _variantes(aparato: str | None) -> tuple[tuple[str, str], ...]:
    variantes: tuple[tuple[str, str], ...] = ele.APARATOS.get(aparato or "", {}).get("variantes", ())
    return variantes


class GestionarPropuestasDeInstalacionElectrica(GestionarPropuestasDeLosa):
    """Las propuestas de los conceptos nuevos por ml del recorrido (EJ-890…898): el mismo ciclo y la misma tabla que la losa (`propuesta_de_estructura`, 0131)."""

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        if not ele.elemento_electrico(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de instalación eléctrica «{elemento_clave}» en la biblioteca.")
        return list(await self._flujo.del_elemento(elemento_clave))

    async def proponer_conceptos_de_recorrido(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Los conceptos nuevos por ml del recorrido (uno por tipo y diámetro, o por calibre; regla F7), con clave provisional, sin destajo ni precio. Idempotente."""
        if not ele.es_recorrido(elemento_clave):
            raise ElementoParametricoNoEncontrado(f"«{elemento_clave}» no es un recorrido eléctrico de la biblioteca (REC-DUC, REC-CAB).")
        return await self.proponer(_conceptos_de(elemento_clave), usuario_id=usuario_id, rol=rol)


def _conceptos_de(elemento_clave: str, usados: set[tuple[str | None, str | None, str | None]] | None = None) -> list[dict[str, Any]]:
    """Las propuestas de concepto nuevo del recorrido: todas las del elemento o solo las de lo `usados` (tipo de ducto, diámetro, calibre)."""
    todas: list[tuple[str | None, str | None, str | None]]
    if ele.familia_de(elemento_clave) == "ducto":
        todas = [(t, d, None) for t, ds in ele.TIPOS_DE_DUCTO.items() for d in ds]
    else:
        todas = [(None, None, c) for c in ele.CALIBRES]
    return [
        ele.concepto_nuevo_de(elemento_clave, tipo_de_ducto=t, diametro=d, calibre=c) for t, d, c in todas if usados is None or (t, d, c) in usados
    ]


class GestionarInstalacionesElectricas(TrazoAutomaticoDeRecorridos):
    def __init__(
        self,
        *,
        zonas: RepositorioZonasDeLosa,
        instalaciones: RepositorioInstalacionesElectricasDeZona,
        propuestas: GestionarPropuestasDeInstalacionElectrica,
        uow: UnidadDeTrabajoConRetorno,
        parametrico: Any | None = None,
        sincronizador: Any | None = None,
        origenes: Any | None = None,
        dejar_de_contar: DejarDeContar | None = None,
    ) -> None:
        self._repartos_leidos: dict[UUID, dict[str, EntradaDeRecorrido]] | None = None
        # Cada salida cuenta una sola vez (D1): el trazo que se vuelve salida o recorrido deja de contar donde se guardó.
        self._dejar_de_contar = dejar_de_contar
        # Con el repositorio de orígenes (0175), la salida que se agrega trae su ducto y su cableado autotrazados.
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
            "tipo": f.get("tipo"), "con_ranura": f["con_ranura"], "con_cableado": f["con_cableado"], "con_mecanismo": f["con_mecanismo"], "tipo_de_ducto": f.get("tipo_de_ducto"),
            "diametro": f.get("diametro"), "calibre": f.get("calibre"), "conductores": f.get("conductores"), "subida_m": _numero(f.get("subida_m")) or 0.0,
            "espacio_id": f.get("espacio_id"), "salidas_conectadas": list(f.get("conectadas") or []),
            "trazado": f.get("trazado") or "manual",
        }

    def por_circuitos(self, salida: dict[str, Any]) -> bool:
        return self.armador is not None and not lleva_recorrido_por_muros(salida["aparato"])

    async def _trazar_de_la_salida(self, s: dict[str, Any], *, autor_id: UUID, horizontal_primero: bool | None = None, forzar: bool = False) -> dict[str, Any]:
        """La eléctrica no traza salida por salida: arma la hoja entera y dice qué quedó de esta. «Volver a trazar» (`forzar`) la vuelve automática y `horizontal_primero` (cualquier valor)
        pasa su arco al otro lado."""
        if self._origenes is None or self.armador is None or not self.por_circuitos(s):
            return await super()._trazar_de_la_salida(s, autor_id=autor_id, horizontal_primero=horizontal_primero, forzar=forzar)
        zona = await self._zona(s["zona_id"])
        salida_id = str(s["id"])
        armado = await self.armador.armar(
            zona["plano_id"], autor_id=autor_id, forzar={salida_id} if forzar else (), voltear={salida_id} if horizontal_primero is not None else ()
        )
        return {
            "recorridos": armado.recorridos.get(salida_id, []), "aviso": armado.aviso_de(salida_id), "ruteo": None, "hoja_base_id": None,
            "circuito": armado.circuito_de(salida_id),
        }

    def _maneja_salida(self, clave: str) -> bool:
        return bool(ele.elemento_electrico(clave)) and ele.es_salida(clave)

    def _parametros_de_recorrido(self, clave: str, salida: dict[str, Any]) -> dict[str, Any]:
        """El tipo y diámetro del ducto, o el calibre del cable, del recorrido que sale con la salida: los que ya trae su APU (el ducto más largo; el calibre con más conductor)."""
        tubos = salida["tubos"] if "tubos" in salida else ele.tubo_de_salida(
            salida["aparato"], variante=salida.get("variante"), tipo=salida.get("tipo"), con_cableado=salida["con_cableado"], con_mecanismo=salida["con_mecanismo"]
        )
        if ele.familia_de(clave) == "ducto":
            return ele.ducto_de_los_tubos(tubos)
        por_calibre: dict[str, float] = {}
        for t in tubos:
            if t["material"] == "cable" and t["diametro"] in ele.CALIBRES:
                por_calibre[t["diametro"]] = por_calibre.get(t["diametro"], 0.0) + t["metros"]
        return {"calibre": max(por_calibre, key=lambda c: por_calibre[c])} if por_calibre else {}

    async def _una_fila(self, instalacion_id: UUID) -> dict[str, Any]:
        return await self._una(instalacion_id)

    async def instalaciones(self, zona_id: UUID) -> list[dict[str, Any]]:
        await self._zona(zona_id)
        return [self._fila(f) for f in await self._instalaciones.de_la_zona(zona_id)]

    async def _datos(
        self, zona: dict[str, Any], *, elemento_clave: str, trazo_id: UUID, espacio_id: UUID | None, propio: UUID | None = None, aparato: str | None = None,
        variante: str | None = None, tipo: str | None = None, con_ranura: bool | None = None, con_cableado: bool | None = None, con_mecanismo: bool | None = None,
        tipo_de_ducto: str | None = None, diametro: str | None = None, calibre: str | None = None, conductores: int | None = None, subida_m: float | None = None,
        salidas_conectadas: list[UUID] | None = None,
    ) -> dict[str, Any]:
        if not ele.elemento_electrico(elemento_clave):
            raise ErrorDeInstalacionElectrica(f"«{elemento_clave}» no es un elemento de la instalación eléctrica de la biblioteca (SAL-ELE, REC-DUC, REC-CAB).")
        escala, _, obra_id = await self._escala(zona["plano_id"])
        if espacio_id is not None and not await self._instalaciones.espacio_existe(obra_id, espacio_id):
            raise ErrorDeInstalacionElectrica("El espacio no existe en esta obra.")
        trazo = await self._zonas.trazo(trazo_id)
        if trazo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if trazo["hueco_de"] is not None:
            raise ErrorDeInstalacionElectrica("Un hueco no puede medir una salida ni un recorrido.")
        if trazo["plano_id"] != zona["plano_id"]:
            raise ErrorDeInstalacionElectrica("El trazo es de otro plano que la zona.")
        ya = await self._instalaciones.con_el_trazo(trazo_id)
        if ya is not None and ya != propio:
            raise ErrorDeInstalacionElectrica("Ese trazo ya mide otra salida o recorrido: se contaría dos veces.")
        conectadas = list(dict.fromkeys(salidas_conectadas or []))
        vacias = {"tipo_de_ducto": None, "diametro": None, "calibre": None, "conductores": None}
        if ele.es_salida(elemento_clave):
            if trazo["tipo"] != "POINT":
                raise ErrorDeInstalacionElectrica("La salida eléctrica se mide con un punto del plano (no una línea ni un polígono).")
            if conectadas:
                raise ErrorDeInstalacionElectrica("Solo un recorrido se conecta a salidas: la salida no lleva salidas conectadas.")
            if any(x is not None for x in (tipo_de_ducto, diametro, calibre, conductores)) or subida_m:
                raise ErrorDeInstalacionElectrica("El tipo de ducto, el diámetro, el calibre, los conductores y la subida son solo de los recorridos.")
            if propio is None and variante is None:  # una salida nueva sin variante elegida toma la del presupuesto
                variante = await variante_del_presupuesto(self._parametrico, obra_id, zona["id"], _variantes(aparato), espacio_id=espacio_id)
            p = ele.normalizar_salida(aparato or "", variante=variante, tipo=tipo, con_ranura=con_ranura, con_cableado=con_cableado, con_mecanismo=con_mecanismo)
            datos = {**p, **vacias, "subida_m": 0.0}
        else:
            if trazo["tipo"] != "LINESTRING":
                raise ErrorDeInstalacionElectrica("El recorrido eléctrico se mide con una línea del plano (no un punto ni un polígono).")
            if _largo_de_linea_m(trazo["geojson"], escala) < 0.001:
                raise ErrorDeInstalacionElectrica("La línea no tiene largo.")
            if any(x is not None for x in (aparato, variante, tipo, con_ranura, con_cableado, con_mecanismo)):
                raise ErrorDeInstalacionElectrica("El aparato, la variante, el tipo y las partes son solo de las salidas.")
            p = ele.normalizar_recorrido(elemento_clave, tipo_de_ducto=tipo_de_ducto, diametro=diametro, calibre=calibre, conductores=conductores, subida_m=subida_m)
            datos = {"aparato": None, "variante": None, "tipo": None, "con_ranura": True, "con_cableado": True, "con_mecanismo": True, **p}
            await self._validar_conexiones(zona, elemento_clave, conectadas, propio)
        return {"elemento_clave": elemento_clave, "trazo_id": trazo_id, "espacio_id": espacio_id, "salidas_conectadas": conectadas, **datos}

    async def _validar_conexiones(self, zona: dict[str, Any], elemento_clave: str, conectadas: list[UUID], propio: UUID | None) -> None:
        familia = ele.familia_de(elemento_clave)
        for salida_id in conectadas:
            s = await self._instalaciones.uno(salida_id)
            if s is None or s["zona_id"] != zona["id"]:
                raise ErrorDeInstalacionElectrica("Una salida conectada no existe en esta zona.")
            if not ele.es_salida(s["elemento_clave"]):
                raise ErrorDeInstalacionElectrica("Un recorrido solo se conecta con salidas.")
            ocupada = await self._instalaciones.recorrido_de(salida_id, familia)
            if ocupada is not None and ocupada != propio:
                que = "ducto" if familia == "ducto" else "cable"
                raise ErrorDeInstalacionElectrica(f"Una salida ya está conectada a otro recorrido de {que}: su {que} se restaría dos veces.")

    async def agregar(self, zona_id: UUID, *, autor_id: UUID, autotrazar: bool = True, **campos: Any) -> dict[str, Any]:
        """Agrega una salida o un recorrido. Una salida con `autotrazar` (por omisión) trae su ducto y su cableado: salen con ella hacia el origen más cercano de la hoja (0175)."""
        zona = await self._zona(zona_id)
        datos = await self._datos(zona, **campos)
        con_recorrido = autotrazar and self._origenes is not None and self._maneja_salida(datos["elemento_clave"])
        traza = None
        async with self._uow:
            nueva = await self._instalaciones.agregar(zona_id=zona_id, datos=datos, autor_id=autor_id)
            dejo = await self._dejan_de_contar(datos["trazo_id"])
            if ele.es_recorrido(datos["elemento_clave"]):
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
        if ele.elemento_electrico(nueva_clave) and ele.es_salida(nueva_clave) != ele.es_salida(f["elemento_clave"]):
            raise ErrorDeInstalacionElectrica("Una salida no se vuelve recorrido ni al revés: quítala y agrega la otra.")
        zona = await self._zona(f["zona_id"])
        datos = await self._datos(zona, espacio_id=espacio_id, propio=instalacion_id, **campos)
        con_recorrido = autotrazar and autor_id is not None and self._origenes is not None and self._maneja_salida(datos["elemento_clave"])
        traza = None
        async with self._uow:
            await self._instalaciones.actualizar(instalacion_id, datos)
            # Solo si pasa a medir OTRO trazo: lo ya guardado conserva su cuenta hasta que alguien la quite («Dejar de contar ahí»).
            dejo = await self._dejan_de_contar(datos["trazo_id"]) if str(datos["trazo_id"]) != str(f["trazo_id"]) else []
            if ele.es_recorrido(datos["elemento_clave"]):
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

    async def quitar(self, instalacion_id: UUID, *, autor_id: UUID | None = None) -> None:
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
            if autor_id is not None and self.armador is not None and self._maneja_salida(f["elemento_clave"]):
                await self.armador.armar(zona["plano_id"], autor_id=autor_id)
            await self._resincronizar(zona["plano_id"])
            await self._uow.commit()

    async def medido(self, zona_id: UUID) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """``(filas, lo calculado de cada una)`` de la zona: lo que mide cada salida y cada recorrido, sin conceptos propuestos ni partidas. Es la primera
        parte de `calculo`; las láminas la leen así."""
        zona = await self._zona(zona_id)
        escala, escala_definida, _ = await self._escala(zona["plano_id"])
        return await self._medir_filas(zona_id, zona["plano_id"], escala, escala_definida)

    @contextmanager
    def recordando_lecturas(self) -> Iterator[None]:
        """Mientras solo se lee (rehacer lo que toma la obra), cada hoja se lee y se reparte una vez para todas sus zonas. Fuera de este bloque no se recuerda nada."""
        self._repartos_leidos = {}
        try:
            yield
        finally:
            self._repartos_leidos = None

    async def _repartos(self, plano_id: UUID) -> dict[str, EntradaDeRecorrido]:
        """Con qué se mide cada recorrido que va en un circuito, igual que en el cuadro (`entradas_de_los_recorridos`)."""
        if self.armador is None:
            return {}
        leidos = self._repartos_leidos
        if leidos is not None and plano_id in leidos:
            return leidos[plano_id]
        repartos: dict[str, EntradaDeRecorrido] = await self.armador.repartos(plano_id)
        if leidos is not None:
            leidos[plano_id] = repartos
        return repartos

    async def _medir_filas(self, zona_id: UUID, plano_id: UUID, escala: float, escala_definida: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        filas = await self._instalaciones.de_la_zona(zona_id)
        por_id = {UUID(str(f["id"])): f for f in filas}
        de_muebles = await self._traidos_por_muebles(filas)
        repartos = await self._repartos(plano_id) if escala_definida else {}
        calculados: list[dict[str, Any]] = []
        for f in filas:
            clave = f["elemento_clave"]
            espacio = str(f["espacio_id"]) if f.get("espacio_id") else None
            item: dict[str, Any] = {"id": f["id"], "elemento_clave": clave, "trazo_id": f["trazo_id"], "espacio_id": f.get("espacio_id"), "longitud_m": None, "error": None, "calculo": None}
            try:
                if ele.es_salida(clave):
                    r = ele.calcular_salida(
                        EntradaDeSalida(
                            elemento_clave=clave, aparato=f["aparato"], variante=f.get("variante"), tipo=f.get("tipo"), con_ranura=f["con_ranura"], con_cableado=f["con_cableado"],
                            con_mecanismo=f["con_mecanismo"], espacio_id=espacio,
                        )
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
                                salida_id=str(s["id"]), aparato=s["aparato"], variante=s.get("variante"), concepto=s.get("variante"),
                                tubo=tuple(
                                    ele.tubo_de_salida(
                                        s["aparato"], variante=s.get("variante"), tipo=s.get("tipo"), con_cableado=s["con_cableado"], con_mecanismo=s["con_mecanismo"]
                                    )
                                ),
                            )
                        )
                    conectadas.extend(
                        Conectada(salida_id=m.salida_id, aparato=m.aparato, variante=m.variante, concepto=m.concepto, tubo=m.tubos)
                        for m in de_muebles.get(str(f["id"]), [])
                    )
                    repartida = repartos.get(str(f["id"]))
                    r = ele.calcular_recorrido(
                        replace(repartida, espacio_id=espacio)
                        if repartida is not None
                        else EntradaDeRecorrido(
                            elemento_clave=clave, largo_m=largo, tipo_de_ducto=f.get("tipo_de_ducto"), diametro=f.get("diametro"), calibre=f.get("calibre"), conductores=f.get("conductores"),
                            subida_m=_numero(f["subida_m"]), conectadas=tuple(conectadas), espacio_id=espacio, tierra=f.get("tierra"),
                        )
                    )
                    if not escala_definida:
                        sin_cantidad_por_falta_de_escala(r)
                        r["advertencias"].insert(0, "El plano no tiene escala calibrada: el recorrido no tiene cantidad y no se escribe en ninguna partida.")
            except ErrorDeInstalacionElectrica as e:
                item["error"] = str(e)
                calculados.append(item)
                continue
            item["calculo"] = r
            calculados.append(item)
        return filas, calculados

    async def calculo(self, zona_id: UUID) -> dict[str, Any]:
        """Las salidas y recorridos de la zona con la longitud de sus líneas, lo que resta cada recorrido, el estado de sus conceptos, lo que paga cada espacio y los avisos de precedencia.
        Una instalación con un dato que no vale se devuelve con su `error` y sin cálculo."""
        zona = await self._zona(zona_id)
        escala, escala_definida, obra_id = await self._escala(zona["plano_id"])
        filas, calculados = await self._medir_filas(zona_id, zona["plano_id"], escala, escala_definida)
        # La propuesta de cada concepto se lee una vez, no una por salida o recorrido.
        propuestas: dict[str, Any] = {}
        for item in calculados:
            for c in (item["calculo"] or {}).get("conceptos", []):
                clave_del_concepto = c["concepto"]["clave"]
                if c["concepto"]["provisional"] and clave_del_concepto not in propuestas:
                    propuestas[clave_del_concepto] = await self._propuestas.estado_de(clave_del_concepto)
                c["propuesta"] = propuestas.get(clave_del_concepto) if c["concepto"]["provisional"] else None
        validas = [c["calculo"] for c in calculados if c["calculo"] is not None]
        guardadas = [(f["variante"], _variantes(f["aparato"]), f.get("espacio_id")) for f in filas if ele.es_salida(f["elemento_clave"]) and f.get("variante")]
        lugares = await lugares_para_las_variantes(self._parametrico, obra_id, guardadas)
        ranuras = await self.de_muebles.ranuras_de_la_zona(zona["plano_id"], zona_id) if self.de_muebles is not None else []
        por_espacio, precedencias = await self._por_espacio(obra_id, zona_id, _juntar_por_espacio(validas), lugares, ranuras)
        return {
            "zona": {"id": zona["id"], "plano_id": zona["plano_id"], "nombre": zona["nombre"], "nivel": zona["nivel"], "cota_piso_m": float(zona["cota_piso_m"])},
            "escala_definida": escala_definida,
            "instalaciones": calculados,
            "totales": _totales(validas),
            "por_espacio": por_espacio,
            "precedencias": precedencias,
            "advertencias": [f"Una instalación no se puede calcular: {c['error']}" for c in calculados if c["error"]] + [p["texto"] for p in precedencias]
            + await avisos_de_variante(self._parametrico, lugares, zona_id, guardadas),
        }

    async def _por_espacio(
        self, obra_id: UUID, zona_id: UUID, grupos: list[dict[str, Any]], lugares: LugaresDeLaObra | None = None, de_muebles: Sequence[dict[str, Any]] = ()
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        nombres: dict[UUID, str] = {}
        partidas: list[Partida] = []
        concepto_id_de: dict[str, UUID] = {}
        capas: dict[str, Any] = {}
        cierre: dict[UUID, str] = {}
        if self._parametrico is not None:
            capas = await self._parametrico.capas(obra_id)
            nombres = {UUID(str(e["id"])): e["nombre"] for e in capas.get("espacios", [])}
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
            for clave in ele.CONCEPTOS_DE_CERRAMIENTO:
                concepto = await self._parametrico.concepto_por_clave(clave)
                if concepto is not None:
                    cierre[UUID(str(concepto["id"]))] = clave
        regla = await regla_para_lo_calculado(self._parametrico, obra_id, zona_id, grupos, lugares=lugares)
        resueltos = resolver_matriz_por_espacio(grupos, partidas=partidas, concepto_id_de=concepto_id_de, nombres=nombres, regla=regla)
        return resueltos, _precedencias(resueltos, partidas, capas, cierre, nombres, de_muebles)

    async def proponer_conceptos(self, zona_id: UUID, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Propone los conceptos nuevos por ml de los tipos, diámetros y calibres que los recorridos de la zona usan. Idempotente: lo ya propuesto o autorizado se omite."""
        await self._zona(zona_id)
        por_elemento: dict[str, set[tuple[str | None, str | None, str | None]]] = {}
        for f in await self._instalaciones.de_la_zona(zona_id):
            if ele.es_recorrido(f["elemento_clave"]):
                usados = por_elemento.setdefault(f["elemento_clave"], set())
                usados.add((f.get("tipo_de_ducto"), f.get("diametro"), f.get("calibre")))
                if f.get("tierra"):
                    usados.add((f.get("tipo_de_ducto"), f.get("diametro"), f["tierra"]))
        if not por_elemento:
            return {"creadas": [], "omitidas": []}
        propuestas = [p for clave, usados in sorted(por_elemento.items()) for p in _conceptos_de(clave, usados)]
        return await self._propuestas.proponer(propuestas, usuario_id=usuario_id, rol=rol)


def _precedencias(
    resueltos: list[dict[str, Any]], partidas: list[Partida], capas: dict[str, Any], cierre: dict[UUID, str], nombres: Mapping[UUID, str],
    de_muebles: Sequence[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Los avisos de D-387/D-388: la ranura eléctrica en muro (la partida donde se mide) contra las cadenas de cerramiento del árbol en el mismo nivel y espacio."""
    if not partidas or not cierre:
        return []
    etapas = {UUID(str(e["id"])): e for e in capas.get("etapas", [])}
    niveles = {UUID(str(n["id"])): n for n in capas.get("niveles", [])}
    por_id = {p.id: p for p in partidas}

    def _datos(p: Partida) -> dict[str, Any]:
        etapa = etapas.get(p.etapa_id) if p.etapa_id else None
        nivel = niveles.get(p.nivel_id) if p.nivel_id else None
        return {
            "nivel_id": p.nivel_id, "nivel_nombre": (nivel or {}).get("descripcion") or (nivel or {}).get("clave"), "etapa_nombre": (etapa or {}).get("descripcion") or (etapa or {}).get("clave"),
            "etapa_orden": (etapa or {}).get("orden"),
        }

    ranuras: list[dict[str, Any]] = []
    for g in resueltos:
        for c in g["conceptos"]:
            res = c["resolucion"]
            if c["parte"] != "ranura" or not res["cuenta"] or res["partida_id"] is None:
                continue
            p = por_id.get(res["partida_id"])
            if p is not None:
                ranuras.append({"espacio_id": g["espacio_id"], "espacio_nombre": g.get("espacio_nombre"), "concepto": c["concepto"]["clave"], **_datos(p)})
    for m in de_muebles:
        p = por_id.get(m["partida_id"])
        if p is not None:
            espacio = UUID(str(m["espacio_id"])) if m["espacio_id"] else None
            ranuras.append({"espacio_id": espacio, "espacio_nombre": nombres.get(espacio) if espacio else None, "concepto": m["concepto"], **_datos(p)})
    cadenas = [{"concepto": cierre[p.concepto_id], "espacio_id": str(p.espacio_id) if p.espacio_id else None, **_datos(p)} for p in partidas if p.concepto_id in cierre]
    for r in ranuras:
        r["espacio_id"] = str(r["espacio_id"]) if r["espacio_id"] else None
    return ele.evaluar_precedencia(ranuras, cadenas)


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
    ductos = [r for r in calculados if r["forma"] == "recorrido" and r["familia"] == "ducto"]
    cables = [r for r in calculados if r["forma"] == "recorrido" and r["familia"] == "cable"]
    return {
        "salidas": sum(1 for r in calculados if r["forma"] == "salida"),
        "recorridos": len(ductos) + len(cables),
        "ducto": {"medido_m": sum(r["medido_m"] for r in ductos), "resta_m": sum(r["resta_m"] for r in ductos), "exceso_m": sum(r["exceso_m"] for r in ductos)},
        "cable": {"medido_m": sum(r["medido_m"] for r in cables), "resta_m": sum(r["resta_m"] for r in cables), "exceso_m": sum(r["exceso_m"] for r in cables)},
        "conceptos": list(conceptos.values()),
    }
