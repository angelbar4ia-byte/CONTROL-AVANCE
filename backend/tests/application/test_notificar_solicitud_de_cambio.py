"""A quién se avisa de una solicitud de cambio, y con qué. Sin BD ni red."""

from __future__ import annotations

import uuid

import pytest

from obractrl.application.casos_uso.notificar_solicitud_de_cambio import (
    NotificarSolicitudDeCambio,
)
from obractrl.application.eventos import (
    SolicitudDeCambioEnviada,
    SolicitudDeCambioResuelta,
)

OBRA, SOLICITUD = uuid.uuid4(), uuid.uuid4()
PERSONAS = {rol: uuid.uuid4() for rol in ("residente", "supervisor", "control_obra", "costos")}


class _Solicitudes:
    async def obtener(self, _id):
        return {"motivo": "Falta <muro>", "estatus": "parcial", "orden_cambio": "OC-7"}

    async def lineas_de(self, _id):
        return [
            {"descripcion": "Muro", "estatus": "autorizada"},
            {"descripcion": "Barda", "estatus": "rechazada", "nota_resolucion": "No procede"},
        ]


class _Obras:
    async def obtener(self, _id):
        return {"clave": "L-01"}


class _Usuarios:
    async def de_la_obra(self, _id):
        return [{"id": i, "rol": r, "email": f"{r}@x.mx"} for r, i in PERSONAS.items()]

    async def tokens_push_de(self, ids):
        return [f"t-{i}" for i in ids]


class _Correo:
    def __init__(self) -> None:
        self.enviados = []

    async def enviar(self, correo) -> bool:
        self.enviados.append(correo)
        return True


class _Push:
    def __init__(self) -> None:
        self.avisos = []

    async def enviar(self, aviso) -> int:
        self.avisos.append(aviso)
        return len(aviso.tokens)


@pytest.fixture
def armado():
    correo, push = _Correo(), _Push()
    return (
        NotificarSolicitudDeCambio(
            solicitudes=_Solicitudes(),
            obras=_Obras(),
            usuarios=_Usuarios(),
            correo=correo,
            push=push,
        ),
        correo,
        push,
    )


async def test_enviada_avisa_a_control_de_obra(armado) -> None:
    caso, correo, _ = armado
    assert await caso.enviada(SolicitudDeCambioEnviada(OBRA, SOLICITUD, PERSONAS["residente"]))
    assert correo.enviados[0].para == ("control_obra@x.mx",)


async def test_resuelta_avisa_al_residente_con_lo_autorizado_y_lo_rechazado(armado) -> None:
    caso, correo, push = armado
    assert await caso.resuelta(
        SolicitudDeCambioResuelta(OBRA, SOLICITUD, PERSONAS["control_obra"])
    )
    enviado = correo.enviados[0]
    assert enviado.para == ("residente@x.mx", "supervisor@x.mx")
    assert "Autorizada: Muro." in enviado.texto
    assert "Rechazada: Barda. No procede" in enviado.texto
    assert "OC-7" in enviado.texto
    # Lo que escribe una persona va escapado en el HTML y fuera del push.
    assert "<muro>" not in enviado.html
    assert "muro" not in push.avisos[0].cuerpo
