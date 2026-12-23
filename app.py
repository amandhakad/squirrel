#!/usr/bin/env python3
"""squirrel: tiny key/value snippet search. Stdlib only. Run: python3 app.py"""
import ast, glob, hashlib, hmac, json, operator, os, re, secrets, sqlite3, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = int(os.environ.get("SQUIRREL_PORT", 4004))
DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("SQUIRREL_DB", os.path.join(DIR, "squirrel.db"))
HTML = os.path.join(DIR, "index.html")
SPOT = os.path.join(DIR, "spotlight.html")

os.umask(0o077)  # files squirrel creates are readable by you only
# only pages served by squirrel itself may call the API (blocks other websites and DNS rebinding)
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ORIGINS = {"http://" + h for h in HOSTS}

db = sqlite3.connect(DB, check_same_thread=False)
db.execute("""CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL, value TEXT NOT NULL,
  hits INTEGER DEFAULT 0, updated REAL)""")
if "grp" not in [c[1] for c in db.execute("PRAGMA table_info(items)")]:
    db.execute("ALTER TABLE items ADD COLUMN grp TEXT NOT NULL DEFAULT ''")
db.execute("CREATE TABLE IF NOT EXISTS app_hits(path TEXT PRIMARY KEY, hits INTEGER DEFAULT 0)")
db.execute("CREATE TABLE IF NOT EXISTS secrets(id INTEGER PRIMARY KEY, name TEXT NOT NULL, hits INTEGER DEFAULT 0, updated REAL)")
db.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
db.execute("""CREATE TABLE IF NOT EXISTS todos(id INTEGER PRIMARY KEY, text TEXT NOT NULL,
  done INTEGER DEFAULT 0, pos REAL, created REAL, done_at REAL)""")
lock = threading.Lock()
items = []  # in-memory cache: search never touches disk


def reload():
    global items
    items = [dict(id=r[0], key=r[1], value=r[2], hits=r[3], updated=r[4], grp=r[5],
                  _k=r[1].lower(), _v=r[2].lower(), _g=r[5].lower())
             for r in db.execute("SELECT id,key,value,hits,updated,grp FROM items")]


def score(it, toks, q):
    s = 0.0
    for t in toks:
        if t in it["_k"]:
            s += 3
            if re.search(r"(^|\W)" + re.escape(t), it["_k"]):
                s += 2  # word-prefix match in key
        elif t in it["_g"]:
            s += 2
        elif t in it["_v"]:
            s += 1
        else:
            return 0  # every token must match somewhere
    if it["_k"] == q:
        s += 10
    elif it["_k"].startswith(q):
        s += 4
    return s + min(it["hits"], 20) * 0.1  # frequently copied floats up


def is_link(i):
    return re.match(r"https?://\S+$", i["value"].strip()) is not None


def search(q, limit=50, links=False, grp=None):
    q = q.strip().lower()
    pool = [i for i in items if is_link(i)] if links else items
    if grp is not None:
        pool = [i for i in pool if i["_g"] == grp.lower()]
    if not q:
        key = (lambda i: -i["hits"]) if links else (lambda i: -(i["updated"] or 0))
        return sorted(pool, key=key)[:limit]
    toks = q.split()
    scored = [(score(i, toks, q), i) for i in pool]
    scored = [x for x in scored if x[0] > 0]
    scored.sort(key=lambda x: -x[0])
    return [i for _, i in scored[:limit]]


def groups(links=False):
    out = {}
    for i in items:
        if i["grp"] and (not links or is_link(i)):
            g = out.setdefault(i["grp"], {"name": i["grp"], "count": 0, "hits": 0})
            g["count"] += 1; g["hits"] += i["hits"]
    return sorted(out.values(), key=lambda g: -g["hits"])


# ---------- spotlight: apps, calculator, time, entries in one ranked list ----------
APP_DIRS = ["/Applications", "/Applications/Utilities", "/System/Applications",
            "/System/Applications/Utilities", os.path.expanduser("~/Applications")]
