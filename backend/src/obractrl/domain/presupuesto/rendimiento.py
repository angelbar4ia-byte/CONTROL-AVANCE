"""Cómo se mide una desviación (§5.1 «Rendimientos», §7.3).

La comparación en sí la hace SQL —sumar cantidades e importes es trabajo de la
base—. Lo que vive aquí es qué significan esos números, y son tres decisiones
que ninguna consulta puede tomar:

1. **Cuándo una desviación importa.** Un 0.3 % sobre un concepto de un millón no
   es lo mismo que un 40 % sobre uno de mil pesos, y ninguno de los dos se
   explica solo con el porcentaje.
2. **Qué hacer cuando no hay contra qué comparar.** Un extra-catálogo no estaba
   presupuestado: su desviación no es «infinito por ciento», es «todo esto es
   extra».
3. **Qué es peor.** Gastar de más y gastar de menos no son el mismo problema —el
   segundo suele ser trabajo que no se hizo, no un ahorro.

Módulo puro: sin FastAPI, SQLModel ni RLS (§12.11).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

__all__ = [
    "UMBRAL_DESVIACION",
    "Desviacion",
    "clasificar",
    "desviacion_al_avance",
    "desviacion_de",
    "rendimiento_diario",
    "umbral_en_porcentaje",
]

UMBRAL_DESVIACION = Decimal("5")
"""Porcentaje a partir del cual una desviación se marca (§3.6).

Es el default. El §3.6 lo declara **configurable por organización**
(`configuracion.clave = 'umbral_desviacion'`), así que quien tenga el valor de
la org debe pasarlo; esta constante es lo que se usa cuando no hay ninguno
configurado, no una regla fija.
"""

MONTO_IRRELEVANTE = Decimal("1000")
"""Por debajo de esto, un porcentaje alto no es noticia.

Sin este piso, un concepto de cien pesos que se pasó por veinte encabezaría la
lista con un 20 % y empujaría fuera de la vista a uno de un millón que se pasó
por el 3 %. La lista se ordena por importe absoluto justamente por eso, y esto
es su contraparte al clasificar.
"""


@dataclass(frozen=True, slots=True)
class Desviacion:
    """Lo que se desvió una partida, en dinero y en porcentaje."""

    importe: Decimal
    """Ejecutado menos presupuestado. Positivo es gastar de más."""
    porcentaje: Decimal | None
    """`None` cuando no había presupuesto: dividir entre cero no da infinito,
    da que la pregunta no aplica."""
    clasificacion: str
    """`sin_presupuesto` · `no_ejecutado` · `sobre_costo` · `bajo_costo` ·
    `dentro_de_rango` · `sin_precio` (solo `desviacion_al_avance`)."""

    @property
    def relevante(self) -> bool:
        """¿Merece que alguien la mire?"""
        return self.clasificacion in ("sin_presupuesto", "no_ejecutado", "sobre_costo", "bajo_costo")


def desviacion_de(
    *,
    importe_presupuestado: Decimal,
    importe_ejecutado: Decimal,
    umbral: Decimal = UMBRAL_DESVIACION,
) -> Desviacion:
    """Compara dos importes y dice qué tan lejos quedaron (§3.6)."""
    diferencia = importe_ejecutado - importe_presupuestado

    if importe_presupuestado == 0:
        # No estaba presupuestado. Si además no se ejecutó nada, no hay nada que
        # decir; si se ejecutó, es extra y el porcentaje no aplica.
        clasificacion = "sin_presupuesto" if importe_ejecutado != 0 else "dentro_de_rango"
        return Desviacion(
            importe=diferencia, porcentaje=None, clasificacion=clasificacion
        )

    porcentaje = (diferencia / importe_presupuestado) * Decimal(100)

    if importe_ejecutado == 0:
        # Presupuestado y sin ejecutar: no es un ahorro, es trabajo que no se ha
        # hecho —o que se dejó de hacer—. Se distingue del `bajo_costo` porque
        # la acción es otra: ahí se revisa el precio, aquí se pregunta por qué
        # no se hizo.
        return Desviacion(
            importe=diferencia, porcentaje=porcentaje, clasificacion="no_ejecutado"
        )

    return Desviacion(
        importe=diferencia,
        porcentaje=porcentaje,
        clasificacion=clasificar(
            diferencia=diferencia, porcentaje=porcentaje, umbral=umbral
        ),
    )


def clasificar(
    *, diferencia: Decimal, porcentaje: Decimal, umbral: Decimal
) -> str:
    """Traduce una desviación a una de tres palabras.

    El piso de monto es lo que impide que un concepto de cien pesos con un 20 %
    de desviación se vea igual de importante que uno de un millón con un 3 %.
    """
    if abs(porcentaje) < umbral or abs(diferencia) < MONTO_IRRELEVANTE:
        return "dentro_de_rango"
    return "sobre_costo" if diferencia > 0 else "bajo_costo"


def desviacion_al_avance(
    *,
    importe_presupuestado: Decimal,
    importe_al_avance: Decimal,
    importe_ejecutado: Decimal,
    umbral: Decimal = UMBRAL_DESVIACION,
) -> Desviacion:
    """Lo ejecutado contra lo que el presupuesto preveía **para ese avance** (§5.1).

    Contra el presupuesto completo, toda obra en proceso parece barata: a la mitad lleva la mitad
    del gasto. Los tres importes van a precio unitario total; el destajo es solo una porción de él.

    ``importe_al_avance`` es lo presupuestado de cada concepto por el avance de sus actividades.
    Los extras no cuentan como avance: suman a lo ejecutado y por eso se ven como gasto de más.
    """
    if importe_presupuestado == 0:
        return desviacion_de(
            importe_presupuestado=importe_presupuestado,
            importe_ejecutado=importe_ejecutado,
            umbral=umbral,
        )
    if importe_al_avance == 0:
        # Sin avance no hay desviación que medir; lo que ya se ejecutó es solo de extras.
        return Desviacion(
            importe=importe_ejecutado,
            porcentaje=None,
            clasificacion="no_ejecutado" if importe_ejecutado == 0 else "sin_presupuesto",
        )
    if importe_ejecutado == 0:
        # Hay avance pero no vale nada: a las actividades les falta el precio, no es un ahorro.
        return Desviacion(importe=Decimal(0), porcentaje=None, clasificacion="sin_precio")
    return desviacion_de(
        importe_presupuestado=importe_al_avance, importe_ejecutado=importe_ejecutado, umbral=umbral
    )


def umbral_en_porcentaje(configurado: Decimal | None) -> Decimal:
    """El umbral de la organización, en porcentaje (§3.6).

    `configuracion` lo guarda como fracción (`0.05`), igual que la tasa de IVA. Un valor mayor que
    uno solo puede ser un porcentaje: 500 % de tolerancia no es un umbral.
    """
    if configurado is None or configurado < 0:
        return UMBRAL_DESVIACION
    return configurado * 100 if configurado <= 1 else configurado


def rendimiento_diario(*, cantidad: Decimal, dias: int) -> Decimal | None:
    """Lo que la cuadrilla produjo por jornada, comparable con su rendimiento de catálogo (§7.6)."""
    if dias <= 0 or cantidad <= 0:
        return None
    return (cantidad / dias).quantize(Decimal("0.0001"))
