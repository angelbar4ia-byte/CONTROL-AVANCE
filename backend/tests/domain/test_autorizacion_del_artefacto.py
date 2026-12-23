"""Solo se traza con un artefacto autorizado (D-661): validado por Control de obra y con clave definitiva. Una `clave_propuesta` no basta. Con la versión nueva en revisión se
traza con la última autorizada; una autorizada más vieja que esa ya no se traza."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.muro_plantilla import (
    ErrorDeArtefactoSinAutorizar,
    autorizacion_del_artefacto,
    esta_autorizado,
    exigir_que_se_pueda_trazar,
)


def _v(n: int, *, validacion: str = "validada", clave: str | None = "ART-1", propuesta: str | None = None, vigente: bool = False) -> dict[str, object]:
    return {"id": f"v{n}", "version": n, "validacion": validacion, "clave": clave, "clave_propuesta": propuesta, "vigente": vigente, "nombre": "Confinado"}


def test_autorizado_es_validada_y_con_clave_definitiva() -> None:
    assert esta_autorizado(_v(1))
    assert not esta_autorizado(_v(1, validacion="por_validar"))
    assert not esta_autorizado(_v(1, clave=None))
    assert not esta_autorizado(_v(1, clave=None, propuesta="PROP-1"))  # una clave propuesta no es la definitiva
    assert not esta_autorizado(_v(1, clave="   "))


def test_lo_que_falta_se_dice_en_palabras_de_obra() -> None:
    assert autorizacion_del_artefacto([_v(1, validacion="por_validar", clave=None, vigente=True)])["aviso"] == "Falta que Control de obra lo valide y le ponga clave."
    assert autorizacion_del_artefacto([_v(1, validacion="por_validar", vigente=True)])["aviso"] == "Falta que Control de obra lo valide."
    assert autorizacion_del_artefacto([_v(1, clave=None, vigente=True)])["aviso"] == "Falta que Control de obra le ponga clave."
    assert autorizacion_del_artefacto([_v(1, vigente=True)])["aviso"] is None


def test_con_la_version_nueva_en_revision_se_traza_con_la_ultima_autorizada() -> None:
    versiones = [_v(3, validacion="por_validar", vigente=True), _v(2), _v(1)]
    a = autorizacion_del_artefacto(versiones)
    assert (a["autorizado"], a["se_traza_con_id"], a["se_traza_con_version"], a["en_revision"]) == (True, "v2", 2, True)
    assert a["aviso"] == "Se traza con la v2; la v3 está en revisión."
    exigir_que_se_pueda_trazar("v2", versiones)
    with pytest.raises(ErrorDeArtefactoSinAutorizar, match="está en revisión: se traza con la v2"):
        exigir_que_se_pueda_trazar("v3", versiones)
    with pytest.raises(ErrorDeArtefactoSinAutorizar, match="ya no se traza: usa la v2"):
        exigir_que_se_pueda_trazar("v1", versiones)


def test_sin_ninguna_version_autorizada_no_se_traza_y_dice_que_falta() -> None:
    with pytest.raises(ErrorDeArtefactoSinAutorizar, match="Falta que Control de obra lo valide y le ponga clave"):
        exigir_que_se_pueda_trazar("v1", [_v(1, validacion="por_validar", clave=None, vigente=True)])
    with pytest.raises(ErrorDeArtefactoSinAutorizar, match="Falta que Control de obra le ponga clave"):
        exigir_que_se_pueda_trazar("v1", [_v(1, clave=None, vigente=True)])
