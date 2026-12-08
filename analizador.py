import re
from collections import namedtuple
from difflib import get_close_matches

import pyodbc

from reglas_lexicas import IDENTIFICADOR_OLLIN

NOMBRE = "Analizador léxico OLLIN"
AUTORES = "Daniela Espinosa; Fernando Campos; Karla Villa"

SERVIDOR = r"localhost\SQLEXPRESS"
BASE = "OLLIN"
DRIVER = "ODBC Driver 17 for SQL Server"

INICIAL, ERROR = "q0", "qERR"
SANGRIA_MULTIPLO = 5
RESERVADAS = dict(zip(
    ("START END PRINT READ IF ORIF OTHERWISE ENDIF WHILE FOR DO ENDWHILE ENDFOR "
     "BREAK CONTINUE CLEAR LOCATE VAR INTEGER DECIMAL STRING TRUE FALSE").split(),
    (f"PR{numero}" for numero in range(1, 24)),
))
RESERVADAS["CLEAN"] = RESERVADAS["CLEAR"]
RESERVADAS["PAUSE"] = "PR500"
TIPOS_DATO = {"PR19": "INTEGER", "PR20": "DECIMAL", "PR21": "STRING"}
OPERADORES = {
    "+": "OPA1", "-": "OPA2", "*": "OPA3", "/": "OPA4",
    "AND": "OL1", "NOT": "OL2", "OR": "OL3",
    ">": "OPR1", ">=": "OPR2", "<": "OPR3", "<=": "OPR4",
    "<>": "OPR5", "!=": "OPR5", "==": "OPR6", "=": "POA",
}
ESPECIALES = {simbolo: f"CE{numero}" for numero, simbolo in enumerate(
    ("¡", "@", "#", "$", "%", "^", "&", "*", "(", ")", "{", "}", ":",
     '"', "'", ";", "?", "\\", ",", ".", "~", "[", "]", "/"), 1
)}
SIN_NUMERO = {
    "SHOWMESSAGE": "PR_SHOW_MESSAGE", "READFILE": "PR_READ_FILE",
    "WRITEFILE": "PR_WRITE_FILE", "FUNCTION": "PR_FUNCTION", "RETURN": "PR_RETURN",
    "SHOW_MESSAGE": "PR_SHOW_MESSAGE", "READ_FILE": "PR_READ_FILE", "WRITE_FILE": "PR_WRITE_FILE",
}
CATEGORIAS = {"IDENTIFICADOR": "IDVA", "IDEN": "IDVA", "CN": "CNTNUM", "CONU": "CNTNUM",
              "CADENA": "CDN", "COMENTARIO": "CMT"}
ESPECIALES_SUELTOS = ESPECIALES.keys() - {'"'}
PALABRA = re.compile(r"[^\W\d]\w*")

Token = namedtuple("Token", "linea columna lexema categoria")
ErrorLexico = namedtuple("ErrorLexico", "linea columna fragmento texto sugerencia")

matTransicion = None
matCategoria = None
NUM_ESTADOS = 0
NUM_SIMBOLOS = 0


def conectar(servidor=SERVIDOR, base=BASE, driver=DRIVER):
    return pyodbc.connect(f"DRIVER={{{driver}}};SERVER={servidor};DATABASE={base};Trusted_Connection=yes;")


def cargar_desde_bd(con):
    cur = con.cursor()
    categorias = {id_: cat for id_, cat in cur.execute("SELECT id_estado, categoria FROM dbo.estados")}
    nombre_de = {id_: s for id_, s in cur.execute("SELECT id_simbolo, simbolo FROM dbo.simbolos")}
    transiciones = {}
    for id_estado, id_simbolo, destino in cur.execute(
            "SELECT id_estado, id_simbolo, destino FROM dbo.transiciones"):
        transiciones.setdefault(id_estado, {})[nombre_de[id_simbolo]] = destino
    return transiciones, categorias, nombre_de


def inicializar(con=None):
    global matTransicion, matCategoria, NUM_ESTADOS, NUM_SIMBOLOS
    propia = con is None
    con = con or conectar()
    matTransicion, matCategoria, simbolos = cargar_desde_bd(con)
    NUM_ESTADOS, NUM_SIMBOLOS = len(matTransicion), len(simbolos)
    if propia:
        con.close()
    return NUM_ESTADOS


def columna(c):
    return "ESP" if c == " " else c


def paso(strEstado, c):
    return matTransicion[strEstado].get(columna(c)) or ERROR