_apps, _apps_at = [], 0.0


def apps():
    """Installed .app bundles, rescanned at most once a minute."""
    global _apps, _apps_at
    if time.time() - _apps_at > 60:
        paths = [p for d in APP_DIRS for p in glob.glob(d + "/*.app")]
        paths.append("/System/Library/CoreServices/Finder.app")
        hits = dict(db.execute("SELECT path, hits FROM app_hits"))
        seen, out = set(), []
        for p in sorted(paths):
            name = os.path.basename(p)[:-4]
            if name.lower() not in seen:
                seen.add(name.lower())
                out.append({"name": name, "path": p, "_n": name.lower(), "hits": hits.get(p, 0)})
        _apps, _apps_at = out, time.time()
    return _apps


def initials(n):
    return "".join(w[0] for w in re.split(r"[\s\-_.]+", n) if w)


def name_score(n, q):
    """How well a name matches: "vsc" -> "visual studio code" by initials."""
    ini = initials(n)
    if n == q: return 20
    if n.startswith(q): return 12
    if ini == q and len(q) > 1: return 11
    if re.search(r"(^|\W)" + re.escape(q), n): return 8
    if q in ini and len(q) > 1: return 7   # "gs" -> "Google Sheets", also mid-name
    if q in n: return 3
    return 0


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
       ast.USub: operator.neg, ast.UAdd: operator.pos}


def calc(q):
    """Safe arithmetic: numbers, + - * / // % ^ and brackets only. None if q isn't maths."""
    e = q.replace(",", "").replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**")
    if not re.fullmatch(r"[\d\s.+\-*/%()]+", e) or not re.search(r"\d\s*[-+*/%]", e):
        return None

    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return float(n.value)
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS: return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 1000: raise ValueError
            return OPS[type(n.op)](a, b)
        raise ValueError
    try:
        r = ev(ast.parse(e, mode="eval"))
    except Exception:
        return None
    if r != r or r in (float("inf"), float("-inf")): return None
    return str(int(r)) if r == int(r) and abs(r) < 1e15 else f"{r:.10g}"


def clock(mins, zone=""):
    """minutes since midnight -> '5:30 AM UTC' (+ day shift)"""
    shift = " (next day)" if mins >= 1440 else " (prev day)" if mins < 0 else ""
    h, m = divmod(mins % 1440, 60)
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'} {zone}{shift}"


def times(q):
    """'5:30 am', '5:50pm', '17:50', '5pm utc' -> conversions between the Mac's timezone and UTC."""
    lt = time.localtime()
    local, off = lt.tm_zone, lt.tm_gmtoff // 60   # e.g. "CET", +60 (follows daylight saving)
    if off == 0: return []                        # local time already is UTC
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(" + re.escape(local.lower()) + r"|local|utc)?", q)
    if not m or not (m[2] or m[3]): return []
    h, mi, ap, zone = int(m[1]), int(m[2] or 0), m[3], m[4]
    if mi > 59 or (ap and not 1 <= h <= 12) or h > 23: return []
    if ap: h = h % 12 + (12 if ap == "pm" else 0)
    t, out = h * 60 + mi, []
    if zone != "utc":
        r = clock(t - off, "UTC")
        out.append({"type": "time", "title": f"{clock(t, local)}  =  {r}", "sub": f"{local} → UTC", "value": r})
    if zone in (None, "utc"):
        r = clock(t + off, local)
        out.append({"type": "time", "title": f"{clock(t, 'UTC')}  =  {r}", "sub": f"UTC → {local}", "value": r})
    return out


def todo_list():
    """Open todos in their order, then the 10 most recently finished."""
    cols = "id, text, done, created, done_at"
    rows = db.execute(f"SELECT {cols} FROM todos WHERE done=0 ORDER BY pos").fetchall() + \
        db.execute(f"SELECT {cols} FROM todos WHERE done=1 ORDER BY done_at DESC LIMIT 10").fetchall()
    return [dict(id=r[0], text=r[1], done=bool(r[2]), created=r[3], done_at=r[4]) for r in rows]


