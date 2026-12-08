"""Analizador Top-Down de OLLIN y lector de sus reportes de tokens."""

import argparse
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple


# Cada cadena es una ruta de izquierda a derecha. ? = opcional; * = repetible.
RULES = {
    "programa": ("START instrucciones END EOF",),
    "if_instr": ("seleccion EOF",),
    "instrucciones": ("instruccion*",),
    "instruccion": (
        "declaracion", "asignacion_aritmetica", "salida", "entrada", "archivos", "pantalla",
        "seleccion", "mientras", "para", "salto", "funcion", "retorno",
    ),
    "bloque": ("{ instrucciones }",),
    "declaracion": ("VAR tipo IDEN inicializacion? ;",),
    "tipo": ("INTEGER", "DECIMAL", "STRING"),
    "inicializacion": ("= expresion",),
    "asignacion_aritmetica": ("IDEN = arg opat arg ;",),
    "arg": ("CONU", "IDEN"),
    "opat": ("+", "-", "*", "/"),
    # Las asignaciones de la cabecera FOR conservan su propia regla.
    "asignacion": ("IDEN = expresion",),
    "salida": ("PRINT expresion ;", "SHOW_MESSAGE expresion ;"),
    "entrada": ("READ IDEN ;",),
    "archivos": ("READ_FILE ( CADENA , IDEN ) ;", "WRITE_FILE ( CADENA , expresion ) ;"),
    "pantalla": ("CLEAN ;", "CLEAR ;", "LOCATE ( expresion , expresion ) ;"),
    "seleccion": ("IF ( condicion ) bloque rama_orif* rama_otherwise? ENDIF ;",),
    "rama_orif": ("ORIF ( condicion ) bloque",),
    "rama_otherwise": ("OTHERWISE bloque",),
    "condicion": ("expresion",),
    "mientras": ("WHILE ( condicion ) DO bloque ENDWHILE ;",),
    "para": ("FOR ( asignacion ; condicion ; asignacion ) DO bloque ENDFOR ;",),
    "salto": ("BREAK ;", "CONTINUE ;"),
    "funcion": ("FUNCTION IDEN ( parametros? ) bloque",),
    "parametros": ("IDEN otro_parametro*",),
    "otro_parametro": (", IDEN",),
    "retorno": ("RETURN expresion ;",),
    "expresion": ("conjuncion otro_or*",),
    "otro_or": ("OR conjuncion",),
    "conjuncion": ("negacion otro_and*",),
    "otro_and": ("AND negacion",),
    "negacion": ("NOT negacion", "comparacion"),
    "comparacion": ("suma comparador?",),
    "comparador": ("relacional suma",),
    "relacional": ("==", "!=", "<>", "<", "<=", ">", ">="),
    "suma": ("producto otro_sumando*",),
    "otro_sumando": ("+ producto", "- producto"),
    "producto": ("unario otro_factor*",),
    "otro_factor": ("* unario", "/ unario"),
    "unario": ("+ unario", "- unario", "potencia"),
    "potencia": ("primario exponente?",),
    "exponente": ("^ unario",),
    "primario": ("IDEN", "CONU", "CADENA", "TRUE", "FALSE", "( expresion )"),
}
PRODUCTIONS = {name: tuple(tuple(arm.split()) for arm in alternatives)
               for name, alternatives in RULES.items()}

# El léxico actual usa IDENTIFICADOR y CN; las fichas los llaman IDEN y CONU.
ALIASES = {"IDENTIFICADOR": "IDEN", "IDEN": "IDEN", "IDVA": "IDEN",
           "CN": "CONU", "CONU": "CONU", "CNTNUM": "CONU",
           "CADENA": "CADENA", "CDN": "CADENA"}
NOMBRES_ANTERIORES = {"SHOWMESSAGE": "SHOW_MESSAGE", "READFILE": "READ_FILE", "WRITEFILE": "WRITE_FILE"}
ESPERADO = {"IDEN": "un identificador", "CONU": "un número",
            "CADENA": "una cadena", "EOF": "fin de archivo",
            "FIN_LINEA": "un salto de línea", "END_LINEA": "END en una línea propia",
            "ID_CON_GUION": "un identificador que empiece con '_' y use A–Z, 0–9 o '_'",
            "CONDICION_LOGICA": "una expresión lógica", "OPR": "un operador relacional"}
IDENTIFICADOR_OLLIN = re.compile(r"_[A-Z0-9_]*")
FILA_TOKEN = re.compile(r"\s*línea\s+([1-9]\d*),\s+col\s+([1-9]\d*):\s+(\S+)( +.*)")
CABECERA_TOKENS = re.compile(r"ARCHIVO DE TOKENS \((\d+)\)")
CABECERA_ERRORES = re.compile(r"ERRORES LÉXICOS \((\d+)\)")