def mayor_lexema(strLinea, intI):
    strEstado, tupMejor = INICIAL, None
    for pos in range(intI, len(strLinea)):
        strEstado = paso(strEstado, strLinea[pos])
        if strEstado == ERROR:
            break
        if matCategoria.get(strEstado):
            tupMejor = (pos + 1, matCategoria[strEstado])
    return tupMejor


def _siguiente(linea, inicio):
    palabra = PALABRA.match(linea, inicio)
    if palabra:
        lexema = palabra.group()
        categoria = RESERVADAS.get(lexema) or SIN_NUMERO.get(lexema) or OPERADORES.get(lexema)
        if categoria is None and IDENTIFICADOR_OLLIN.fullmatch(lexema):
            categoria = "IDVA"
        # Consume la palabra completa aunque sea inválida, sin rescatar prefijos.
        return palabra.end(), categoria
    # La Actividad 3 también lista caracteres que faltan en la matriz SQL actual.
    if linea.startswith("<>", inicio):
        return inicio + 2, "OPR5"
    cierre = {"“": "”", "”": "”"}.get(linea[inicio])
    if cierre:
        fin = linea.find(cierre, inicio + 1)
        if fin != -1:
            return fin + 1, "CDN"
    reconocido = mayor_lexema(linea, inicio)
    if reconocido is None and (linea[inicio] in ESPECIALES_SUELTOS or linea[inicio] == "’"):
        return inicio + 1, ESPECIALES["'" if linea[inicio] == "’" else linea[inicio]]
    return reconocido


def normalizar_token(token):
    """Traduce categorías de la matriz y de reportes anteriores a las de la Actividad 3."""
    categoria = CATEGORIAS.get(token.categoria, token.categoria)
    if categoria not in {"CNTNUM", "CDN", "CMT"}:
        lexema = token.lexema
        categoria = (RESERVADAS.get(lexema) or OPERADORES.get(lexema) or
                     ESPECIALES.get(lexema) or SIN_NUMERO.get(lexema) or categoria)
    return token._replace(categoria=categoria)


def sugerir(fragmento):
    if PALABRA.fullmatch(fragmento):
        mayusculas = fragmento.upper()
        reservadas = RESERVADAS.keys() | SIN_NUMERO.keys() | {"AND", "NOT", "OR"}
        if mayusculas != fragmento and (mayusculas in reservadas or IDENTIFICADOR_OLLIN.fullmatch(mayusculas)):
            return f"Escriba '{mayusculas}' en mayúsculas."
        if not fragmento.startswith("_"):
            coincidencias = get_close_matches(mayusculas, sorted(reservadas), n=1, cutoff=.75)
            if coincidencias:
                return f"¿Quiso escribir la palabra reservada '{coincidencias[0]}'?"
            return "Palabra desconocida. Los identificadores deben comenzar con '_'."
        return "Después de '_' use letras mayúsculas, dígitos o guiones bajos."
    c = fragmento[0]
    if c.isdigit():
        return "Número mal formado. Ejemplos válidos: 10, 3.14, 2.5E3."
    if c in "&|":
        return f"Use AND / OR en lugar de '{c}'."
    if c == "!":
        return "'!' solo es válido dentro de '!='."
    if c == "'":
        return 'Para cadenas use comillas dobles ( " ).'
    if c == '"':
        return "Cadena sin cerrar: agregue la comilla doble de cierre."
    return "Símbolo o texto fuera del alfabeto de OLLIN: elimínelo o reemplácelo."


