"""
Verifica la lógica de autenticación del gateway: ejecuta el Lua REAL del plugin
pre-function de kong/kong.yml (rutas públicas, roles, caché de validación,
revocación al cerrar sesión, límite por usuario) contra dobles de kong / ngx /
resty.http, en LuaJIT como Kong.

Cada escenario imprime OK o FALLA; termina con código 1 si alguno falla.

Uso (desde la raíz del repo; necesita PyYAML y lupa):
    python scripts/verificar_kong.py [kong/kong.yml]
"""
import hashlib
import json
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")  # tildes legibles también en Windows

try:
    from lupa import luajit21 as lupa_mod  # la misma familia de VM que usa Kong (LuaJIT)
    MOTOR = "LuaJIT 2.1"
except ImportError:  # plataformas sin LuaJIT en lupa
    from lupa import lua54 as lupa_mod
    MOTOR = "Lua 5.4"

ruta = sys.argv[1] if len(sys.argv) > 1 else "kong/kong.yml"
kong_yml = yaml.safe_load(open(ruta, encoding="utf-8"))
codigo = next(p for p in kong_yml["plugins"] if p["name"] == "pre-function")["config"]["access"][0]

lua = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
reloj = {"t": 1_000_000}
store = {}  # key -> (value, expires_at)
auth = {"llamadas": 0, "modo": "ok", "role": "afiliado", "sub": "7", "exp": None}


def dict_get(_, k):
    v = store.get(k)
    if not v or (v[1] is not None and v[1] <= reloj["t"]):
        store.pop(k, None)
        return None
    return v[0]


def dict_set(_, k, v, ttl=None):
    store[k] = (v, reloj["t"] + ttl if ttl else None)
    return True


def dict_incr(_, k, n, init=0, ttl=None):
    actual = dict_get(None, k)
    if actual is None:
        store[k] = (init + n, reloj["t"] + ttl if ttl else None)
        return init + n
    store[k] = (actual + n, store[k][1])
    return actual + n


def http_request(url, opts):
    auth["llamadas"] += 1
    if auth["modo"] == "caido":
        return None, "connection refused"
    if auth["modo"] == "401":
        return lua.table_from({"status": 401, "body": '{"detail":"Token expirado"}'}), None
    requerido = opts["headers"]["X-Required-Role"]
    if requerido and requerido != auth["role"]:
        return lua.table_from({"status": 403, "body": '{"detail":"Rol insuficiente para este recurso"}'}), None
    cuerpo = {"sub": auth["sub"], "role": auth["role"], "jti": "j1", "exp": auth["exp"]}
    return lua.table_from({"status": 200, "body": json.dumps(cuerpo)}), None


def decode(s):
    try:
        return lua.table_from(json.loads(s))
    except Exception:
        return None


def encode(t):
    return json.dumps(dict(t))


ctx = {}
g = lua.globals()
g.py = lua.table_from({
    "dict_get": dict_get, "dict_set": dict_set, "dict_incr": dict_incr,
    "http_request": http_request, "decode": decode, "encode": encode,
    "now": lambda: reloj["t"], "md5": lambda s: hashlib.md5(s.encode()).hexdigest(),
})
lua.execute("""
  local dict = {}
  function dict:get(k) return py.dict_get(self, k) end
  function dict:set(k, v, ttl) return py.dict_set(self, k, v, ttl) end
  function dict:incr(k, n, init, ttl) return py.dict_incr(self, k, n, init, ttl) end
  ngx = { shared = { omnicitas_rl = dict }, time = function() return py.now() end,
          md5 = function(s) return py.md5(s) end }
  local http = { new = function()
    return { set_timeout = function() end,
             request_uri = function(self, url, opts) return py.http_request(url, opts) end }
  end }
  local cjson = { decode = function(s) return py.decode(s) end, encode = function(t) return py.encode(t) end }
  function require(nombre)
    if nombre == "resty.http" then return http end
    if nombre == "cjson.safe" then return cjson end
    error("require no permitido: " .. nombre)
  end
""")
acceso = lua.eval("function(src) return assert(load(src, 'pre-function')) end")(codigo)


def peticion(path, token="Bearer A"):
    ctx.clear()
    ctx.update({"status": None, "body": None, "upstream": {}})
    kong = lua.table_from({
        "request": lua.table_from({
            "get_path": lambda: path,
            "get_header": lambda h: token if h == "Authorization" else None,
        }),
        "response": lua.table_from({
            "set_header": lambda k, v: None,
            "exit": lambda s, b=None: ctx.update({"status": s, "body": b}),
        }),
        "service": lua.table_from({"request": lua.table_from({
            "set_header": lambda k, v: ctx["upstream"].__setitem__(k, v),
        })}),
    })
    g.kong = kong
    acceso()
    return ctx["status"] or 200, ctx["body"], dict(ctx["upstream"])


