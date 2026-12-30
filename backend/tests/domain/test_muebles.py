"""Acomodar un juego de muebles (I1)."""

from obractrl.domain.cuantificacion.muebles import acomodar


def test_un_juego_que_se_gira_para_caber_dice_cuanto_giro() -> None:
    angosto = [(0, 0), (1, 0), (1, 4), (0, 4)]
    en_fila = [(-1.0, 0.0), (0.0, 0.0), (1.0, 0.0)]
    girado = acomodar((0.5, 2.0), en_fila, escala_m_por_unidad=1.0, cuarto=angosto)
    assert girado.giro_grados == 90 and not girado.apretado
    assert acomodar((2.0, 2.0), en_fila, escala_m_por_unidad=1.0, cuarto=[(0, 0), (4, 0), (4, 4), (0, 4)]).giro_grados == 0
