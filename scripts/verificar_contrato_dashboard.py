"""
Verifica que los tipos del dashboard en el frontend coincidan con los contratos del backend.

Compara, campo por campo (incluidos objetos anidados y listas), los modelos
Pydantic de cada servicio (schemas_estadisticas.py) con las interfaces de
frontend/src/features/indicadores/types.ts. Si alguien renombra o agrega un
campo en un lado y no en el otro, falla y dice cuál.

Uso (desde la raíz del repo; solo necesita pydantic):
    python scripts/verificar_contrato_dashboard.py
"""
import importlib.util
import re
import sys


def cargar(ruta, nombre):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo

def campos_schema(modelo):
    """{ruta: set(campos)} recorriendo el JSON schema (objetos anidados y listas de objetos)."""
    schema = modelo.model_json_schema()
    defs = schema.get("$defs", {})
    salida = {}
    def visitar(nodo, ruta):
        if "$ref" in nodo: nodo = defs[nodo["$ref"].split("/")[-1]]
        for opcion in nodo.get("anyOf", []):
            if opcion.get("type") != "null": visitar(opcion, ruta)
        if nodo.get("type") == "array": visitar(nodo["items"], ruta + "[]")
        if "properties" in nodo:
            salida[ruta] = set(nodo["properties"])
            for k, v in nodo["properties"].items(): visitar(v, f"{ruta}.{k}")
    visitar(schema, "")
    return salida

ts = open("frontend/src/features/indicadores/types.ts", encoding="utf-8").read()
def campos_ts(interfaz):
    """Campos de una interfaz TS, con objetos anidados en línea ({ ... } y { ... }[])."""
    cuerpo = re.search(r"export interface " + interfaz + r"\s*\{(.*?)\n\}", ts, re.S).group(1)
    salida = {}

    def parsear(texto, ruta):
        texto = re.sub(r"/\*.*?\*/|//[^\n]*", "", texto, flags=re.S)
        nivel, actual, campos = 0, "", []
        for ch in texto:
            if ch == "{": nivel += 1
            if ch == "}": nivel -= 1
            if ch in ";\n" and nivel == 0:
                if actual.strip(): campos.append(actual.strip())
                actual = ""
            else: actual += ch
        if actual.strip(): campos.append(actual.strip())
        salida[ruta] = set()
        for c in campos:
            m = re.match(r"(\w+)\??\s*:\s*(.*)$", c, re.S)
            if not m: continue
            nombre, tipo = m.groups(); salida[ruta].add(nombre); tipo = tipo.strip()
            sub = f"{ruta}.{nombre}"
            if tipo.startswith("{"):
                interno = tipo[1:tipo.rindex("}")]
                parsear(interno, sub + ("[]" if tipo.endswith("[]") else ""))
            elif re.fullmatch(r"(Grupo|GrupoSimple)\[\]", tipo):
                salida.update({sub + "[]" + k: v for k, v in campos_ts(tipo[:-2]).items()})
    parsear(cuerpo, "")
    return salida

servicios = [
    ("services/appointment-service/src/schemas_estadisticas.py", "EstadisticasCitas"),
    ("services/user-service/src/schemas_estadisticas.py", "EstadisticasAfiliados"),
    ("services/medical-service/src/schemas_estadisticas.py", "EstadisticasAgenda"),
]
fallas = 0
for ruta, modelo in servicios:
    backend = campos_schema(getattr(cargar(ruta, modelo), modelo))
    frontend = campos_ts(modelo)
    for clave in sorted(set(backend) | set(frontend)):
        b, f = backend.get(clave, set()), frontend.get(clave, set())
        if b != f:
            fallas += 1
            print(f"FALLA {modelo}{clave or '(raíz)'}: solo backend={sorted(b - f)} solo frontend={sorted(f - b)}")
    print(f"{modelo}: {len(backend)} objetos comparados")
print("CONTRATO OK" if not fallas else f"{fallas} diferencias"); sys.exit(1 if fallas else 0)