def analizar(strCadena):
    if matTransicion is None:
        inicializar()
    lstTokens, lstErrores = [], []
    bloque = None
    for intNum, strLinea in enumerate(strCadena.split("\n"), 1):
        strLinea = strLinea.removesuffix("\r")
        intI = 0
        while intI < len(strLinea):
            if bloque or strLinea.startswith("/*", intI):
                inicio = intI + (0 if bloque else 2)
                if bloque is None:
                    bloque = (intNum, intI, strLinea)
                else:
                    intI = len(strLinea) - len(strLinea.lstrip(" \t"))
                cierre = strLinea.find("*/", inicio)
                intFin = len(strLinea) if cierre == -1 else cierre + 2
                if intI < intFin:
                    lstTokens.append(Token(intNum, intI + 1, strLinea[intI:intFin], "CMT"))
                if cierre != -1:
                    bloque = None
                intI = intFin
                continue
            if strLinea.startswith("//", intI):
                lstTokens.append(Token(intNum, intI + 1, strLinea[intI:], "CMT"))
                break
            if strLinea[intI] in (" ", "\t"):
                intI += 1
                continue
            m = _siguiente(strLinea, intI)
            if m is None:
                j = intI + 1
                while j < len(strLinea) and strLinea[j] not in (" ", "\t") and _siguiente(strLinea, j) is None:
                    j += 1
                fragmento = strLinea[intI:j]
                lstErrores.append(ErrorLexico(intNum, intI + 1, fragmento, strLinea, sugerir(fragmento)))
                intI = j
                continue
            intFin, strCategoria = m
            lexema = strLinea[intI:intFin]
            if strCategoria is None:
                lstErrores.append(ErrorLexico(intNum, intI + 1, lexema, strLinea, sugerir(lexema)))
            else:
                lstTokens.append(normalizar_token(Token(intNum, intI + 1, lexema, strCategoria)))
            intI = intFin
    if bloque is not None:
        linea, indice, texto = bloque
        lstErrores.append(ErrorLexico(linea, indice + 1, "/*", texto, "Falta cerrar el comentario con */."))
        lstTokens = [t for t in lstTokens if (t.linea, t.columna) < (linea, indice + 1)]
    return {
        "tokens": lstTokens,
        "errores": lstErrores,
        "simbolos": construir_tabla(lstTokens, lstErrores),
        "tabulacion": revisar_sangrias(strCadena),
    }


def asignar_valores(lstTabla, nombre, tipo=None, valor=None):
    encontrados = buscar(lstTabla, nombre)
    if not encontrados:
        return None
    registro = encontrados[0]
    if tipo is not None:
        registro["tipo"] = tipo
    if valor is not None:
        registro["valor"] = valor
    return registro


def construir_tabla(lstTokens, lstErrores=()):
    lstTokens = [t for t in lstTokens if t.categoria != "CMT"]
    errores_pos = {(e.linea, e.columna) for e in lstErrores}
    lstTabla = []
    for t in lstTokens:
        if t.categoria == "IDVA" and not buscar(lstTabla, t.lexema):
            lstTabla.append({"numero": len(lstTabla) + 1, "nombre": t.lexema,
                             "tipo": "sin declarar", "valor": "", "linea": t.linea})
    for k, t in enumerate(lstTokens):
        if t.categoria != "IDVA":
            continue
        tipo = None
        if k >= 2 and lstTokens[k - 2].categoria == "PR18" and lstTokens[k - 1].categoria in TIPOS_DATO:
            tipo = TIPOS_DATO[lstTokens[k - 1].categoria]
        valor = None
        if (k + 2 < len(lstTokens) and lstTokens[k + 1].categoria == "POA"
                and lstTokens[k + 2].categoria in ("CNTNUM", "CDN")
                and lstTokens[k + 1].linea == t.linea and lstTokens[k + 2].linea == t.linea
                and not _hay_error_entre(t, lstTokens[k + 1], errores_pos)):
            valor = lstTokens[k + 2].lexema
        asignar_valores(lstTabla, t.lexema, tipo=tipo, valor=valor)
    return lstTabla


def tokens_por_linea(texto, tokens, errores=()):
    """Mantiene saltos e indentación y separa los códigos de lexemas contiguos."""
    lineas = texto.split("\n") if texto is not None else [""] * max(
        (t.linea for t in tokens), default=1)
    segmentos = [[] for _ in lineas]
    for t in tokens:
        segmentos[t.linea - 1].append((t.columna - 1, len(t.lexema), t.categoria))
    for e in errores:
        segmentos[e.linea - 1].append((e.columna - 1, len(e.fragmento), "ERROR"))
    for i, tramos in enumerate(segmentos):
        cursor, partes = 0, []
        for inicio, largo, clave in sorted(tramos):
            hueco = lineas[i][cursor:inicio] if texto is not None else " " * (inicio - cursor)
            partes.append(hueco or (" " if partes else ""))
            partes.append(clave)
            cursor = inicio + largo
        partes.append(lineas[i][cursor:])
        lineas[i] = "".join(partes)
    return "\n".join(lineas)


def _hay_error_entre(a, b, posiciones):
    return any(linea == a.linea and a.columna < col < b.columna for linea, col in posiciones)


def buscar(lstTabla, strCadena, modo="exacta"):
    if modo == "prefijo":
        return [s for s in lstTabla if s["nombre"].startswith(strCadena)]
    return [s for s in lstTabla if s["nombre"] == strCadena]