class TokenArchivo(NamedTuple):
    linea: int
    columna: int
    lexema: str
    categoria: str


@dataclass(frozen=True)
class ReglaDetectada:
    linea: int
    nombre: str
    produccion: tuple[str, ...]


@dataclass(frozen=True)
class Resultado:
    pasos: tuple[str, ...]
    error: str | None = None
    reglas: tuple[ReglaDetectada, ...] = ()
    fila_error: tuple[int, str] | None = None

    @property
    def valido(self):
        return self.error is None


class ErrorSintactico(ValueError):
    """Interrumpe la derivación cuando una regla ya no coincide."""

    def __init__(self, detalle, linea, mensaje):
        super().__init__(detalle)
        self.fila = (linea, mensaje)


def leer_tokens(texto):
    """Lee la sección ARCHIVO DE TOKENS del reporte que guarda OLLIN."""
    lineas = texto.lstrip("\ufeff").splitlines()
    for posicion, linea in enumerate(lineas):
        cabecera = CABECERA_TOKENS.fullmatch(linea.strip())
        if cabecera:
            break
    else:
        raise ValueError("Falta la cabecera ARCHIVO DE TOKENS del reporte léxico de OLLIN.")
    cantidad = int(cabecera[1])
    filas = lineas[posicion + 1:posicion + 1 + cantidad]
    tokens = []
    for fila in filas:
        coincidencia = FILA_TOKEN.fullmatch(fila)
        if not coincidencia:
            raise ValueError(f"Fila de token inválida en el reporte: {fila!r}")
        linea, columna, categoria, resto = coincidencia.groups()
        relleno = " " * max(1, 27 - len(categoria))
        lexema = resto[len(relleno):] if resto.startswith(relleno) else resto.lstrip(" ")
        if not lexema:
            raise ValueError("El reporte contiene un token sin lexema.")
        token = TokenArchivo(int(linea), int(columna), lexema, categoria)
        if tokens:
            anterior = tokens[-1]
            if (token.linea, token.columna) < (anterior.linea, anterior.columna + len(anterior.lexema)):
                raise ValueError("El reporte contiene tokens fuera de orden o superpuestos.")
        tokens.append(token)
    if len(tokens) != cantidad:
        raise ValueError(f"El reporte declara {cantidad} tokens y contiene {len(tokens)}.")
    resto = [linea.strip() for linea in lineas[posicion + 1 + cantidad:] if linea.strip()]
    if resto and FILA_TOKEN.fullmatch(resto[0]):
        raise ValueError("El reporte contiene más tokens de los que declara la cabecera.")
    for linea in resto:
        errores = CABECERA_ERRORES.fullmatch(linea)
        if errores and int(errores[1]):
            raise ValueError("El reporte contiene errores léxicos. Corrige el código antes del Top-Down.")
    return tokens


def _forma(simbolo):
    if len(simbolo) > 1 and simbolo[-1] in "?*":
        return simbolo[:-1], simbolo[-1]
    return simbolo, ""


@lru_cache(maxsize=None)
def _inicio_secuencia(secuencia):
    """Calcula los terminales iniciales y si la secuencia puede ser vacía."""
    iniciales = set()
    for simbolo in secuencia:
        base, marca = _forma(simbolo)
        terminales, vacia = _inicio(base)
        iniciales.update(terminales)
        if not marca and not vacia:
            return frozenset(iniciales), False
    return frozenset(iniciales), True


@lru_cache(maxsize=None)
def _inicio(simbolo):
    if simbolo not in PRODUCTIONS:
        return frozenset({simbolo}), False
    alternativas = tuple(_inicio_secuencia(ruta) for ruta in PRODUCTIONS[simbolo])
    return (frozenset().union(*(inicio for inicio, _ in alternativas)),
            any(vacia for _, vacia in alternativas))


def _clave(token):
    if token.categoria in ALIASES:
        return ALIASES[token.categoria]
    return NOMBRES_ANTERIORES.get(token.lexema, token.lexema)


def _forma_expresion(regla, ruta, partes):
    """Distingue una condición escrita de un literal o una operación aritmética aislada."""
    if regla == "primario":
        primero = ruta[0]
        if primero == "(":
            return partes[0]
        # Un identificador puede representar un valor lógico. El tipo se verifica después.
        return primero in {"IDEN", "TRUE", "FALSE"}
    if regla in {"comparador", "otro_and", "otro_or"} or ruta[0] == "NOT":
        return True
    if regla in {"otro_sumando", "otro_factor", "exponente"} or (
        regla == "unario" and ruta[0] in {"+", "-"}
    ):
        return False
    if regla in {"expresion", "conjuncion", "negacion", "comparacion", "suma",
                 "producto", "unario", "potencia", "condicion"}:
        return partes[-1]
    return None


