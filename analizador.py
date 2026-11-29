import re
from collections import namedtuple

import pyodbc

NOMBRE = "Analizador léxico OLLIN"
AUTORES = "Daniela Espinosa; Fernando Campos; Karla Villa"

SERVIDOR = r"localhost\SQLEXPRESS"
BASE = "OLLIN"
DRIVER = "ODBC Driver 17 for SQL Server"

INICIAL, ERROR = "q0", "qERR"
SANGRIA_MULTIPLO = 5
TIPOS_DATO = {"PR_INTEGER": "INTEGER", "PR_DECIMAL": "DECIMAL", "PR_STRING": "STRING"}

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


def sugerir(fragmento):
    if fragmento.isalpha() and fragmento.islower():
        return f"El lenguaje solo acepta mayúsculas: escriba '{fragmento.upper()}' en lugar de '{fragmento}'."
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
    lstTokens, lstErrores = [], []
    for intNum, strLinea in enumerate(strCadena.splitlines() or [""], 1):
        intI = 0
        while intI < len(strLinea):
            if strLinea[intI] in (" ", "\t"):
                intI += 1
                continue
            m = mayor_lexema(strLinea, intI)
            if m is None:
                j = intI + 1
                while j < len(strLinea) and strLinea[j] not in (" ", "\t") and mayor_lexema(strLinea, j) is None:
                    j += 1
                fragmento = strLinea[intI:j]
                lstErrores.append(ErrorLexico(intNum, intI + 1, fragmento, strLinea, sugerir(fragmento)))
                intI = j
                continue
            intFin, strCategoria = m
            if strCategoria != "COMENTARIO":
                lstTokens.append(Token(intNum, intI + 1, strLinea[intI:intFin], strCategoria))
            intI = intFin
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
    errores_pos = {(e.linea, e.columna) for e in lstErrores}
    lstTabla = []
    for t in lstTokens:
        if t.categoria == "IDENTIFICADOR" and not buscar(lstTabla, t.lexema):
            lstTabla.append({"numero": len(lstTabla) + 1, "nombre": t.lexema,
                             "tipo": "sin declarar", "valor": "", "linea": t.linea})
    for k, t in enumerate(lstTokens):
        if t.categoria != "IDENTIFICADOR":
            continue
        tipo = None
        if k >= 2 and lstTokens[k - 2].categoria == "PR_VAR" and lstTokens[k - 1].categoria in TIPOS_DATO:
            tipo = TIPOS_DATO[lstTokens[k - 1].categoria]
        valor = None
        if (k + 2 < len(lstTokens) and lstTokens[k + 1].categoria == "ASIGNACION"
                and lstTokens[k + 2].categoria in ("CN", "CADENA")
                and lstTokens[k + 1].linea == t.linea and lstTokens[k + 2].linea == t.linea
                and not _hay_error_entre(t, lstTokens[k + 1], errores_pos)):
            valor = lstTokens[k + 2].lexema
        asignar_valores(lstTabla, t.lexema, tipo=tipo, valor=valor)
    return lstTabla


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
    class Ventana { +abrir() +analizar() +guardar_uml() +buscar_simbolo() }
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


def reporte(strCadena):
    if matTransicion is None:
        inicializar()
    r = analizar(strCadena)
    out = [NOMBRE, f"Autores: {AUTORES}",
           f"Matriz: {NUM_ESTADOS} estados, {NUM_SIMBOLOS} símbolos (base {BASE})", ""]

    out.append(f"ARCHIVO DE TOKENS ({len(r['tokens'])})")
    out += [f"  línea {t.linea:>3}, col {t.columna:>3}: {t.categoria:<26} {t.lexema}" for t in r["tokens"]]

    out.append(f"\nERRORES LÉXICOS ({len(r['errores'])})")
    for e in r["errores"]:
        out.append(f"  línea {e.linea}, columna {e.columna}: texto no válido '{e.fragmento}'")
        out.append(_linea_con_marca(e.texto, e.columna, e.fragmento))
        out.append(f"      Solución rápida: {e.sugerencia}")
    if not r["errores"]:
        out.append("  Sin errores léxicos.")

    out.append(f"\nADVERTENCIAS DE TABULACIÓN ({len(r['tabulacion'])})")
    out += [f"  {a}" for a in r["tabulacion"]] or ["  Sin advertencias."]

    out.append(f"\nTABLA DE SÍMBOLOS ({len(r['simbolos'])})")
    out.append(f"  {'Nº':>3}  {'NOMBRE':<20} {'TIPO DE DATO':<14} {'VALOR':<12} LÍNEA")
    out += [f"  {s['numero']:>3}  {s['nombre']:<20} {s['tipo']:<14} {s['valor']:<12} {s['linea']}"
            for s in r["simbolos"]]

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
