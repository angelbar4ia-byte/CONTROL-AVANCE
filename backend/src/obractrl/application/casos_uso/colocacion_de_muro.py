"""Colocar en el plano lo que trae la plantilla de un muro y ver a qué conceptos alimenta (Ola 4C; M-4, Q5).

`ver` no cambia nada: dice qué castillos y cadenas lleva la plantilla en ESTE muro (su largo, su altura, su nivel), cuántos ya están
colocados y qué concepto paga cada parte en ese contexto, o por qué no cuenta (falta la partida en el árbol, concepto sin autorizar).
`colocar` pone los castillos ubicados como vanos `castillo` —instancias del elemento de la plantilla— y rehace lo que los conceptos toman;
es idempotente: reemplaza solo las instancias de la plantilla, no los castillos ni los vanos puestos a mano. `retirar` las quita.

Un muro sin plantilla se comporta como siempre (la regla vieja del «muro con cadena» sigue en `GestionarVanos.agregar`).

**Cambiar de plantilla** (`ver_cambio`, `cambiar_plantilla`): un trazo pasa de la plantilla 1 (muro confinado: propone los castillos) a la 2
(«muros y cadena»: los castillos reales se siembran uno por uno) y viceversa **sin perder lo medido**: la medición del muro y todos sus
vanos se conservan. `ver_cambio` dice antes qué cambia (qué deja de estimarse, qué empieza a estimarse, los castillos ya sembrados); solo
con `retirar_castillos` se quitan los castillos sembrados (por ejemplo, al volver a un muro confinado que ya los estima).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.conceptos_de_lo_colocado import (
    ancho_de_castillo,
    conceptos_de_lo_colocado,
    nivel_para_conceptos,
)
from obractrl.application.casos_uso.cuantificar import (
    GestionarVanos,
    PlanoNoEncontrado,
    TrazoNoEncontrado,
    VanoCambiado,
    area_de_muro,
)
from obractrl.application.casos_uso.parametrico import vigentes_de_obra
from obractrl.application.casos_uso.plantillas_de_muro import (
    PlantillaNoEncontrada,
    normalizar_entrada_de_plantilla,
)
from obractrl.domain.cuantificacion.cadenas_del_muro import vanos_de_muro
from obractrl.domain.cuantificacion.capas_de_acabado import LADOS_DE_MURO
from obractrl.domain.cuantificacion.capas_de_muro import caras_por_ubicacion
from obractrl.domain.cuantificacion.colocacion_de_plantilla import (
    Colocacion,
    ConceptoColocado,
    colocar_plantilla,
    m2_de_castillos_estimados,
    piezas_en_texto,
    sembrados_por_tipo,
)
from obractrl.domain.cuantificacion.costo_de_artefacto import (
    PartidaConPrecio,
    RenglonACostear,
    costear,
    elegir_precio,
)
from obractrl.domain.cuantificacion.mamposteria_del_muro import concepto_por_defecto
from obractrl.domain.cuantificacion.muro_plantilla import (
    ErrorDePlantillaDeMuro,
    autorizacion_del_artefacto,
    exigir_que_se_pueda_trazar,
)
from obractrl.domain.cuantificacion.muro_tipo import acabado_normalizado
from obractrl.domain.cuantificacion.muro_ubicacion import MATERIALES_DE_MURO
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.shared.diccionario import Rol

__all__ = ["ColocarElementosDeMuro"]

_PREFIJO_DE_CASTILLO = "K"
_LARGO_DE_MUESTRA_M = Decimal(6)
_UNIDADES_DE_M2 = {"m2", "m²"}


def fmt(n: Decimal | None) -> str:
    """Una cantidad en texto, con sus decimales útiles (3 como mucho): `2`, `2.8`, `6.234`."""
    if n is None:
        return "—"
    t = f"{Decimal(n):.3f}".rstrip("0").rstrip(".")
    return t or "0"


def _fmt2(n: Decimal) -> str:
    """Con 2 decimales como mínimo (3 si los trae): `0.90`, `17.10`, `1.238`."""
    t = f"{Decimal(n):.3f}"
    return t[:-1] if t.endswith("0") else t


class _ConMemoria:
    """Un repositorio que recuerda lo que ya contestó en `metodos`: al costear todos los artefactos de una vez, la biblioteca, los drivers y las partidas
    se leen una sola vez, no una por plantilla."""

    def __init__(self, repo: Any, *metodos: str) -> None:
        self._repo, self._metodos, self._memoria = repo, set(metodos), {}

    def __getattr__(self, nombre: str) -> Any:
        atributo = getattr(self._repo, nombre)
        if nombre not in self._metodos:
            return atributo

        async def recordado(*args: Any) -> Any:
            if (nombre, args) not in self._memoria:
                self._memoria[(nombre, args)] = await atributo(*args)
            return self._memoria[(nombre, args)]

        return recordado


def _renglon_a_costear(
    destino: dict[str, Any], clave: str | None, nombre: str, unidad: str, cantidad: Decimal, *, nivel: int | None, nodo_id: Any = None, admitida: bool = True,
    fichas: dict[str, dict[str, Any]], partidas: dict[str, list[PartidaConPrecio]], avisos: list[str], filas: list[tuple[dict[str, Any], RenglonACostear]],
) -> None:
    """Agrega a `filas` el renglón de un concepto con el precio que le toca (y, a `avisos`, por qué no se usó el de la obra)."""
    precio, origen, ficha = None, None, fichas.get(clave.upper()) if clave else None
    if clave and ficha is not None:
        precio, origen, aviso = elegir_precio(partidas.get(clave.upper(), []), ficha["precio_de_catalogo"], clave=clave, nivel=nivel, nodo_id=nodo_id)
        if aviso:
            avisos.append(aviso)
    filas.append((destino, RenglonACostear(clave, nombre, str((ficha or {}).get("descripcion") or ""), unidad, cantidad, precio, origen, admitida)))


def _concepto_dict(c: ConceptoColocado) -> dict[str, Any]:
    return {
        "ranura": c.ranura, "concepto_id": c.concepto_id, "clave": c.clave, "unidad": c.unidad, "cantidad": c.cantidad,
        "cuenta": c.cuenta, "estado": c.estado, "origen": c.origen, "aviso": c.aviso, "partida_id": c.partida_id,
        "espacio_id": c.espacio_id,
    }


class ColocarElementosDeMuro(GestionarVanos):
    def __init__(
        self, *, elementos: Any, parametrico: Any, plantillas: Any | None = None, aplicar: Any | None = None, capas: Any | None = None, **deps: Any
    ) -> None:
        super().__init__(elementos=elementos, **deps)
        # El catálogo de capas de acabado (0221) y los muros de una hoja.
        self._capas = capas
        # Para medir un muro con la altura del nivel al que se pasa (0214).
        self._aplicar = aplicar
        self._parametrico = parametrico
        # Las plantillas de muro: para cambiar de una a otra.
        self._plantillas = plantillas
        # (bruto, vanos, neto) del último muro leído por `_plan`.
        self._area: tuple[Decimal, Decimal, Decimal] = (Decimal(0), Decimal(0), Decimal(0))

    async def _separacion_de_castillos(self, contexto: dict[str, Any]) -> Decimal | None:
        """El driver `separacion_castillos` vigente en la obra del muro (la separación de un castillo que la plantilla no fija)."""
        if not contexto.get("obra_id"):
            return None
        vigentes = await vigentes_de_obra(self._parametrico, UUID(str(contexto["obra_id"])))
        v = vigentes.get("separacion_castillos")
        return v.valor if v is not None else None

    async def _sembrados(self, trazo_id: UUID, plantilla: dict[str, Any] | None) -> dict[str, Decimal]:
        """Las piezas de castillo ya sembradas en el muro, por tipo K: el confinado las descuenta de las que estima (no se cuentan dos veces)."""
        return sembrados_por_tipo(await self._trazos.vanos_de_trazo(trazo_id), (plantilla["elementos"] or []) if plantilla else [])

    @staticmethod
    def _anchos(elementos: list[dict[str, Any]], catalogo: dict[str, dict[str, Any]]) -> dict[str, Decimal]:
        """Lo que ocupa cada castillo de la plantilla a lo largo del muro, por clave del elemento."""
        return {
            str(e["ref"]): ancho_de_castillo(catalogo[str(e["ref"])])
            for e in elementos
            if e.get("clase") == "castillo" and str(e.get("ref")) in catalogo
        }

    async def _plan(self, trazo_id: UUID) -> tuple[dict[str, Any], dict[str, Any], Colocacion, dict[str, dict[str, Any]]]:
        """(plantilla, contexto del trazo, lo que coloca la plantilla en este muro, los elementos por clave). Levanta 404 o 422."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("La plantilla se coloca sobre una línea (un muro).")
        plantilla = await self._trazos.plantilla_de_muro(trazo_id)
        if plantilla is None:
            raise ErrorDeCuantificacion("Este muro no tiene plantilla: elige una en su detalle para colocar sus elementos.")
        contexto = await self._elementos.contexto_de_trazo(trazo_id) or {}
        catalogo = {e["clave"]: e for e in await self._elementos.listar()}
        anchos = self._anchos(plantilla["elementos"] or [], catalogo)
        largo, altura = await self._trazos.largo_del_eje(trazo_id), await self._altura_del_muro(trazo_id)
        self._area = await area_de_muro(self._trazos, trazo_id, largo, altura)
        vanos, apoyos = vanos_de_muro(await self._trazos.vanos_de_trazo(trazo_id))
        colocacion = colocar_plantilla(
            plantilla["elementos"] or [],
            largo_m=largo,
            altura_m=altura,
            anchos_m=anchos,
            separacion_m=await self._separacion_de_castillos(contexto),
            area_m2=self._area[2],
            sembrados=await self._sembrados(trazo_id, plantilla),
            vanos=vanos,
            apoyos=apoyos,
        )
        return plantilla, contexto, colocacion, catalogo

    async def ver_colocacion(self, trazo_id: UUID) -> dict[str, Any]:
        plantilla, contexto, colocacion, catalogo = await self._plan(trazo_id)
        area = self._area
        puestos = [v for v in await self._trazos.vanos_de_trazo(trazo_id) if v.get("elemento_uid")]
        obra_id = UUID(str(contexto["obra_id"])) if contexto.get("obra_id") else None
        # Los castillos (estimados y ubicados) y las cadenas alimentan conceptos: la cadena cuenta el largo del muro en ml (no se coloca).
        grupos = [
            {
                "elemento_id": catalogo[i.ref]["id"], "ref": i.ref, "uid": i.uid, "trazo_id": trazo_id,
                "numero_de_nivel": contexto.get("numero_de_nivel"), "nivel_id": contexto.get("nivel_id"), "etapa_id": contexto.get("etapa_id"),
                "ubicacion": contexto.get("ubicacion"),
                "espacio_id": contexto.get("espacio_id"), "espacio_comparte_id": contexto.get("espacio_comparte_id"),
                "espacio_reparto_pct": contexto.get("espacio_reparto_pct"),
                **(
                    {"alto_m": i.alto_m, "piezas": i.piezas_exactas}
                    if i.clase == "castillo"
                    else {"alto_m": None, "piezas": 1, "metros": i.metros}
                ),
            }
            for i in colocacion.instancias
            if i.ref in catalogo
            and ((i.clase == "cadena" and i.metros > 0) or (i.clase == "castillo" and i.alto_m is not None and i.piezas_exactas > 0))
        ]
        conceptos: dict[str, tuple[list[ConceptoColocado], list[str]]] = {}
        if obra_id is not None and grupos:
            for g, cs, avisos in await conceptos_de_lo_colocado(
                elementos=self._elementos, parametrico=self._parametrico, obra_id=obra_id, instancias=grupos
            ):
                # Un muro compartido sale como una entrada por espacio con la misma `uid`: se juntan (cada concepto lleva su espacio y su partida).
                antes, antes_avisos = conceptos.get(g["uid"], ([], []))
                conceptos[g["uid"]] = ([*antes, *cs], [*antes_avisos, *avisos])
        avisos_generales = list(colocacion.avisos)
        # Primer artefacto muro (F3): el nivel y la etapa del muro eligen el concepto de cada parte; si se infieren del primer enlace (no son del muro) se dice.
        if contexto.get("nivel_inferido"):
            avisos_generales.append(
                "El nivel del muro se infiere de la actividad de su primer enlace, no es del muro: fíjalo en el muro para que no cambie si se reemplaza ese enlace."
            )
        elif contexto.get("nivel_id") is None:
            avisos_generales.append("El muro no tiene nivel: ningún concepto del elemento se descarta por nivel. Fija el nivel del muro.")
        origenes = {str(e.get("uid")): e.get("origen") for e in plantilla["elementos"] or []}
        elementos = []
        for i in colocacion.instancias:
            cs, avisos = conceptos.get(i.uid, ([], []))
            avisos_generales.extend(avisos)
            elementos.append(
                {
                    "uid": i.uid, "ref": i.ref, "nombre": catalogo.get(i.ref, {}).get("nombre", i.ref), "clase": i.clase, "modo": i.modo,
                    "regla": i.regla, "piezas_estimadas": i.piezas_estimadas, "piezas_sembradas": i.piezas_sembradas,
                    "piezas_contadas": i.piezas_exactas, "origen": origenes.get(i.uid),
                    "piezas": i.piezas, "alto_m": i.alto_m, "z_m": i.z_m, "metros": i.metros,
                    "posiciones_m": list(i.posiciones_m), "se_coloca": i.se_coloca,
                    "colocados": sum(int(v["piezas"]) for v in puestos if v["elemento_uid"] == i.uid),
                    "descuento_m2_por_cara": i.descuento_m2_por_cara,
                    "conceptos": [_concepto_dict(c) for c in cs],
                }
            )
        return {
            "trazo_id": trazo_id,
            "plantilla_id": plantilla["id"], "plantilla": plantilla["nombre"], "version": plantilla["version"], "tipo": plantilla["tipo"],
            "largo_m": colocacion.largo_m, "altura_m": colocacion.altura_m,
            "area_bruta_m2": area[0], "vanos_m2": area[1], "area_neta_m2": area[2], "area_usada": "neto" if area[1] > 0 else "bruto",
            "nivel": nivel_para_conceptos(contexto.get("numero_de_nivel")), "ubicacion": contexto.get("ubicacion"),
            "nivel_id": contexto.get("nivel_id"), "etapa_id": contexto.get("etapa_id"),
            "nivel_inferido": bool(contexto.get("nivel_inferido")), "etapa_inferida": bool(contexto.get("etapa_inferida")),
            "descuento_castillos_m2": await self._descuento_de_castillos(trazo_id),
            "elementos": elementos,
            "castillos_de_la_red": await self._castillos_de_la_red(trazo_id),
            "avisos": list(dict.fromkeys(avisos_generales)),
        }

    async def composicion(
        self, entrada: dict[str, Any], *, largo_m: Decimal, altura_m: Decimal | None, nivel: int | None, obra_id: UUID | None, con_precios: bool = False
    ) -> dict[str, Any]:
        """Lo que lleva un artefacto (plantilla de muro, guardada o en borrador) en un muro de muestra de este largo y esta altura: por elemento sus
        piezas, su alto, sus metros, su fórmula y el concepto del catálogo que paga cada parte con su cantidad. Con `con_precios` agrega además lo que cuesta
        (`costo`). No escribe nada. Sin obra los conceptos se eligen igual (nivel, ubicación y alto) y no se sabe en qué partidas se miden."""
        r = await self._componer(
            entrada, largo_m=largo_m, altura_m=altura_m, nivel=nivel, obra_id=obra_id, elementos=self._elementos, parametrico=self._parametrico
        )
        r["costo"] = None
        if con_precios:
            await self._costear([r], obra_id=obra_id)
        return r

    async def _componer(
        self, entrada: dict[str, Any], *, largo_m: Decimal, altura_m: Decimal | None, nivel: int | None, obra_id: UUID | None,
        elementos: Any, parametrico: Any,
    ) -> dict[str, Any]:
        datos = await normalizar_entrada_de_plantilla(elementos, entrada, self._capas)
        altura = altura_m if altura_m is not None else (Decimal(str(datos["altura_m"])) if datos.get("altura_m") else Decimal(3))
        catalogo = {e["clave"]: e for e in await elementos.listar()}
        instancias_guardadas = datos["elementos"] or []
        separacion = None
        if obra_id is not None:
            vigente = (await vigentes_de_obra(parametrico, obra_id)).get("separacion_castillos")
            separacion = vigente.valor if vigente is not None else None
        anchos = self._anchos(instancias_guardadas, catalogo)
        area = largo_m * altura
        colocacion = colocar_plantilla(
            instancias_guardadas, largo_m=largo_m, altura_m=altura, anchos_m=anchos, separacion_m=separacion, area_m2=area,
        )
        grupos = [
            {
                "elemento_id": catalogo[i.ref]["id"], "ref": i.ref, "uid": i.uid, "numero_de_nivel": nivel, "ubicacion": datos.get("ubicacion"),
                **({"alto_m": i.alto_m, "piezas": i.piezas_exactas} if i.clase == "castillo" else {"alto_m": None, "piezas": 1, "metros": i.metros}),
            }
            for i in colocacion.instancias
            if i.ref in catalogo
            and ((i.clase == "cadena" and i.metros > 0) or (i.clase == "castillo" and i.alto_m is not None and i.piezas_exactas > 0))
        ]
        conceptos: dict[str, tuple[list[ConceptoColocado], list[str]]] = {}
        avisos = list(colocacion.avisos)
        if grupos:
            for g, cs, av in await conceptos_de_lo_colocado(elementos=elementos, parametrico=parametrico, obra_id=obra_id, instancias=grupos):
                antes, antes_av = conceptos.get(g["uid"], ([], []))
                conceptos[g["uid"]] = ([*antes, *cs], [*antes_av, *av])
            if obra_id is None:
                avisos.append("Sin obra elegida no se sabe en qué partidas se miden los conceptos: se eligen por nivel, ubicación y alto.")
        descripciones: dict[str, str] = {}
        for e in {i.ref for i in colocacion.instancias if i.ref in catalogo}:
            for f in await elementos.conceptos_por_contexto(catalogo[e]["id"]):
                descripciones[str(f["clave"])] = str(f.get("descripcion") or "")
        salida = []
        for i in colocacion.instancias:
            cs, av = conceptos.get(i.uid, ([], []))
            dicts = [{**_concepto_dict(c), "descripcion": descripciones.get(c.clave, "")} for c in cs]
            if obra_id is None:
                # Sin obra no hay partida que falte: ni estado de la obra ni el aviso «no cuenta».
                for d in dicts:
                    if d["estado"] == "falta_partida":
                        av = [x for x in av if x != d["aviso"]]
                        d.update(estado="sin_obra", aviso=None)
            avisos.extend(av)
            if i.clase == "castillo":
                formula = f"{fmt(i.piezas_exactas)} pza × {fmt(i.alto_m)} m = {fmt(i.metros)} ml"
            else:
                formula = f"largo del muro {fmt(colocacion.largo_m)} m = {fmt(i.metros)} ml"
            salida.append(
                {
                    "uid": i.uid, "ref": i.ref, "nombre": catalogo.get(i.ref, {}).get("nombre", i.ref), "clase": i.clase, "modo": i.modo,
                    "regla": i.regla, "posicion": i.posicion, "piezas": i.piezas_exactas, "alto_m": i.alto_m, "metros": i.metros, "formula": formula,
                    "conceptos": dicts,
                }
            )
        # La mampostería, como en el muro trazado: el concepto lo eligen el material y el nivel, y los castillos estimados del confinado le restan.
        material = MATERIALES_DE_MURO.get(str(datos["material"]), {})
        decision = concepto_por_defecto(datos["material"], nivel)
        if decision.aviso:
            avisos.append(decision.aviso)
        castillos = m2_de_castillos_estimados(
            instancias_guardadas, tipo_de_muro=datos.get("tipo"), anchos_m=anchos, largo_m=largo_m, altura_m=altura, separacion_m=separacion, area_m2=area,
        )
        neta = max(area - castillos, Decimal(0))
        bruta = f"largo {fmt(largo_m)} m × alto {fmt(altura)} m"
        formula = f"{bruta} − castillos {_fmt2(castillos)} m² = {_fmt2(neta)} m²" if castillos > 0 else f"{bruta} = {fmt(area)} m²"
        capas = await self._capas_de_muestra(datos, largo_m=largo_m, altura_m=altura)
        return {
            "capas": capas,
            "largo_m": largo_m, "altura_m": altura, "nivel": nivel, "area_m2": area,
            "mamposteria": {
                "material": datos["material"], "material_nombre": material.get("nombre"), "concepto_clave": decision.clave,
                "unidad": "m2", "cantidad": neta, "descuento_castillos_m2": castillos, "formula": formula,
            },
            "elementos": salida,
            "avisos": list(dict.fromkeys(avisos)),
        }

    async def _capas_de_muestra(self, datos: dict[str, Any], *, largo_m: Decimal, altura_m: Decimal) -> list[dict[str, Any]]:
        """Los acabados por capas en el muro de muestra (0221): cada lado lleva la lista de la cara que le da la ubicación del artefacto, y cada
        concepto los m² de su banda que caben en la altura. Sin losas ni vanos: es una muestra."""
        por_cara = datos.get("capas")
        if not por_cara:
            return []
        caras = caras_por_ubicacion(str(datos.get("ubicacion") or ""), datos.get("partes") or [])
        renglones = []
        for lado in LADOS_DE_MURO:
            for capa in por_cara.get(caras[lado]) or []:
                for c in capa["conceptos"]:
                    desde = Decimal(str(c["desde_m"]))
                    hasta = None if c["hasta_m"] is None else Decimal(str(c["hasta_m"]))
                    alto = min(altura_m, hasta if hasta is not None else altura_m) - desde
                    if alto <= 0:
                        continue
                    renglones.append(
                        {
                            "lado": lado, "cara": caras[lado], "uid": capa["uid"], "nombre": capa["nombre"], "concepto_id": str(c["concepto_id"]),
                            "concepto_clave": c["clave"], "descripcion": "", "unidad": "m2", "desde_m": desde, "hasta_m": hasta,
                            "cantidad": (largo_m * alto).quantize(Decimal("0.001")),
                        }
                    )
        if renglones and self._capas is not None:
            fichas = await self._capas.conceptos_por_id(sorted({r["concepto_id"] for r in renglones}))
            for r in renglones:
                ficha = fichas.get(r["concepto_id"]) or {}
                r["descripcion"] = str(ficha.get("descripcion") or "")
                r["unidad"] = str(ficha.get("unidad") or "m2")
        return renglones

    async def _costear(self, composiciones: list[dict[str, Any]], *, obra_id: UUID | None) -> None:
        """Pone en cada composición lo que cuesta: precio, importe y origen de cada renglón, y el `costo` (total, por m², lo que falta). Los precios de todas las
        claves de todas las composiciones se piden en una sola consulta."""
        if self._plantillas is None:
            raise ErrorDeCuantificacion("El costo de un artefacto necesita las plantillas de muro.")
        claves: set[str] = set()
        for c in composiciones:
            if c["mamposteria"]["concepto_clave"]:
                claves.add(str(c["mamposteria"]["concepto_clave"]).upper())
            claves.update(str(x["clave"]).upper() for e in c["elementos"] for x in e["conceptos"])
            claves.update(str(x["concepto_clave"]).upper() for x in c["capas"])
        fichas: dict[str, dict[str, Any]] = {}
        partidas: dict[str, list[PartidaConPrecio]] = {}
        for f in await self._plantillas.precios_de_conceptos(obra_id, sorted(claves)):
            fichas[f["clave"]] = f
            if f["hay_partida"]:
                partidas.setdefault(f["clave"], []).append(PartidaConPrecio(f["precio_de_obra"], f["numero_de_nivel"], f["nodo_id"]))
        for c in composiciones:
            avisos: list[str] = []
            filas: list[tuple[dict[str, Any], RenglonACostear]] = []

            renglon = partial(_renglon_a_costear, fichas=fichas, partidas=partidas, avisos=avisos, filas=filas)

            m = c["mamposteria"]
            ficha = fichas.get(str(m["concepto_clave"] or "").upper())
            # La mampostería se mide en m²: un concepto del catálogo en otra unidad no se multiplica.
            renglon(
                m, m["concepto_clave"], "Mampostería", "m2", m["cantidad"], nivel=c["nivel"],
                admitida=ficha is None or ficha["unidad"] is None or str(ficha["unidad"]).lower() in _UNIDADES_DE_M2,
            )
            for e in c["elementos"]:
                if not e["conceptos"]:
                    filas.append((e, RenglonACostear(None, str(e["uid"]), "", "ml", e["metros"], None, None)))
                for x in e["conceptos"]:
                    renglon(
                        x, x["clave"], str(e["uid"]), x["unidad"], x["cantidad"], nivel=c["nivel"], nodo_id=x["partida_id"],
                        admitida=x["estado"] != "unidad_no_admitida",
                    )
                    if x["estado"] == "propuesto":
                        # Un concepto sin autorizar no tiene cantidad ni precio que valga.
                        filas[-1] = (x, RenglonACostear(x["clave"], str(e["uid"]), "", x["unidad"], x["cantidad"], None, None))
            for x in c["capas"]:
                renglon(x, x["concepto_clave"], f"Capa {x['nombre']}", x["unidad"], x["cantidad"], nivel=c["nivel"], admitida=str(x["unidad"]).lower() in _UNIDADES_DE_M2)
            costo = costear([r for _, r in filas], c["area_m2"])
            for (destino, _), r in zip(filas, costo.renglones, strict=True):
                if "conceptos" not in destino:  # un elemento sin concepto no tiene renglón propio que anotar
                    destino.update(precio=r.precio, origen_precio=r.origen, importe=r.importe)
            c["costo"] = {
                "total": costo.total, "costo_m2": costo.costo_m2, "completo": costo.completo, "sin_precio": list(costo.sin_precio),
                "no_admitidos": list(costo.no_admitidos), "avisos": list(dict.fromkeys(avisos)),
            }

    async def costos_de_las_plantillas(self, plano_id: UUID | None) -> dict[str, Any]:
        """El costo por m² de cada artefacto vigente, todos con el mismo muro de muestra (6.00 m × la altura base de cada uno, o 3.00 m) y el nivel y la obra
        de la hoja (sin hoja, solo catálogo). La biblioteca, los drivers, las partidas y los precios se leen una sola vez para todos."""
        if self._plantillas is None:
            raise ErrorDeCuantificacion("El costo de los artefactos necesita las plantillas de muro.")
        obra_id, nivel, descripcion_del_nivel = None, None, None
        if plano_id is not None:
            plano = await self._plantillas.nivel_del_plano(plano_id)
            if plano is None:
                raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
            obra_id = UUID(str(plano["obra_id"]))
            nivel = nivel_para_conceptos(plano["numero_de_nivel"])
            descripcion_del_nivel = plano["nivel_descripcion"]
        elementos = _ConMemoria(self._elementos, "listar", "conceptos_por_contexto")
        parametrico = _ConMemoria(self._parametrico, "partidas", "globales", "de_obra")
        composiciones: dict[UUID, dict[str, Any]] = {}
        fallidas: dict[UUID, str] = {}
        plantillas = await self._plantillas.listar()
        for p in plantillas:
            try:
                composiciones[p["id"]] = await self._componer(
                    dict(p), largo_m=_LARGO_DE_MUESTRA_M, altura_m=None, nivel=nivel, obra_id=obra_id, elementos=elementos, parametrico=parametrico
                )
            except ErrorDeCuantificacion as e:
                fallidas[p["id"]] = str(e)
        if composiciones:
            await self._costear(list(composiciones.values()), obra_id=obra_id)
        salida: list[dict[str, Any]] = []
        for p in plantillas:
            c = composiciones.get(p["id"])
            if c is None:
                salida.append(
                    {"plantilla_id": p["id"], "altura_m": None, "total": None, "costo_m2": None, "completo": False, "sin_precio": [],
                     "no_admitidos": [], "avisos": [fallidas[p["id"]]]}
                )
                continue
            salida.append({"plantilla_id": p["id"], "altura_m": c["altura_m"], **c["costo"]})
        return {"largo_m": _LARGO_DE_MUESTRA_M, "nivel": descripcion_del_nivel, "plantillas": salida}

    async def alcance(self, plantilla_id: UUID, plano_id: UUID) -> dict[str, Any]:
        """Manera 4 «por artefacto» (Presupuesto como catálogo guía, P3): al elegir un artefacto para trazar en un plano, qué nivel identifica (el de la hoja)
        y qué conceptos cuantifica en ese nivel, y si cada uno ya tiene su partida en el presupuesto de la obra. No escribe nada: las cantidades las siguen
        escribiendo solo los aportes del dominio al trazar (D-659); aquí solo se dice dónde van a caer."""
        if self._plantillas is None:
            raise ErrorDeCuantificacion("El alcance de un artefacto necesita las plantillas de muro.")
        p = await self._plantillas.obtener(plantilla_id)
        if p is None:
            raise PlantillaNoEncontrada(f"La plantilla de muro {plantilla_id} no existe o está fuera de tu alcance.")
        plano = await self._plantillas.nivel_del_plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        obra_id = UUID(str(plano["obra_id"]))
        numero = nivel_para_conceptos(plano["numero_de_nivel"])
        avisos: list[str] = []
        if plano["nivel_id"] is None:
            avisos.append("La hoja del plano no tiene nivel: asígnala a un nivel para que el artefacto sepa dónde cuantifica.")
        composicion = await self.composicion(dict(p), largo_m=Decimal(6), altura_m=None, nivel=numero, obra_id=obra_id)
        avisos.extend(composicion["avisos"])
        conceptos: list[dict[str, Any]] = []
        vistos: set[str] = set()

        def agregar(clave: str, *, origen: str, elemento: str | None, estado: str, unidad: str | None, descripcion: str | None) -> None:
            if clave.upper() in vistos:
                return
            vistos.add(clave.upper())
            conceptos.append({"clave": clave, "descripcion": descripcion or "", "unidad": unidad or "", "origen": origen, "elemento": elemento, "estado": estado})

        # 1. La mampostería: la decide el artefacto por material y nivel.
        decision = concepto_por_defecto(p["material"], numero)
        if decision.aviso:
            avisos.append(decision.aviso)
        if decision.clave:
            partidas = await self._elementos.actividades_de_concepto(obra_id, decision.clave)
            enlazables = [a for a in partidas if plano["nivel_id"] is None or a["nivel_id"] in (None, plano["nivel_id"])]
            agregar(decision.clave, origen="mamposteria", elemento=None, estado="cuenta" if enlazables else "falta_partida", unidad="m²", descripcion=None)
        # 2. Los conceptos de cada elemento que lleva (castillos, cadenas), elegidos por el nivel de la hoja.
        for e in composicion["elementos"]:
            for c in e["conceptos"]:
                agregar(c["clave"], origen="elemento", elemento=e["nombre"], estado=c["estado"], unidad=c["unidad"], descripcion=c["descripcion"])
        fichas = await self._plantillas.conceptos_por_clave([c["clave"] for c in conceptos])
        for c in conceptos:
            f = fichas.get(c["clave"].upper())
            if f is not None:
                c["descripcion"] = c["descripcion"] or f["descripcion"]
                c["unidad"] = f["unidad"] or c["unidad"]
        return {
            "plantilla_id": p["id"], "clave": p.get("clave"), "nombre": p["nombre"], "version": p["version"], "validacion": p["validacion"],
            "unidad": p.get("unidad"), "familia": p.get("familia"), "plano_id": plano_id,
            "nivel": (
                {"id": plano["nivel_id"], "clave": plano["nivel_clave"], "descripcion": plano["nivel_descripcion"], "numero": numero}
                if plano["nivel_id"] is not None
                else None
            ),
            "conceptos": conceptos,
            "avisos": list(dict.fromkeys(avisos)),
        }

    async def _descuento_de_castillos(self, trazo_id: UUID) -> Decimal:
        """Lo que restan por cara los castillos estimados del confinado (0154): ya está en lo que mide el muro."""
        return Decimal(str(await self._elementos.descuento_de_castillos(trazo_id)))

    async def fijar_contexto(
        self, trazo_id: UUID, *, nivel_id: UUID | None, etapa_id: UUID | None, rol: Rol, autor_id: UUID, detectada_en: datetime,
        nivel_piso_techo_id: UUID | None = None, quitar_nivel_piso_techo: bool = False,
    ) -> dict[str, Any]:
        """Fija el nivel y la etapa EXPLÍCITOS del muro (0154, F3): con ellos el concepto de cada parte y la partida donde se mide ya no dependen del primer
        enlace. Rehace las tomas de la obra. `None` en uno de los dos lo deja como estaba."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("El nivel y la etapa se fijan sobre una línea (un muro).")

        altura_del_nivel: dict[str, Any] = {}

        async def guardar() -> UUID:
            await self._elementos.fijar_contexto_del_muro(trazo_id, nivel_id=nivel_id, etapa_id=etapa_id, conservar=True)
            # Pasar el muro a otro nivel (0214) es una acción explícita sobre ESE muro: se mide de una vez con la altura de ese nivel. Si trae su alto a mano no se toca, y si lo cubre
            # una losa dibujada su nivel sale de la losa: en los dos casos se dice.
            if nivel_piso_techo_id is not None or quitar_nivel_piso_techo:
                await self._trazos.fijar_nivel_piso_techo(trazo_id, None if quitar_nivel_piso_techo else nivel_piso_techo_id)
            if nivel_piso_techo_id is not None and not quitar_nivel_piso_techo and self._aplicar is not None:
                datos = await self._aplicar.resolucion(trazo_id)
                if datos["altura_explicita_m"] is not None:
                    altura_del_nivel.update(estado="a_mano", texto="El muro trae su alto a mano: no se cambió su altura.")
                elif datos["resolucion"].con_zona:
                    altura_del_nivel.update(estado="losa", texto="Lo cubre una losa dibujada: su nivel y su altura salen de la losa.")
                else:
                    await self._aplicar.reevaluar(trazo_id, rol=rol, usuario_id=autor_id, detectada_en=detectada_en, con_nivel=True)
                    altura_del_nivel.update(estado="aplicada", texto="El muro se midió con la altura de su nuevo nivel.")
            return trazo_id

        await self._cambiar(trazo_id, rol, autor_id, detectada_en, guardar)
        contexto = await self._elementos.contexto_de_trazo(trazo_id) or {}
        return {
            "altura_del_nivel": altura_del_nivel.get("estado"), "aviso_de_altura": altura_del_nivel.get("texto"),
            "nivel_piso_techo_id": contexto.get("nivel_piso_techo_id"),
            "nivel_id": contexto.get("nivel_id"), "etapa_id": contexto.get("etapa_id"), "nivel": nivel_para_conceptos(contexto.get("numero_de_nivel")),
            "nivel_inferido": bool(contexto.get("nivel_inferido")), "etapa_inferida": bool(contexto.get("etapa_inferida")),
        }

    async def _claves_libres(self, trazo_id: UUID, cuantas: int) -> list[str]:
        usadas = {str(v["clave"]).upper() for v in await self._trazos.vanos_de_trazo(trazo_id) if not v.get("elemento_uid")}
        claves: list[str] = []
        n = 1
        while len(claves) < cuantas:
            clave = f"{_PREFIJO_DE_CASTILLO}-{n:02d}"
            if clave not in usadas:
                claves.append(clave)
            n += 1
        return claves

    async def _castillos_de_la_red(self, trazo_id: UUID) -> list[dict[str, Any]] | None:
        """Los castillos que el muro lleva en la planta si es un tramo de la red; `None` si no lo es."""
        return await self._red.castillos_que_carga(trazo_id) if self._red is not None else None

    async def colocar(self, trazo_id: UUID, *, rol: Rol, autor_id: UUID, detectada_en: datetime) -> dict[str, Any]:
        if await self._castillos_de_la_red(trazo_id) is not None:
            raise ErrorDeCuantificacion("Este muro está en la red: sus castillos ya están en la planta (los del artefacto y los que pusiste a mano). Muévelos o cámbialos ahí.")
        _, _, colocacion, _ = await self._plan(trazo_id)
        a_colocar = [i for i in colocacion.instancias if i.se_coloca]
        if not a_colocar:
            raise ErrorDeCuantificacion(
                "La plantilla de este muro no lleva castillos ubicados: no hay nada que colocar en el plano "
                "(los castillos estimados solo se cuentan)."
            )
        claves = await self._claves_libres(trazo_id, sum(i.piezas for i in a_colocar))
        quitados = 0

        async def poner() -> UUID:
            nonlocal quitados
            quitados = await self._trazos.quitar_instancias_de_plantilla(trazo_id, [i.uid for i in a_colocar])
            primero: UUID | None = None
            for i in a_colocar:
                assert i.alto_m is not None and i.ancho_m is not None
                for posicion in i.posiciones_m:
                    vano_id = await self._trazos.crear_vano(
                        trazo_id=trazo_id, clave=claves.pop(0), tipo="castillo", ancho_m=i.ancho_m, alto_m=i.alto_m,
                        antepecho_m=Decimal(0), piezas=1, posicion_m=posicion, autor_id=autor_id, elemento_uid=i.uid,
                    )
                    primero = primero or vano_id
            assert primero is not None
            return primero

        r: VanoCambiado = await self._cambiar(trazo_id, rol, autor_id, detectada_en, poner)
        return {
            "colocados": sum(i.piezas for i in a_colocar),
            "reemplazados": quitados,
            "recalculos": r.recalculos,
            "descuento_m2_por_cara": sum((i.descuento_m2_por_cara for i in a_colocar), Decimal(0)),
        }

    async def retirar(self, trazo_id: UUID, *, rol: Rol, autor_id: UUID, detectada_en: datetime) -> dict[str, Any]:
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        quitados = 0
        plantilla = await self._trazos.plantilla_de_muro(trazo_id)
        # Solo lo que la plantilla coloca (sus castillos ubicados): un castillo sembrado a mano de otro K no se toca.
        uids = [str(e["uid"]) for e in (plantilla["elementos"] if plantilla else []) or [] if e.get("clase") == "castillo" and e.get("modo") == "ubicado"]

        async def quitar() -> UUID:
            nonlocal quitados
            quitados = await self._trazos.quitar_instancias_de_plantilla(trazo_id, uids if plantilla is not None else None)
            return trazo_id

        r = await self._cambiar(trazo_id, rol, autor_id, detectada_en, quitar)
        return {"retirados": quitados, "recalculos": r.recalculos}

    # --- Cambiar de plantilla sin perder lo medido --------------------------------------------------------------------

    async def _estimado_de(
        self,
        plantilla: dict[str, Any] | None,
        *,
        largo: Decimal,
        altura: Decimal,
        separacion: Decimal | None,
        area_m2: Decimal,
        sembrados: dict[str, Decimal],
        vanos: list[dict[str, Any]],
        catalogo: dict[str, dict[str, Any]],
    ) -> Colocacion | None:
        """Lo que la plantilla cuenta en este muro sin colocarlo (castillos estimados y cadenas); `None` si la plantilla no cabe en el muro."""
        if plantilla is None:
            return None
        elementos = [e for e in plantilla["elementos"] or [] if e.get("clase") == "cadena" or (e.get("clase") == "castillo" and e.get("modo") == "estimado")]
        aberturas, apoyos = vanos_de_muro(vanos)
        try:
            return colocar_plantilla(
                elementos, largo_m=largo, altura_m=altura, anchos_m=self._anchos(elementos, catalogo), separacion_m=separacion, area_m2=area_m2,
                sembrados=sembrados, vanos=aberturas, apoyos=apoyos,
            )
        except ErrorDeCuantificacion:
            return None

    @staticmethod
    def _efectos(antes: Colocacion | None, despues: Colocacion | None) -> list[dict[str, Any]]:
        """Qué elementos que la plantilla cuenta (castillos estimados y cadenas) dejan de contarse, empiezan o siguen."""
        previos = {i.uid: i for i in (antes.instancias if antes else [])}
        nuevos = {i.uid: i for i in (despues.instancias if despues else [])}
        salida: list[dict[str, Any]] = []
        for uid in dict.fromkeys([*previos, *nuevos]):
            i = nuevos.get(uid) or previos[uid]
            efecto = "sigue" if uid in previos and uid in nuevos else ("nuevo" if uid in nuevos else "deja")
            salida.append(
                {
                    "uid": uid, "ref": i.ref, "clase": i.clase, "efecto": efecto, "regla": i.regla,
                    "piezas": i.piezas_exactas if i.clase == "castillo" else Decimal(0), "metros": i.metros,
                    "piezas_estimadas": i.piezas_estimadas, "piezas_sembradas": i.piezas_sembradas,
                }
            )
        return salida

    async def version_vigente(self, trazo_id: UUID) -> dict[str, Any]:
        """La plantilla del muro frente a la versión vigente de la misma plantilla (C4). Un muro ya medido conserva la versión que eligió (Q9);
        si hay una más nueva se ofrece «actualizar a la versión vigente», que pasa por `ver_cambio` (qué cambia) y `cambiar_plantilla`. No cambia nada."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("La plantilla se consulta sobre una línea (un muro).")
        actual = await self._trazos.plantilla_de_muro(trazo_id)
        if actual is None or self._plantillas is None:
            return {"trazo_id": trazo_id, "actual": None, "vigente": None, "hay_version_nueva": False}
        versiones = await self._plantillas.versiones(actual["raiz_id"])
        # A lo que se puede actualizar un muro es a la última versión AUTORIZADA (D-661): la vigente puede estar en revisión.
        a_la_que_se_traza = autorizacion_del_artefacto(versiones)["se_traza_con_id"]
        vigente = next((v for v in versiones if v["id"] == a_la_que_se_traza), None)

        def ficha(p: dict[str, Any]) -> dict[str, Any]:
            return {"id": p["id"], "nombre": p["nombre"], "version": p["version"], "tipo": p["tipo"]}

        return {
            "trazo_id": trazo_id,
            "actual": ficha(actual),
            "vigente": ficha(vigente) if vigente is not None else None,
            "hay_version_nueva": vigente is not None and vigente["id"] != actual["id"],
        }

    async def ver_cambio(self, trazo_id: UUID, hacia_id: UUID) -> dict[str, Any]:
        """Qué cambia si el muro pasa a la plantilla `hacia_id`: el tipo, el material y la ubicación; los castillos estimados y las cadenas
        que dejan de contarse, empiezan o siguen; los castillos ya sembrados; y lo que se conserva. No cambia nada."""
        if await self._trazos.obtener(trazo_id) is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no existe o no está en tu alcance.")
        if not await self._trazos.es_linea(trazo_id):
            raise ErrorDeCuantificacion("La plantilla se cambia sobre una línea (un muro).")
        hacia = await self._plantillas.obtener(hacia_id) if self._plantillas is not None else None
        if hacia is None:
            raise PlantillaNoEncontrada(f"La plantilla de muro {hacia_id} no existe o está fuera de tu alcance.")
        actual = await self._trazos.plantilla_de_muro(trazo_id)
        clasificacion = await self._trazos.clasificacion_de_muro(trazo_id)
        contexto = await self._elementos.contexto_de_trazo(trazo_id) or {}
        largo, altura = await self._trazos.largo_del_eje(trazo_id), await self._altura_del_muro(trazo_id)
        separacion = await self._separacion_de_castillos(contexto)
        neta = (await area_de_muro(self._trazos, trazo_id, largo, altura))[2]
        vanos = await self._trazos.vanos_de_trazo(trazo_id)
        catalogo = {e["clave"]: e for e in await self._elementos.listar()}
        # Los castillos ya sembrados se conservan y la plantilla de confinado no los cuenta otra vez (se descuentan, por tipo K, de los que estima).
        por_tipo = sembrados_por_tipo(vanos, (actual["elementos"] or []) if actual else [])
        por_tipo_hacia = sembrados_por_tipo(vanos, hacia["elementos"] or [])
        efectos = self._efectos(
            await self._estimado_de(actual, largo=largo, altura=altura, separacion=separacion, area_m2=neta, sembrados=por_tipo, vanos=vanos, catalogo=catalogo),
            await self._estimado_de(hacia, largo=largo, altura=altura, separacion=separacion, area_m2=neta, sembrados=por_tipo_hacia, vanos=vanos, catalogo=catalogo),
        )
        sembrados = [v for v in vanos if v["tipo"] == "castillo" and v.get("elemento_uid")]
        otros = [v for v in vanos if not (v["tipo"] == "castillo" and v.get("elemento_uid"))]
        por_colocar = sum(
            1 for e in hacia["elementos"] or [] if e.get("clase") == "castillo" and e.get("modo") == "ubicado"
        )
        cambia = [
            {"campo": campo, "de": clasificacion.get(campo), "a": hacia[campo]}
            for campo in ("tipo", "material", "ubicacion")
            if clasificacion.get(campo) != hacia[campo]
        ]
        avisos: list[str] = []
        if actual is not None and actual["id"] == hacia["id"]:
            avisos.append("El muro ya tiene esta plantilla.")
        if any(e["clase"] == "castillo" and e["efecto"] == "deja" for e in efectos):
            avisos.append("Los castillos que la plantilla actual estimaba dejan de contarse por regla.")
        if hacia["tipo"] == "con_cadena" and any(e["clase"] == "castillo" and e["efecto"] == "deja" for e in efectos):
            avisos.append("La plantilla nueva es de «muros y cadena»: los castillos reales se siembran uno por uno en el plano, cada uno de su tipo K.")
        if hacia["tipo"] == "confinado" and sembrados:
            for e in efectos:
                if e["clase"] == "castillo" and e["efecto"] != "deja" and e["piezas_sembradas"] > 0:
                    avisos.append(
                        f"Castillos {e['ref']}: estimados {piezas_en_texto(e['piezas_estimadas'])}, sembrados {piezas_en_texto(e['piezas_sembradas'])}, "
                        f"contados {piezas_en_texto(e['piezas'])}. "
                        "Los sembrados se conservan y no se cuentan dos veces."
                    )
            avisos.append(
                f"El muro tiene {len(sembrados)} castillo{'s' if len(sembrados) != 1 else ''} sembrado{'s' if len(sembrados) != 1 else ''}: "
                "se conservan y la plantilla nueva no los cuenta otra vez (descuenta, por tipo K, los sembrados de los que estima). "
                "Solo se retiran si tú lo pides."
            )
        if hacia["tipo"] == "con_cadena" and por_colocar:
            avisos.append("La plantilla nueva lleva castillos ubicados: colócalos con «Colocar los elementos de la plantilla».")
        if hacia["tipo"] != "con_cadena" and hacia["tipo"] != "confinado":
            avisos.append("Un muro de tabique no lleva castillos ni cadenas.")
        if hacia["validacion"] != "validada":
            avisos.append("La plantilla nueva aún está por validar: es provisional.")
        try:
            exigir_que_se_pueda_trazar(hacia_id, await self._plantillas.versiones(hacia["raiz_id"]))
        except ErrorDePlantillaDeMuro as e:
            avisos.append(str(e))
        acabado_capturado = clasificacion.get("acabado") is not None
        if acabado_capturado:
            avisos.append("El acabado ya capturado se conserva: la plantilla es la guía (tipo, material, ubicación y elementos), no pisa el acabado.")
        conserva = [f"La medición del muro ({altura:g} m de alto × {largo:.2f} m de largo)."]
        if otros:
            conserva.append(f"{len(otros)} vano{'s' if len(otros) != 1 else ''} (puertas, ventanas, pasos y castillos a mano sin elemento).")
        if acabado_capturado:
            conserva.append("El acabado ya capturado (por cara y capa).")
        if sembrados:
            conserva.append(f"{len(sembrados)} castillo{'s' if len(sembrados) != 1 else ''} sembrado{'s' if len(sembrados) != 1 else ''} con su elemento.")
        return {
            "trazo_id": trazo_id,
            "de": None if actual is None else {"id": actual["id"], "nombre": actual["nombre"], "version": actual["version"], "tipo": actual["tipo"]},
            "hacia": {"id": hacia["id"], "nombre": hacia["nombre"], "version": hacia["version"], "tipo": hacia["tipo"]},
            "cambia": cambia, "efectos": efectos, "acabado_se_conserva": acabado_capturado,
            "castillos_sembrados": len(sembrados), "castillos_por_colocar": por_colocar,
            "conserva": conserva, "avisos": list(dict.fromkeys(avisos)),
        }

    async def _poner_plantilla(self, trazo_id: UUID, hacia: dict[str, Any]) -> None:
        """El muro toma el tipo, el material, la ubicación y la versión de la plantilla (sin confirmar la transacción ni rehacer cantidades)."""
        clasificacion = await self._trazos.clasificacion_de_muro(trazo_id)
        await self._trazos.clasificar_muro(
            trazo_id=trazo_id, tipo=hacia["tipo"], material=hacia["material"],
            # La plantilla es la guía, no pisa el acabado ya capturado; sin acabado capturado toma el de la plantilla.
            acabado=clasificacion["acabado"] if clasificacion.get("acabado") is not None else acabado_normalizado(hacia["acabado"]),
            ubicacion=hacia["ubicacion"], plantilla_id=hacia["id"],
        )

    # ── Los muros de una hoja a la versión vigente de su artefacto (0221) ──────────────────────────

    async def _por_actualizar(self, plano_id: UUID, plantilla_id: UUID) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        """La versión a la que se actualiza (la última autorizada), las versiones del artefacto y los muros de la hoja con una anterior."""
        if self._plantillas is None or self._capas is None:
            raise ErrorDeCuantificacion("Actualizar los muros de una hoja necesita las plantillas de muro.")
        if await self._plantillas.nivel_del_plano(plano_id) is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        plantilla = await self._plantillas.obtener(plantilla_id)
        if plantilla is None:
            raise PlantillaNoEncontrada(f"La plantilla de muro {plantilla_id} no existe o está fuera de tu alcance.")
        versiones = await self._plantillas.versiones(plantilla["raiz_id"])
        a_la_que_se_traza = autorizacion_del_artefacto(versiones)["se_traza_con_id"]
        hacia = next((v for v in versiones if v["id"] == a_la_que_se_traza), None)
        if hacia is None:
            exigir_que_se_pueda_trazar(plantilla_id, versiones)  # dice qué le falta al artefacto
            raise ErrorDeCuantificacion("El artefacto no tiene una versión con la que se pueda trazar.")
        anteriores = [v["id"] for v in versiones if int(v["version"]) < int(hacia["version"])]
        muros = await self._capas.muros_del_plano(plano_id, anteriores) if anteriores else []
        return hacia, versiones, muros

    async def ver_actualizacion(self, plano_id: UUID, plantilla_id: UUID) -> dict[str, Any]:
        """Cuántos muros de la hoja usan una versión anterior del artefacto y qué cambiaría. No escribe."""
        hacia, versiones, muros = await self._por_actualizar(plano_id, plantilla_id)
        usadas = {m["muro_plantilla_id"] for m in muros}
        anteriores = [v for v in versiones if v["id"] in usadas]
        cambia: list[dict[str, Any]] = []
        for campo in ("tipo", "material", "ubicacion"):
            for de in sorted({str(v[campo]) for v in anteriores if v[campo] != hacia[campo]}):
                cambia.append({"campo": campo, "de": de, "a": hacia[campo]})
        antes = max(anteriores, key=lambda v: int(v["version"]), default=None)
        capas_antes = antes.get("capas") if antes else None
        avisos = [] if muros else ["No hay muros de esta hoja con una versión anterior de este artefacto."]
        return {
            "plano_id": plano_id, "hacia": {"id": hacia["id"], "nombre": hacia["nombre"], "version": hacia["version"], "tipo": hacia["tipo"]},
            "muros": len(muros), "trazos": [m["trazo_id"] for m in muros], "desde_versiones": sorted({int(v["version"]) for v in anteriores}),
            "cambia": cambia, "cambian_las_capas": any(v.get("capas") != hacia.get("capas") for v in anteriores),
            "capas_antes": capas_antes, "capas_despues": hacia.get("capas"), "avisos": avisos,
        }

    async def actualizar_los_del_plano(
        self, plano_id: UUID, plantilla_id: UUID, *, rol: Rol, autor_id: UUID, detectada_en: datetime
    ) -> dict[str, Any]:
        """Pasa a la versión vigente todos los muros de la hoja que usan una anterior, en UNA transacción, y rehace las cantidades una vez. Lo
        ajustado a mano en cada muro se conserva."""
        hacia, _, muros = await self._por_actualizar(plano_id, plantilla_id)
        trazos = [m["trazo_id"] for m in muros]

        async def aplicar() -> UUID:
            for trazo_id in trazos:
                await self._poner_plantilla(trazo_id, hacia)
            return UUID(str(trazos[0]))

        if trazos:
            await self._cambiar_varios(trazos, rol, detectada_en, aplicar)
        ficha = {"id": hacia["id"], "nombre": hacia["nombre"], "version": hacia["version"], "tipo": hacia["tipo"]}
        return {"plano_id": plano_id, "hacia": ficha, "actualizados": len(trazos), "trazos": trazos}

    async def cambiar_plantilla(
        self, trazo_id: UUID, hacia_id: UUID, *, retirar_castillos: bool, rol: Rol, autor_id: UUID, detectada_en: datetime
    ) -> dict[str, Any]:
        """El muro pasa a la plantilla `hacia_id`: toma su tipo, material y ubicación y guarda la versión (Q9). El acabado ya capturado se
        conserva (la plantilla es la guía). La medición y los vanos se conservan; los castillos sembrados solo se quitan con
        `retirar_castillos`. Rehace lo que los conceptos toman."""
        antes = await self.ver_cambio(trazo_id, hacia_id)
        hacia = await self._plantillas.obtener(hacia_id)
        assert hacia is not None
        # Solo se traza lo autorizado (D-661): antes de escribir nada.
        exigir_que_se_pueda_trazar(hacia_id, await self._plantillas.versiones(hacia["raiz_id"]))
        retirados = 0

        async def aplicar() -> UUID:
            nonlocal retirados
            await self._poner_plantilla(trazo_id, hacia)
            if retirar_castillos:
                retirados = await self._trazos.quitar_instancias_de_plantilla(trazo_id)
            return trazo_id

        r = await self._cambiar(trazo_id, rol, autor_id, detectada_en, aplicar)
        return {
            "antes": antes["de"], "despues": antes["hacia"], "retirados": retirados,
            "conservados": 0 if retirar_castillos else antes["castillos_sembrados"],
            "recalculos": r.recalculos, "avisos": antes["avisos"],
        }
