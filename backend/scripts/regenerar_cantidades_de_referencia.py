"""Regenera `tests/referencia/cantidades_de_referencia.json` y muestra el diff (la tabla de diferencias de una fase que cambia números a propósito).

Uso (con DATABASE_URL_ADMIN y DATABASE_URL_TEST puestas, como para `pytest`):

    python scripts/regenerar_cantidades_de_referencia.py [argumentos de pytest, p. ej. -k escalera]

Es lo mismo que `REGENERAR_CANTIDADES=1 pytest tests/integracion/test_cantidades_de_referencia.py`.
"""

from __future__ import annotations

import os
import sys

import pytest

if __name__ == "__main__":
    os.environ["REGENERAR_CANTIDADES"] = "1"
    sys.exit(pytest.main(["tests/integracion/test_cantidades_de_referencia.py", "-p", "no:cacheprovider", *sys.argv[1:]]))