class Descendente:
    def __init__(self, tokens, fin=None):
        self.tokens = tuple(tokens)
        self.claves = tuple(map(_clave, self.tokens)) + ("EOF",)
        self.indice = 0
        self.pasos = []
        self.reglas = []
        self.programa_completo = False
        ultimo = self.tokens[-1] if self.tokens else None
        self.fin = fin or ((ultimo.linea, ultimo.columna + len(ultimo.lexema)) if ultimo else (1, 1))

    @property
    def actual(self):
        return self.claves[self.indice]

    def _paso(self, profundidad, descripcion):
        sangria = "  " * profundidad
        self.pasos.append(f"{len(self.pasos) + 1:03d}  {sangria}{descripcion}")

    def _fallar(self, esperados, regla, profundidad):
        if self.actual == "EOF":
            linea, columna = self.fin
            encontrado = "fin de archivo"
        else:
            token = self.tokens[self.indice]
            linea, columna, encontrado = token.linea, token.columna, repr(token.lexema)
        alternativas = " o ".join(ESPERADO.get(s, repr(s)) for s in sorted(esperados))
        error = (f"Línea {linea}, columna {columna}, regla {regla.upper()}: "
                 f"se esperaba {alternativas}, se encontró {encontrado}.")
        self._paso(profundidad, f"ERROR en el token {self.indice + 1}. {error}")
        linea_esperada = self.tokens[self.indice - 1].linea if esperados == {";"} and self.indice else linea
        if regla in {"unario", "primario"}:
            alternativas = "un operando"
        elif regla == "arg":
            alternativas = "un operando (número o identificador)"
        elif regla == "opat":
            alternativas = "un operador aritmético (+, -, * o /)"
        raise ErrorSintactico(error, linea_esperada, f"Se esperaba {alternativas}.")

    def _consumir(self, simbolo, regla, profundidad):
        if self.actual != simbolo:
            self._fallar({simbolo}, regla, profundidad)
        if simbolo == "IDEN" and self.programa_completo and not IDENTIFICADOR_OLLIN.fullmatch(
            self.tokens[self.indice].lexema
        ):
            self._fallar({"ID_CON_GUION"}, regla, profundidad)
        if regla == "programa" and simbolo == "END" and (
            self.tokens[self.indice - 1].linea == self.tokens[self.indice].linea
        ):
            self._fallar({"END_LINEA"}, regla, profundidad)
        if simbolo == "EOF":
            self._paso(profundidad, "Coincide EOF. Se consumió toda la entrada.")
        else:
            token = self.tokens[self.indice]
            if simbolo in {"START", "END", "ENDIF", "ENDWHILE", "ENDFOR"}:
                self.reglas.append(ReglaDetectada(token.linea, simbolo, ()))
            self._paso(profundidad, f"Token {self.indice + 1} | línea {token.linea}, "
                                   f"col. {token.columna} | {token.categoria} "
                                   f"{token.lexema!r} coincide con {simbolo}")
        self.indice += 1
        if regla == "programa" and simbolo == "START" and self.indice < len(self.tokens) and (
            self.tokens[self.indice - 1].linea == self.tokens[self.indice].linea
        ):
            self._fallar({"FIN_LINEA"}, regla, profundidad)

    def _simbolo(self, simbolo, regla, profundidad):
        if simbolo in PRODUCTIONS:
            return self._regla(simbolo, profundidad)
        self._consumir(simbolo, regla, profundidad)
        return None

    def _regla(self, regla, profundidad):
        if profundidad > 120:
            self._paso(profundidad, "ERROR. Se excedió la profundidad admitida.")
            linea = self.tokens[self.indice].linea if self.indice < len(self.tokens) else self.fin[0]
            mensaje = "El programa excedió la profundidad de análisis admitida."
            raise ErrorSintactico(mensaje, linea, mensaje)
        # Top-Down predictivo: el siguiente token selecciona la producción.
        rutas = PRODUCTIONS[regla]
        if len(rutas) == 1:
            seleccionada = rutas[0]
        else:
            seleccionada = next((ruta for ruta in rutas if self.actual in _inicio_secuencia(ruta)[0]), None)
            if seleccionada is None:
                self._fallar(_inicio(regla)[0], regla, profundidad)
        produccion = " ".join(s.upper() if _forma(s)[0] in PRODUCTIONS else s for s in seleccionada)
        self._paso(profundidad, f"{regla.upper()} → {produccion}")
        if regla in REGLAS_VISIBLES:
            linea = self.tokens[self.indice].linea if self.indice < len(self.tokens) else self.fin[0]
            self.reglas.append(ReglaDetectada(linea, regla, seleccionada))
        partes = []
        for simbolo in seleccionada:
            base, marca = _forma(simbolo)
            if not marca:
                forma = self._simbolo(base, regla, profundidad + 1)
                if forma is not None:
                    partes.append(forma)
                continue
            # Los sufijos de la gramática se aplican solo a reglas con avance.
            iniciales, _ = _inicio(base)
            if self.actual not in iniciales:
                self._paso(profundidad + 1, f"{base.upper()}{marca} → ε (se omite)")
            while self.actual in iniciales:
                forma = self._simbolo(base, regla, profundidad + 1)
                if forma is not None:
                    partes.append(forma)
                if marca == "?":
                    break
        forma = _forma_expresion(regla, seleccionada, partes)
        if regla == "condicion" and not forma:
            self._fallar({"CONDICION_LOGICA", "OPR"}, regla, profundidad)
        return forma

    def analizar(self, inicial):
        self.programa_completo = inicial == "programa"
        self._paso(0, f"Símbolo inicial: {inicial.upper()}")
        try:
            self._regla(inicial, 0)
        except ErrorSintactico as error:
            return Resultado(tuple(self.pasos), str(error), tuple(self.reglas), error.fila)
        return Resultado(tuple(self.pasos), reglas=tuple(self.reglas))