def spot(q, grp=None, limit=8):
    raw = q.strip()
    q = raw.lower()
    if grp is not None:
        return [dict(public(i), type="entry") for i in search(q, limit, grp=grp)]
    top = [] if not q else times(q) or ([{"type": "calc", "title": "= " + c, "sub": q, "value": c}]
                                        if (c := calc(q)) is not None else [])
    if q.startswith("todo ") and raw[5:].strip():
        top = [{"type": "todoadd", "text": raw[5:].strip()}] + top
    ranked = []   # (score, row)
    if q and (sc := max(name_score(n, q) for n in ("todo", "todos", "tasks"))):
        n_open = db.execute("SELECT COUNT(*) FROM todos WHERE done=0").fetchone()[0]
        ranked.append((sc + 1, {"type": "todos", "name": "todo", "open": n_open}))
    if q and (sc := name_score("passwords", q)):
        ranked.append((sc + 1, {"type": "vault", "name": "passwords"}))
    for g in groups():
        sc = name_score(g["name"].lower(), q) if q else 4
        if sc: ranked.append((sc + 0.5, dict(g, type="group")))
    if q:
        for a in apps():
            sc = name_score(a["_n"], q)
            if sc: ranked.append((sc + min(a["hits"], 20) * 0.2, {"type": "app", "name": a["name"], "path": a["path"]}))
        toks = q.split()
        for i in items:
            sc = score(i, toks, q)
            if sc: ranked.append((sc, dict(public(i), type="entry")))
    else:
        ranked += [(0, dict(public(i), type="entry")) for i in search("", limit)]
    ranked.sort(key=lambda x: -x[0])
    return top + [r for _, r in ranked][:limit - len(top)]


# ---------- passwords: values live in the macOS Keychain, the db only holds names ----------
KC = os.environ.get("SQUIRREL_KC", "squirrel-passwords")  # Keychain service; account = secret id
SECURITY = "/usr/bin/security"
tokens = {}                        # unlock token -> expiry time
fails, locked_until = 0, 0.0       # wrong-PIN throttle


def kc_set(acct, pw):
    subprocess.run([SECURITY, "add-generic-password", "-U", "-s", KC, "-a", acct, "-w", pw],
                   check=True, capture_output=True)


def kc_get(acct):
    return subprocess.run([SECURITY, "find-generic-password", "-s", KC, "-a", acct, "-w"],
                          check=True, capture_output=True, text=True).stdout.rstrip("\n")


def kc_del(acct):
    subprocess.run([SECURITY, "delete-generic-password", "-s", KC, "-a", acct], capture_output=True)


def pin_hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200_000).hex()


def setting(k):
    r = db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    return r and r[0]


def unlock(pin):
    """Check (or, the first time, set) the 4-character code. Returns a token or an error message."""
    global fails, locked_until
    if not re.fullmatch(r"[A-Za-z0-9]{4}", pin or ""):
        return None, "The code must be 4 letters or digits."
    if time.time() < locked_until:
        return None, f"Too many wrong codes. Try again in {int(locked_until - time.time()) + 1}s."
    stored = setting("pin")
    if stored is None:
        salt = secrets.token_hex(16)
        db.execute("INSERT INTO settings VALUES('pin', ?)", (salt + "$" + pin_hash(pin, salt),))
        db.commit()
    else:
        salt, h = stored.split("$")
        if not hmac.compare_digest(pin_hash(pin, salt), h):
            fails += 1
            if fails >= 5:   # 30s, 60s, 120s ... up to an hour
                locked_until = time.time() + min(3600, 30 * 2 ** (fails - 5))
            return None, "Wrong code."
    fails = 0
    t = secrets.token_urlsafe(24)
    tokens[t] = time.time() + 120
    return t, None