def revisar_sangrias(strCadena):
    avisos = []
    for intNum, strLinea in enumerate(strCadena.splitlines(), 1):
        sangria = re.match(r"[ \t]*", strLinea).group(0)
        if not sangria:
            continue
        if "\t" in sangria:
            avisos.append(f"línea {intNum}: contiene tabulador. Use espacios, en múltiplos de {SANGRIA_MULTIPLO}.")
        elif len(sangria) % SANGRIA_MULTIPLO:
            sugerido = -(-len(sangria) // SANGRIA_MULTIPLO) * SANGRIA_MULTIPLO
            avisos.append(f"línea {intNum}: sangría de {len(sangria)} espacios. "
                          f"Debe ser múltiplo de {SANGRIA_MULTIPLO} (sugerido: {sugerido}).")
    return avisos


UML_MERMAID = """classDiagram
    class Ventana { +abrir() +analizar() +analizar_sintaxis() +guardar_uml() }
    class Analizador { +inicializar() +analizar(texto) +reporte(texto) }
    class MatrizTransicion { +cargar_desde_bd(con) +paso(estado, c) +mayor_lexema(linea, i) }
    class TablaSimbolos { +construir_tabla(tokens) +buscar(tabla, texto, modo) }
    class Token { linea columna lexema categoria }
    class ErrorLexico { linea columna fragmento sugerencia }
    Ventana --> Analizador
    Analizador --> MatrizTransicion
    Analizador --> TablaSimbolos
    Analizador --> Token
    Analizador --> ErrorLexico
"""

UML_SECUENCIA = """sequenceDiagram
    participant U as Usuario
    participant V as Ventana
    participant A as Analizador
    participant BD as SQL Server
    U->>V: Presiona Analizar
    V->>A: reporte(texto)
    A->>BD: SELECT estados, simbolos, transiciones
    BD-->>A: matriz de transición
    loop cada línea y cada lexema
        A->>A: mayor_lexema
    end
    A-->>V: tokens, errores, tabulación, tabla de símbolos
    V-->>U: muestra el resultado
"""


def diagrama_uml():
    return UML_MERMAID + "\n" + UML_SECUENCIA


def _linea_con_marca(texto_linea, columna, fragmento):
    return f"      | {texto_linea}\n      | {' ' * (columna - 1)}{'^' * len(fragmento)}"


def formatear_tokens(tokens):
    filas = [f"ARCHIVO DE TOKENS ({len(tokens)})"]
    filas.extend(f"  línea {t.linea:>3}, col {t.columna:>3}: {t.categoria:<26} {t.lexema}" for t in tokens)
    return "\n".join(filas)


def formatear_tabla(simbolos):
    salida = [f"TABLA DE SÍMBOLOS ({len(simbolos)})",
              f"  {'Nº':>3}  {'NOMBRE':<20} {'TIPO':<23} {'VALOR':<12} LÍNEA"]
    salida.extend(f"  {s['numero']:>3}  {s['nombre']:<20} {s['tipo']:<23} {s['valor']:<12} {s['linea']}"
                  for s in simbolos)
    return "\n".join(salida)


def reporte(strCadena, resultado=None):
    r = analizar(strCadena) if resultado is None else resultado
    out = [NOMBRE, f"Autores: {AUTORES}",
           f"Matriz: {NUM_ESTADOS} estados, {NUM_SIMBOLOS} símbolos (base {BASE})", ""]

    out.append(formatear_tokens(r["tokens"]))

    out.append(f"\nERRORES LÉXICOS ({len(r['errores'])})")
    for e in r["errores"]:
        out.append(f"  línea {e.linea}, columna {e.columna}: texto no válido '{e.fragmento}'")
        out.append(_linea_con_marca(e.texto, e.columna, e.fragmento))
        out.append(f"      Solución rápida: {e.sugerencia}")
    if not r["errores"]:
        out.append("  Sin errores léxicos.")

    out.append(f"\nADVERTENCIAS DE TABULACIÓN ({len(r['tabulacion'])})")
    out += [f"  {a}" for a in r["tabulacion"]] or ["  Sin advertencias."]

    out.append("\n" + formatear_tabla(r["simbolos"]))

    out.append("\nDIAGRAMA UML DEL ANÁLISIS (Mermaid)")
    out.append(diagrama_uml())
    return "\n".join(out)


if __name__ == "__main__":
    import sys
    inicializar()
    if len(sys.argv) > 1:
        print(reporte(open(sys.argv[1], encoding="utf-8").read()))
    else:
        import ventana
        ventana.abrir()
