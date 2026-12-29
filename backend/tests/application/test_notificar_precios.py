"""Lo que dicen los avisos de precio y lo que se callan. Sin BD ni red."""

from __future__ import annotations

import uuid
from typing import Any

from obractrl.application.casos_uso.notificar_precios import NotificarPrecios
from obractrl.application.eventos import (
    PrecioDevuelto,
    PrecioPorAutorizar,
    PreciosPedidos,
    PreciosResueltos,
)

ANA, BETO, CARLA = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
"""Proyectos, Costos y Control de obra."""


class _Precios:
    def __init__(self, pendientes: list[dict[str, Any]] | None = None, resueltas: list[dict[str, Any]] | None = None) -> None:
        self.pendientes, self.resueltas = pendientes or [], resueltas or []

    async def solicitudes(self, estado: str | None) -> list[dict[str, Any]]:
        assert estado == "pendiente"
        return self.pendientes

    async def conceptos(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
        return {i: {"clave": "MUR-1", "descripcion": "Muro"} for i in ids}

    async def tomar_por_avisar(self) -> list[dict[str, Any]]:
        tomadas, self.resueltas = self.resueltas, []
        return tomadas


class _Usuarios:
    def __init__(self, *, con_correo: bool = True) -> None:
        self.con_correo = con_correo

    async def listar(self, *, rol: str | None = None) -> list[dict[str, Any]]:
        ids = {"proyectos": ANA, "costos": BETO, "control_obra": CARLA}
        return [{"id": ids[rol or ""], "estatus": "activo"}, {"id": uuid.uuid4(), "estatus": "inactivo"}]

    async def correos_de(self, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
        return [{"id": i, "email": f"{i}@x.mx"} for i in ids] if self.con_correo else []

    async def tokens_push_de(self, ids: list[uuid.UUID]) -> list[str]:
        return [f"t-{i}" for i in ids] if self.con_correo else []


class _Uow:
    async def __aenter__(self) -> _Uow:
        return self

    async def __aexit__(self, *_: object) -> None: ...

    async def commit(self) -> None: ...


class _Salida:
    def __init__(self) -> None:
        self.enviados: list[Any] = []

    async def enviar(self, mensaje: Any) -> bool:
        self.enviados.append(mensaje)
        return True


def _armar(precios: _Precios, usuarios: _Usuarios | None = None) -> tuple[NotificarPrecios, _Salida, _Salida]:
    correo, push = _Salida(), _Salida()
    caso = NotificarPrecios(precios=precios, usuarios=usuarios or _Usuarios(), correo=correo, uow=_Uow(), push=push)  # type: ignore[arg-type]
    return caso, correo, push


def _pedida(**otros: Any) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(), "concepto_id": uuid.uuid4(), "concepto_clave": "MUR-1", "descripcion": "Muro <de> block", "nota": None,
        "hoja_folio": "PRE-1", "hoja_nombre": "Casa", "pedida_por": "Ana", **otros,
    }


def _resuelta(**otros: Any) -> dict[str, Any]:
    return {
        "pedida_por": ANA, "resuelta_por": BETO, "estado": "atendida", "respuesta": None, "clave": "MUR-1", "descripcion": "Muro",
        "hoja": "PRE-1 · Casa", "le_faltan": 0, **otros,
    }


async def test_el_correo_escapa_lo_que_alguien_escribio_y_el_telefono_no_dice_que_es() -> None:
    pedida = _pedida(nota="Urge <b>hoy</b>")
    caso, correo, push = _armar(_Precios([pedida, _pedida()]))
    assert await caso.pedidos(PreciosPedidos((pedida["id"],), BETO))
    [enviado] = correo.enviados
    # Beto lo pidió: solo le llega a Carla. La otra solicitud ya se había avisado.
    assert enviado.para == (f"{CARLA}@x.mx",) and enviado.asunto == "Precio pedido: MUR-1"
    assert "Muro <de> block" in enviado.texto and "<de>" not in enviado.html and "<b>" not in enviado.html
    [aviso] = push.enviados
    assert "MUR-1" not in aviso.titulo + aviso.cuerpo and "Casa" not in aviso.cuerpo and aviso.datos == {"tipo": "precio_pedido"}


async def test_si_son_muchos_nombra_los_primeros_y_dice_cuantos_faltan() -> None:
    pedidas = [_pedida(concepto_clave=f"C-{i:02}", nota="Para el jueves") for i in range(40)]
    caso, correo, _ = _armar(_Precios(pedidas))
    assert await caso.pedidos(PreciosPedidos(tuple(p["id"] for p in pedidas), ANA))
    texto = correo.enviados[0].texto
    assert "C-24" in texto and "C-25" not in texto and "Y 15 más." in texto and texto.count("jueves") == 1


async def test_cada_quien_recibe_un_solo_correo_con_lo_suyo_y_nada_de_lo_que_resolvio_el_mismo() -> None:
    caso, correo, _ = _armar(
        _Precios(
            resueltas=[
                _resuelta(clave="A", le_faltan=1),
                _resuelta(clave=None, descripcion="Domo", estado="rechazada", respuesta="Va en la losa", le_faltan=1),
                _resuelta(clave="B", pedida_por=BETO), _resuelta(clave="C", pedida_por=CARLA, hoja=None),
                _resuelta(clave="D", pedida_por=None),
            ]
        )
    )
    assert await caso.resueltos(PreciosResueltos(BETO))
    ana, carla = correo.enviados
    assert (ana.para, ana.asunto) == ((f"{ANA}@x.mx",), "Respuesta a 2 precios que pediste")
    assert "Con precio: A · Muro, para PRE-1 · Casa" in ana.texto
    assert "Rechazado: Fuera de catálogo · Domo, para PRE-1 · Casa. Va en la losa" in ana.texto
    assert "Otro que pediste sigue pendiente." in ana.texto
    assert carla.asunto == "Ya hay precio: C" and "Actualizar precios" not in carla.texto
    # Ya se tomaron: la siguiente vez no hay nada.
    assert not await caso.resueltos(PreciosResueltos(BETO)) and len(correo.enviados) == 2


async def test_a_control_de_obra_solo_se_le_avisa_del_precio_que_alguien_espera() -> None:
    esperado = _pedida()
    caso, correo, _ = _armar(_Precios([esperado]))
    assert not await caso.por_autorizar(PrecioPorAutorizar(uuid.uuid4(), BETO))
    assert await caso.por_autorizar(PrecioPorAutorizar(esperado["concepto_id"], BETO))
    assert [c.para for c in correo.enviados] == [(f"{CARLA}@x.mx",)]


async def test_sin_a_quien_escribir_no_sale_nada_y_no_truena() -> None:
    caso, correo, push = _armar(_Precios(), _Usuarios(con_correo=False))
    concepto = uuid.uuid4()
    assert not await caso.devuelto(PrecioDevuelto(concepto, BETO, "Falta la malla", CARLA))
    assert not await caso.devuelto(PrecioDevuelto(concepto, None, "Falta la malla", CARLA))
    assert not await caso.pedidos(PreciosPedidos((uuid.uuid4(),), ANA))
    assert correo.enviados == push.enviados == []