def valid(t):
    """Tokens last 2 minutes from their last use."""
    now = time.time()
    for k in [k for k, e in tokens.items() if e < now]:
        del tokens[k]
    if t not in tokens:
        return False
    tokens[t] = now + 120
    return True


def pass_list(q):
    q = q.strip().lower()
    rows = [dict(id=r[0], name=r[1], hits=r[2]) for r in db.execute("SELECT id, name, hits FROM secrets")]
    if q:
        rows = [(name_score(r["name"].lower(), q) or (3 if all(t in r["name"].lower() for t in q.split()) else 0), r)
                for r in rows]
        rows = [r for sc, r in sorted(rows, key=lambda x: (-x[0], -x[1]["hits"])) if sc]
    else:
        rows.sort(key=lambda r: (-r["hits"], r["name"].lower()))
    return rows


def public(i):
    return {k: i[k] for k in ("id", "key", "value", "hits", "updated", "grp")}


class H(BaseHTTPRequestHandler):
    def send(self, code, body=b"", ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def allowed(self, write):
        if self.headers.get("Host") not in HOSTS:
            return False
        origin = self.headers.get("Origin")   # browsers always send it on cross-site writes
        return not write or origin is None or origin in ORIGINS

    def do_GET(self):
        if not self.allowed(False):
            return self.send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        if u.path == "/":
            return self.send(200, open(HTML, "rb").read(), "text/html; charset=utf-8")
        if u.path == "/spotlight":
            return self.send(200, open(SPOT, "rb").read(), "text/html; charset=utf-8")
        if u.path == "/api/search":
            qs = parse_qs(u.query)
            q, links = qs.get("q", [""])[0], qs.get("links", [""])[0] == "1"
            grp = qs["grp"][0] if "grp" in qs else None
            return self.send(200, [public(i) for i in search(q, links=links, grp=grp)])
        if u.path == "/api/spot":
            qs = parse_qs(u.query)
            return self.send(200, spot(qs.get("q", [""])[0], qs["grp"][0] if "grp" in qs else None))
        if u.path == "/api/todos":
            return self.send(200, todo_list())
        if u.path == "/api/groups":
            links = parse_qs(u.query).get("links", [""])[0] == "1"
            return self.send(200, groups(links))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.allowed(True):
            return self.send(403, {"error": "forbidden"})
        p = urlparse(self.path).path
        if p.startswith("/api/pass/"):
            return self.passwords(p[10:])
        if p == "/api/todos" or p.startswith("/api/todos/"):
            return self.todos(p)
        with lock:
            if p == "/api/items":
                d = self.body()
                k, v = (d.get("key") or "").strip(), d.get("value") or ""
                g = (d.get("grp") or "").strip()
                if not k:
                    return self.send(400, {"error": "key required"})
                if d.get("id"):
                    db.execute("UPDATE items SET key=?,value=?,grp=?,updated=? WHERE id=?",
                               (k, v, g, time.time(), d["id"]))
                else:
                    db.execute("INSERT INTO items(key,value,grp,updated) VALUES(?,?,?,?)",
                               (k, v, g, time.time()))
            elif m := re.fullmatch(r"/api/items/(\d+)/hit", p):
                db.execute("UPDATE items SET hits=hits+1 WHERE id=?", (m[1],))
            elif p == "/api/apps/hit":
                path = self.body().get("path", "")
                db.execute("INSERT INTO app_hits(path, hits) VALUES(?, 1) "
                           "ON CONFLICT(path) DO UPDATE SET hits = hits + 1", (path,))
                for a in _apps:
                    if a["path"] == path: a["hits"] += 1
                db.commit()
                return self.send(200, {"ok": True})
            elif m := re.fullmatch(r"/api/items/(\d+)/delete", p):
                db.execute("DELETE FROM items WHERE id=?", (m[1],))
            else:
                return self.send(404, {"error": "not found"})
            db.commit()
            reload()
        self.send(200, {"ok": True})

    def passwords(self, action):
        d = self.body()
        with lock:
            if action == "status":
                return self.send(200, {"pinSet": setting("pin") is not None})
            if action == "unlock":
                t, err = unlock(d.get("pin"))
                return self.send(200, {"token": t} if t else {"error": err})
            if not valid(d.get("token")):
                return self.send(401, {"error": "locked"})
            if action == "list":
                return self.send(200, pass_list(d.get("q", "")))
            if action == "get":
                r = db.execute("SELECT id FROM secrets WHERE id=?", (d.get("id"),)).fetchone()
                if not r:
                    return self.send(404, {"error": "not found"})
                db.execute("UPDATE secrets SET hits=hits+1 WHERE id=?", (r[0],)); db.commit()
                try:
                    return self.send(200, {"password": kc_get(str(r[0]))})
                except subprocess.CalledProcessError:
                    return self.send(500, {"error": "not found in Keychain"})
            if action == "add":
                name, pw = (d.get("name") or "").strip(), d.get("password") or ""
                if not name or not pw:
                    return self.send(400, {"error": "name and password required"})
                cur = db.execute("INSERT INTO secrets(name, updated) VALUES(?, ?)", (name, time.time()))
                try:
                    kc_set(str(cur.lastrowid), pw)
                except subprocess.CalledProcessError:
                    db.rollback()
                    return self.send(500, {"error": "could not save to Keychain"})
                db.commit()
                return self.send(200, {"ok": True})
            if action == "delete":
                kc_del(str(d.get("id")))
                db.execute("DELETE FROM secrets WHERE id=?", (d.get("id"),)); db.commit()
                return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})

    def todos(self, p):
        """POST /api/todos {text, done?} add · /api/todos/<id> {text?, done?} update ·
        /api/todos/<id>/delete · /api/todos/<id>/move {dir: -1|1}"""
        d, now = self.body(), time.time()
        with lock:
            if p == "/api/todos":
                text = (d.get("text") or "").strip()
                if not text:
                    return self.send(400, {"error": "text required"})
                pos = (db.execute("SELECT MAX(pos) FROM todos").fetchone()[0] or 0) + 1
                done = 1 if d.get("done") else 0
                cur = db.execute("INSERT INTO todos(text, done, pos, created, done_at) VALUES(?,?,?,?,?)",
                                 (text, done, pos, now, now if done else None))
                db.commit()
                return self.send(200, {"id": cur.lastrowid})
            m = re.fullmatch(r"/api/todos/(\d+)(/delete|/move)?", p)
            if not m:
                return self.send(404, {"error": "not found"})
            tid, action = int(m[1]), m[2]
            if action == "/delete":
                db.execute("DELETE FROM todos WHERE id=?", (tid,))
            elif action == "/move":   # swap places with the open todo above/below
                me = db.execute("SELECT pos FROM todos WHERE id=?", (tid,)).fetchone()
                if me:
                    up = d.get("dir", 1) < 0
                    other = db.execute("SELECT id, pos FROM todos WHERE done=0 AND pos " + ("<" if up else ">") +
                                       " ? ORDER BY pos " + ("DESC" if up else "ASC") + " LIMIT 1", (me[0],)).fetchone()
                    if other:
                        db.execute("UPDATE todos SET pos=? WHERE id=?", (other[1], tid))
                        db.execute("UPDATE todos SET pos=? WHERE id=?", (me[0], other[0]))
            else:
                if (text := (d.get("text") or "").strip()):
                    db.execute("UPDATE todos SET text=? WHERE id=?", (text, tid))
                if "done" in d:
                    db.execute("UPDATE todos SET done=?, done_at=? WHERE id=?",
                               (1 if d["done"] else 0, now if d["done"] else None, tid))
            db.commit()
        self.send(200, {"ok": True})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    reload()
    print(f"squirrel on http://localhost:{PORT}  (db: {DB})")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
