"""Patrones léxicos compartidos por el analizador y el lector de tokens."""

import re


IDENTIFICADOR_OLLIN = re.compile(r"_[A-Z0-9_]*")

#IDENTIFICADOR_OLLIN = re.compile(r"[A-Z_][A-Z0-9_]*")  --- → OPCIONAL GUION BAJO