def analizar(tokens, fin=None, *, programa_completo=False):
    """Verifica un IF aislado o un programa START…END y devuelve la traza."""
    parser = Descendente((t for t in tokens if t.categoria not in {"CMT", "COMENTARIO"}), fin)
    inicial = "if_instr" if not programa_completo and parser.actual == "IF" else "programa"
    return parser.analizar(inicial)


REGLAS_VISIBLES = {
    "declaracion", "asignacion", "asignacion_aritmetica", "salida", "entrada", "archivos", "pantalla", "seleccion",
    "rama_orif", "rama_otherwise", "bloque", "mientras", "para", "salto", "funcion", "retorno",
}


def formatear_reglas(resultado):
    """Presenta el patrón de cada instrucción detectada, sin la traza del parser."""
    patrones = {
        "START": "START\n    <instrucciones>\nEND",
        "declaracion": "var DECLARACION id ;",
        "asignacion_aritmetica": "id = ARG opat ARG;",
        "seleccion": "IF ( <condición> ) { <instrucciones> }\n"
                     "    [ ORIF ( <condición> ) { <instrucciones> } ]*\n"
                     "    [ OTHERWISE { <instrucciones> } ]\nENDIF ;",
    }
    nombres = {"IDEN": "id", "CONU": "número", "CADENA": "cadena",
               "SHOW_MESSAGE": "SHOWMESSAGE", "READ_FILE": "READFILE", "WRITE_FILE": "WRITEFILE"}
    filas = []
    for regla in resultado.reglas:
        if regla.nombre == "END":
            continue
        patron = patrones.get(regla.nombre)
        if patron is None:
            partes = []
            for simbolo in regla.produccion:
                base, marca = _forma(simbolo)
                rotulo = f"<{base}>" if base in PRODUCTIONS else nombres.get(base, base)
                partes.append(f"[ {rotulo} ]{marca}" if marca else rotulo)
            patron = " ".join(partes) or f"{regla.nombre} ;"
        filas.append(f"Línea {regla.linea}\n{patron}")
    return "\n\n".join(filas)


def formatear(resultado, origen):
    estado = "VÁLIDA" if resultado.valido else "INVÁLIDA"
    encabezado = ["OLLIN | ANÁLISIS SINTÁCTICO TOP-DOWN", f"Entrada: {origen}",
                  f"Cadena {estado}"]
    if resultado.error:
        encabezado.append(resultado.error)
    return "\n".join([*encabezado, "", "RECORRIDO DESCENDENTE", *resultado.pasos])


def main():
    cli = argparse.ArgumentParser(description="Analiza un reporte de tokens de OLLIN por Top-Down.")
    cli.add_argument("archivo", type=Path)
    opciones = cli.parse_args()
    try:
        tokens = leer_tokens(opciones.archivo.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        cli.exit(2, f"Error al leer el reporte: {error}\n")
    resultado = analizar(tokens)
    print(formatear(resultado, opciones.archivo.name))
    return 0 if resultado.valido else 1


if __name__ == "__main__":
    raise SystemExit(main())