resultados = []


def ok(cond, msg):
    resultados.append(cond)
    print(("OK    " if cond else "FALLA ") + msg)


print(f"Motor: {MOTOR}")
st, _, up = peticion("/api/citas/mis-citas")
ok(st == 200 and auth["llamadas"] == 1 and up.get("X-User-Id") == "7", "1ª petición: valida en auth-service y propaga X-User-Id")
peticion("/api/citas/mis-citas")
peticion("/api/users/me")
ok(auth["llamadas"] == 1, "peticiones siguientes con el mismo token: sin llamar a auth-service")

st, body, _ = peticion("/api/admin/citas")
ok(st == 403 and auth["llamadas"] == 1 and "Rol insuficiente" in body, "rol incorrecto con token en caché: 403 sin llamar a auth-service")

reloj["t"] += 31
peticion("/api/citas/mis-citas")
ok(auth["llamadas"] == 2, "a los 31 s la caché vence y se vuelve a validar")

auth.update(llamadas=0, exp=reloj["t"] + 10)
peticion("/api/citas/mis-citas", token="Bearer CORTO")
reloj["t"] += 11
peticion("/api/citas/mis-citas", token="Bearer CORTO")
ok(auth["llamadas"] == 2, "token que vence en 10 s: la caché dura 10 s, no 30")
auth["exp"] = None

auth.update(llamadas=0, modo="401")
st1, _, _ = peticion("/api/citas/mis-citas", token="Bearer MALO")
st2, _, _ = peticion("/api/citas/mis-citas", token="Bearer MALO")
ok(st1 == st2 == 401 and auth["llamadas"] == 2, "respuestas 401 no se guardan en caché")
auth["modo"] = "ok"

auth["llamadas"] = 0
peticion("/api/citas/mis-citas", token="Bearer SALIR")
st, _, _ = peticion("/api/auth/logout", token="Bearer SALIR")
ok(st == 200, "logout pasa hacia auth-service (que revoca el token)")
st, body, _ = peticion("/api/citas/mis-citas", token="Bearer SALIR")
ok(st == 401 and "revocado" in body and auth["llamadas"] == 1, "después del logout el token se rechaza al instante (sin esperar la caché)")

auth["llamadas"] = 0
st, _, _ = peticion("/api/auth/login", token=None)
ok(st == 200 and auth["llamadas"] == 0, "ruta pública: sin validación")
st, _, _ = peticion("/api/citas/mis-citas", token=None)
ok(st == 401, "sin header Authorization: 401")

auth["modo"] = "caido"
st, _, _ = peticion("/api/citas/mis-citas", token="Bearer NUEVO")
ok(st == 503, "auth-service caído y token sin caché: 503")
auth["modo"] = "ok"

auth.update(sub="99")
codigos = [peticion("/api/citas/mis-citas", token="Bearer RL")[0] for _ in range(61)]
ok(codigos[:60].count(200) == 60 and codigos[60] == 429, "límite por usuario intacto: la petición 61 del minuto recibe 429")

auth["llamadas"] = 0
st, _, _ = peticion("/api/citas/reglas", token=None)
ok(st == 200 and auth["llamadas"] == 0, "GET /api/citas/reglas es público: sin token y sin validar")
st, _, _ = peticion("/api/citas/historial", token=None)
ok(st == 401, "las demás rutas de citas siguen exigiendo token")

auth.update(llamadas=0, role="afiliado")
st, _, _ = peticion("/api/ofertas-cupo/abc123/aceptar", token=None)
ok(st == 200 and auth["llamadas"] == 0, "oferta de lista de espera: pública (el token del enlace es la credencial)")
st, _, _ = peticion("/api/lista-espera", token=None)
ok(st == 401, "lista de espera del paciente: exige token")
auth.update(role="admin", sub="1")
st, body, _ = peticion("/api/lista-espera", token="Bearer ADMIN-EN-RUTA-PACIENTE")
ok(st == 403 and "Rol insuficiente" in body, "lista de espera del paciente: un admin no entra (rol afiliado)")
st, _, _ = peticion("/api/admin/lista-espera", token="Bearer ADMIN-LE")
ok(st == 200, "lista de espera de admin: entra con rol admin")

print(f"\n{sum(resultados)}/{len(resultados)} escenarios correctos")
sys.exit(0 if all(resultados) else 1)
