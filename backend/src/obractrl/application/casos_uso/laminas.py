"""Las láminas constructivas de una hoja: lo que dice cada una, armado con las MISMAS funciones con que el Cuantificador mide y explica.

Los acabados (ACA) van en `laminas_de_acabados` y las instalaciones (ELE, HID, SAN) en `laminas_de_instalaciones`.

No hay una cuenta propia: los m² de un muro son los del rastro (`area_de_muro`), las cadenas y los castillos estimados son las instancias que se
pagan (`instancias_de_plantillas`), los castillos de la red son los de su tabla, los elementos colocados son los de `trazos_de_la_obra` y los cuartos,
los de los recintos. Solo se guardan los ejes y el norte de la hoja, que no entran en ninguna cantidad. Ninguna lámina lleva precios."""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from itertools import pairwise
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    PlanoNoEncontrado,
    altura_del_muro,
    area_de_muro,
)
from obractrl.application.casos_uso.laminas_de_acabados import acabados_de_la_hoja
from obractrl.application.casos_uso.laminas_de_instalaciones import (
    instalaciones_de_la_hoja,
)
from obractrl.application.lecturas_recordadas import leer_de_una_vez, recordando_lecturas
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.ejes_de_plano import (
    Eje,
    MuroParaEjes,
    VistaDeHoja,
    ejes_propuestos,
    ordenar_como_se_ven,
    validar_ejes,
)
from obractrl.domain.cuantificacion.elementos_parametricos import normalizar_parametros
from obractrl.domain.cuantificacion.laminas import (
    VANO_A_CUARTO_SIN_CONFIRMAR,
    VANO_A_HUECO_SIN_ESPACIO,
    CastilloDeLamina,
    ElementoDeLamina,
    FilaDeMuro,
    MuroDeLamina,
    PiezaDeLamina,
    VanoDeLamina,
    _natural,
    avisos_de_la_hoja,
    como_se_dice_donde,
    donde_van_los_castillos,
    elemento_de_lamina,
    filas_de_muros,
    filas_de_piezas,
    filas_de_vanos,
    lado_exterior,
    lados_del_rectangulo,
    lados_del_vano,
    nivel_como_se_dice,
    sin_capturar,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["MOTIVO_SIN_ESCALA", "ArmarLaminas"]

MOTIVO_SIN_ESCALA = "Calibra la hoja primero"
_CATEGORIAS_DE_ALBANILERIA = {"castillos", "columnas", "cadenas", "dalas"}
_EN_EL_EJE_M = 0.20
"""A menos de esto de dos ejes, un castillo está en su cruce («B-2»)."""


class ArmarLaminas:
    def __init__(
        self, *, planos: Any, laminas: Any, trazos: Any, tomas: Any, elementos: Any, castillos: Any, recintos: Any, capas: Any,
        uow: UnidadDeTrabajo, acabados: Any, espacios: Any, zonas: Any, electricas: Any, hidrosanitarias: Any, gas: Any, muebles: Any, repo_muebles: Any,
        artefactos: Any, origenes: Any, parametrico: Any,
    ) -> None:
        self._planos = planos
        self._laminas = laminas
        self._trazos = trazos
        self._tomas = tomas
        self._elementos = elementos
        self._castillos = castillos
        self._recintos = recintos
        self._capas = capas
        self._uow = uow
        self._acabados = acabados
        self._espacios = espacios
        self._zonas = zonas
        self._electricas = electricas
        self._hidrosanitarias = hidrosanitarias
        self._gas = gas
        self._muebles = muebles
        self._repo_muebles = repo_muebles
        self._artefactos = artefactos
        self._origenes = origenes
        self._parametrico = parametrico

    async def _plano(self, plano_id: UUID) -> dict[str, Any]:
        plano = await self._planos.obtener(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"La hoja {plano_id} no existe o no está en tu alcance.")
        return dict(plano)

    @staticmethod
    def _vista(plano: dict[str, Any]) -> VistaDeHoja:
        return VistaDeHoja(int(plano.get("rotacion_grados") or 0), bool(plano.get("volteo_horizontal")), bool(plano.get("volteo_vertical")))

    # ── Ejes y norte ─────────────────────────────────────────────────────────────────────────────────

    async def guardar_ejes(self, plano_id: UUID, ejes: Sequence[tuple[str, str, float]]) -> None:
        """``(sentido, rótulo, posición)``: la hoja queda con exactamente estos; sin ninguno, vuelven a proponerse."""
        plano = await self._plano(plano_id)
        validos = validar_ejes([Eje(sentido, posicion, rotulo) for sentido, rotulo, posicion in ejes])
        async with self._uow:
            await self._laminas.reemplazar_ejes(plano_id, int(plano["version"]), validos)
            await self._uow.commit()

    async def fijar_norte(self, plano_id: UUID, grados: Decimal | None) -> None:
        await self._plano(plano_id)
        async with self._uow:
            await self._laminas.fijar_norte(plano_id, None if grados is None else (grados.quantize(Decimal("0.1")) % 360 + 360) % 360)
            await self._uow.commit()

    async def _ejes(
        self, plano: dict[str, Any], m_por_unidad: float, lineas: Sequence[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], bool, int]:
        """``(ejes como se ven, son propuestos, muros en diagonal)``."""
        vista = self._vista(plano)
        muros = [
            MuroParaEjes(
                puntos=tuple((float(p[0]), float(p[1])) for p in t["puntos"]), grosor=float(t["grosor_m"] or 0) / m_por_unidad,
                alineacion=str(t["alineacion"] or "centro"), fachada=str(t["muro_ubicacion"] or "").startswith("fachada"),
            )
            for t in lineas
            if t["es_muro"]
        ]
        propuestos, diagonales = ejes_propuestos(muros, m_por_unidad, vista)
        guardados = await self._laminas.ejes(plano["id"], int(plano["version"]))
        ejes = [Eje(str(f["sentido"]), float(f["posicion"]), str(f["rotulo"])) for f in guardados] if guardados else propuestos
        salida: list[dict[str, Any]] = []
        anterior: dict[bool, float] = {}
        for e, vertical in ordenar_como_se_ven(ejes, vista):
            antes = anterior.get(vertical)
            salida.append(
                {
                    "sentido": e.sentido, "rotulo": e.rotulo, "posicion": e.posicion, "vertical": vertical,
                    "distancia_m": None if antes is None else round(abs(e.posicion - antes) * m_por_unidad, 3),
                }
            )
            anterior[vertical] = e.posicion
        return salida, not guardados, diagonales

    # ── Las láminas ──────────────────────────────────────────────────────────────────────────────────

    async def de_la_hoja(self, plano_id: UUID, *, usuario_id: UUID) -> dict[str, Any]:
        plano = await self._plano(plano_id)
        plano_id = UUID(str(plano["id"]))
        obra_id = UUID(str(plano["obra_id"]))
        cajetin = await self._laminas.cajetin(plano_id, usuario_id)
        cajetin["nivel"] = nivel_como_se_dice(cajetin.get("nivel"), cajetin.get("cota_piso_m"))
        norte = await self._laminas.norte(plano_id)
        base = {"plano_id": plano_id, "version_plano": int(plano["version"]), "cajetin": cajetin, "norte_grados": norte}
        escala = plano.get("escala_m_por_unidad")
        if not escala:
            return {**base, "motivo_sin_laminas": MOTIVO_SIN_ESCALA}
        m = float(escala)

        # Todo lo de abajo solo lee: lo que se repite muro por muro se lee una vez.
        with recordando_lecturas(self._elementos), recordando_lecturas(self._parametrico), recordando_lecturas(self._zonas):
            return await self._de_la_hoja_calibrada(plano, obra_id, m, cajetin, norte, base)

    async def _de_la_hoja_calibrada(
        self, plano: dict[str, Any], obra_id: UUID, m: float, cajetin: dict[str, Any], norte: Any, base: dict[str, Any],
    ) -> dict[str, Any]:
        plano_id = UUID(str(plano["id"]))
        lineas = await self._laminas.trazos_de_la_hoja(plano_id)
        por_trazo = {str(t["trazo_id"]): t for t in lineas}
        ejes, propuestos, diagonales = await self._ejes(plano, m, lineas)

        con_artefacto = [f for f in await self._tomas.muros_con_plantilla(obra_id) if str(f["plano_id"]) == str(plano_id)]
        # Lo que se mide de cada muro (largo, altura, vanos), en una consulta por dato para todos a la vez: las mismas funciones que el rastro, sin un viaje por muro.
        await leer_de_una_vez(self._trazos, "leer_muros_de_una_vez", [f["trazo_id"] for f in con_artefacto])
        medidos = [await self._muro(f, por_trazo) for f in con_artefacto]
        muros = filas_de_muros(medidos)
        marca = {t: fila.clave for fila in muros for t in fila.trazo_ids}
        sin_artefacto = [str(t["trazo_id"]) for t in lineas if t["es_muro"] and str(t["trazo_id"]) not in marca]

        instancias = await self._tomas.instancias_de_plantillas(obra_id, con_artefacto)
        piezas, dibujados, elementos, sin_altura = await self._piezas(plano, m, lineas, marca, ejes, instancias)
        recintos = await self._recintos.propuestas(plano_id, int(plano["version"]))
        vanos = await self._vanos(plano_id, m, recintos)
        cuartos, por_confirmar = self._cuartos(recintos, m)
        renglones, sin_clave = donde_van_los_castillos(filas_de_piezas(piezas, elementos), dibujados)

        sin_validar = {
            str(f["plantilla_id"]) for f in con_artefacto if f["plantilla_validacion"] != "validada" or not f["plantilla_clave"]
        }
        acabados = await acabados_de_la_hoja(
            obra_id=obra_id, plano_id=plano_id, m=m, trazos_de_la_hoja=lineas, recintos=recintos, vanos=await self._trazos.vanos_del_plano(plano_id),
            medidor=self._acabados, capas=self._capas, espacios=self._espacios, trazos=self._trazos, laminas=self._laminas,
        )
        instalaciones = await instalaciones_de_la_hoja(
            obra_id=obra_id, plano_id=plano_id, m=m, trazos_de_la_hoja=lineas, zonas=self._zonas, electricas=self._electricas,
            hidrosanitarias=self._hidrosanitarias, gas=self._gas, muebles=self._muebles, repo_muebles=self._repo_muebles, artefactos=self._artefactos,
            origenes=self._origenes,
        )

        return {
            **base,
            "acabados": acabados,
            "instalaciones": instalaciones,
            "motivo_sin_laminas": None,
            "m_por_unidad": m,
            "ejes": ejes,
            "ejes_propuestos": propuestos,
            "muros_en_diagonal": diagonales,
            "avisos": avisos_de_la_hoja(
                cuartos_por_confirmar=por_confirmar, artefactos_sin_validar=len(sin_validar),
                trazos_por_revisar=await self._laminas.trazos_por_revisar(plano_id), muros_en_diagonal=diagonales,
            ),
            "sin_capturar": sin_capturar(
                muros_sin_artefacto=len(sin_artefacto), muros_sin_altura=sum(1 for x in medidos if x.altura_m is None),
                castillos_sin_altura=sin_altura, prototipo=cajetin.get("prototipo") is not None, nivel=cajetin["nivel"] is not None,
                cota=cajetin.get("cota_piso_m") is not None, norte=norte is not None, cuartos=bool(cuartos),
                secciones_sin_datos=sorted({r.clave for r in renglones if r.elemento.seccion is None}, key=lambda c: (_natural(c), c)),
            ),
            "muros": muros,
            "trazos_de_muro": [str(t["trazo_id"]) for t in lineas if t["es_muro"]],
            "piezas": renglones,
            "castillos": dibujados,
            "castillo_sin_clave": sin_clave,
            "vanos": filas_de_vanos(vanos),
            "cuartos": cuartos,
            "corte": await self._corte(obra_id, muros, instancias, elementos, cajetin.get("espesor_losa_m")),
        }

    async def _muro(self, f: dict[str, Any], por_trazo: dict[str, dict[str, Any]]) -> MuroDeLamina:
        """Un muro con artefacto medido como lo mide el rastro de artefactos: largo del eje, altura del muro y área neta de vanos."""
        trazo_id = f["trazo_id"]
        linea = por_trazo.get(str(trazo_id), {})
        altura = m2 = None
        try:
            altura = await altura_del_muro(self._trazos, trazo_id)
            m2 = (await area_de_muro(self._trazos, trazo_id, await self._trazos.largo_del_eje(trazo_id), altura))[2]
        except ErrorDeCuantificacion:
            pass
        nombre = f"{f['plantilla_clave']} · {f['plantilla_nombre']}" if f["plantilla_clave"] else str(f["plantilla_nombre"])
        return MuroDeLamina(
            trazo_id=str(trazo_id), orden=int(linea.get("numero") or 0), artefacto_id=str(f["plantilla_raiz_id"]), artefacto=nombre,
            material=linea.get("muro_material") or f.get("plantilla_material"),
            grosor_m=Decimal(str(linea["grosor_m"])) if linea.get("grosor_m") else None, altura_m=altura, m2=m2,
        )

    async def _elementos_de_la_biblioteca(self, claves: set[str]) -> dict[str, tuple[ElementoDeLamina, str | None]]:
        """``clave → (sección y armado, categoría)`` de la última versión de cada elemento."""
        catalogo = {str(e["clave"]): e for e in await self._elementos.listar_todos() if str(e["clave"]) in claves}
        armex = {c: str(e["materiales"]["armex"]) for c, e in catalogo.items() if (e.get("materiales") or {}).get("armex")}
        descripciones = await self._laminas.descripciones_de_insumos(set(armex.values()))
        salida = {}
        for clave, e in catalogo.items():
            try:
                parametros = normalizar_parametros(str(e["tipo"]), e["parametros"] or {})
            except ErrorDeCuantificacion:
                parametros = {}
            con = armex.get(clave)
            salida[clave] = (
                elemento_de_lamina(clave, e.get("nombre"), str(e["tipo"]), parametros, armex=descripciones.get(con, f"armex {con}") if con else None),
                e.get("categoria"),
            )
        return salida

    async def _piezas(
        self, plano: dict[str, Any], m: float, lineas: Sequence[dict[str, Any]], marca: dict[str, str], ejes: Sequence[dict[str, Any]],
        instancias: Sequence[dict[str, Any]],
    ) -> tuple[list[PiezaDeLamina], list[CastilloDeLamina], dict[str, ElementoDeLamina], int]:
        """Los castillos y las cadenas de la hoja, de sus tres orígenes (la red, lo colocado y lo que trae el artefacto de cada muro), cómo se
        dibujan en planta y cuántos no tienen altura."""
        plano_id, version, obra_id = UUID(str(plano["id"])), int(plano["version"]), UUID(str(plano["obra_id"]))
        por_trazo = {str(t["trazo_id"]): t for t in lineas}
        de_la_red = [c for c in (await self._castillos.de_la_hoja(plano_id, version))["castillos"] if not c["suprimido"]]
        vanos_castillo = [v for v in await self._trazos.vanos_del_plano(plano_id) if v["tipo"] == "castillo"]
        colocados = await self._laminas.elementos_colocados(plano_id)
        instancia_de_vano = {
            str(f["vano_id"]): str(f["ref"]) for f in await self._elementos.instancias_de_la_obra(obra_id) if str(f["trazo_id"]) in por_trazo
        }

        claves = {str(c["elemento_ref"]) for c in de_la_red} | {str(i["ref"]) for i in instancias} | set(instancia_de_vano.values())
        claves |= {str(c["clave"]) for c in colocados}
        claves |= {str(v["elemento_uid"] or v["clave"]) for v in vanos_castillo if str(v["id"]) not in instancia_de_vano}
        biblioteca = await self._elementos_de_la_biblioteca(claves)
        elementos = {c: e for c, (e, _) in biblioteca.items()}

        def cruce(x: float, y: float) -> str | None:
            def cerca(sentido: str, valor: float) -> str | None:
                candidatos = [(abs(e["posicion"] - valor) * m, e) for e in ejes if e["sentido"] == sentido]
                d, e = min(candidatos, key=lambda c: c[0], default=(math.inf, None))
                return str(e["rotulo"]) if e is not None and d <= _EN_EL_EJE_M else None

            a, b = cerca("x", x), cerca("y", y)
            if a is None or b is None:
                return None
            # La letra primero, como se lee un plano («B-2»).
            return "-".join(sorted((a, b), key=lambda r: (r.isdigit(), r)))

        def en_ejes(x: float | None, y: float | None) -> str:
            return (cruce(x, y) if x is not None and y is not None else None) or ""

        def lugar(trazo_id: Any) -> str:
            return marca.get(str(trazo_id)) or "muro sin artefacto"

        def en_planta(clave: str, x: float, y: float, angulo: float) -> CastilloDeLamina | None:
            e = elementos.get(clave)
            if e is None or e.ancho_m is None or e.alto_m is None:
                return None
            return CastilloDeLamina(clave=clave, x=x, y=y, ancho=float(e.ancho_m) / m, alto=float(e.alto_m) / m, angulo=angulo)

        piezas: list[PiezaDeLamina] = []
        dibujados: list[CastilloDeLamina] = []
        sin_altura = 0

        def dibujar(clave: str, x: float, y: float, angulo: float, ancho: float | None = None) -> None:
            c = en_planta(clave, x, y, angulo)
            if c is None:
                lado = ancho if ancho is not None else 0.15 / m
                c = CastilloDeLamina(clave=clave, x=x, y=y, ancho=lado, alto=lado, angulo=angulo)
            dibujados.append(c)

        for c in de_la_red:
            clave = str(c["elemento_ref"])
            sin_altura += c["alto_m"] is None
            piezas.append(PiezaDeLamina(clave, "castillo", en_ejes(c["x"], c["y"]), piezas=Decimal(1)))
            if c["x"] is not None:
                dibujar(clave, c["x"], c["y"], _angulo_en(por_trazo.get(str(c["cargo_tramo_id"])), c["x"], c["y"]), float(c["ancho_m"]) / m)
        for v in vanos_castillo:
            clave = instancia_de_vano.get(str(v["id"])) or str(v["elemento_uid"] or v["clave"])
            x, y = float(v["x"]), float(v["y"])
            piezas.append(PiezaDeLamina(clave, "castillo", en_ejes(x, y), piezas=Decimal(int(v["piezas"]))))
            dibujar(clave, x, y, float(v["angulo"] or 0), float(v["ancho_plano"]))

        cantidades = {str(t["id"]): t["cantidad"] for t in await self._elementos.trazos_de_la_obra(obra_id)} if colocados else {}
        for c in colocados:
            clave = str(c["clave"])
            if clave not in biblioteca or biblioteca[clave][1] not in _CATEGORIAS_DE_ALBANILERIA or str(c["trazo_id"]) not in cantidades:
                continue
            cantidad = Decimal(str(cantidades[str(c["trazo_id"])]))
            if c["tipo"] == "castillo":
                x, y = c["x"], c["y"]
                piezas.append(PiezaDeLamina(clave, "castillo", en_ejes(x, y), piezas=cantidad))
                dibujar(clave, x, y, 0.0)
            else:
                piezas.append(PiezaDeLamina(clave, "cadena", "trazada en planta", metros=cantidad))

        for i in instancias:
            castillo = i["clase"] == "castillo"
            if castillo:
                piezas.append(PiezaDeLamina(str(i["ref"]), "castillo", lugar(i["trazo_id"]), piezas=Decimal(str(i["piezas"])), estimado=True))
            else:
                piezas.append(
                    PiezaDeLamina(
                        str(i["ref"]), "cadena", lugar(i["trazo_id"]), metros=Decimal(str(i["metros"])), z_m=i.get("z_m"), posicion=i.get("posicion"),
                    )
                )
        return piezas, dibujados, elementos, sin_altura

    async def _vanos(self, plano_id: UUID, m: float, recintos: dict[str, Any]) -> list[VanoDeLamina]:
        contornos = [
            (r["contorno_pano"], r["espacio_nombre"] if r["estado"] == "confirmado" else VANO_A_CUARTO_SIN_CONFIRMAR) for r in recintos["recintos"]
        ] + [(r["contorno_pano"], VANO_A_HUECO_SIN_ESPACIO) for r in recintos["descartados"]]
        salida = []
        for v in await self._trazos.vanos_del_plano(plano_id):
            if v["tipo"] == "castillo":
                continue
            # 15 cm más allá del paño: dentro del cuarto de ese lado.
            lados = lados_del_vano(float(v["x"]), float(v["y"]), float(v["angulo"]), float(v["grosor_plano"]) / 2 + 0.15 / m, contornos)
            salida.append(
                VanoDeLamina(
                    id=str(v["id"]), clave=str(v["clave"]), tipo=str(v["tipo"]), ancho_m=Decimal(str(v["ancho_m"])), alto_m=Decimal(str(v["alto_m"])),
                    antepecho_m=Decimal(str(v["antepecho_m"] or 0)), piezas=int(v["piezas"]), como_abre=v["como_abre"],
                    donde=como_se_dice_donde(lados), exterior=lado_exterior(lados),
                )
            )
        return salida

    @staticmethod
    def _cuartos(vista: dict[str, Any], m: float) -> tuple[list[dict[str, Any]], int]:
        """``(cuartos confirmados, cuántos quedan por confirmar)``, con las medidas a paño de los recintos."""
        cuartos = []
        por_confirmar = 0
        for r in vista["recintos"]:
            if r["estado"] != "confirmado":
                por_confirmar += 1
                continue
            lados = lados_del_rectangulo(r["contorno_pano"])
            x, y = r["punto_interior"]
            cuartos.append(
                {
                    "nombre": r["espacio_nombre"], "area_m2": round(float(r["area_pano_m2"]), 2), "x": x, "y": y,
                    "ancho_m": round(lados[0] * m, 3) if lados else None, "largo_m": round(lados[1] * m, 3) if lados else None,
                }
            )
        return cuartos, por_confirmar

    async def _corte(
        self, obra_id: UUID, muros: Sequence[FilaDeMuro], instancias: Sequence[dict[str, Any]], elementos: dict[str, ElementoDeLamina],
        losa_m: Decimal | None,
    ) -> dict[str, Any] | None:
        """El corte del muro que más mide en la hoja, con lo que se sabe de su artefacto: altura, grosor, cadenas y capas de acabado."""
        conocidos = [x for x in muros if x.altura_m is not None and x.grosor_m is not None]
        if not conocidos:
            return None
        muro = max(conocidos, key=lambda x: x.m2 or Decimal(0))
        suyos = set(muro.trazo_ids)
        cadenas: dict[tuple[str, Any, Any], dict[str, Any]] = {}
        for i in instancias:
            if i["clase"] != "cadena" or str(i["trazo_id"]) not in suyos:
                continue
            clave = str(i["ref"])
            e = elementos.get(clave) or ElementoDeLamina(clave=clave)
            cadenas.setdefault(
                (clave, i.get("z_m"), i.get("posicion")),
                {"clave": clave, "z_m": i.get("z_m"), "posicion": i.get("posicion"), "ancho_m": e.ancho_m, "alto_m": e.alto_m},
            )
        capas: dict[str, list[str]] = {}
        for medido in await self._capas.muros(obra_id, UUID(muro.trazo_ids[0])):
            for lado, datos in medido.lados.items():
                capas[lado] = [str(c["nombre"]) for c in datos.capas]
        return {
            "muro": muro.clave, "artefacto": muro.artefacto, "material": muro.material, "altura_m": muro.altura_m, "grosor_m": muro.grosor_m,
            "losa_m": losa_m, "cadenas": list(cadenas.values()), "capas_a": capas.get("a", []), "capas_b": capas.get("b", []),
        }


def _angulo_en(trazo: dict[str, Any] | None, x: float, y: float) -> float:
    """Hacia dónde corre el muro junto al punto (grados), para girar el castillo con él."""
    if not trazo:
        return 0.0

    def distancia(a: Sequence[float], b: Sequence[float]) -> float:
        dx, dy = b[0] - a[0], b[1] - a[1]
        largo2 = dx * dx + dy * dy
        t = 0.0 if largo2 == 0 else min(max(((x - a[0]) * dx + (y - a[1]) * dy) / largo2, 0.0), 1.0)
        return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)

    puntos = trazo["puntos"]
    a, b = min(pairwise(puntos), key=lambda s: distancia(*s))
    return round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), 2)
