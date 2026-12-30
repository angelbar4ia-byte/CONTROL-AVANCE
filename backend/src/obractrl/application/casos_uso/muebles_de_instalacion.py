"""Los muebles de instalación completos (I1): darlos de alta, sus juegos y ponerlos de un clic.

Los muebles son artefactos generales de punto: aquí no hay otro motor. Se cargan con `GestionarArtefactos.crear` y se colocan con `ColocarArtefactos.colocar`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    PlanoNoEncontrado,
    PlanoSinEscala,
)
from obractrl.domain.cuantificacion.artefacto_general import (
    ErrorDeArtefactoGeneral,
    exigir_que_edita,
)
from obractrl.domain.cuantificacion.lineas_principales_datos import (
    GRUPO_DE_LAS_LINEAS,
    LINEAS,
)
from obractrl.domain.cuantificacion.muebles import acomodar
from obractrl.domain.cuantificacion.muebles_de_instalacion_datos import JUEGOS, MUEBLES
from obractrl.domain.cuantificacion.muro_plantilla import autorizacion_del_artefacto

__all__ = ["CargarMuebles", "GestionarJuegos"]


class CargarMuebles:
    """Da de alta los muebles y las líneas principales que falten en la organización. Se puede repetir: lo que ya está (por su clave) no se toca."""

    def __init__(self, *, artefactos: Any, repo: Any, muebles: Any, juegos: GestionarJuegos, catalogos: Any, uow: Any) -> None:
        # El catálogo de unidades y familias de artefacto: el grupo de la paleta es la familia.
        self._catalogos = catalogos
        self._uow = uow
        self._artefactos = artefactos
        self._repo = repo
        self._muebles = muebles
        self._juegos = juegos

    async def ejecutar(self, *, autor_id: UUID, rol: str) -> dict[str, Any]:
        exigir_que_edita(rol)
        ya: set[str] = set()
        nombres: set[str] = set()
        for a in await self._repo.listar():
            ya.update(str(x).upper() for x in (a["clave"], a["clave_propuesta"]) if x)
            nombres.add(str(a["nombre"]).casefold())
        claves = sorted({c for m in MUEBLES for e in m[5] for c, _ in e[5]} | {c for x in LINEAS for c, _ in x[5]})
        catalogo = await self._muebles.conceptos_por_clave(claves)
        async with self._uow:
            await self._catalogos.asegurar_unidad("pza", "Pieza", autor_id)
            for grupo in (*dict.fromkeys(m[2] for m in MUEBLES), GRUPO_DE_LAS_LINEAS):
                await self._catalogos.asegurar_familia(grupo, autor_id)
            await self._uow.commit()
        creados: list[dict[str, Any]] = []
        omitidos: list[dict[str, Any]] = []
        existentes = 0
        for propuesta, nombre, grupo, simbolo, tipos, elementos in MUEBLES:
            if propuesta in ya:
                existentes += 1
                continue
            if nombre.casefold() in nombres:
                motivo = f"Ya hay un artefacto llamado «{nombre}»: no se dio de alta. Cámbiale el nombre y vuelve a cargar."
                omitidos.append({"mueble": nombre, "elemento": None, "motivo": motivo})
                continue
            puestos = []
            for elemento, servicio, lugar, cantidad, va_en, equivalentes in elementos:
                conceptos = [
                    {"concepto_id": f["id"], "etiqueta": etiqueta} for clave, etiqueta in equivalentes
                    if (f := catalogo.get(clave)) is not None and f["activo"]
                ]
                if not conceptos:
                    lista = ", ".join(c for c, _ in equivalentes)
                    omitidos.append(
                        {"mueble": nombre, "elemento": elemento, "motivo": f"Ningún concepto está activo en el catálogo: {lista}."}
                    )
                    continue
                puestos.append(
                    {
                        "nombre": elemento, "servicio": servicio, "lugar": lugar, "regla": "por_pieza", "cantidad": Decimal(cantidad),
                        "tipos": list(va_en) if va_en is not None else None, "conceptos": conceptos,
                    }
                )
            if not puestos:
                omitidos.append({"mueble": nombre, "elemento": None, "motivo": "No se dio de alta: ninguno de sus conceptos está en el catálogo."})
                continue
            creado = await self._artefactos.crear(
                {
                    "nombre": nombre, "forma": "punto", "tipos": [{"clave": c, "nombre": n} for c, n in tipos], "elementos": puestos,
                    "simbolo": simbolo, "clave_propuesta": propuesta, "unidad": "pza", "familia": grupo,
                },
                autor_id=autor_id, rol=rol,
            )
            creados.append({"id": creado["id"], "nombre": nombre, "grupo": grupo})
        for propuesta, nombre, simbolo, servicio, recibe, equivalentes in LINEAS:
            if propuesta in ya:
                existentes += 1
                continue
            if nombre.casefold() in nombres:
                motivo = f"Ya hay un artefacto llamado «{nombre}»: no se dio de alta. Cámbiale el nombre y vuelve a cargar."
                omitidos.append({"mueble": nombre, "elemento": None, "motivo": motivo})
                continue
            conceptos = [
                {"concepto_id": f["id"], "cubre_m": Decimal(metros)} for clave, metros in equivalentes
                if (f := catalogo.get(clave)) is not None and f["activo"]
            ]
            if not conceptos:
                omitidos.append({"mueble": nombre, "elemento": None, "motivo": "No se dio de alta: ninguno de sus conceptos está en el catálogo."})
                continue
            linea = {
                "nombre": nombre, "servicio": servicio, "lugar": "donde_arranca", "regla": "por_largo", "cantidad": Decimal(1),
                "recibe_recorridos": recibe, "conceptos": conceptos,
            }
            creado = await self._artefactos.crear(
                {
                    "nombre": nombre, "forma": "linea", "elementos": [linea], "simbolo": simbolo, "clave_propuesta": propuesta, "unidad": "pza",
                    "familia": GRUPO_DE_LAS_LINEAS,
                },
                autor_id=autor_id, rol=rol,
            )
            creados.append({"id": creado["id"], "nombre": nombre, "grupo": GRUPO_DE_LAS_LINEAS})
        juegos, sin_armar = await self._juegos.sembrar(autor_id=autor_id)
        return {"creados": creados, "existentes": existentes, "omitidos": omitidos + sin_armar, "juegos_creados": juegos}


class GestionarJuegos:
    """Varios muebles con su acomodo, que se ponen de un clic."""

    def __init__(self, *, repo: Any, muebles: Any, colocar: Any, uow: Any) -> None:
        self._repo = repo
        self._muebles = muebles
        self._colocar = colocar
        self._uow = uow

    async def _raices(self) -> dict[str, list[dict[str, Any]]]:
        versiones: dict[str, list[dict[str, Any]]] = {}
        for v in await self._repo.todas_las_versiones():
            versiones.setdefault(str(v["raiz_id"]), []).append(v)
        return versiones

    async def _armados(self, juego_id: UUID | None = None) -> list[dict[str, Any]]:
        """Cada juego con sus piezas: cuál versión se pondría de cada una y si todas se pueden poner."""
        juegos = await self._muebles.juegos(juego_id)
        versiones = await self._raices()
        vigentes = {str(a["raiz_id"]): a for a in await self._repo.listar()}
        salida = []
        for juego in juegos:
            piezas = []
            for p in juego["piezas"]:
                suyas = versiones.get(str(p["raiz_id"])) or []
                actual = vigentes[str(p["raiz_id"])]
                piezas.append(
                    {
                        "raiz_id": p["raiz_id"], "artefacto_id": autorizacion_del_artefacto(suyas)["se_traza_con_id"], "nombre": actual["nombre"],
                        "giro_grados": float(p.get("giro_grados") or 0), "simbolo": actual["simbolo"], "tipo": p["tipo"], "dx_m": float(p["dx_m"]), "dy_m": float(p["dy_m"]),
                    }
                )
            faltan = list(dict.fromkeys(p["nombre"] for p in piezas if p["artefacto_id"] is None))
            salida.append({**juego, "piezas": piezas, "faltan": faltan, "listo": bool(piezas) and not faltan})
        return salida

    async def listar(self) -> list[dict[str, Any]]:
        return await self._armados()

    async def sembrar(self, *, autor_id: UUID) -> tuple[int, list[dict[str, Any]]]:
        """Los juegos de fábrica que falten. Uno al que le falta un mueble no se arma a medias: se dice."""
        ya = {str(j["nombre"]).casefold() for j in await self._muebles.juegos()}
        por_nombre: dict[str, Any] = {}
        por_clave = {str(x).upper(): a for a in await self._repo.listar() for x in (a["clave"], a["clave_propuesta"]) if x}
        for propuesta, nombre, *_ in MUEBLES:
            if propuesta in por_clave:
                por_nombre[nombre] = por_clave[propuesta]["raiz_id"]
        creados, omitidos = 0, []
        async with self._uow:
            for orden, (juego, piezas) in enumerate(JUEGOS):
                if juego.casefold() in ya:
                    continue
                faltan = [n for n, _, _ in piezas if n not in por_nombre]
                if faltan:
                    omitidos.append({"mueble": juego, "elemento": None, "motivo": "No se armó el juego: falta " + ", ".join(faltan) + "."})
                    continue
                await self._muebles.crear_juego(
                    juego_id=uuid.uuid4(), nombre=juego, orden=orden, autor_id=autor_id,
                    piezas=[{"raiz_id": por_nombre[n], "tipo": None, "dx_m": x, "dy_m": y} for n, x, y in piezas],
                )
                creados += 1
            await self._uow.commit()
        return creados, omitidos

    async def guardar(self, *, nombre: str, colocado_ids: Sequence[UUID], autor_id: UUID, rol: str) -> dict[str, Any]:
        """Un juego nuevo con lo que se seleccionó en el plano, conservando su acomodo."""
        exigir_que_edita(rol)
        nombre = " ".join(nombre.split())
        if not 1 <= len(nombre) <= 60:
            raise ErrorDeArtefactoGeneral("Ponle al juego un nombre de 60 letras como máximo.")
        pedidos = list(dict.fromkeys(colocado_ids))
        puntos = {str(p["id"]): p for p in await self._muebles.puntos(pedidos)}
        if not pedidos or len(puntos) != len(pedidos):
            raise ErrorDeArtefactoGeneral("Un juego se arma con muebles puestos en puntos del plano.")
        hojas = {p["plano_id"] for p in puntos.values()}
        if len(hojas) != 1:
            raise ErrorDeArtefactoGeneral("Elige muebles de una sola hoja.")
        plano = await self._repo.plano(next(iter(hojas)))
        if plano is None or plano["escala"] is None:
            raise PlanoSinEscala("Este plano no tiene escala calibrada: calibra la escala para guardar el acomodo.")
        escala = float(plano["escala"])
        fichas = {a["id"]: a for a in await self._repo.por_ids(sorted({str(p["artefacto_id"]) for p in puntos.values()}))}
        origen = puntos[str(pedidos[0])]["geojson"]["coordinates"]
        piezas = [
            {
                "raiz_id": fichas[p["artefacto_id"]]["raiz_id"], "tipo": p["tipo"], "giro_grados": float(p["giro_grados"] or 0),
                "dx_m": round((p["geojson"]["coordinates"][0] - origen[0]) * escala, 3),
                "dy_m": round((p["geojson"]["coordinates"][1] - origen[1]) * escala, 3),
            }
            for p in (puntos[str(i)] for i in pedidos)
        ]
        juego_id = uuid.uuid4()
        orden = len(await self._muebles.juegos())
        async with self._uow:
            await self._muebles.crear_juego(juego_id=juego_id, nombre=nombre, orden=orden, piezas=piezas, autor_id=autor_id)
            await self._uow.commit()
        return (await self._armados(juego_id))[0]

    async def eliminar(self, juego_id: UUID, *, rol: str) -> None:
        exigir_que_edita(rol)
        async with self._uow:
            if not await self._muebles.eliminar_juego(juego_id):
                raise ErrorDeArtefactoGeneral("Ese juego ya no existe.")
            await self._uow.commit()

    async def colocar(
        self, plano_id: UUID, juego_id: UUID, *, version_plano: int, fuente: str, punto_wkt: str, autor_id: UUID
    ) -> dict[str, Any]:
        """Un clic pone el juego entero dentro del cuarto de ese punto, sin encimar las piezas: todo o nada."""
        juegos = await self._armados(juego_id)
        if not juegos:
            raise ErrorDeArtefactoGeneral("Ese juego ya no existe.")
        juego = juegos[0]
        if not juego["listo"]:
            falta = ", ".join(f"«{n}»" for n in juego["faltan"]) or "ninguna pieza"
            raise ErrorDeArtefactoGeneral(f"No se colocó nada: falta validar {falta}.")
        plano = await self._repo.plano(plano_id)
        if plano is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        if plano["escala"] is None:
            raise PlanoSinEscala("Este plano no tiene escala calibrada: calibra la escala antes de poner un juego.")
        [(tipo, motivo)] = await self._repo.motivos_de_las_geometrias([punto_wkt])
        if motivo is not None or tipo != "ST_Point":
            raise ErrorDeArtefactoGeneral("Un juego se pone con un punto del plano.")
        coords = punto_wkt[punto_wkt.index("(") + 1 : punto_wkt.rindex(")")].split()
        cuarto = await self._muebles.cuarto_en(plano_id, punto_wkt)
        acomodo = acomodar(
            (float(coords[0]), float(coords[1])), [(p["dx_m"], p["dy_m"]) for p in juego["piezas"]], escala_m_por_unidad=float(plano["escala"]),
            cuarto=cuarto["contorno"] if cuarto else None, ocupados=await self._muebles.puntos_de_los_muebles(plano_id),
        )
        instancias = [
            {
                "artefacto_id": p["artefacto_id"], "tipo": p["tipo"], "geometria_wkt": f"POINT({x:.6f} {y:.6f})",
                "espacio_id": cuarto["espacio_id"] if cuarto else None,
                # Si el juego se giró para caber, cada símbolo gira con él.
                "giro_grados": (p["giro_grados"] + acomodo.giro_grados) % 360,
            }
            for p, (x, y) in zip(juego["piezas"], acomodo.puntos, strict=True)
        ]
        colocados = await self._colocar.colocar(
            plano_id, None, version_plano=version_plano, fuente=fuente, instancias=instancias, autor_id=autor_id
        )
        aviso = None
        if cuarto is None:
            aviso = "Ahí no hay un cuarto dibujado: quedaron alrededor del punto. Arrástralos a su lugar."
        elif acomodo.apretado:
            aviso = "No cupieron separados en el cuarto: acomódalos a mano."
        return {"colocados": colocados, "aviso": aviso}
